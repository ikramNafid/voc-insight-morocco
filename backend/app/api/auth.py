import hashlib
import logging
import secrets
import smtplib
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_current_user
from app.core.config import settings
from app.core.db import get_db
from app.core.security import create_token, hash_password, verify_password
from app.models import Company, CompanyMember, PasswordResetToken, Role, User
from app.schemas import ChangePasswordIn, ForgotIn, LoginIn, RegisterIn, ResetIn
from app.services.common import audit, seed_company_aspects

router = APIRouter(prefix="/auth", tags=["auth"])
log = logging.getLogger("voc.auth")


def _user_payload(db: Session, u: User) -> dict:
    m = db.scalar(select(CompanyMember).where(CompanyMember.user_id == u.id))
    return {"id": u.id, "email": u.email, "full_name": u.full_name, "is_superadmin": u.is_superadmin,
            "role": m.role.name if m else ("superadmin" if u.is_superadmin else None),
            "company": {"id": m.company.id, "name": m.company.name, "onboarding_done": m.company.onboarding_done, "brand_colors": m.company.brand_colors,
                        "logo": bool(m.company.logo_path)} if m else None}


@router.post("/register", status_code=201)
def register(data: RegisterIn, db: Session = Depends(get_db)):
    if data.password != data.confirm_password:
        raise HTTPException(422, "Les mots de passe ne correspondent pas")
    email = data.email.lower()
    if db.scalar(select(User).where(User.email == email)):
        raise HTTPException(409, "Cet e-mail est déjà utilisé")
    company = Company(name=data.company_name, sector=data.sector, country=data.country, city=data.city, phone=data.phone, email=email,
                      settings={"languages": ["darija", "arabizi", "arabic", "french", "english"], "default_period_days": 90, "alert_z": 2.0})
    user = User(email=email, password_hash=hash_password(data.password), full_name=data.full_name, phone=data.phone)
    db.add_all([company, user])
    db.flush()
    owner = db.scalar(select(Role).where(Role.name == "owner"))
    db.add(CompanyMember(user_id=user.id, company_id=company.id, role_id=owner.id))
    seed_company_aspects(db, company.id)
    audit(db, "auth.register", user.id, company.id, {"email": email})
    db.commit()
    return {"token": create_token({"sub": str(user.id)}, settings.ACCESS_TOKEN_MINUTES), "user": _user_payload(db, user)}


@router.post("/login")
def login(data: LoginIn, db: Session = Depends(get_db)):
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if not user or not verify_password(data.password, user.password_hash):
        audit(db, "auth.login_failed", detail={"email": data.email.lower()})
        db.commit()
        raise HTTPException(401, "E-mail ou mot de passe incorrect")
    if not user.is_active:
        raise HTTPException(403, "Compte désactivé")
    m = db.scalar(select(CompanyMember).where(CompanyMember.user_id == user.id))
    if m and not m.company.is_active:
        raise HTTPException(403, "Entreprise désactivée")
    user.last_login = datetime.now(timezone.utc)
    audit(db, "auth.login", user.id, m.company_id if m else None)
    db.commit()
    return {"token": create_token({"sub": str(user.id)}, settings.ACCESS_TOKEN_MINUTES), "user": _user_payload(db, user)}


@router.get("/me")
def me(user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    return _user_payload(db, user)


def _send_reset_email(to: str, link: str) -> bool:
    if not settings.SMTP_HOST:
        log.warning("SMTP non configuré — lien de réinitialisation (DEV) pour %s : %s", to, link)
        return False
    msg = EmailMessage()
    msg["Subject"], msg["From"], msg["To"] = "Réinitialisation de votre mot de passe — VoC Insight Morocco", settings.SMTP_FROM, to
    msg.set_content(f"Pour choisir un nouveau mot de passe, ouvrez ce lien (valable {settings.RESET_TOKEN_MINUTES} minutes) :\n{link}")
    try:
        with smtplib.SMTP(settings.SMTP_HOST, settings.SMTP_PORT, timeout=10) as s:
            s.starttls()
            if settings.SMTP_USER:
                s.login(settings.SMTP_USER, settings.SMTP_PASSWORD)
            s.send_message(msg)
        return True
    except Exception as e:
        log.error("Envoi e-mail échoué : %s", e)
        return False


@router.post("/forgot-password")
def forgot(data: ForgotIn, db: Session = Depends(get_db)):
    resp = {"message": "Si ce compte existe, un lien de réinitialisation a été envoyé."}
    user = db.scalar(select(User).where(User.email == data.email.lower()))
    if user and user.is_active:
        raw = secrets.token_urlsafe(32)
        db.add(PasswordResetToken(user_id=user.id, token_hash=hashlib.sha256(raw.encode()).hexdigest(),
                                  expires_at=datetime.now(timezone.utc) + timedelta(minutes=settings.RESET_TOKEN_MINUTES)))
        audit(db, "auth.forgot_password", user.id)
        db.commit()
        link = f"{settings.FRONTEND_URL}/reset-password?token={raw}"
        sent = _send_reset_email(user.email, link)
        if not sent and settings.DEV_EXPOSE_RESET_TOKEN:
            resp["dev_reset_token"] = raw  # MODE DEV uniquement (DEV_EXPOSE_RESET_TOKEN=false en production)
    return resp


@router.post("/reset-password")
def reset(data: ResetIn, db: Session = Depends(get_db)):
    h = hashlib.sha256(data.token.encode()).hexdigest()
    t = db.scalar(select(PasswordResetToken).where(PasswordResetToken.token_hash == h))
    now = datetime.now(timezone.utc)
    exp = t.expires_at if t and t.expires_at.tzinfo else (t.expires_at.replace(tzinfo=timezone.utc) if t else None)
    if not t or t.used or exp < now:
        raise HTTPException(400, "Lien invalide ou expiré")
    user = db.get(User, t.user_id)
    user.password_hash = hash_password(data.password)
    t.used = True
    audit(db, "auth.reset_password", user.id)
    db.commit()
    return {"message": "Mot de passe mis à jour. Vous pouvez vous connecter."}


@router.post("/change-password")
def change_password(data: ChangePasswordIn, user: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not verify_password(data.current_password, user.password_hash):
        raise HTTPException(400, "Mot de passe actuel incorrect")
    user.password_hash = hash_password(data.new_password)
    audit(db, "auth.change_password", user.id)
    db.commit()
    return {"message": "Mot de passe modifié"}
