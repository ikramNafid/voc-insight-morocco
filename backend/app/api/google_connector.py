"""Routes dédiées au connecteur Google Business Profile.

Le callback OAuth est public par nécessité (redirection navigateur depuis Google) mais reste
protégé par un `state` aléatoire, haché en base, à usage unique et lié à l'entreprise/utilisateur
qui a initié la connexion. Aucun identifiant d'entreprise n'est accepté depuis l'URL de callback.
"""
from __future__ import annotations

import logging
from urllib.parse import quote

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from fastapi.responses import RedirectResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Ctx, get_ctx, require_role
from app.core.config import settings
from app.core.db import get_db
from app.integrations import google_business as gb
from app.integrations.base import configured
from app.models import DataSourceLocation
from app.schemas import ConnectorSyncIn, LocationSelectIn
from app.services import connectors as svc
from app.services.common import audit

router = APIRouter(prefix="/connectors/google_maps", tags=["connectors"])
log = logging.getLogger("voc.connectors.api")


def _redirect(status: str, reason: str | None = None) -> RedirectResponse:
    url = f"{settings.FRONTEND_URL.rstrip('/')}/app/connectors?google={quote(status)}"
    if reason:
        url += f"&reason={quote(reason[:400])}"
    return RedirectResponse(url, status_code=303)


def _require_google_config() -> None:
    if not configured("google_maps"):
        raise HTTPException(409, "Google Business Profile n'est pas configuré côté serveur (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).")


def _google_error(exc: gb.GoogleError) -> HTTPException:
    message = str(exc)
    if isinstance(exc, gb.GoogleAPIError) and exc.status_code == 403:
        message += (" — Vérifiez que l'accès à la Google Business Profile API est approuvé pour ce projet Google Cloud "
                    "(quota 0 QPM = projet non approuvé).")
    return HTTPException(502, message)


def _location_payload(loc: DataSourceLocation) -> dict:
    return {"id": loc.id, "external_id": loc.external_id, "account_id": loc.account_id, "title": loc.title,
            "address": loc.address, "is_selected": loc.is_selected}


@router.get("/oauth/start")
def oauth_start(ctx: Ctx = Depends(require_role("admin"))):
    """Génère l'URL d'autorisation Google. Le frontend y redirige le navigateur."""
    _require_google_config()
    state = svc.create_oauth_state(ctx.db, ctx.company_id, ctx.user.id)
    audit(ctx.db, "connector.google_oauth_started", ctx.user.id, ctx.company_id)
    ctx.db.commit()
    try:
        url = gb.authorization_url(state)
    except gb.GoogleError as exc:
        raise _google_error(exc)
    return {"authorization_url": url, "expires_in": svc.OAUTH_STATE_MINUTES * 60}


@router.get("/oauth/callback")
def oauth_callback(code: str | None = None, state: str | None = None, error: str | None = None,
                   db: Session = Depends(get_db)):
    """Callback public Google. Ne renvoie jamais de jeton : redirige vers l'interface."""
    if error:
        return _redirect("error", f"Autorisation refusée par Google : {error}")
    if not code or not state:
        return _redirect("error", "Paramètres OAuth manquants (code ou state).")
    st = svc.consume_oauth_state(db, state)
    if st is None:
        return _redirect("error", "État OAuth invalide, expiré ou déjà utilisé. Recommencez la connexion.")
    try:
        tokens = gb.exchange_code(code)
        svc.save_credentials(db, st.company_id, st.user_id, tokens)
    except gb.GoogleError as exc:
        log.warning("Échange OAuth Google refusé : %s", exc)
        audit(db, "connector.google_oauth_failed", st.user_id, st.company_id, {"error": str(exc)[:300]})
        db.commit()
        return _redirect("error", str(exc))
    except Exception as exc:  # erreur inattendue : on ne renvoie pas de détail technique au navigateur
        log.exception("Callback OAuth Google en échec")
        db.rollback()
        audit(db, "connector.google_oauth_failed", st.user_id, st.company_id, {"error": type(exc).__name__})
        db.commit()
        return _redirect("error", "La connexion Google a échoué. Consultez les journaux du serveur.")
    audit(db, "connector.google_connected", st.user_id, st.company_id)
    db.commit()
    return _redirect("connected")


@router.post("/oauth/disconnect")
def disconnect(ctx: Ctx = Depends(require_role("admin"))):
    removed = svc.disconnect_google(ctx.db, ctx.company_id, ctx.user.id)
    if not removed:
        raise HTTPException(409, "Aucun compte Google connecté.")
    return {"message": "Compte Google déconnecté. Les avis déjà collectés sont conservés."}


@router.get("/locations")
def locations(refresh: bool = False, ctx: Ctx = Depends(get_ctx)):
    _require_google_config()
    cred = svc.get_credential(ctx.db, ctx.company_id)
    if cred is None or cred.status != "connected":
        raise HTTPException(409, "Connectez d'abord votre compte Google.")
    try:
        rows = svc.list_locations(ctx.db, ctx.company_id)
        if refresh or not rows:
            rows, accounts = svc.refresh_locations(ctx.db, ctx.company_id)
        else:
            accounts = len({r.account_id for r in rows if r.account_id})
    except svc.NotConnected as exc:
        raise HTTPException(409, str(exc))
    except gb.GoogleError as exc:
        raise _google_error(exc)
    return {"locations": [_location_payload(loc) for loc in rows], "accounts": accounts}


@router.post("/locations/{location_id}/select")
def select_location(location_id: int, data: LocationSelectIn, ctx: Ctx = Depends(require_role("admin"))):
    loc = ctx.db.scalar(select(DataSourceLocation).where(DataSourceLocation.id == location_id, DataSourceLocation.company_id == ctx.company_id))
    if loc is None:
        raise HTTPException(404, "Établissement introuvable")
    loc.is_selected = data.selected
    audit(ctx.db, "connector.google_location_selection", ctx.user.id, ctx.company_id, {"location_id": loc.id, "selected": data.selected})
    ctx.db.commit()
    return _location_payload(loc)


@router.post("/sync")
def sync(bg: BackgroundTasks, data: ConnectorSyncIn | None = None, ctx: Ctx = Depends(require_role("admin"))):
    _require_google_config()
    try:
        run = svc.queue_sync(ctx.db, ctx.company_id, ctx.user.id, bg, data.run_analysis if data else True)
    except svc.NotConnected as exc:
        raise HTTPException(409, str(exc))
    except svc.SyncAlreadyRunning as exc:
        raise HTTPException(409, str(exc))
    except svc.ConnectorError as exc:
        raise HTTPException(422, str(exc))
    return svc.run_payload(run)


@router.get("/sync-runs")
def sync_runs(ctx: Ctx = Depends(get_ctx)):
    return [svc.run_payload(r) for r in svc.sync_history(ctx.db, ctx.company_id)]
