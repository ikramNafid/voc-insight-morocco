"""Agrégations du dashboard — toujours filtrées par company_id (isolation multi-tenant)."""
import math
from datetime import datetime, timedelta, timezone

import pandas as pd
from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import AnalysisResult, Aspect, Company, Feedback, FeedbackAspect, Sentiment

LAB = {"positive": "pos", "negative": "neg", "neutral": "neu"}


def _eff_date():
    return func.coalesce(Feedback.feedback_date, Feedback.created_at)


def _filters(q, company_id, start=None, end=None, source=None, language=None):
    q = q.where(Feedback.company_id == company_id)
    if start is not None:
        q = q.where(_eff_date() >= start)
    if end is not None:
        q = q.where(_eff_date() < end)
    if source:
        q = q.where(Feedback.source == source)
    if language:
        q = q.where(Feedback.language == language)
    return q


def kpis(db: Session, company_id: int, start=None, end=None) -> dict:
    total = db.scalar(_filters(select(func.count(Feedback.id)), company_id, start, end)) or 0
    analyzed = db.scalar(_filters(select(func.count(Feedback.id)), company_id, start, end).where(Feedback.status == "analyzed")) or 0
    dist = sentiment_distribution(db, company_id, start, end)
    n = sum(dist.values())
    score = round(50 + 50 * (dist["positive"] - dist["negative"]) / n, 1) if n else None
    n_aspects = db.scalar(select(func.count(func.distinct(FeedbackAspect.aspect_id))).where(FeedbackAspect.company_id == company_id)) or 0
    week_ago = datetime.now(timezone.utc) - timedelta(days=7)
    new = db.scalar(select(func.count(Feedback.id)).where(Feedback.company_id == company_id, Feedback.created_at >= week_ago)) or 0
    return {"total": total, "analyzed": analyzed, "positive": dist["positive"], "negative": dist["negative"], "neutral": dist["neutral"],
            "satisfaction_score": score, "aspects_identified": n_aspects, "new_feedbacks": new}


def sentiment_distribution(db, company_id, start=None, end=None, source=None, language=None) -> dict:
    q = (select(Sentiment.label, func.count(AnalysisResult.id)).join(AnalysisResult, AnalysisResult.sentiment_id == Sentiment.id)
         .join(Feedback, Feedback.id == AnalysisResult.feedback_id).group_by(Sentiment.label))
    rows = db.execute(_filters(q, company_id, start, end, source, language)).all()
    d = {"positive": 0, "negative": 0, "neutral": 0}
    d.update({k: v for k, v in rows})
    return d


def aspect_counts(db, company_id, start=None, end=None) -> dict:
    q = (select(Aspect.name, Sentiment.label, func.count(FeedbackAspect.id)).join(Aspect, Aspect.id == FeedbackAspect.aspect_id)
         .join(Sentiment, Sentiment.id == FeedbackAspect.sentiment_id).join(Feedback, Feedback.id == FeedbackAspect.feedback_id)
         .group_by(Aspect.name, Sentiment.label))
    out: dict = {}
    for name, label, c in db.execute(_filters(q, company_id, start, end)).all():
        out.setdefault(name, {"pos": 0, "neg": 0, "neu": 0})[LAB[label]] = c
    return out


def aspects_summary(db, company_id, start=None, end=None) -> list[dict]:
    res = []
    for name, s in aspect_counts(db, company_id, start, end).items():
        m = s["pos"] + s["neg"] + s["neu"]
        res.append({"aspect": name, "mentions": m, "positive": s["pos"], "negative": s["neg"], "neutral": s["neu"],
                    "score": round(50 + 50 * (s["pos"] - s["neg"]) / m, 1) if m else None})
    return sorted(res, key=lambda r: r["mentions"], reverse=True)


def _frame(db, company_id, start=None, end=None) -> pd.DataFrame:
    q = (select(_eff_date().label("d"), Sentiment.label.label("sentiment"), Feedback.id.label("id")).join(AnalysisResult, AnalysisResult.feedback_id == Feedback.id)
         .join(Sentiment, Sentiment.id == AnalysisResult.sentiment_id))
    rows = db.execute(_filters(q, company_id, start, end)).all()
    df = pd.DataFrame(rows, columns=["d", "sentiment", "id"])
    if not df.empty:
        df["d"] = pd.to_datetime(df["d"], utc=True)
    return df


def trends(db, company_id, granularity="day", start=None, end=None) -> list[dict]:
    df = _frame(db, company_id, start, end)
    if df.empty:
        return []
    freq = {"day": "D", "week": "W-MON", "month": "MS"}.get(granularity, "D")
    df["bucket"] = df["d"].dt.tz_convert(None).dt.to_period({"D": "D", "W-MON": "W", "MS": "M"}[freq]).dt.start_time
    g = df.groupby(["bucket", "sentiment"]).size().unstack(fill_value=0)
    for c in ("positive", "negative", "neutral"):
        if c not in g:
            g[c] = 0
    g["total"] = g[["positive", "negative", "neutral"]].sum(axis=1)
    g["score"] = (50 + 50 * (g["positive"] - g["negative"]) / g["total"]).round(1)
    return [{"date": idx.strftime("%Y-%m-%d"), **{k: int(r[k]) for k in ("positive", "negative", "neutral", "total")}, "score": float(r["score"])} for idx, r in g.sort_index().iterrows()]


