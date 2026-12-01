"""Routes Google Maps Platform — Places API (New).

Connecteur indépendant du connecteur Google Business Profile OAuth.
Clé API utilisée uniquement côté serveur. Aucun contenu d'avis n'est stocké durablement.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import Ctx, get_ctx, require_role
from app.integrations import google_places as gp
from app.models import DataSource
from app.schemas import GooglePlacesSearchIn
from app.services.common import audit

router = APIRouter(prefix="/connectors/google_places", tags=["connectors"])
log = logging.getLogger("voc.google_places.api")

KIND = "google_places"
LABEL = "Google Maps – Places API"


def _get_or_create_source(db, company_id: int) -> DataSource:
    ds = db.scalar(select(DataSource).where(DataSource.company_id == company_id, DataSource.kind == KIND))
    if ds:
        return ds
    ds = DataSource(company_id=company_id, kind=KIND, name=LABEL, status="configured" if gp.is_configured() else "not_configured", config={})
    db.add(ds)
    db.flush()
    return ds


def _selected_place_id(db, company_id: int) -> str | None:
    ds = db.scalar(select(DataSource).where(DataSource.company_id == company_id, DataSource.kind == KIND))
    if not ds or not isinstance(ds.config, dict):
        return None
    pid = ds.config.get("selected_place_id")
    return str(pid).strip() if isinstance(pid, str) and pid.strip() else None


def _error(exc: gp.GooglePlacesError) -> HTTPException:
    status = 503
    if isinstance(exc, gp.GooglePlacesConfigError):
        status = 409
    elif isinstance(exc, gp.GooglePlacesAPIError):
        if exc.status_code in (400, 401, 403, 404, 429):
            status = exc.status_code
        elif exc.status_code and 400 <= exc.status_code < 500:
            status = exc.status_code
        else:
            status = 502
    elif isinstance(exc, gp.GooglePlacesError):
        status = 422
    return HTTPException(status, str(exc))


@router.get("/status")
def status(ctx: Ctx = Depends(get_ctx)):
    configured = gp.is_configured()
    selected = _selected_place_id(ctx.db, ctx.company_id)
    return {
        "kind": KIND,
        "label": LABEL,
        "configured": configured,
        "credentials_configured": configured,
        "status": "configured" if configured else "not_configured",
        "missing_env": gp.missing_env(),
        "mode": "api_key",
        "docs": "Google Maps Platform — Places API (New). Utilise une clé API serveur. Aucun OAuth utilisateur.",
        "attribution_required": True,
        "max_reviews_per_place": gp.MAX_REVIEWS,
        "storage_policy": "temporary_consultation",
        "selected_place_id": selected,
    }


@router.post("/search")
def search(data: GooglePlacesSearchIn, ctx: Ctx = Depends(get_ctx)):
    try:
        results = gp.search_places(data.query, data.city, language_code=data.language_code,
                                   region_code=data.region_code, max_results=data.max_results)
    except gp.GooglePlacesError as exc:
        raise _error(exc)
    audit(ctx.db, "connector.google_places_search", ctx.user.id, ctx.company_id,
          {"query": data.query[:120], "city": (data.city or "")[:80], "results": len(results)})
    ctx.db.commit()
    return {
        "results": results,
        "count": len(results),
        "attribution": {
            "provider": "Google Maps",
            "google_logo_required": True,
            "notice": "Résultats fournis par Google Maps Places API. Affichage soumis aux conditions Google Maps Platform.",
        },
    }


@router.post("/{place_id}/import-reviews")
def import_reviews(place_id: str, language_code: str = "fr", ctx: Ctx = Depends(require_role("admin"))):
    """Consultation temporaire : renvoie les avis en direct, sans stockage durable du contenu.

    Stocke uniquement le Place ID sélectionné (identifiant exempt de restriction de cache).
    """
    try:
        place = gp.get_place_details(place_id, language_code=language_code)
    except gp.GooglePlacesError as exc:
        raise _error(exc)

    ds = _get_or_create_source(ctx.db, ctx.company_id)
    cfg = dict(ds.config or {})
    # Stocker uniquement le Place ID sélectionné (autorisé). Pas de contenu d'avis, pas de nom/adresse/rating.
    cfg["selected_place_id"] = place["place_id"]
    ds.config = cfg
    ds.status = "configured" if gp.is_configured() else "not_configured"
    ds.name = LABEL
    audit(ctx.db, "connector.google_places_consulted", ctx.user.id, ctx.company_id,
          {"place_id": place["place_id"], "reviews_count": place.get("reviews_count", 0), "storage": "temporary_consultation"})
    ctx.db.commit()

    return {
        "place": place,
        "storage": "temporary_consultation",
        "persisted": {"selected_place_id": place["place_id"]},
        "message": "Avis consultés en direct via Google Maps Places API. Aucun texte, note, date ou auteur d'avis n'est stocké durablement dans VoC Insight.",
        "attribution": {
            "provider": "Google Maps",
            "google_logo_required": True,
            "reviews_notice": "Avis fournis par Google Maps. Affichez l'attribution auteur et les liens Google requis.",
        },
    }


@router.get("/{place_id}")
def details(place_id: str, language_code: str = "fr", ctx: Ctx = Depends(get_ctx)):
    try:
        place = gp.get_place_details(place_id, language_code=language_code)
    except gp.GooglePlacesError as exc:
        raise _error(exc)
    return {
        "place": place,
        "attribution": {
            "provider": "Google Maps",
            "google_logo_required": True,
            "reviews_notice": "Avis fournis par Google Maps. Jusqu'à 5 avis disponibles via Places API. Ces avis sont consultés en direct et ne sont pas stockés durablement par VoC Insight.",
        },
    }
