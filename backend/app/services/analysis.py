
"""Pipeline : feedbacks en attente -> prétraitement -> langue -> sentiment -> ABSA -> topics -> recommandations."""
import logging
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.models import (
    AnalysisHistory,
    AnalysisResult,
    Aspect,
    Company,
    Feedback,
    FeedbackAspect,
    Notification,
    Recommendation,
    Topic,
)
from app.nlp.model_loader.loader import registry
from app.nlp.preprocessing.text_normalizer import preprocess
from app.nlp.recommendations.recommendation_engine import build_recommendations
from app.nlp.topic_modeling.topic_analyzer import enrich_topics
from app.nlp.topic_modeling.topic_extractor import extract_topics
from app.services.common import (
    audit,
    seed_company_aspects,
    sentiment_ids,
    sync_model_versions,
)
from app.services.stats import aspect_counts

log = logging.getLogger("voc.analysis")


def company_aspect_config(db: Session, company_id: int) -> tuple[dict, dict]:
    from app.nlp.aspect_based_sentiment.aspect_extractor import DEFAULT_ASPECTS

    rows = db.scalars(
        select(Aspect).where(
            Aspect.company_id == company_id,
            Aspect.is_active.is_(True),
        )
    ).all()

    cfg = {
        a.name: list(DEFAULT_ASPECTS.get(a.name, [])) + list(a.keywords or [])
        for a in rows
    }

    return cfg, {a.name: a.id for a in rows}


def run_analysis(
    db: Session,
    company_id: int,
    user_id: int | None = None,
    reanalyze: bool = False,
    run: AnalysisHistory | None = None,
    feedback_ids: list[int] | None = None,
) -> AnalysisHistory:
    """
    Exécute le pipeline d'analyse des feedbacks.

    Args:
        db: Session SQLAlchemy.
        company_id: Identifiant de l'entreprise.
        user_id: Identifiant de l'utilisateur.
        reanalyze: Autorise la réanalyse des feedbacks déjà analysés.
        run: Historique d'analyse existant, facultatif.
        feedback_ids: Liste facultative des IDs à analyser.
                      Si None, tous les feedbacks éligibles sont sélectionnés.
    """

    seed_company_aspects(db, company_id)

    if run is None:
        run = AnalysisHistory(
            company_id=company_id,
            user_id=user_id,
            status="running",
        )
        db.add(run)
        db.flush()

    try:
        model_ids = sync_model_versions(db)
        sids = sentiment_ids(db)
        cfg, aspect_ids = company_aspect_config(db, company_id)

        absa = registry.absa(cfg)
        sp = registry.sentiment()

        run.model_versions = {
            d["task"]: f'{d["name"]}@{d["version"]} ({d["status"]})'
            for d in registry.describe()
        }

        # Sélection des feedbacks de l'entreprise.
        q = select(Feedback).where(
            Feedback.company_id == company_id
        )

        # Si des IDs sont fournis, limiter l'analyse à ces feedbacks.
        if feedback_ids is not None:
            q = q.where(Feedback.id.in_(feedback_ids))

        # Par défaut, ignorer les feedbacks déjà analysés.
        if not reanalyze:
            q = q.where(Feedback.status != "analyzed")

        feedbacks = db.scalars(q).all()
        run.total = len(feedbacks)

        for i, fb in enumerate(feedbacks):
            try:
                n = preprocess(fb.original_text)

                pred = sp.predict(n.normalized)
                aspects = absa.analyze(n.normalized)

                db.execute(
                    delete(FeedbackAspect).where(
                        FeedbackAspect.feedback_id == fb.id
                    )
                )

                db.execute(
                    delete(AnalysisResult).where(
                        AnalysisResult.feedback_id == fb.id
                    )
                )

                db.flush()

                fb.cleaned_text = n.normalized
                fb.language = n.language
                fb.status = "analyzed"

                db.add(
                    AnalysisResult(
                        company_id=company_id,
                        feedback_id=fb.id,
                        sentiment_id=sids[pred.label],
                        confidence=pred.confidence,
                        scores=pred.scores,
                        sentiment_model_id=model_ids.get("sentiment"),
                        analyzed_at=datetime.now(timezone.utc),
                    )
                )

                for a in aspects:
                    if a.aspect in aspect_ids:
                        db.add(
                            FeedbackAspect(
                                company_id=company_id,
                                feedback_id=fb.id,
                                aspect_id=aspect_ids[a.aspect],
                                sentiment_id=sids[a.label],
                                confidence=a.confidence,
                                evidence=a.evidence[:290],
                            )
                        )

                run.analyzed += 1

            except Exception:
                log.exception("Feedback %s en échec", fb.id)
                fb.status = "failed"
                run.failed += 1

            if i % 200 == 199:
                db.commit()

        db.commit()

        # Extraction et enrichissement des topics.
        _topics(db, company_id, run, sids)

        # Génération des recommandations.
        _recommendations(db, company_id, run)

        run.status = "completed"
        run.summary = {
            "analyzed": run.analyzed,
            "failed": run.failed,
        }

        db.add(
            Notification(
                company_id=company_id,
                title="Analyse terminée",
                body=f"{run.analyzed} feedbacks analysés.",
                level="info",
            )
        )

        audit(
            db,
            "analysis.completed",
            user_id,
            company_id,
            {
                "run_id": run.id,
                "analyzed": run.analyzed,
                "failed": run.failed,
            },
        )

    except Exception as e:
        log.exception("Analyse échouée")

        db.rollback()
        run = db.merge(run)

        run.status = "failed"
        run.error = f"{type(e).__name__}: {e}"

        audit(
            db,
            "analysis.failed",
            user_id,
            company_id,
            {"error": run.error},
        )

    run.finished_at = datetime.now(timezone.utc)
    db.commit()

    return run


