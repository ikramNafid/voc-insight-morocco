"""Durable PostgreSQL-backed queue for scheduled and manual Google Maps jobs."""
from datetime import datetime, timedelta, timezone
import logging
from threading import Event, Thread
from uuid import uuid4

from sqlalchemy import exists, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, aliased

from app.core.config import settings
from app.core.db import SessionLocal
from app.integrations import apify
from app.integrations.apify import format_reviews_start_date
from app.models import Company, Feedback, GoogleMapsSync, ImportJob
from app.services.analysis import run_analysis

logger = logging.getLogger(__name__)
LEASE = timedelta(seconds=max(600, settings.APIFY_TIMEOUT_SECONDS + 120))
INCREMENTAL_OVERLAP = timedelta(days=2)
REVIEW_INSERT_BATCH_SIZE = 500


def enqueue_sync_job(db: Session, sync: GoogleMapsSync, *, user_id: int | None = None,
                     commit: bool = True) -> ImportJob | None:
    """Enqueue at most one live Google Maps job per company under the company row lock."""
    sync_id, company_id = sync.id, sync.company_id
    db.scalar(select(Company.id).where(Company.id == company_id).with_for_update())
    sync = db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.id == sync_id).with_for_update())
    if sync.run_uncertain:
        raise RuntimeError("Un ancien run Apify peut encore être actif. Vérifiez-le avant une nouvelle synchronisation.")
    active = db.scalar(select(ImportJob).where(
        ImportJob.company_id == sync.company_id,
        ImportJob.file_type == "google_maps",
        ImportJob.status.in_(("pending", "processing")),
    ).order_by(ImportJob.id.desc()).with_for_update().limit(1))
    if active and active.google_maps_sync_id != sync.id:
        sync.last_status = "queued"
        if commit:
            db.commit()
        return None
    if active:
        sync.active_job_id = active.id
        sync.last_status = "running" if active.status == "processing" else "queued"
        sync.next_run_at = None
        if commit:
            db.commit()
        return active
    if sync.active_job_id:
        active = db.get(ImportJob, sync.active_job_id)
        if active and active.status in {"pending", "processing"}:
            return active
    since = sync.last_run_at - INCREMENTAL_OVERLAP if sync.last_run_at else None
    report = {
        "queue_kind": "automatic" if user_id is None else "manual_sync",
        "apify_url": sync.url,
        "apify_language": "fr",
        "reviews_start_date": format_reviews_start_date(since) if since else None,
    }
    job = ImportJob(company_id=sync.company_id, user_id=user_id, filename=sync.url[:300], file_type="google_maps",
                    status="pending", total_rows=0, report=report, google_maps_sync_id=sync.id)
    db.add(job)
    db.flush()
    sync.active_job_id = job.id
    sync.last_status = "queued"
    sync.last_error = None
    sync.next_run_at = None
    if commit:
        db.commit()
        db.refresh(job)
    return job


def _claim_job(db: Session) -> tuple[int, str] | None:
    now = datetime.now(timezone.utc)
    other_job = aliased(ImportJob)
    candidate = db.scalar(
        select(ImportJob)
        .where(ImportJob.file_type == "google_maps", or_(
            ImportJob.status == "pending",
            (ImportJob.status == "processing") & (ImportJob.lease_expires_at < now),
        ), ~exists(select(1).where(
            other_job.company_id == ImportJob.company_id,
            other_job.id != ImportJob.id,
            other_job.file_type == "google_maps",
            other_job.status == "processing",
            other_job.lease_expires_at > now,
        )))
        .order_by(ImportJob.created_at, ImportJob.id)
        .limit(1)
    )
    if not candidate:
        return None
    # Lock in company -> job order, matching API enqueue transactions.
    db.scalar(select(Company.id).where(Company.id == candidate.company_id).with_for_update())
    job = db.scalar(select(ImportJob).where(
        ImportJob.id == candidate.id,
        ImportJob.file_type == "google_maps",
        or_(ImportJob.status == "pending", (ImportJob.status == "processing") & (ImportJob.lease_expires_at < now)),
    ).with_for_update())
    if not job:
        db.rollback()
        return None
    active_other = db.scalar(select(ImportJob.id).where(
        ImportJob.company_id == job.company_id,
        ImportJob.file_type == "google_maps",
        ImportJob.status == "processing",
        ImportJob.lease_expires_at > now,
        ImportJob.id != job.id,
    ).limit(1))
    if active_other:
        db.rollback()
        return None
    token = str(uuid4())
    job.status = "processing"
    job.lease_token = token
    job.lease_expires_at = now + LEASE
    job.attempt_count = (job.attempt_count or 0) + 1
    sync = db.get(GoogleMapsSync, job.google_maps_sync_id) if job.google_maps_sync_id else None
    if sync:
        sync.running = True
        sync.run_started_at = now
        sync.run_token = token
        sync.last_status = "running"
    db.commit()
    return job.id, token


