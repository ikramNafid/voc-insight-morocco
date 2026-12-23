from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.deps import Ctx, require_role
from app.integrations.apify import _is_valid_google_maps_url
from app.models import Company, GoogleMapsSync, ImportJob
from app.services.google_maps_sync import enqueue_sync_job

router = APIRouter(prefix="/google-maps-sync", tags=["connectors"])


class SyncConfigIn(BaseModel):
    url: str | None = Field(default=None, max_length=2000)
    enabled: bool = False


class ResolveRunIn(BaseModel):
    confirm_no_active_apify_run: bool = False


class ResolveRejectedStartIn(BaseModel):
    rejected_status_code: int = Field(ge=400, lt=500)


def _view(sync):
    return {
        "url": sync.url,
        "enabled": sync.enabled,
        "frequency_days": 7,
        "last_run_at": sync.last_run_at,
        "next_run_at": sync.next_run_at if sync.enabled else None,
        "status": "failed" if sync.run_uncertain else ("running" if sync.running else (sync.last_status if sync.enabled else "disabled")),
        "run_uncertain": sync.run_uncertain,
        "active_job_id": sync.active_job_id,
        "last_imported": sync.last_imported,
        "last_duplicates": sync.last_duplicates,
        "last_error": "Impossible de récupérer vos avis pour le moment. Vous pourrez réessayer." if sync.last_error else None,
    }


@router.get("")
def read_sync(ctx: Ctx = Depends(require_role("analyst"))):
    sync = ctx.db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.company_id == ctx.company_id))
    if not sync:
        return None
    state = _view(sync)
    uncertain_jobs = ctx.db.scalars(select(ImportJob).where(
        ImportJob.company_id == ctx.company_id,
        ImportJob.file_type == "google_maps",
        ImportJob.status == "failed",
        ImportJob.apify_start_uncertain.is_(True),
    )).all()
    state["rejected_start_confirmable"] = any(
        (job.report or {}).get("apify_start_intent") and not (job.report or {}).get("apify_run_id")
        for job in uncertain_jobs
    )
    latest_job = ctx.db.scalar(select(ImportJob).where(
        ImportJob.company_id == ctx.company_id,
        ImportJob.file_type == "google_maps",
    ).order_by(ImportJob.id.desc()).limit(1))
    state["retry_job_id"] = (
        latest_job.id if latest_job and latest_job.status == "failed" and not latest_job.apify_start_uncertain else None
    )
    return state


@router.put("")
def save_sync(data: SyncConfigIn, ctx: Ctx = Depends(require_role("admin"))):
    if data.enabled and (not data.url or len(data.url) < 8 or not _is_valid_google_maps_url(data.url)):
        raise HTTPException(422, "Saisissez une URL Google Maps valide.")
    ctx.db.scalar(select(Company.id).where(Company.id == ctx.company_id).with_for_update())
    sync = ctx.db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.company_id == ctx.company_id).with_for_update())
    now = datetime.now(timezone.utc)
    if sync is None and not data.enabled:
        return None
    if sync is None:
        sync = GoogleMapsSync(company_id=ctx.company_id, url=data.url)
        ctx.db.add(sync)
        ctx.db.flush()
    if data.enabled and sync.run_uncertain:
        raise HTTPException(409, "Un ancien run Apify peut encore être actif. Vérifiez Apify avant de réactiver la synchronisation.")
    was_enabled = sync.enabled
    should_first_import = data.enabled and (not was_enabled or sync.last_run_at is None) and not sync.active_job_id
    sync.url, sync.enabled, sync.updated_at = data.url or sync.url, data.enabled, now
    sync.next_run_at = now if data.enabled and (not was_enabled or sync.last_run_at is None or sync.next_run_at is None) else (sync.next_run_at if data.enabled else None)
    if not data.enabled and sync.active_job_id:
        active = ctx.db.get(ImportJob, sync.active_job_id)
        if active and active.status == "pending" and (active.report or {}).get("queue_kind") == "automatic":
            active.status = "failed"
            active.finished_at = now
            active.report = {**(active.report or {}), "error": "Synchronisation désactivée avant le démarrage du worker."}
            sync.active_job_id = None
    if not data.enabled and not sync.running and not sync.active_job_id:
        sync.last_status = "disabled"
    if not should_first_import:
        ctx.db.commit()
    if should_first_import:
        try:
            job = enqueue_sync_job(ctx.db, sync, commit=False)
            if job is None:
                raise RuntimeError("A Google Maps job could not be queued")
            ctx.db.commit()
        except Exception as exc:
            ctx.db.rollback()
            raise HTTPException(409, "Un import Google Maps est déjà en attente ou en cours.") from exc
    ctx.db.refresh(sync)
    return _view(sync)


