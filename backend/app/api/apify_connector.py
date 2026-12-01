"""Connecteur Apify (indépendant des connecteurs Google).

Garde-fou: la collecte/export réelle des avis Google Maps via Apify est bloquée
par défaut tant que APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION n'est pas validé.
"""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import StreamingResponse
from sqlalchemy import select

from app.api.deps import Ctx, get_ctx, require_role
from app.integrations import apify
from app.models import DataSource
from app.schemas import ApifyRunIn
from app.services.common import audit

router = APIRouter(prefix="/connectors/apify", tags=["connectors"])
KIND = "apify"
LABEL = "Google Maps Reviews – Apify"


def _get_or_create_source(db, company_id: int) -> DataSource:
    ds = db.scalar(select(DataSource).where(DataSource.company_id == company_id, DataSource.kind == KIND))
    if ds:
        return ds
    ds = DataSource(company_id=company_id, kind=KIND, name=LABEL,
                    status="configured" if apify.configured() else "not_configured", config={})
    db.add(ds)
    db.flush()
    return ds


def _http_error(exc: Exception) -> HTTPException:
    if isinstance(exc, apify.ApifyConfigError):
        return HTTPException(409, str(exc))
    if isinstance(exc, apify.ApifyRightsError):
        return HTTPException(403, str(exc))
    if isinstance(exc, apify.ApifyAPIError):
        status = exc.status_code or 502
        if status < 400:
            status = 502
        return HTTPException(status, str(exc))
    if isinstance(exc, apify.ApifyError):
        return HTTPException(422, str(exc))
    return HTTPException(500, "Erreur Apify inattendue")


@router.get("/status")
def status(ctx: Ctx = Depends(get_ctx)):
    configured = apify.configured()
    rights = apify.rights_acknowledged()
    ds = db_source = ctx.db.scalar(select(DataSource).where(DataSource.company_id == ctx.company_id, DataSource.kind == KIND))
    last_run = (db_source.config or {}).get("last_run") if db_source and isinstance(db_source.config, dict) else None
    return {
        "kind": KIND,
        "label": LABEL,
        "configured": configured,
        "status": "configured" if configured else "not_configured",
        "missing_env": apify.missing_env(),
        "actor_id": apify.actor_id(),
        "rights_acknowledged": rights,
        "collection_enabled": configured and rights,
        "storage_policy": "no_durable_review_storage_until_validated",
        "last_run": last_run,
        "docs": "Connecteur Apify indépendant. Token serveur uniquement. Collecte/export bloqués tant que les droits Google/Apify ne sont pas validés.",
        "rights_notice": (
            "Le paiement Apify n'autorise pas automatiquement la réutilisation des avis Google Maps. "
            "Vérifiez les conditions Apify, les conditions Google Maps/Google, et les droits de stockage, export CSV et analyse NLP "
            "avant toute collecte réelle."
        ),
    }


@router.post("/test-connection")
def test_connection(ctx: Ctx = Depends(require_role("admin"))):
    """Teste la connexion Apify (métadonnées acteur uniquement). Aucun run, aucun dataset, aucun avis."""
    if not apify.configured():
        return {
            "ok": False,
            "status": "not_configured",
            "message": "Apify n'est pas configuré côté serveur (APIFY_API_TOKEN manquant).",
            "actor_id": apify.actor_id(),
        }
    try:
        actor = apify.get_actor()
        return {
            "ok": True,
            "status": "connected",
            "message": "Connexion Apify réussie: token valide et Actor accessible.",
            "actor_id": actor.get("id") or apify.actor_id(),
            "actor_name": actor.get("name"),
            "actor_title": actor.get("title"),
            "actor_username": actor.get("username"),
        }
    except apify.ApifyAPIError as exc:
        code = exc.status_code
        msg_low = str(exc).lower()
        if code in (401, 403):
            status, msg = "auth_failed", "Échec d'authentification Apify: token invalide ou non autorisé."
        elif code == 404:
            status, msg = "actor_inaccessible", "Actor Apify inaccessible: acteur inexistant ou non autorisé."
        elif code is None and ("réseau" in msg_low or "network" in msg_low or "délai" in msg_low or "timeout" in msg_low):
            status, msg = "network_error", "Erreur réseau: API Apify inaccessible."
        else:
            status, msg = "api_error", f"Erreur API Apify: {exc}"
        return {"ok": False, "status": status, "message": msg, "actor_id": apify.actor_id(), "http_status": code}
    except apify.ApifyError as exc:
        return {"ok": False, "status": "error", "message": str(exc), "actor_id": apify.actor_id()}
    except Exception as exc:  # noqa: BLE001
        msg = str(exc)
        status = "network_error" if "network" in msg.lower() or "timeout" in msg.lower() or "délai" in msg.lower() else "error"
        return {"ok": False, "status": status, "message": f"Erreur lors du test Apify: {msg}", "actor_id": apify.actor_id()}