def _heartbeat(job_id: int, token: str) -> None:
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        job = db.get(ImportJob, job_id)
        if not job:
            raise RuntimeError("Google Maps job disappeared")
        db.scalar(select(Company.id).where(Company.id == job.company_id).with_for_update())
        job = db.scalar(select(ImportJob).where(
            ImportJob.id == job_id,
            ImportJob.lease_token == token,
            ImportJob.status == "processing",
        ).with_for_update())
        if not job:
            raise RuntimeError("Google Maps job lease was lost")
        job.lease_expires_at = now + LEASE
        if job and job.google_maps_sync_id:
            sync = db.scalar(select(GoogleMapsSync).where(
                GoogleMapsSync.id == job.google_maps_sync_id,
                GoogleMapsSync.run_token == token,
            ).with_for_update())
            if sync:
                sync.run_started_at = now
        db.commit()
    finally:
        db.close()


def _insert_reviews(db: Session, job: ImportJob, items: list[dict]) -> tuple[list[int], int, datetime | None]:
    rows = []
    latest_review = None
    for item in items:
        mapped = apify._map_apify_review(item)
        mapped["company_id"] = job.company_id
        mapped["import_job_id"] = job.id
        mapped["status"] = "pending"
        rows.append(mapped)
        date = mapped.get("feedback_date")
        if date and (latest_review is None or date > latest_review):
            latest_review = date
    if not rows:
        return [], 0, None
    dialect = db.get_bind().dialect.name
    insert_fn = pg_insert if dialect == "postgresql" else sqlite_insert if dialect == "sqlite" else None
    if insert_fn is None:
        raise RuntimeError(f"Atomic Google Maps ingestion is unsupported on database dialect {dialect}")
    inserted_ids = []
    for offset in range(0, len(rows), REVIEW_INSERT_BATCH_SIZE):
        batch = rows[offset:offset + REVIEW_INSERT_BATCH_SIZE]
        result = db.execute(insert_fn(Feedback).values(batch).on_conflict_do_nothing().returning(Feedback.id))
        inserted_ids.extend(result.scalars())
    return inserted_ids, len(rows) - len(inserted_ids), latest_review


def _finish_failure(db: Session, job_id: int, token: str, message: str, *, uncertain: bool = False,
                    apify_terminal: bool = False) -> None:
    identity = db.get(ImportJob, job_id)
    if identity:
        db.scalar(select(Company.id).where(Company.id == identity.company_id).with_for_update())
    job = db.scalar(select(ImportJob).where(ImportJob.id == job_id, ImportJob.lease_token == token).with_for_update())
    if not job:
        db.rollback()
        return
    job.status = "failed"
    job.finished_at = datetime.now(timezone.utc)
    job.lease_token = None
    job.lease_expires_at = None
    job.report = {**(job.report or {}), "error": message,
                  **({"apify_start_uncertain": True} if uncertain else {}),
                  **({"apify_terminal": True} if apify_terminal else {})}
    job.apify_start_uncertain = uncertain
    if job.google_maps_sync_id:
        sync = db.get(GoogleMapsSync, job.google_maps_sync_id)
        if sync and sync.run_token == token:
            sync.running = False
            sync.run_started_at = None
            sync.run_token = None
            sync.active_job_id = None
            sync.last_status = "failed"
            sync.last_error = message[:500]
            sync.run_uncertain = uncertain
            sync.next_run_at = datetime.now(timezone.utc) + timedelta(days=7) if sync.enabled else None
    db.commit()


