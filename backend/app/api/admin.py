from datetime import datetime, timedelta, timezone

from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.api.deps import require_superadmin
from app.core.db import get_db
from app.models import (AnalysisHistory, AuditLog, Company, CompanyMember, DataSource, Feedback, ImportJob, ModelVersion, User)
from app.nlp.model_loader.loader import registry
from app.schemas import AdminCompanyUpdate
from app.services.common import audit, sync_model_versions

router = APIRouter(prefix="/admin", tags=["admin"])


def _count(db, model, *where):
    return db.scalar(select(func.count()).select_from(model).where(*where)) or 0


@router.get("/dashboard")
def dashboard(db: Session = Depends(get_db), _: User = Depends(require_superadmin)):
    since = datetime.now(timezone.utc) - timedelta(days=30)
    signups = db.execute(select(func.date(Company.created_at), func.count()).where(Company.created_at >= since).group_by(func.date(Company.created_at)).order_by(func.date(Company.created_at))).all()
    sectors = db.execute(select(Company.sector, func.count()).group_by(Company.sector)).all()
    recent = db.scalars(select(Company).order_by(Company.created_at.desc()).limit(5)).all()
    return {"companies": _count(db, Company), "active_companies": _count(db, Company, Company.is_active.is_(True)), "users": _count(db, User, User.is_superadmin.is_(False)),
            "feedbacks": _count(db, Feedback), "imports": _count(db, ImportJob), "analyses": _count(db, AnalysisHistory),
            "signups_30d": [{"date": str(d), "count": c} for d, c in signups], "sectors": [{"sector": s or "Non renseigné", "count": c} for s, c in sectors],
            "recent_companies": [{"id": c.id, "name": c.name, "created_at": c.created_at} for c in recent]}


def _company_row(db, c: Company) -> dict:
    owner = db.scalar(select(User).join(CompanyMember, CompanyMember.user_id == User.id).where(CompanyMember.company_id == c.id).order_by(CompanyMember.id))
    return {"id": c.id, "name": c.name, "sector": c.sector, "city": c.city, "country": c.country, "is_active": c.is_active, "created_at": c.created_at,
            "owner_name": owner.full_name if owner else None, "owner_email": owner.email if owner else None,
            "users": _count(db, CompanyMember, CompanyMember.company_id == c.id), "feedbacks": _count(db, Feedback, Feedback.company_id == c.id)}


