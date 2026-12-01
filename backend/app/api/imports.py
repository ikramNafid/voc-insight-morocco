import json
import uuid
from datetime import datetime, timezone
from pathlib import Path

from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from sqlalchemy import and_, select
from sqlalchemy.orm import Session

from app.api.deps import Ctx, get_ctx, require_role
from app.core.config import settings
from app.core.db import SessionLocal
from app.data_engineering.cleaning import clean_dataframe, detect_columns
from app.data_engineering.extractors import ExtractionError, check_magic, detect_type, extract
from app.models import Feedback, ImportJob
from app.schemas import ConfirmImportIn
from app.services.analysis import run_analysis
from app.services.common import audit

router = APIRouter(prefix="/import", tags=["import"])


def _job_dict(j: ImportJob, full=False) -> dict:
    d = {"id": j.id, "filename": j.filename, "type": j.file_type, "status": j.status, "total_rows": j.total_rows, "imported": j.imported, "duplicates": j.duplicates,
         "rejected": j.rejected, "created_at": j.created_at, "finished_at": j.finished_at}
    if full:
        d["report"] = j.report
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
        existing_hashes = set(db.scalars(select(Feedback.text_hash).where(Feedback.company_id == job.company_id, Feedback.text_hash.is_not(None))))
        existing_ext = set(
            (s, e)
            for s, e in db.execute(
                select(Feedback.source, Feedback.external_id).where(
                    Feedback.company_id == job.company_id,
                    Feedback.external_id.is_not(None),
                )
            ).all()
        )
        imported = dup_db = 0
        for r in res.rows:
            src = r.get("source") or default_source
            ext_id = (r.get("external_id") or "").strip() or None
            text_h = r.get("text_hash")

            if ext_id and (src, ext_id) in existing_ext:
                dup_db += 1
                continue
            # Pour les imports manuels, la contrainte unique partielle est sur (company_id,text_hash).
            if src == "manual" and text_h in existing_hashes:
                dup_db += 1
                continue
            # Pour les imports externes sans external_id, éviter doublons évidents par hash.
            if src != "manual" and not ext_id and text_h in existing_hashes:
                dup_db += 1
                continue

            if ext_id:
                existing_ext.add((src, ext_id))
            if text_h:
                existing_hashes.add(text_h)
            db.add(Feedback(
                company_id=job.company_id,
                import_job_id=job.id,
                status="pending",
                original_text=r["original_text"],
                text_hash=text_h,
                feedback_date=r.get("feedback_date"),
                source=src,
                rating=r.get("rating"),
                author_name=r.get("author_name"),
                external_id=ext_id,
                business_id=r.get("business_name") or r.get("business_id"),
            ))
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
    if data.default_source not in ("manual", "google_maps", "facebook", "instagram", "tiktok", "apify_google_maps"):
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
