import logging
from contextlib import asynccontextmanager

from fastapi import APIRouter, FastAPI
from fastapi.middleware.cors import CORSMiddleware

from app.api import admin, analysis, apify_connector, auth, companies, connectors, dashboard, feedbacks, google_connector, google_places, imports
from app.core.config import settings
from app.core.db import Base, SessionLocal, engine
from app.services.common import ensure_superadmin, seed_reference_data, sync_model_versions

logging.basicConfig(level=logging.INFO)


@asynccontextmanager
async def lifespan(app: FastAPI):
    # En production PostgreSQL, le schéma est géré exclusivement par Alembic (`alembic upgrade head`).
    # create_all() ne doit jamais s'exécuter avant/à la place des migrations : il créerait des tables
    # sans mettre à jour `alembic_version` (cause du conflit « relation already exists »).
    # Il reste autorisé explicitement (dev) ou automatiquement sur SQLite (tests).
    if settings.AUTO_CREATE_SCHEMA or settings.DATABASE_URL.startswith("sqlite"):
        Base.metadata.create_all(engine)
    db = SessionLocal()
    try:
        seed_reference_data(db)
        ensure_superadmin(db)
        sync_model_versions(db)
    finally:
        db.close()
    yield


app = FastAPI(title="VoC Insight Morocco API", version="1.0.0", lifespan=lifespan,
              description="Plateforme multi-entreprises d'analyse Voice of Customer (Darija, Arabizi, arabe, français, anglais).")
app.add_middleware(CORSMiddleware, allow_origins=[o.strip() for o in settings.CORS_ORIGINS.split(",")], allow_credentials=True, allow_methods=["*"], allow_headers=["*"])

api = APIRouter(prefix="/api/v1")
for r in (auth.router, companies.router, imports.router, feedbacks.router, dashboard.router, analysis.router, connectors.router, google_connector.router, google_places.router, apify_connector.router, admin.router):
    api.include_router(r)
app.include_router(api)


@app.get("/health", tags=["system"])
def health():
    return {"status": "ok"}