def process_one_google_maps_job() -> bool:
    db = SessionLocal()
    claimed = None
    try:
        claimed = _claim_job(db)
    finally:
        db.close()
    if not claimed:
        return False
    job_id, token = claimed
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        if not job or job.lease_token != token:
            return True
        report = dict(job.report or {})
        # A crash between Apify accepting a start and returning its run ID is unknowable.
        # Never launch a second Actor automatically in that state.
        if report.get("apify_start_intent") and not report.get("apify_run_id"):
            _finish_failure(db, job_id, token,
                            "État Apify incertain après interruption. Vérifiez les runs Apify avant toute relance.", uncertain=True)
            return True
        run_id = report.get("apify_run_id")
        if not run_id:
            report["apify_start_intent"] = True
            job.report = report
            db.commit()
            try:
                run = apify._start_run(report["apify_url"], report.get("apify_language", "fr"),
                                       report.get("reviews_start_date"))
            except Exception as exc:
                status_code = getattr(exc, "status_code", None)
                explicitly_rejected = status_code is not None and 400 <= status_code < 500
                uncertain = not explicitly_rejected and status_code != 503
                detail = getattr(exc, "detail", None) or str(exc)
                logger.error("Apify Actor start failed for job %s (HTTP %s): %s", job_id, status_code, detail)
                message = (f"Démarrage Apify rejeté (HTTP {status_code}): {detail}" if explicitly_rejected
                           else f"Échec de démarrage Apify ({type(exc).__name__}).")
                _finish_failure(db, job_id, token, message +
                                (" Vérifiez les runs Apify avant toute relance." if uncertain else " Relance contrôlée disponible."),
                                uncertain=uncertain)
                return True
            run_id = run.get("id")
            if not run_id:
                _finish_failure(db, job_id, token, "Apify n’a pas renvoyé d’identifiant de run.", uncertain=True)
                return True
            job = db.get(ImportJob, job_id)
            if not job or job.lease_token != token:
                return True
            job.report = {**(job.report or {}), "apify_run_id": run_id}
            db.commit()
        try:
            items = apify.fetch_google_maps_reviews(report["apify_url"], report.get("apify_language", "fr"),
                                                   run_id=run_id,
                                                   heartbeat=lambda: _heartbeat(job_id, token))
        except Exception as exc:
            logger.exception("Apify review retrieval failed for Google Maps job %s", job_id)
            try:
                remote = apify.get_run(run_id)
            except Exception:
                remote = {}
            remote_status = str(remote.get("status", "")).upper()
            if remote_status == "SUCCEEDED":
                _finish_failure(db, job_id, token,
                                f"Le run Apify a rÃ©ussi mais son Dataset nâ€™a pas pu Ãªtre rÃ©cupÃ©rÃ© ({type(exc).__name__}).",
                                apify_terminal=True)
                return True
            if remote_status in {"FAILED", "ABORTED", "TIMED-OUT", "CANCELLED"}:
                _finish_failure(db, job_id, token, f"Le run Apify s’est terminé avec l’état {remote_status}.", apify_terminal=True)
                return True
            # A polling timeout/network failure does not imply the remote Actor stopped.
            db.rollback()
            identity = db.get(ImportJob, job_id)
            if identity:
                db.scalar(select(Company.id).where(Company.id == identity.company_id).with_for_update())
            current = db.get(ImportJob, job_id)
            if current and current.lease_token == token:
                # The remote Actor is still active or its state could not be
                # checked. Keep this job leased until a later worker pass can
                # resume polling the same durable run ID. Other companies can
                # still be claimed while this lease is valid.
                current.status = "processing"
                current.lease_expires_at = datetime.now(timezone.utc) + LEASE
                current.report = {**(current.report or {}), "last_poll_error": f"{type(exc).__name__}"}
                sync = db.get(GoogleMapsSync, current.google_maps_sync_id) if current.google_maps_sync_id else None
                if sync and sync.run_token == token:
                    sync.running = True
                    sync.run_started_at = datetime.now(timezone.utc)
                    sync.last_status = "running"
                db.commit()
            return True
        # Lock the queue row through ingestion and commit. A second worker cannot
        # reclaim an expired lease in the middle of this transaction.
        db.scalar(select(Company.id).where(Company.id == job.company_id).with_for_update())
        job = db.scalar(select(ImportJob).where(ImportJob.id == job_id, ImportJob.lease_token == token)
                        .with_for_update())
        if not job:
            db.rollback()
            return True
        report = dict(job.report or {})
        if not report.get("ingestion_complete"):
            inserted_ids, duplicates, latest_review = _insert_reviews(db, job, items)
            job.total_rows = len(items)
            job.imported = len(inserted_ids)
            job.duplicates = duplicates
            job.report = {**report, "ingestion_complete": True,
                          "analysis_status": "pending" if inserted_ids else "not_needed",
                          "latest_review_at": latest_review.isoformat() if latest_review else None}
            db.commit()
        else:
            inserted_ids = []
            duplicates = job.duplicates
            latest_review = datetime.fromisoformat(report["latest_review_at"]) if report.get("latest_review_at") else None
        analysis_ids = list(db.scalars(select(Feedback.id).where(
            Feedback.company_id == job.company_id,
            Feedback.import_job_id == job.id,
            Feedback.status != "analyzed",
        )))
        sync = db.get(GoogleMapsSync, job.google_maps_sync_id) if job.google_maps_sync_id else None
        if analysis_ids:
            stop_heartbeat = Event()
            def keep_lease_alive():
                while not stop_heartbeat.wait(60):
                    try:
                        _heartbeat(job_id, token)
                    except Exception:
                        logger.exception("Could not renew Google Maps job lease %s", job_id)
                        return
            heartbeat_thread = Thread(target=keep_lease_alive, name=f"gmaps-heartbeat-{job_id}", daemon=True)
            heartbeat_thread.start()
            try:
                analysis = run_analysis(db, job.company_id, job.user_id, feedback_ids=analysis_ids)
                if analysis.status == "failed":
                    job.report = {**(job.report or {}), "analysis_status": "failed", "analysis_error": analysis.error or "Échec NLP"}
                elif analysis.failed:
                    job.report = {**(job.report or {}), "analysis_status": "partial",
                                  "analysis_error": f"{analysis.failed} avis n’ont pas pu être analysés."}
                else:
                    job.report = {**(job.report or {}), "analysis_status": "completed"}
            except Exception as exc:
                db.rollback()
                job = db.get(ImportJob, job_id)
                job.report = {**(job.report or {}), "analysis_status": "failed",
                              "analysis_error": f"Analyse non terminée ({type(exc).__name__}). Les avis sont conservés."}
                sync = db.get(GoogleMapsSync, job.google_maps_sync_id) if job.google_maps_sync_id else None
            finally:
                stop_heartbeat.set()
                heartbeat_thread.join(timeout=2)
        else:
            job.report = {**(job.report or {}), "analysis_status": "not_needed"}
        db.scalar(select(Company.id).where(Company.id == job.company_id).with_for_update())
        job = db.scalar(select(ImportJob).where(ImportJob.id == job_id, ImportJob.lease_token == token)
                        .with_for_update())
        if not job:
            db.rollback()
            return True
        finished = datetime.now(timezone.utc)
        job.status = "completed"
        job.finished_at = finished
        job.lease_token = None
        job.lease_expires_at = None
        sync = db.get(GoogleMapsSync, job.google_maps_sync_id) if job.google_maps_sync_id else None
        if sync and sync.run_token == token:
            sync.last_run_at = finished
            previous_review = sync.last_review_at
            if previous_review and previous_review.tzinfo is None:
                previous_review = previous_review.replace(tzinfo=timezone.utc)
            if latest_review and latest_review.tzinfo is None:
                latest_review = latest_review.replace(tzinfo=timezone.utc)
            sync.last_review_at = max(filter(None, [previous_review, latest_review]), default=None)
            sync.last_status = "completed"
            sync.last_imported = job.imported
            sync.last_duplicates = job.duplicates
            # Review retrieval succeeded independently of NLP; analysis details stay on the import job.
            sync.last_error = None
            sync.next_run_at = finished + timedelta(days=7) if sync.enabled else None
            sync.running = False
            sync.run_started_at = None
            sync.run_token = None
            sync.active_job_id = None
        db.commit()
        return True
    except IntegrityError:
        db.rollback()
        _finish_failure(db, job_id, token, "Conflit PostgreSQL inattendu pendant l’import ; relancez la tâche.")
        return True
    finally:
        db.close()


