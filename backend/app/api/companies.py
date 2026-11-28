import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import Ctx, get_ctx, require_role
from app.core.config import settings
from app.core.db import get_db
from app.core.security import hash_password
from app.models import Aspect, CompanyMember, Notification, Role, User
from app.nlp.aspect_based_sentiment.aspect_extractor import DEFAULT_ASPECTS
from app.schemas import CompanyProfileIn, CompanySettingsIn, MemberIn, MemberUpdateIn
from app.services.common import ROLE_RANK, audit, seed_company_aspects

router = APIRouter(prefix="/companies", tags=["companies"])
PROFILE_FIELDS = ["name", "legal_name", "sector", "description", "address", "city", "country", "website", "phone", "email", "brand_name", "brand_description", "brand_colors", "products"]


def _profile(c) -> dict:
    return {**{f: getattr(c, f) for f in PROFILE_FIELDS}, "id": c.id, "has_logo": bool(c.logo_path), "onboarding_done": c.onboarding_done, "created_at": c.created_at}


@router.get("/profile")
def get_profile(ctx: Ctx = Depends(get_ctx)):
    return _profile(ctx.company)


@router.put("/profile")
def update_profile(data: CompanyProfileIn, ctx: Ctx = Depends(require_role("admin"))):
    for k, v in data.model_dump(exclude_unset=True).items():
        setattr(ctx.company, k, v)
    audit(ctx.db, "company.profile_update", ctx.user.id, ctx.company_id)
    ctx.db.commit()
    return _profile(ctx.company)


@router.post("/logo")
async def upload_logo(file: UploadFile = File(...), ctx: Ctx = Depends(require_role("admin"))):
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".png", ".jpg", ".jpeg", ".webp"):
        raise HTTPException(400, "Format d'image non supporté (png, jpg, webp)")
    data = await file.read()
    if len(data) > 2 * 1024 * 1024:
        raise HTTPException(400, "Logo trop volumineux (max 2 Mo)")
    sig_ok = data.startswith(b"\x89PNG") or data.startswith(b"\xff\xd8") or data[8:12] == b"WEBP"
    if not sig_ok:
        raise HTTPException(400, "Le fichier n'est pas une image valide")
    d = Path(settings.UPLOAD_DIR) / "logos"
    d.mkdir(parents=True, exist_ok=True)
    path = d / f"{ctx.company_id}_{uuid.uuid4().hex}{ext}"
    path.write_bytes(data)
    ctx.company.logo_path = str(path)
    ctx.db.commit()
    return {"message": "Logo mis à jour"}


@router.get("/logo")
def get_logo(ctx: Ctx = Depends(get_ctx)):
    if not ctx.company.logo_path or not Path(ctx.company.logo_path).exists():
        raise HTTPException(404, "Aucun logo")
    return FileResponse(ctx.company.logo_path)


@router.get("/settings")
def get_settings(ctx: Ctx = Depends(get_ctx)):
    aspects = ctx.db.scalars(select(Aspect).where(Aspect.company_id == ctx.company_id)).all()
    s = ctx.company.settings or {}
    return {"aspects": [{"name": a.name, "is_custom": a.is_custom, "is_active": a.is_active, "keywords": a.keywords or []} for a in aspects],
            "default_aspects": list(DEFAULT_ASPECTS), "languages": s.get("languages", []), "default_period_days": s.get("default_period_days", 90),
            "alert_z": s.get("alert_z", 2.0), "notifications": s.get("notifications", {}), "onboarding_done": ctx.company.onboarding_done}


