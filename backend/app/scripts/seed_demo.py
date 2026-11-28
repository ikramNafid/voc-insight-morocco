"""Crée une entreprise de DÉMONSTRATION (données 100 % fictives) : python -m app.scripts.seed_demo
Compte : demo@voc-demo.ma / DemoPass123  — à ne jamais utiliser en production."""
from pathlib import Path

from sqlalchemy import select

from app.core.db import SessionLocal
from app.core.security import hash_password
from app.data_engineering.cleaning import clean_dataframe, detect_columns
from app.data_engineering.extractors import read_csv
from app.models import Company, CompanyMember, Feedback, Role, User
from app.services.analysis import run_analysis
from app.services.common import seed_company_aspects, seed_reference_data

SAMPLE = Path(__file__).resolve().parents[3] / "data" / "samples" / "sample_feedbacks.csv"
EMAIL = "demo@voc-demo.ma"


def main():
    db = SessionLocal()
    seed_reference_data(db)
    if db.scalar(select(User).where(User.email == EMAIL)):
        print("Compte démo déjà présent :", EMAIL)
        return
    c = Company(name="Démo Boutique (données fictives)", sector="E-commerce", city="Oujda", country="Maroc", onboarding_done=True,
                settings={"languages": ["darija", "arabizi", "arabic", "french", "english"], "default_period_days": 90, "alert_z": 2.0})
    u = User(email=EMAIL, password_hash=hash_password("DemoPass123"), full_name="Compte Démo")
    db.add_all([c, u])
    db.flush()
    db.add(CompanyMember(user_id=u.id, company_id=c.id, role_id=db.scalar(select(Role).where(Role.name == "owner")).id))
    seed_company_aspects(db, c.id)
    df = read_csv(SAMPLE.read_bytes())
    res = clean_dataframe(df, detect_columns(df))
    for r in res.rows:
        db.add(Feedback(company_id=c.id, status="pending", **{k: v for k, v in r.items() if k != "language"}))
    db.commit()
    run = run_analysis(db, c.id, u.id)
    print(f"Démo créée : {EMAIL} / DemoPass123 — {run.analyzed} feedbacks analysés (fictifs).")


if __name__ == "__main__":
    main()