def _topics(
    db: Session,
    company_id: int,
    run: AnalysisHistory,
    sids: dict,
):
    rows = db.execute(
        select(
            Feedback.id,
            Feedback.cleaned_text,
            AnalysisResult.sentiment_id,
        )
        .join(
            AnalysisResult,
            AnalysisResult.feedback_id == Feedback.id,
        )
        .where(Feedback.company_id == company_id)
    ).all()

    if not rows:
        return

    inv = {v: k for k, v in sids.items()}

    res = extract_topics([r[1] or "" for r in rows])

    db.execute(
        delete(Topic).where(Topic.company_id == company_id)
    )

    db.flush()

    if not res.topics:
        return

    topics = enrich_topics(
        res.topics,
        res.assignments,
        [inv[r[2]] for r in rows],
    )

    # enrich_topics a réordonné : on mappe via le label.
    objs = {}

    for t in topics:
        o = Topic(
            company_id=company_id,
            run_id=run.id,
            label=t["label"],
            keywords=t["keywords"],
            size=t["size"],
            negative_ratio=t["negative_ratio"],
        )

        db.add(o)
        objs[t["label"]] = o

    db.flush()

    # Recalcul des assignations -> topic_id.
    for (fid, _, _), a in zip(rows, res.assignments):
        if a >= 0:
            label = _label_for_index(res, a)

            if label in objs:
                r = db.scalar(
                    select(AnalysisResult).where(
                        AnalysisResult.feedback_id == fid
                    )
                )

                if r:
                    r.topic_id = objs[label].id

    db.commit()


def _label_for_index(res, idx: int) -> str:
    return res.topics[idx]["label"] if idx < len(res.topics) else ""


def _recommendations(
    db: Session,
    company_id: int,
    run: AnalysisHistory,
):
    now = datetime.now(timezone.utc)

    all_dates = db.execute(
        select(Feedback.feedback_date).where(
            Feedback.company_id == company_id,
            Feedback.feedback_date.is_not(None),
        )
    ).scalars().all()

    if all_dates:
        end = max(
            d if d.tzinfo else d.replace(tzinfo=timezone.utc)
            for d in all_dates
        )
    else:
        end = now

    start_recent = end - timedelta(days=30)
    start_prev = end - timedelta(days=60)

    recent = aspect_counts(
        db,
        company_id,
        start_recent,
        end + timedelta(seconds=1),
    )

    previous = aspect_counts(
        db,
        company_id,
        start_prev,
        start_recent,
    )

    if not all_dates:
        # Sans dates : utiliser tout l'historique, sans comparaison.
        recent = aspect_counts(db, company_id)
        previous = {}

    recs = build_recommendations(recent, previous)

    db.execute(
        delete(Recommendation).where(
            Recommendation.company_id == company_id,
            Recommendation.run_id.is_(None),
        )
    )

    for r in recs:
        db.add(
            Recommendation(
                company_id=company_id,
                run_id=run.id,
                aspect=r["aspect"],
                problem=r["problem"],
                evidence=r["evidence"],
                priority=r["priority"],
                action=r["action"],
                kind=r["kind"],
                period_start=start_recent if all_dates else None,
                period_end=end if all_dates else None,
            )
        )

    n_high = sum(
        1 for r in recs if r["priority"] == "high"
    )

    if n_high:
        db.add(
            Notification(
                company_id=company_id,
                title="Recommandations prioritaires",
                body=f"{n_high} recommandation(s) à priorité haute.",
                level="warning",
            )
        )

    db.commit()