@router.get("/companies")
def companies(q: str | None = None, active: bool | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100),
              db: Session = Depends(get_db), _: User = Depends(require_superadmin)):
    s = select(Company)
    if q:
        s = s.where(Company.name.ilike(f"%{q}%"))
    if active is not None:
        s = s.where(Company.is_active.is_(active))
    total = db.scalar(select(func.count()).select_from(s.subquery()))
    rows = db.scalars(s.order_by(Company.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [_company_row(db, c) for c in rows]}


@router.get("/companies/{cid}")
def company_detail(cid: int, db: Session = Depends(get_db), admin: User = Depends(require_superadmin)):
    """Métadonnées uniquement : le contenu des feedbacks n'est volontairement pas exposé à l'admin."""
    c = db.get(Company, cid)
    if not c:
        raise HTTPException(404, "Entreprise introuvable")
    audit(db, "admin.company_view", admin.id, cid)
    db.commit()
    members = db.scalars(select(CompanyMember).where(CompanyMember.company_id == cid)).all()
    imports = db.scalars(select(ImportJob).where(ImportJob.company_id == cid).order_by(ImportJob.created_at.desc()).limit(10)).all()
    runs = db.scalars(select(AnalysisHistory).where(AnalysisHistory.company_id == cid).order_by(AnalysisHistory.started_at.desc()).limit(10)).all()
    errors = db.scalars(select(AuditLog).where(AuditLog.company_id == cid, AuditLog.action.like("%failed%")).order_by(AuditLog.created_at.desc()).limit(10)).all()
    recent = db.scalars(select(AuditLog).where(AuditLog.company_id == cid).order_by(AuditLog.created_at.desc()).limit(15)).all()
    sources = db.scalars(select(DataSource).where(DataSource.company_id == cid)).all()
    return {**_company_row(db, c), "profile": {"legal_name": c.legal_name, "website": c.website, "email": c.email, "phone": c.phone, "description": c.description},
            "members": [{"user_id": m.user_id, "email": m.user.email, "full_name": m.user.full_name, "role": m.role.name, "is_active": m.user.is_active, "last_login": m.user.last_login} for m in members],
            "imports": [{"id": j.id, "filename": j.filename, "status": j.status, "imported": j.imported, "created_at": j.created_at} for j in imports],
            "analyses": [{"id": r.id, "status": r.status, "analyzed": r.analyzed, "failed": r.failed, "started_at": r.started_at} for r in runs],
            "connectors": [{"kind": d.kind, "status": d.status, "last_sync_at": d.last_sync_at} for d in sources],
            "errors": [{"action": e.action, "detail": e.detail, "created_at": e.created_at} for e in errors],
            "recent_activity": [{"action": e.action, "created_at": e.created_at} for e in recent]}


@router.patch("/companies/{cid}")
def update_company(cid: int, data: AdminCompanyUpdate, db: Session = Depends(get_db), admin: User = Depends(require_superadmin)):
    c = db.get(Company, cid)
    if not c:
        raise HTTPException(404, "Entreprise introuvable")
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(c, k, v)
    audit(db, "admin.company_update", admin.id, cid, data.model_dump(exclude_unset=True))
    db.commit()
    return _company_row(db, c)


@router.get("/users")
def users(q: str | None = None, page: int = Query(1, ge=1), page_size: int = Query(20, ge=1, le=100), db: Session = Depends(get_db), _: User = Depends(require_superadmin)):
    s = select(User).where(User.is_superadmin.is_(False))
    if q:
        s = s.where(User.email.ilike(f"%{q}%") | User.full_name.ilike(f"%{q}%"))
    total = db.scalar(select(func.count()).select_from(s.subquery()))
    rows = db.scalars(s.order_by(User.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    items = []
    for u in rows:
        m = db.scalar(select(CompanyMember).where(CompanyMember.user_id == u.id))
        items.append({"id": u.id, "email": u.email, "full_name": u.full_name, "company": m.company.name if m else None, "role": m.role.name if m else None,
                      "is_active": u.is_active, "last_login": u.last_login})
    return {"total": total, "items": items}


@router.patch("/users/{uid}")
def toggle_user(uid: int, is_active: bool, db: Session = Depends(get_db), admin: User = Depends(require_superadmin)):
    u = db.get(User, uid)
    if not u or u.is_superadmin:
        raise HTTPException(404, "Utilisateur introuvable")
    u.is_active = is_active
    audit(db, "admin.user_toggle", admin.id, None, {"user_id": uid, "is_active": is_active})
    db.commit()
    return {"id": uid, "is_active": is_active}


@router.get("/monitoring")
def monitoring(db: Session = Depends(get_db), _: User = Depends(require_superadmin)):
    try:
        db.execute(text("SELECT 1"))
        db_ok = True
    except Exception:
        db_ok = False
    jobs = dict(db.execute(select(ImportJob.status, func.count()).group_by(ImportJob.status)).all())
    runs = dict(db.execute(select(AnalysisHistory.status, func.count()).group_by(AnalysisHistory.status)).all())
    since = datetime.now(timezone.utc) - timedelta(days=7)
    errs = db.scalars(select(AuditLog).where(AuditLog.action.like("%failed%"), AuditLog.created_at >= since).order_by(AuditLog.created_at.desc()).limit(20)).all()
    nlp = [{k: v for k, v in d.items() if k != "weights_path"} for d in registry.describe()]
    return {"backend": {"status": "ok"}, "database": {"status": "ok" if db_ok else "down"}, "nlp": nlp,
            "tasks": {"imports": jobs, "analyses": runs, "pending": jobs.get("pending", 0) + jobs.get("processing", 0) + runs.get("running", 0),
                      "completed": jobs.get("completed", 0) + runs.get("completed", 0), "failed": jobs.get("failed", 0) + runs.get("failed", 0)},
            "recent_errors": [{"action": e.action, "detail": e.detail, "created_at": e.created_at} for e in errs],
            "connectors": [{"kind": k, "connected_companies": n} for k, n in db.execute(select(DataSource.kind, func.count()).where(DataSource.status == "connected").group_by(DataSource.kind)).all()]}


@router.get("/models")
def models(db: Session = Depends(get_db), _: User = Depends(require_superadmin)):
    sync_model_versions(db)
    rows = db.scalars(select(ModelVersion).order_by(ModelVersion.task, ModelVersion.created_at.desc())).all()
    return [{"id": m.id, "task": m.task, "name": m.name, "version": m.version, "status": m.status, "weights_path": m.weights_path, "metrics": m.metrics, "trained_at": m.trained_at} for m in rows]


@router.post("/models/reload")
def reload_models(db: Session = Depends(get_db), admin: User = Depends(require_superadmin)):
    """Recharge les poids sans redémarrer l'application (après dépôt de nouveaux fichiers)."""
    registry.reload()
    sync_model_versions(db)
    audit(db, "admin.models_reload", admin.id)
    db.commit()
    return registry.describe()


@router.get("/audit-logs")
def audit_logs(action: str | None = None, company_id: int | None = None, page: int = Query(1, ge=1), page_size: int = Query(50, ge=1, le=200),
               db: Session = Depends(get_db), _: User = Depends(require_superadmin)):
    s = select(AuditLog)
    if action:
        s = s.where(AuditLog.action.like(f"{action}%"))
    if company_id:
        s = s.where(AuditLog.company_id == company_id)
    total = db.scalar(select(func.count()).select_from(s.subquery()))
    rows = db.scalars(s.order_by(AuditLog.created_at.desc()).offset((page - 1) * page_size).limit(page_size)).all()
    return {"total": total, "items": [{"id": r.id, "action": r.action, "user_id": r.user_id, "company_id": r.company_id, "detail": r.detail, "created_at": r.created_at} for r in rows]}
