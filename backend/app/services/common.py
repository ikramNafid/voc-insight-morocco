import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.security import hash_password
from app.models import Aspect, AuditLog, Role, Sentiment, User
from app.nlp.aspect_based_sentiment.aspect_extractor import DEFAULT_ASPECTS

log = logging.getLogger("voc")
ROLE_RANK = {"analyst": 1, "admin": 2, "owner": 3}


def audit(db: Session, action: str, user_id=None, company_id=None, detail=None):
    db.add(AuditLog(action=action, user_id=user_id, company_id=company_id, detail=detail or {}))


def seed_reference_data(db: Session):
    for r in ("owner", "admin", "analyst"):
        if not db.scalar(select(Role).where(Role.name == r)):
            db.add(Role(name=r))
    for s in ("positive", "negative", "neutral"):
        if not db.scalar(select(Sentiment).where(Sentiment.label == s)):
            db.add(Sentiment(label=s))
    db.commit()


def ensure_superadmin(db: Session):
    """Super admin créé au démarrage depuis les variables d'environnement (jamais via l'inscription publique)."""
    email = settings.SUPERADMIN_EMAIL.lower()
    if not db.scalar(select(User).where(User.email == email)):
        db.add(User(email=email, password_hash=hash_password(settings.SUPERADMIN_PASSWORD), full_name="Super Admin", is_superadmin=True))
        db.commit()
        log.warning("Super admin créé : %s (changez le mot de passe par défaut !)", email)


def seed_company_aspects(db: Session, company_id: int, names: list[str] | None = None):
    existing = {a.name for a in db.scalars(select(Aspect).where(Aspect.company_id == company_id))}
    for name in names or list(DEFAULT_ASPECTS):
        if name not in existing:
            db.add(Aspect(company_id=company_id, name=name, is_custom=name not in DEFAULT_ASPECTS, keywords=[]))
    db.flush()


def sentiment_ids(db: Session) -> dict:
    return {s.label: s.id for s in db.scalars(select(Sentiment))}


def sync_model_versions(db: Session) -> dict:
    """Enregistre/maj les versions de modèles réellement utilisées (baseline ou entraîné) et retourne {task: id}."""
    from app.models import ModelVersion
    from app.nlp.model_loader.loader import registry
    ids = {}
    for d in registry.describe():
        mv = db.scalar(select(ModelVersion).where(ModelVersion.task == d["task"], ModelVersion.name == d["name"], ModelVersion.version == d["version"]))
        if not mv:
            mv = ModelVersion(task=d["task"], name=d["name"], version=d["version"], status=d["status"], weights_path=d["weights_path"], metrics=d["metrics"])
            db.add(mv)
            db.flush()
        else:
            mv.status, mv.metrics = d["status"], d["metrics"]
        ids[d["task"]] = mv.id
    db.commit()
    return ids