@router.post("/run", status_code=202)
def manual_sync(ctx: Ctx = Depends(require_role("admin"))):
    sync = ctx.db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.company_id == ctx.company_id))
    if not sync:
        raise HTTPException(404, "Configurez d'abord la synchronisation Google Maps.")
    try:
        job = enqueue_sync_job(ctx.db, sync, user_id=ctx.user.id)
    except Exception as exc:
        ctx.db.rollback()
        raise HTTPException(409, "Une synchronisation est déjà en attente ou en cours.") from exc
    if job is None:
        raise HTTPException(409, "Un import Google Maps est déjà en attente ou en cours.")
    ctx.db.refresh(sync)
    return {**_view(sync), "active_job_id": job.id}


@router.post("/resolve-uncertain")
def resolve_uncertain(data: ResolveRunIn, ctx: Ctx = Depends(require_role("admin"))):
    if not data.confirm_no_active_apify_run:
        raise HTTPException(422, "Confirmez d’abord dans Apify qu’aucun ancien run n’est actif.")
    ctx.db.scalar(select(Company.id).where(Company.id == ctx.company_id).with_for_update())
    sync = ctx.db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.company_id == ctx.company_id).with_for_update())
    if not sync:
        raise HTTPException(404, "Synchronisation Google Maps introuvable.")
    sync.run_uncertain = False
    sync.last_error = None
    sync.last_status = "queued" if sync.enabled else "disabled"
    if sync.enabled:
        sync.next_run_at = datetime.now(timezone.utc)
    uncertain_jobs = ctx.db.scalars(select(ImportJob).where(
        ImportJob.company_id == ctx.company_id,
        ImportJob.file_type == "google_maps",
        ImportJob.status == "failed",
        ImportJob.apify_start_uncertain.is_(True),
    ).with_for_update()).all()
    for job in uncertain_jobs:
        job.apify_start_uncertain = False
        job.report = {k: v for k, v in (job.report or {}).items() if k != "apify_start_uncertain"}
        job.report["operator_confirmed_stopped"] = True
    ctx.db.commit()
    ctx.db.refresh(sync)
    return _view(sync)


@router.post("/resolve-start-rejection")
def resolve_start_rejection(data: ResolveRejectedStartIn, ctx: Ctx = Depends(require_role("admin"))):
    """Admin confirms a rejected Actor start; this clears the block without queueing a retry."""
    ctx.db.scalar(select(Company.id).where(Company.id == ctx.company_id).with_for_update())
    sync = ctx.db.scalar(select(GoogleMapsSync).where(
        GoogleMapsSync.company_id == ctx.company_id,
    ).with_for_update())
    if not sync:
        raise HTTPException(404, "Synchronisation Google Maps introuvable.")
    jobs = ctx.db.scalars(select(ImportJob).where(
        ImportJob.company_id == ctx.company_id,
        ImportJob.file_type == "google_maps",
        ImportJob.status == "failed",
        ImportJob.apify_start_uncertain.is_(True),
    ).with_for_update()).all()
    candidates = [job for job in jobs if (job.report or {}).get("apify_start_intent")
                  and not (job.report or {}).get("apify_run_id")]
    if len(candidates) != 1:
        raise HTTPException(409, "Un seul job de lancement rejeté doit être identifiable pour cette entreprise.")
    job = candidates[0]
    job.apify_start_uncertain = False
    report = dict(job.report or {})
    report.pop("apify_start_uncertain", None)
    job.report = {**report, "apify_start_rejected_status": data.rejected_status_code}
    other_uncertain = any(other.id != job.id for other in jobs)
    if not other_uncertain:
        sync.run_uncertain = False
        active = ctx.db.get(ImportJob, sync.active_job_id) if sync.active_job_id else None
        if not active or active.status not in {"pending", "processing"}:
            sync.running = False
            sync.run_started_at = None
            sync.run_token = None
    # Deliberately preserve next_run_at: resolving a rejected start never queues a run.
    ctx.db.commit()
    ctx.db.refresh(sync)
    return _view(sync)