def aspect_evolution(db, company_id, start=None, end=None) -> list[dict]:
    """Compare la 1re et la 2e moitié de la période : quels aspects s'améliorent / se dégradent."""
    q = select(func.min(_eff_date()), func.max(_eff_date())).where(Feedback.company_id == company_id)
    lo, hi = db.execute(q).one()
    if not lo or not hi:
        return []
    lo = lo.replace(tzinfo=lo.tzinfo or timezone.utc)
    hi = hi.replace(tzinfo=hi.tzinfo or timezone.utc)
    start = start or lo
    end = end or hi + timedelta(seconds=1)
    mid = start + (end - start) / 2
    a, b = aspect_counts(db, company_id, start, mid), aspect_counts(db, company_id, mid, end)
    out = []
    for name in set(a) | set(b):
        def sc(s):
            m = sum(s.values()) if s else 0
            return None if m < 3 else 50 + 50 * (s["pos"] - s["neg"]) / m
        s1, s2 = sc(a.get(name)), sc(b.get(name))
        delta = round(s2 - s1, 1) if s1 is not None and s2 is not None else None
        trend = "stable" if delta is None or abs(delta) < 5 else ("improving" if delta > 0 else "declining")
        out.append({"aspect": name, "previous_score": round(s1, 1) if s1 is not None else None, "current_score": round(s2, 1) if s2 is not None else None,
                    "delta": delta, "trend": trend if delta is not None else "insufficient_data", "mentions": sum(a.get(name, {}).values()) + sum(b.get(name, {}).values())})
    return sorted(out, key=lambda r: r["mentions"], reverse=True)


def languages(db, company_id, start=None, end=None) -> list[dict]:
    q = select(Feedback.language, func.count(Feedback.id)).where(Feedback.language.is_not(None)).group_by(Feedback.language)
    return [{"language": l, "count": c} for l, c in db.execute(_filters(q, company_id, start, end)).all()]


def sources(db, company_id, start=None, end=None) -> list[dict]:
    q = select(Feedback.source, func.count(Feedback.id)).group_by(Feedback.source)
    return [{"source": s, "count": c} for s, c in db.execute(_filters(q, company_id, start, end)).all()]


def _z_two_prop(x1, n1, x2, n2) -> float:
    p = (x1 + x2) / (n1 + n2)
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2)) if 0 < p < 1 else 0
    return ((x1 / n1) - (x2 / n2)) / se if se else 0.0


def alerts(db: Session, company_id: int, window_days=7, baseline_days=28, z_threshold=None, min_n=8) -> list[dict]:
    """Alertes statistiques (test z de deux proportions) : hausse des négatifs, baisse de satisfaction, aspects en hausse de plaintes.
    Aucune alerte n'est produite si l'échantillon est insuffisant."""
    company = db.get(Company, company_id)
    z_thr = z_threshold or float((company.settings or {}).get("alert_z", 2.0)) if company else 2.0
    hi = db.scalar(select(func.max(_eff_date())).where(Feedback.company_id == company_id))
    if not hi:
        return []
    hi = hi if hi.tzinfo else hi.replace(tzinfo=timezone.utc)
    end = hi + timedelta(seconds=1)
    w0, b0 = end - timedelta(days=window_days), end - timedelta(days=window_days + baseline_days)
    cur, base = sentiment_distribution(db, company_id, w0, end), sentiment_distribution(db, company_id, b0, w0)
    n1, n2 = sum(cur.values()), sum(base.values())
    out = []
    if n1 >= min_n and n2 >= min_n:
        z = _z_two_prop(cur["negative"], n1, base["negative"], n2)
        if z >= z_thr:
            out.append({"type": "negative_spike", "severity": "high", "message": f"Hausse inhabituelle des avis négatifs : {cur['negative']/n1:.0%} sur {window_days} j contre {base['negative']/n2:.0%} auparavant.",
                        "evidence": {"z": round(z, 2), "recent_n": n1, "baseline_n": n2}})
        z2 = _z_two_prop(cur["positive"], n1, base["positive"], n2)
        if z2 <= -z_thr:
            out.append({"type": "satisfaction_drop", "severity": "medium", "message": f"Baisse de la part d'avis positifs : {cur['positive']/n1:.0%} contre {base['positive']/n2:.0%}.",
                        "evidence": {"z": round(z2, 2), "recent_n": n1, "baseline_n": n2}})
    ra, ba = aspect_counts(db, company_id, w0, end), aspect_counts(db, company_id, b0, w0)
    for name, s in ra.items():
        m1 = sum(s.values())
        b = ba.get(name)
        m2 = sum(b.values()) if b else 0
        if m1 >= min_n // 2 and m2 >= min_n:
            z = _z_two_prop(s["neg"], m1, b["neg"], m2)
            if z >= z_thr:
                out.append({"type": "aspect_complaints", "severity": "medium", "aspect": name,
                            "message": f"Plaintes en hausse sur « {name} » : {s['neg']/m1:.0%} vs {b['neg']/m2:.0%}.", "evidence": {"z": round(z, 2), "recent_n": m1, "baseline_n": m2}})
    return out