@router.put("/settings")
def update_settings(data: CompanySettingsIn, ctx: Ctx = Depends(require_role("admin"))):
    db, cid = ctx.db, ctx.company_id
    seed_company_aspects(db, cid)
    s = dict(ctx.company.settings or {})
    for k in ("languages", "default_period_days", "alert_z", "notifications"):
        v = getattr(data, k)
        if v is not None:
            s[k] = v
    ctx.company.settings = s
    existing = {a.name: a for a in db.scalars(select(Aspect).where(Aspect.company_id == cid))}
    if data.aspects is not None:
        for name, a in existing.items():
            a.is_active = name in data.aspects
    for ca in data.custom_aspects or []:
        name = str(ca.get("name", "")).strip()[:60]
        if not name:
            continue
        kws = [str(k).strip() for k in ca.get("keywords", []) if str(k).strip()][:50]
        if name in existing:
            existing[name].keywords, existing[name].is_active = kws, True
        else:
            db.add(Aspect(company_id=cid, name=name, keywords=kws, is_custom=True, is_active=True))
    if data.complete_onboarding:
        ctx.company.onboarding_done = True
    audit(db, "company.settings_update", ctx.user.id, cid)
    db.commit()
    return get_settings(ctx)


@router.get("/members")
def members(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(CompanyMember).where(CompanyMember.company_id == ctx.company_id)).all()
    return [{"user_id": m.user_id, "email": m.user.email, "full_name": m.user.full_name, "role": m.role.name, "is_active": m.user.is_active, "last_login": m.user.last_login} for m in rows]


@router.post("/members", status_code=201)
def add_member(data: MemberIn, ctx: Ctx = Depends(require_role("admin"))):
    db = ctx.db
    if ROLE_RANK[data.role] >= ROLE_RANK[ctx.role]:
        raise HTTPException(403, "Vous ne pouvez pas attribuer un rôle égal ou supérieur au vôtre")
    if db.scalar(select(User).where(User.email == data.email.lower())):
        raise HTTPException(409, "Cet e-mail est déjà utilisé")
    u = User(email=data.email.lower(), password_hash=hash_password(data.password), full_name=data.full_name)
    db.add(u)
    db.flush()
    db.add(CompanyMember(user_id=u.id, company_id=ctx.company_id, role_id=db.scalar(select(Role).where(Role.name == data.role)).id))
    audit(db, "company.member_add", ctx.user.id, ctx.company_id, {"email": u.email, "role": data.role})
    db.commit()
    return {"user_id": u.id}


@router.patch("/members/{user_id}")
def update_member(user_id: int, data: MemberUpdateIn, ctx: Ctx = Depends(require_role("admin"))):
    db = ctx.db
    m = db.scalar(select(CompanyMember).where(CompanyMember.user_id == user_id, CompanyMember.company_id == ctx.company_id))
    if not m:
        raise HTTPException(404, "Membre introuvable")
    if m.role.name == "owner" or user_id == ctx.user.id:
        raise HTTPException(403, "Ce membre ne peut pas être modifié")
    if ROLE_RANK[m.role.name] >= ROLE_RANK[ctx.role]:
        raise HTTPException(403, "Permissions insuffisantes")
    if data.role:
        if data.role not in ("admin", "analyst") or ROLE_RANK[data.role] >= ROLE_RANK[ctx.role]:
            raise HTTPException(403, "Rôle non autorisé")
        m.role_id = db.scalar(select(Role).where(Role.name == data.role)).id
    if data.is_active is not None:
        m.user.is_active = data.is_active
    audit(db, "company.member_update", ctx.user.id, ctx.company_id, {"user_id": user_id})
    db.commit()
    return {"message": "Membre mis à jour"}


@router.get("/notifications")
def notifications(ctx: Ctx = Depends(get_ctx)):
    rows = ctx.db.scalars(select(Notification).where(Notification.company_id == ctx.company_id).order_by(Notification.created_at.desc()).limit(50)).all()
    return [{"id": n.id, "title": n.title, "body": n.body, "level": n.level, "read": n.read, "created_at": n.created_at} for n in rows]


@router.post("/notifications/read")
def mark_read(ctx: Ctx = Depends(get_ctx)):
    for n in ctx.db.scalars(select(Notification).where(Notification.company_id == ctx.company_id, Notification.read.is_(False))):
        n.read = True
    ctx.db.commit()
    return {"ok": True}
