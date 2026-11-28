"""Crée ou met à jour le Super Admin : python -m app.scripts.create_superadmin --email a@b.ma --password '...'"""
import argparse

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.models import User
from app.services.common import seed_reference_data


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--email", required=True)
    ap.add_argument("--password", required=True)
    a = ap.parse_args()
    if len(a.password) < 10:
        raise SystemExit("Mot de passe trop court (10 caractères minimum)")
    db = SessionLocal()
    seed_reference_data(db)
    u = db.scalar(select(User).where(User.email == a.email.lower()))
    if u:
        u.password_hash, u.is_superadmin, u.is_active = hash_password(a.password), True, True
    else:
        db.add(User(email=a.email.lower(), password_hash=hash_password(a.password), full_name="Super Admin", is_superadmin=True))
    db.commit()
    print("Super admin prêt :", a.email.lower())


if __name__ == "__main__":
    main()
