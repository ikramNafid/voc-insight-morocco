from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import Ctx, get_ctx, require_role
from app.core.config import settings
from app.integrations.base import SPECS, configured, missing_vars
from app.models import DataSource
from app.schemas import ConnectorSyncIn
from app.services import connectors as svc
from app.services.common import audit

router = APIRouter(prefix="/connectors", tags=["connectors"])


def _view(kind: str, ds: DataSource | None, db, company_id: int) -> dict:
    spec = SPECS[kind]
    is_configured = configured(kind)
    status = ds.status if ds else "not_connected"
    connected = False
    locations_count = selected_count = 0
    last_sync = None
    if kind == svc.GOOGLE_KIND:
        cred = svc.get_credential(db, company_id, kind)
        connected = bool(is_configured and cred and cred.status == "connected")
        locations_count, selected_count = svc.connector_counts(db, company_id)
        last_sync = svc.run_payload(svc.latest_sync_run(db, company_id, kind))
        if not is_configured:
            status = "not_configured"
        elif cred and cred.status == "expired":
            status = "expired"
        elif ds:
            status = ds.status
        else:
            status = "connected" if connected else "not_connected"
    elif not is_configured:
        status = "not_configured"

    if not is_configured:
        note = "Aucune connexion active : les identifiants de l'application ne sont pas configurés côté serveur."
    elif kind == svc.GOOGLE_KIND and connected:
        note = "Compte Google connecté. Actualisez les établissements, sélectionnez-en un puis synchronisez ses avis."
    elif kind == svc.GOOGLE_KIND:
        note = "Cliquez sur « Connecter Google » pour autoriser l'accès en lecture aux avis de vos établissements."
    elif spec.sync_implemented:
        note = "Connecteur configuré. Synchronisation disponible."
    else:
        note = "OAuth/synchronisation à brancher (voir docs/CONNECTORS.md)."

    return {
        "kind": kind, "label": spec.label, "status": status, "scopes": spec.scopes, "required_env": spec.env_vars,
        "missing_env": missing_vars(kind), "docs": spec.docs, "credentials_configured": is_configured,
        "sync_implemented": spec.sync_implemented, "oauth_available": kind == svc.GOOGLE_KIND and is_configured,
        "oauth_redirect_uri": settings.GOOGLE_REDIRECT_URI if kind == svc.GOOGLE_KIND else None,
        "connected": connected,
        "locations_count": locations_count, "selected_count": selected_count, "last_sync": last_sync,
        "last_sync_at": ds.last_sync_at if ds else None, "note": note,
    }


@router.get("")
def list_connectors(ctx: Ctx = Depends(get_ctx)):
    rows = {d.kind: d for d in ctx.db.scalars(select(DataSource).where(DataSource.company_id == ctx.company_id))}
    return [_view(k, rows.get(k), ctx.db, ctx.company_id) for k in SPECS]


@router.post("/{kind}/sync")
def sync(kind: str, bg: BackgroundTasks, data: ConnectorSyncIn | None = None, ctx: Ctx = Depends(require_role("admin"))):
    """Point d'entrée générique conservé pour compatibilité. Google dispose aussi d'une route dédiée."""
    if kind not in SPECS:
        raise HTTPException(404, "Connecteur inconnu")
    if not configured(kind):
        audit(ctx.db, "connector.sync_refused", ctx.user.id, ctx.company_id, {"kind": kind, "reason": "not_configured"})
        ctx.db.commit()
        raise HTTPException(409, "Connecteur non configuré : renseignez les identifiants officiels (voir docs/CONNECTORS.md). Aucune synchronisation simulée.")
    if kind != svc.GOOGLE_KIND:
        audit(ctx.db, "connector.sync_refused", ctx.user.id, ctx.company_id, {"kind": kind, "reason": "not_implemented"})
        ctx.db.commit()
        raise HTTPException(501, "Synchronisation non implémentée pour ce connecteur dans cette version.")
    try:
        run = svc.queue_sync(ctx.db, ctx.company_id, ctx.user.id, bg, data.run_analysis if data else True)
    except svc.NotConnected as exc:
        raise HTTPException(409, str(exc))
    except svc.SyncAlreadyRunning as exc:
        raise HTTPException(409, str(exc))
    except svc.ConnectorError as exc:
        raise HTTPException(422, str(exc))
    return svc.run_payload(run)
