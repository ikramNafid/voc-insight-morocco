"""Génération manuelle de recommandations reformulées par Gemini.

Routes : POST /recommendations/generate et GET /recommendations/engine. La liste des recommandations reste servie
par GET /recommendations (app/api/analysis.py). Le company_id vient toujours du contexte authentifié : le corps
de requête n'accepte aucun champ inconnu.
"""
from fastapi import APIRouter, Body, Depends, HTTPException
from pydantic import BaseModel, ConfigDict, Field

from app.api.deps import Ctx, get_ctx, require_role
from app.core.config import settings
from app.nlp.recommendations import gemini_client
from app.nlp.recommendations.prompt_builder import PROMPT_VERSION
from app.services import recommendation_generation as service

router = APIRouter(prefix="/recommendations", tags=["recommendations"])


def get_llm_client():
    """Dépendance remplaçable dans les tests (`app.dependency_overrides`)."""
    return gemini_client.build_llm_client(settings)


class GenerateIn(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_items: int = Field(service.DEFAULT_MAX_ITEMS, ge=1, le=service.MAX_ITEMS_LIMIT)


@router.post("/generate")
def generate(data: GenerateIn | None = Body(default=None), ctx: Ctx = Depends(require_role("analyst")), llm=Depends(get_llm_client)):
    """Reformule par Gemini les recommandations de la dernière analyse terminée (ajout seul, transactionnel).
    En cas d'échec de Gemini : 200 avec `source: "rules_fallback"` et aucune écriture."""
    max_items = data.max_items if data else service.DEFAULT_MAX_ITEMS
    try:
        return service.generate_recommendations(ctx.db, ctx.company, ctx.user.id, llm, max_items)
    except service.GenerationConflict as exc:
        raise HTTPException(409, str(exc))


@router.get("/engine")
def engine(ctx: Ctx = Depends(get_ctx)):
    """État du moteur (aucun secret : seulement la présence d'une clé)."""
    key_set = bool(settings.GEMINI_API_KEY.get_secret_value())
    model = settings.GEMINI_MODEL.strip()
    return {"enabled": settings.LLM_RECOMMENDATIONS_ENABLED, "configured": bool(settings.LLM_RECOMMENDATIONS_ENABLED and key_set and model),
            "api_key_configured": key_set, "model": model or None, "prompt_version": PROMPT_VERSION,
            "send_excerpts": settings.LLM_SEND_EXCERPTS, "timeout_seconds": settings.GEMINI_TIMEOUT_SECONDS,
            "max_retries": settings.GEMINI_MAX_RETRIES, "total_budget_seconds": gemini_client.TOTAL_BUDGET_SECONDS,
            "max_concurrent_calls": gemini_client.MAX_CONCURRENT_CALLS, "max_items_limit": service.MAX_ITEMS_LIMIT}
