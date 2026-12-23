import json
import logging
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile, Query
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import Ctx, get_ctx, require_role
from app.core.config import settings
from app.core.db import SessionLocal
from app.data_engineering.cleaning import clean_dataframe, detect_columns
from app.data_engineering.extractors import ExtractionError, check_magic, detect_type, extract
from app.models import Company, Feedback, GoogleMapsSync, ImportJob
from app.schemas import ConfirmImportIn
from app.services.analysis import run_analysis
from app.services.common import audit
from app.integrations.apify import import_google_maps as start_google_maps_import
from app.services.google_maps_sync import retry_google_maps_job

router = APIRouter(prefix="/import", tags=["import"])
logger = logging.getLogger(__name__)


def _job_dict(j: ImportJob, full=False) -> dict:
    d = {"id": j.id, "filename": j.filename, "type": j.file_type, "status": j.status, "total_rows": j.total_rows, "imported": j.imported, "duplicates": j.duplicates,
         "rejected": j.rejected, "created_at": j.created_at, "finished_at": j.finished_at}
    if full:
        report = j.report or {}
        # Keep operational diagnostics in PostgreSQL and server logs, but expose
        # only stable, customer-safe fields from this endpoint.
        d["report"] = {
            key: report[key] for key in ("analysis_status", "analysis_error", "apify_start_uncertain")
            if key in report
        }
        if report.get("error"):
            d["report"]["error"] = "Impossible de récupérer vos avis pour le moment. Veuillez réessayer."
    return d


def _path(j: ImportJob) -> Path:
    return Path(settings.UPLOAD_DIR) / "imports" / str(j.company_id) / f"{j.id}.bin"


def _get_job(ctx: Ctx, job_id: int) -> ImportJob:
    j = ctx.db.scalar(select(ImportJob).where(ImportJob.id == job_id, ImportJob.company_id == ctx.company_id))
    if not j:
        raise HTTPException(404, "Import introuvable")
    return j


@router.post("/upload", status_code=201)
async def upload(file: UploadFile = File(...), ctx: Ctx = Depends(require_role("analyst"))):
    """Étape 1 : réception sécurisée + extraction + aperçu + détection des colonnes. Rien n'est importé à ce stade."""
    try:
        kind = detect_type(file.filename or "")
    except ExtractionError as e:
        raise HTTPException(400, str(e))
    data = await file.read()
    if len(data) > settings.MAX_UPLOAD_MB * 1024 * 1024:
        raise HTTPException(413, f"Fichier trop volumineux (max {settings.MAX_UPLOAD_MB} Mo)")
    if not data:
        raise HTTPException(400, "Fichier vide")
    try:
        check_magic(kind, data[:8])
        df, info = extract(kind, data)
    except ExtractionError as e:
        raise HTTPException(400, str(e))
    if df.empty:
        raise HTTPException(400, info.get("warning") or "Aucune donnée exploitable dans ce fichier")
    job = ImportJob(company_id=ctx.company_id, user_id=ctx.user.id, filename=(file.filename or "fichier")[:300], file_type=kind, status="pending", total_rows=len(df))
    ctx.db.add(job)
    ctx.db.flush()
    p = _path(job)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(data)  # nom de fichier sur disque = id interne (jamais le nom fourni)
    mapping = detect_columns(df)
    job.report = {"extraction": info, "detected_mapping": mapping}
    audit(ctx.db, "import.upload", ctx.user.id, ctx.company_id, {"job_id": job.id, "type": kind, "rows": len(df)})
    ctx.db.commit()
    return {"job": _job_dict(job), "columns": [str(c) for c in df.columns], "detected_mapping": mapping, "preview": json.loads(df.head(10).to_json(orient="records", force_ascii=False)), "info": info}


def _process(job_id: int, mapping: dict, default_source: str, run: bool):
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        job.status = "processing"
        db.commit()
        df, _ = extract(job.file_type, _path(job).read_bytes())
        res = clean_dataframe(df, mapping, default_source)
        existing = set(db.scalars(select(Feedback.text_hash).where(Feedback.company_id == job.company_id)))
        imported = dup_db = 0
        for r in res.rows:
            if r["text_hash"] in existing:
                dup_db += 1
                continue
            existing.add(r["text_hash"])
            db.add(Feedback(company_id=job.company_id, import_job_id=job.id, status="pending", **{k: v for k, v in r.items() if k != "language"}))
            imported += 1
        job.imported, job.duplicates, job.rejected = imported, res.duplicates_in_file + dup_db, len(res.rejected)
        job.report = {**(job.report or {}), "mapping": mapping, "stats": {**res.stats, "duplicates_in_db": dup_db},
                      "rejected_rows": res.rejected[:200], "rejected_truncated": len(res.rejected) > 200}
        job.status, job.finished_at = "completed", datetime.now(timezone.utc)
        audit(db, "import.completed", job.user_id, job.company_id, {"job_id": job.id, "imported": imported})
        db.commit()
        if run and imported:
            run_analysis(db, job.company_id, job.user_id)
    except Exception as e:
        db.rollback()
        job = db.get(ImportJob, job_id)
        job.status, job.finished_at = "failed", datetime.now(timezone.utc)
        job.report = {**(job.report or {}), "error": f"{type(e).__name__}: {e}"}
        audit(db, "import.failed", job.user_id, job.company_id, {"job_id": job_id, "error": str(e)[:300]})
        db.commit()
    finally:
        db.close()


