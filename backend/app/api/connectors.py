from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import Ctx, get_ctx, require_role
from app.integrations.base import SPECS, configured
from app.models import DataSource
from app.services.common import audit

router = APIRouter(prefix="/connectors", tags=["connectors"])


def _view(kind: str, ds: DataSource | None) -> dict:
    s = SPECS[kind]
    credentials_configured = configured(kind)
    if kind == "google_maps":
        status = "ready" if credentials_configured else "not_configured"
        note = (
            "APIFY_API_TOKEN est configuré. L'import à la demande est disponible ; la synchronisation automatique n'est pas implémentée."
            if credentials_configured
            else "APIFY_API_TOKEN n'est pas configuré côté serveur."
        )
    else:
        status = ds.status if ds else "not_connected"
        if not credentials_configured:
            status = "not_configured"
        note = "Aucune connexion active : les identifiants de l'application ne sont pas configurés côté serveur." if not credentials_configured else "OAuth/synchronisation à brancher (voir docs/CONNECTORS.md)."
    return {"kind": kind, "label": s.label, "status": status, "scopes": s.scopes, "required_env": s.env_vars, "docs": s.docs, "credentials_configured": configured(kind),
            "last_sync_at": ds.last_sync_at if ds else None, "sync_implemented": s.sync_implemented,
            "note": note}


@router.get("")
def list_connectors(ctx: Ctx = Depends(get_ctx)):
    rows = {d.kind: d for d in ctx.db.scalars(select(DataSource).where(DataSource.company_id == ctx.company_id))}
    return [_view(k, rows.get(k)) for k in SPECS]


@router.post("/{kind}/sync")
def sync(kind: str, ctx: Ctx = Depends(require_role("admin"))):
    if kind not in SPECS:
        raise HTTPException(404, "Connecteur inconnu")
    audit(ctx.db, "connector.sync_refused", ctx.user.id, ctx.company_id, {"kind": kind})
    ctx.db.commit()
    if not configured(kind):
        raise HTTPException(409, "Connecteur non configuré : renseignez les identifiants officiels (voir docs/CONNECTORS.md). Aucune synchronisation simulée.")
    raise HTTPException(501, "Synchronisation non implémentée dans cette version.")
