from dataclasses import dataclass

from fastapi import Depends, HTTPException
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.db import get_db
from app.core.security import decode_token
from app.models import Company, CompanyMember, User
from app.services.common import ROLE_RANK

bearer = HTTPBearer(auto_error=False)


def get_current_user(cred: HTTPAuthorizationCredentials | None = Depends(bearer), db: Session = Depends(get_db)) -> User:
    if not cred:
        raise HTTPException(401, "Authentification requise")
    try:
        payload = decode_token(cred.credentials)
        uid = int(payload["sub"])
    except Exception:
        raise HTTPException(401, "Session invalide ou expirée")
    user = db.get(User, uid)
    if not user or not user.is_active:
        raise HTTPException(401, "Compte introuvable ou désactivé")
    return user


@dataclass
class Ctx:
    user: User
    company: Company
    role: str
    db: Session

    @property
    def company_id(self) -> int:
        return self.company.id


def get_ctx(user: User = Depends(get_current_user), db: Session = Depends(get_db)) -> Ctx:
    """Contexte entreprise : company_id vient TOUJOURS de la base (membership), jamais du client."""
    if user.is_superadmin:
        raise HTTPException(403, "Espace réservé aux comptes entreprise")
    m = db.scalar(select(CompanyMember).where(CompanyMember.user_id == user.id))
    if not m:
        raise HTTPException(403, "Aucune entreprise associée")
    company = db.get(Company, m.company_id)
    if not company or not company.is_active:
        raise HTTPException(403, "Entreprise désactivée")
    return Ctx(user, company, m.role.name, db)


def require_role(minimum: str):
    def dep(ctx: Ctx = Depends(get_ctx)) -> Ctx:
        if ROLE_RANK[ctx.role] < ROLE_RANK[minimum]:
            raise HTTPException(403, "Permissions insuffisantes")
        return ctx
    return dep


def require_superadmin(user: User = Depends(get_current_user)) -> User:
    if not user.is_superadmin:
        raise HTTPException(403, "Réservé au Super Admin")
    return user
