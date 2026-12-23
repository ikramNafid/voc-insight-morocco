from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, Query
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Ctx, get_ctx
from app.models import AnalysisHistory, Feedback, Topic
from app.services import spikes as spike_service
from app.services import stats

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


def _range(start, end):
    return start, end


@router.get("/kpis")
def kpis(ctx: Ctx = Depends(get_ctx), start: datetime | None = None, end: datetime | None = None):
    return stats.kpis(ctx.db, ctx.company_id, start, end)


@router.get("/sentiments")
def sentiments(ctx: Ctx = Depends(get_ctx), start: datetime | None = None, end: datetime | None = None, source: str | None = None, language: str | None = None):
    d = stats.sentiment_distribution(ctx.db, ctx.company_id, start, end, source, language)
    return [{"sentiment": k, "count": v} for k, v in d.items()]


@router.get("/aspects")
def aspects(ctx: Ctx = Depends(get_ctx), start: datetime | None = None, end: datetime | None = None):
    return stats.aspects_summary(ctx.db, ctx.company_id, start, end)


@router.get("/aspects/evolution")
def aspects_evolution(ctx: Ctx = Depends(get_ctx), start: datetime | None = None, end: datetime | None = None):
    return stats.aspect_evolution(ctx.db, ctx.company_id, start, end)


@router.get("/trends")
def trends(ctx: Ctx = Depends(get_ctx), granularity: str = Query("day", pattern="^(day|week|month)$"), start: datetime | None = None, end: datetime | None = None):
    return stats.trends(ctx.db, ctx.company_id, granularity, start, end)


@router.get("/compare")
def compare(ctx: Ctx = Depends(get_ctx), a_start: datetime = ..., a_end: datetime = ..., b_start: datetime = ..., b_end: datetime = ...):
    """Comparaison de deux périodes (A vs B)."""
    out = {}
    for key, (s, e) in {"a": (a_start, a_end), "b": (b_start, b_end)}.items():
        out[key] = {"kpis": stats.kpis(ctx.db, ctx.company_id, s, e), "aspects": stats.aspects_summary(ctx.db, ctx.company_id, s, e)}
    return out


@router.get("/languages")
def languages(ctx: Ctx = Depends(get_ctx), start: datetime | None = None, end: datetime | None = None):
    return stats.languages(ctx.db, ctx.company_id, start, end)


@router.get("/sources")
def sources(ctx: Ctx = Depends(get_ctx), start: datetime | None = None, end: datetime | None = None):
    return stats.sources(ctx.db, ctx.company_id, start, end)


@router.get("/alerts")
def alerts(ctx: Ctx = Depends(get_ctx)):
    return stats.alerts(ctx.db, ctx.company_id)


@router.get("/spikes")
def spikes(ctx: Ctx = Depends(get_ctx), days: int = Query(90, ge=7, le=365), granularity: str = Query("day", pattern="^(day|week)$")):
    """Pics d'insatisfaction (taux de négatifs vs référence de 28 jours). L'entreprise vient toujours du contexte authentifié."""
    return spike_service.spike_report(ctx.db, ctx.company_id, days, granularity)


@router.get("/topics")
def topics(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(Topic).where(Topic.company_id == ctx.company_id).order_by(Topic.size.desc())).all()
    return [{"id": t.id, "label": t.label, "keywords": t.keywords, "size": t.size, "negative_ratio": t.negative_ratio} for t in rows]