@router.post("/{job_id}/confirm")
def confirm(job_id: int, data: ConfirmImportIn, bg: BackgroundTasks, ctx: Ctx = Depends(require_role("analyst"))):
    """Étape 2 : mapping validé -> nettoyage, dédoublonnage, stockage (+ analyse) en tâche de fond."""
    job = _get_job(ctx, job_id)
    if job.status != "pending":
        raise HTTPException(409, "Cet import a déjà été traité")
    if not data.mapping.get("text"):
        raise HTTPException(422, "Sélectionnez la colonne contenant le texte")
    if data.default_source not in ("manual", "google_maps", "facebook", "instagram", "tiktok"):
        raise HTTPException(422, "Source invalide")
    job.status = "processing"
    ctx.db.commit()
    bg.add_task(_process, job.id, data.mapping, data.default_source, data.run_analysis)
    return _job_dict(job)


@router.get("/history")
def history(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(ImportJob).where(ImportJob.company_id == ctx.company_id).order_by(ImportJob.created_at.desc()).limit(100)).all()
    return [_job_dict(j) for j in rows]


@router.get("/{job_id}")
def detail(job_id: int, ctx: Ctx = Depends(get_ctx)):
    return _job_dict(_get_job(ctx, job_id), full=True)


@router.post("/google-maps", status_code=202)
def google_maps_import(
    url: str = Query(...),
    language: str = "fr",
    ctx: Ctx = Depends(require_role("analyst")),
) -> dict:
    """Enqueue a durable Google Maps import; the worker starts Apify."""
    try:
        # The first import also establishes the durable establishment connection.
        # Keep automatic scheduling opt-in; the user can enable it after connecting.
        sync = ctx.db.scalar(select(GoogleMapsSync).where(
            GoogleMapsSync.company_id == ctx.company_id,
        ).with_for_update())
        if sync is None:
            sync = GoogleMapsSync(company_id=ctx.company_id, url=url, enabled=False)
            ctx.db.add(sync)
            ctx.db.flush()
        else:
            sync.url = url
        job = start_google_maps_import(ctx.db, ctx.company_id, ctx.user.id, url, language)
        job.google_maps_sync_id = sync.id
        ctx.db.commit()
        return {"job": _job_dict(job, full=True)}
    except IntegrityError as exc:
        ctx.db.rollback()
        raise HTTPException(status_code=409, detail="Un import Google Maps est déjà en attente ou en cours.") from exc
    except HTTPException:
        ctx.db.rollback()
        raise
    except Exception:
        ctx.db.rollback()
        logger.exception("Unexpected error while starting Google Maps import")
        raise HTTPException(status_code=500, detail="Unexpected error while queuing Google Maps import") from None


@router.post("/{job_id}/retry")
def retry_import(job_id: int, confirm_apify_stopped: bool = Query(False), ctx: Ctx = Depends(require_role("analyst"))):
    job = _get_job(ctx, job_id)
    try:
        retried = retry_google_maps_job(ctx.db, job, confirm_apify_stopped=confirm_apify_stopped)
    except (ValueError, RuntimeError) as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return _job_dict(retried, full=True)


@router.post("/{job_id}/resolve-start-rejection")
def resolve_start_rejection(
    job_id: int,
    rejected_status_code: int = Query(..., ge=400, lt=500),
    ctx: Ctx = Depends(require_role("admin")),
):
    """Clear uncertainty after an operator confirms Apify explicitly rejected the start request."""
    job = _get_job(ctx, job_id)
    report = dict(job.report or {})
    if (job.file_type != "google_maps" or job.status != "failed" or not job.apify_start_uncertain or
            not report.get("apify_start_intent") or report.get("apify_run_id")):
        raise HTTPException(409, "Ce job ne correspond pas à un lancement Apify incertain sans run ID.")

    ctx.db.scalar(select(Company.id).where(Company.id == ctx.company_id).with_for_update())
    job = ctx.db.scalar(select(ImportJob).where(
        ImportJob.id == job_id, ImportJob.company_id == ctx.company_id,
    ).with_for_update())
    if not job or not job.apify_start_uncertain or (job.report or {}).get("apify_run_id"):
        raise HTTPException(409, "L’état du job a changé; vérifiez-le avant de continuer.")

    job.apify_start_uncertain = False
    report = dict(job.report or {})
    report.pop("apify_start_uncertain", None)
    job.report = {**report, "apify_start_rejected_status": rejected_status_code}
    if job.google_maps_sync_id:
        sync = ctx.db.scalar(select(GoogleMapsSync).where(
            GoogleMapsSync.id == job.google_maps_sync_id,
        ).with_for_update())
        other_uncertain = ctx.db.scalar(select(ImportJob.id).where(
            ImportJob.company_id == ctx.company_id,
            ImportJob.file_type == "google_maps",
            ImportJob.status == "failed",
            ImportJob.apify_start_uncertain.is_(True),
            ImportJob.id != job_id,
        ).limit(1))
        if sync and not other_uncertain:
            sync.run_uncertain = False
            active = ctx.db.get(ImportJob, sync.active_job_id) if sync.active_job_id else None
            if not active or active.status not in {"pending", "processing"}:
                sync.running = False
                sync.run_started_at = None
                sync.run_token = None
    ctx.db.commit()
    ctx.db.refresh(job)
    return _job_dict(job, full=True)
