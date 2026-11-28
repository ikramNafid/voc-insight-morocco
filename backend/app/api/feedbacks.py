import csv
import io
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.orm import Session, selectinload

from app.api.deps import Ctx, get_ctx
from app.models import AnalysisResult, Aspect, Feedback, FeedbackAspect, Sentiment

router = APIRouter(prefix="/feedbacks", tags=["feedbacks"])
SORTS = {"date": func.coalesce(Feedback.feedback_date, Feedback.created_at), "confidence": AnalysisResult.confidence, "id": Feedback.id}


def _query(ctx: Ctx, q=None, sentiment=None, aspect=None, language=None, source=None, start=None, end=None):
    s = select(Feedback).outerjoin(AnalysisResult, AnalysisResult.feedback_id == Feedback.id).where(Feedback.company_id == ctx.company_id)
    if q:
        s = s.where(Feedback.original_text.ilike(f"%{q}%"))
    if sentiment:
        s = s.join(Sentiment, Sentiment.id == AnalysisResult.sentiment_id).where(Sentiment.label == sentiment)
    if aspect:
        s = s.where(Feedback.id.in_(select(FeedbackAspect.feedback_id).join(Aspect, Aspect.id == FeedbackAspect.aspect_id).where(Aspect.name == aspect, FeedbackAspect.company_id == ctx.company_id)))
    if language:
        s = s.where(Feedback.language == language)
    if source:
        s = s.where(Feedback.source == source)
    if start:
        s = s.where(func.coalesce(Feedback.feedback_date, Feedback.created_at) >= start)
    if end:
        s = s.where(func.coalesce(Feedback.feedback_date, Feedback.created_at) < end)
    return s


def _row(f: Feedback) -> dict:
    return {"id": f.id, "text": f.original_text, "cleaned_text": f.cleaned_text, "date": f.feedback_date or f.created_at, "source": f.source, "language": f.language,
            "rating": f.rating, "status": f.status, "sentiment": f.result.sentiment.label if f.result else None, "confidence": f.result.confidence if f.result else None,
            "aspects": [{"aspect": a.aspect.name, "sentiment": a.sentiment.label, "confidence": a.confidence, "evidence": a.evidence} for a in f.aspects]}


def _load(s):
    return s.options(selectinload(Feedback.result).selectinload(AnalysisResult.sentiment), selectinload(Feedback.aspects).selectinload(FeedbackAspect.aspect),
                     selectinload(Feedback.aspects).selectinload(FeedbackAspect.sentiment))


@router.get("")
def list_feedbacks(ctx: Ctx = Depends(get_ctx), q: str | None = None, sentiment: str | None = None, aspect: str | None = None, language: str | None = None,
                   source: str | None = None, start: datetime | None = None, end: datetime | None = None, sort: str = "date", order: str = "desc",
                   page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100)):
    base = _query(ctx, q, sentiment, aspect, language, source, start, end)
    total = ctx.db.scalar(select(func.count()).select_from(base.subquery()))
    col = SORTS.get(sort, SORTS["date"])
    base = base.order_by(col.desc() if order == "desc" else col.asc(), Feedback.id.desc()).offset((page - 1) * page_size).limit(page_size)
    items = ctx.db.scalars(_load(base)).unique().all()
    return {"total": total, "page": page, "page_size": page_size, "items": [_row(f) for f in items]}


@router.get("/export")
def export_csv(ctx: Ctx = Depends(get_ctx), q: str | None = None, sentiment: str | None = None, aspect: str | None = None, language: str | None = None,
               source: str | None = None, start: datetime | None = None, end: datetime | None = None):
    items = ctx.db.scalars(_load(_query(ctx, q, sentiment, aspect, language, source, start, end).order_by(Feedback.id)).limit(50000)).unique().all()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["id", "date", "source", "language", "text", "sentiment", "confidence", "aspects"])
    for f in items:
        r = _row(f)
        # neutralise les formules (injection CSV)
        txt = r["text"] if not r["text"][:1] in "=+-@" else "'" + r["text"]
        w.writerow([f.id, r["date"], f.source, f.language, txt, r["sentiment"], r["confidence"], "; ".join(f'{a["aspect"]}:{a["sentiment"]}' for a in r["aspects"])])
    return StreamingResponse(iter(["\ufeff" + buf.getvalue()]), media_type="text/csv", headers={"Content-Disposition": "attachment; filename=feedbacks.csv"})


@router.get("/{feedback_id}")
def get_feedback(feedback_id: int, ctx: Ctx = Depends(get_ctx)):
    f = ctx.db.scalars(_load(select(Feedback).where(Feedback.id == feedback_id, Feedback.company_id == ctx.company_id))).unique().first()
    if not f:
        raise HTTPException(404, "Feedback introuvable")
    return _row(f)