@router.post("/runs")
def start_run(data: ApifyRunIn, ctx: Ctx = Depends(require_role("admin"))):
    if not apify.configured():
        raise HTTPException(409, "Apify n'est pas configuré côté serveur (APIFY_API_TOKEN).")
    if not apify.rights_acknowledged():
        raise HTTPException(403, "Collecte bloquée: droits d'utilisation non validés (APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=false).")

    raw = (data.url or "").strip()
    if not raw:
        raise HTTPException(422, "Fournissez une URL Google Maps, un place ID, ou un nom d'établissement.")

    max_reviews = max(1, min(int(data.max_reviews), 5))
    payload = apify.build_run_input(
        url=raw,
        max_reviews=max_reviews,
        reviews_sort=data.reviews_sort,
        language=data.language,
        include_personal_data=data.include_personal_data,
    )

    try:
        run = apify.start_run(payload)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc)

    ds = _get_or_create_source(ctx.db, ctx.company_id)
    cfg = dict(ds.config or {})
    cfg["last_run"] = {k: run.get(k) for k in ("run_id", "status", "dataset_id", "started_at", "finished_at")}
    ds.config = cfg
    ds.status = "configured"
    audit(ctx.db, "connector.apify_run_started", ctx.user.id, ctx.company_id, {"run_id": run.get("run_id"), "actor_id": apify.actor_id()})
    ctx.db.commit()
    return {"run": run, "storage": "no_durable_review_storage"}


@router.get("/runs/{run_id}")
def get_run(run_id: str, ctx: Ctx = Depends(get_ctx)):
    try:
        run = apify.get_run(run_id)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc)
    # Mettre à jour metadata du dernier run, sans contenu d'avis.
    ds = ctx.db.scalar(select(DataSource).where(DataSource.company_id == ctx.company_id, DataSource.kind == KIND))
    if ds and isinstance(ds.config, dict):
        cfg = dict(ds.config)
        last = cfg.get("last_run") if isinstance(cfg.get("last_run"), dict) else {}
        if last.get("run_id") == run.get("run_id") or not last:
            cfg["last_run"] = {**last, **{k: run.get(k) for k in ("run_id", "status", "dataset_id", "started_at", "finished_at")}}
            ds.config = cfg
            ctx.db.commit()
    return {"run": run}


@router.get("/runs/{run_id}/results")
def get_results(run_id: str, limit: int = 5, offset: int = 0, ctx: Ctx = Depends(get_ctx)):
    if not apify.rights_acknowledged():
        raise HTTPException(403, "Résultats bloqués: droits d'utilisation non validés (APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=false).")
    safe_limit = max(1, min(int(limit), 5))
    safe_offset = max(0, int(offset))
    try:
        run = apify.get_run(run_id)
        dataset_id = run.get("dataset_id")
        if not dataset_id:
            return {"run": run, "items": [], "count": 0, "returned": 0, "message": "Aucun dataset disponible pour cette exécution."}
        items = apify.get_dataset_items(dataset_id, limit=safe_limit, offset=safe_offset)
    except Exception as exc:  # noqa: BLE001
        raise _http_error(exc)
    normalized = [apify.normalize_review(i) for i in items[:safe_limit]]
    # Ne pas persister les avis. Réponse live uniquement, limitée au test.
    return {
        "run": run,
        "items": normalized,
        "count": len(normalized),
        "returned": len(normalized),
        "storage": "no_durable_review_storage",
        "rights_notice": "Résultats temporaires uniquement. Vérifiez les droits de stockage/redistribution/analyse avant tout import.",
    }


@router.get("/runs/{run_id}/export.csv")
def export_csv(run_id: str, ctx: Ctx = Depends(require_role("admin"))):
    # Garde-fou strict: pas d'export CSV d'avis Google Maps tant que les droits
    # de stockage/réutilisation ne sont pas explicitement établis.
    if not apify.rights_acknowledged():
        raise HTTPException(403, "Export CSV bloqué: droits d'utilisation non validés (APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=false).")
    raise HTTPException(
        403,
        "Export CSV bloqué: droits de stockage/réutilisation des avis Google Maps non établis. "
        "Les résultats peuvent être affichés temporairement dans l'interface si la collecte est autorisée, "
        "mais aucun export CSV ni stockage durable n'est autorisé à ce stade.",
    )