def retry_google_maps_job(db: Session, job: ImportJob, *, confirm_apify_stopped: bool = False) -> ImportJob:
    if job.file_type != "google_maps" or job.status != "failed":
        raise ValueError("Seul un import Google Maps échoué peut être relancé")
    if job.apify_start_uncertain and not confirm_apify_stopped:
        raise RuntimeError("Vérifiez dans Apify que l’ancien run est arrêté, puis confirmez avant de relancer.")
    db.scalar(select(Company.id).where(Company.id == job.company_id).with_for_update())
    active = db.scalar(select(ImportJob).where(
        ImportJob.company_id == job.company_id, ImportJob.file_type == "google_maps",
        ImportJob.status.in_(("pending", "processing")), ImportJob.id != job.id,
    ).with_for_update().limit(1))
    if active:
        raise RuntimeError("Un autre import Google Maps est déjà en attente ou en cours")
    job.status = "pending"
    job.apify_start_uncertain = False
    job.finished_at = None
    job.lease_token = None
    job.lease_expires_at = None
    report = dict(job.report or {})
    if report.get("apify_terminal") or confirm_apify_stopped or not job.apify_start_uncertain:
        report.pop("apify_run_id", None)
        report.pop("apify_start_intent", None)
    job.report = {k: v for k, v in report.items() if k not in {"error", "last_poll_error", "apify_terminal", "apify_start_uncertain"}}
    if job.google_maps_sync_id:
        sync = db.get(GoogleMapsSync, job.google_maps_sync_id)
        if sync:
            sync.active_job_id = job.id
            sync.run_uncertain = False
            sync.last_status = "queued"
            sync.last_error = None
    db.commit()
    db.refresh(job)
    return job


def run_due_syncs() -> None:
    db = SessionLocal()
    try:
        now = datetime.now(timezone.utc)
        syncs = db.scalars(select(GoogleMapsSync).where(
            GoogleMapsSync.enabled.is_(True),
            GoogleMapsSync.run_uncertain.is_(False),
            GoogleMapsSync.next_run_at.is_not(None),
            GoogleMapsSync.next_run_at <= now,
        )).all()
        for sync in syncs:
            try:
                enqueue_sync_job(db, sync)
            except IntegrityError:
                db.rollback()
                logger.info("Google Maps job already queued for company %s", sync.company_id)
            except RuntimeError as exc:
                # State may become uncertain after the due query. Keep the
                # scheduler loop quiet; a confirmed operator resolution can
                # make the persisted schedule eligible again.
                db.rollback()
                logger.info("Skipping blocked Google Maps sync for company %s: %s", sync.company_id, exc)
    finally:
        db.close()
