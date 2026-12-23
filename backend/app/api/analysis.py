from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import select

from app.api.deps import Ctx, get_ctx, require_role
from app.core.db import SessionLocal
from app.models import AnalysisHistory, Feedback, Recommendation
from app.nlp.model_loader.loader import registry
from app.nlp.preprocessing.text_normalizer import preprocess
from app.schemas import RunAnalysisIn
from app.services import stats
from app.services import recommendation_generation as reco_generation
from app.services.analysis import company_aspect_config, run_analysis
from pydantic import BaseModel

router = APIRouter(tags=["analysis"])


def _run_dict(r: AnalysisHistory) -> dict:
    return {"id": r.id, "status": r.status, "total": r.total, "analyzed": r.analyzed, "failed": r.failed, "started_at": r.started_at, "finished_at": r.finished_at,
            "model_versions": r.model_versions, "summary": r.summary, "error": r.error}


def _bg(run_id: int, company_id: int, user_id: int, reanalyze: bool):
    db = SessionLocal()
    try:
        run = db.get(AnalysisHistory, run_id)
        run_analysis(db, company_id, user_id, reanalyze, run)
    finally:
        db.close()


@router.post("/analysis/run", status_code=202)
def run(data: RunAnalysisIn, bg: BackgroundTasks, ctx: Ctx = Depends(require_role("analyst"))):
    running = ctx.db.scalar(select(AnalysisHistory).where(AnalysisHistory.company_id == ctx.company_id, AnalysisHistory.status == "running"))
    if running:
        raise HTTPException(409, "Une analyse est déjà en cours")
    r = AnalysisHistory(company_id=ctx.company_id, user_id=ctx.user.id, status="running")
    ctx.db.add(r)
    ctx.db.commit()
    bg.add_task(_bg, r.id, ctx.company_id, ctx.user.id, data.reanalyze)
    return _run_dict(r)


@router.get("/analysis/status/{run_id}")
def status(run_id: int, ctx: Ctx = Depends(get_ctx)):
    r = ctx.db.scalar(select(AnalysisHistory).where(AnalysisHistory.id == run_id, AnalysisHistory.company_id == ctx.company_id))
    if not r:
        raise HTTPException(404, "Analyse introuvable")
    return _run_dict(r)


class TextIn(BaseModel):
    text: str


@router.post("/analysis/try")
def try_text(data: TextIn, ctx: Ctx = Depends(get_ctx)):
    """Démo NLP en direct : n'enregistre rien."""
    if not data.text.strip() or len(data.text) > 3000:
        raise HTTPException(422, "Texte vide ou trop long (max 3000 caractères)")
    cfg, _ = company_aspect_config(ctx.db, ctx.company_id)
    n = preprocess(data.text)
    sp = registry.sentiment()
    pred = sp.predict(n.normalized)
    aspects = registry.absa(cfg).analyze(n.normalized)
    return {"original": n.original, "cleaned": n.cleaned, "normalized": n.normalized, "language": n.language, "language_confidence": n.language_confidence,
            "sentiment": {"label": pred.label, "confidence": pred.confidence, "scores": pred.scores, "model": f"{pred.model_name}@{pred.model_version}", "model_status": pred.status},
            "aspects": [{"aspect": a.aspect, "sentiment": a.label, "confidence": a.confidence, "evidence": a.evidence} for a in aspects]}


@router.get("/analysis/sentiment")
def a_sentiment(ctx: Ctx = Depends(get_ctx)):
    d = stats.sentiment_distribution(ctx.db, ctx.company_id)
    return [{"sentiment": k, "count": v} for k, v in d.items()]


@router.get("/analysis/aspects")
def a_aspects(ctx: Ctx = Depends(get_ctx)):
    return stats.aspects_summary(ctx.db, ctx.company_id)


@router.get("/analysis/topics")
def a_topics(ctx: Ctx = Depends(get_ctx)):
    from app.api.dashboard import topics
    return topics(ctx)


@router.get("/analysis/models")
def models(ctx: Ctx = Depends(get_ctx)):
    return [{k: v for k, v in d.items() if k not in ("weights_path", "error")} for d in registry.describe()]


@router.get("/recommendations")
def recommendations(ctx: Ctx = Depends(get_ctx), history: bool = False):
    # Vue courante : run de la dernière analyse terminée (status "completed") ; s'il contient des générations Gemini,
    # uniquement la plus récente (sinon les règles). Sans analyse terminée : lignes sans run_id uniquement.
    # history=true : inchangé (toutes les lignes, anciennes générations comprises).
    if history:
        q = select(Recommendation).where(Recommendation.company_id == ctx.company_id)
        rows = ctx.db.scalars(q.order_by(Recommendation.created_at.desc(), Recommendation.id)).all()
    else:
        rows, _ = reco_generation.select_current_view(ctx.db, ctx.company_id)
    order = {"high": 0, "medium": 1, "low": 2}
    rows = sorted(rows, key=lambda r: (-(r.created_at.timestamp() if history else 0), order.get(r.priority, 3)))
    return [reco_generation.serialize(r) for r in rows]


@router.get("/history")
def history(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(AnalysisHistory).where(AnalysisHistory.company_id == ctx.company_id).order_by(AnalysisHistory.started_at.desc()).limit(100)).all()
    return [_run_dict(r) for r in rows]
