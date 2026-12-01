"""Logique métier du connecteur Google Business Profile.

Séparation volontaire :
- `integrations/google_business.py` : transport HTTP + normalisation des avis ;
- ce module : état OAuth, chiffrement des jetons, établissements, synchronisation idempotente ;
- `api/google_connector.py` : routes FastAPI et contrôle des permissions.
"""
from __future__ import annotations

import hashlib
import logging
import secrets
from datetime import datetime, timedelta, timezone

from sqlalchemy import delete, func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.config import settings
from app.core.crypto import TokenCryptoError, decrypt, encrypt
from app.core.db import SessionLocal
from app.data_engineering.cleaning import text_hash
from app.integrations import google_business as gb
from app.integrations.base import SPECS
from app.models import (
    Company,
    CompanyMember,
    ConnectorCredential,
    ConnectorSyncRun,
    DataSource,
    DataSourceLocation,
    Feedback,
    OAuthState,
)
from app.services.analysis import run_analysis
from app.services.common import audit

log = logging.getLogger("voc.connectors")

GOOGLE_KIND = "google_maps"
OAUTH_STATE_MINUTES = 10
TOKEN_REFRESH_MARGIN_SECONDS = 60


class ConnectorError(Exception):
    """Erreur métier affichable telle quelle à l'utilisateur."""


class NotConfigured(ConnectorError):
    pass


class NotConnected(ConnectorError):
    pass


class SyncAlreadyRunning(ConnectorError):
    pass


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _aware(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


# ---------------------------------------------------------------------------
# Comptes, sources de données et jetons
# ---------------------------------------------------------------------------

def get_credential(db: Session, company_id: int, kind: str = GOOGLE_KIND) -> ConnectorCredential | None:
    return db.scalar(select(ConnectorCredential).where(ConnectorCredential.company_id == company_id, ConnectorCredential.kind == kind))


def get_data_source(db: Session, company_id: int, kind: str = GOOGLE_KIND) -> DataSource | None:
    return db.scalar(select(DataSource).where(DataSource.company_id == company_id, DataSource.kind == kind))


def get_or_create_data_source(db: Session, company_id: int, kind: str = GOOGLE_KIND) -> DataSource:
    ds = get_data_source(db, company_id, kind)
    if ds:
        return ds
    ds = DataSource(company_id=company_id, kind=kind, name=SPECS[kind].label, status="not_connected", config={})
    db.add(ds)
    db.flush()
    return ds


def save_credentials(db: Session, company_id: int, user_id: int, tokens: dict) -> ConnectorCredential:
    access = str(tokens.get("access_token") or "").strip()
    if not access:
        raise ConnectorError("Google n'a pas renvoyé de jeton d'accès.")
    refresh = tokens.get("refresh_token")
    try:
        expires_in = int(tokens.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    now = utcnow()
    cred = get_credential(db, company_id)
    if cred is None:
        cred = ConnectorCredential(company_id=company_id, kind=GOOGLE_KIND, access_token_enc=encrypt(access),
                                   token_expires_at=now + timedelta(seconds=max(expires_in - TOKEN_REFRESH_MARGIN_SECONDS, 60)))
        db.add(cred)
    else:
        cred.access_token_enc = encrypt(access)
        cred.token_expires_at = now + timedelta(seconds=max(expires_in - TOKEN_REFRESH_MARGIN_SECONDS, 60))
    if refresh:
        cred.refresh_token_enc = encrypt(str(refresh))
    cred.scopes = tokens.get("scope")
    cred.connected_by_user_id = user_id
    cred.status = "connected"
    ds = get_or_create_data_source(db, company_id)
    ds.status = "connected"
    db.commit()
    db.refresh(cred)
    return cred


def mark_expired(db: Session, cred: ConnectorCredential | None, company_id: int) -> None:
    if cred is not None:
        cred.status = "expired"
    ds = get_data_source(db, company_id)
    if ds is not None:
        ds.status = "expired"
    db.commit()


def ensure_access_token(db: Session, cred: ConnectorCredential, force: bool = False) -> str:
    """Retourne un jeton valide, en le rafraîchissant si nécessaire."""
    now = utcnow()
    expires = _aware(cred.token_expires_at)
    if not force and expires and expires > now + timedelta(seconds=TOKEN_REFRESH_MARGIN_SECONDS):
        try:
            return decrypt(cred.access_token_enc)
        except TokenCryptoError as exc:
            mark_expired(db, cred, cred.company_id)
            raise gb.GoogleAuthError(str(exc)) from exc

    if not cred.refresh_token_enc:
        mark_expired(db, cred, cred.company_id)
        raise gb.GoogleAuthError("Aucun jeton de rafraîchissement : reconnectez le compte Google.")

    try:
        refresh_token = decrypt(cred.refresh_token_enc)
        tokens = gb.refresh_access_token(refresh_token)
    except (TokenCryptoError, gb.GoogleError) as exc:
        mark_expired(db, cred, cred.company_id)
        raise gb.GoogleAuthError(f"Rafraîchissement du jeton Google impossible : {exc}") from exc

    access = str(tokens.get("access_token") or "").strip()
    if not access:
        mark_expired(db, cred, cred.company_id)
        raise gb.GoogleAuthError("Google n'a pas renvoyé de jeton d'accès lors du rafraîchissement.")
    try:
        expires_in = int(tokens.get("expires_in") or 3600)
    except (TypeError, ValueError):
        expires_in = 3600
    cred.access_token_enc = encrypt(access)
    cred.token_expires_at = utcnow() + timedelta(seconds=max(expires_in - TOKEN_REFRESH_MARGIN_SECONDS, 60))
    if tokens.get("refresh_token"):
        cred.refresh_token_enc = encrypt(str(tokens["refresh_token"]))
    if tokens.get("scope"):
        cred.scopes = tokens["scope"]
    cred.status = "connected"
    ds = get_data_source(db, cred.company_id)
    if ds is not None:
        ds.status = "connected"
    db.commit()
    return access


def disconnect_google(db: Session, company_id: int, user_id: int) -> bool:
    cred = get_credential(db, company_id)
    if cred is None:
        return False
    token = None
    for enc in (cred.refresh_token_enc, cred.access_token_enc):
        if not enc:
            continue
        try:
            token = decrypt(enc)
            break
        except TokenCryptoError:
            continue
    if token:
        gb.revoke_token(token)
    db.delete(cred)
    ds = get_data_source(db, company_id)
    if ds is not None:
        ds.status = "not_connected"
        ds.last_sync_at = None
    for loc in db.scalars(select(DataSourceLocation).where(DataSourceLocation.company_id == company_id)):
        loc.is_selected = False
    audit(db, "connector.google_disconnected", user_id, company_id)
    db.commit()
    return True


# ---------------------------------------------------------------------------
# OAuth state (anti-CSRF, usage unique)
# ---------------------------------------------------------------------------

def create_oauth_state(db: Session, company_id: int, user_id: int, kind: str = GOOGLE_KIND) -> str:
    raw = secrets.token_urlsafe(32)
    db.execute(delete(OAuthState).where(OAuthState.expires_at < utcnow()))
    db.add(OAuthState(state_hash=hashlib.sha256(raw.encode()).hexdigest(), company_id=company_id, user_id=user_id, kind=kind,
                      expires_at=utcnow() + timedelta(minutes=OAUTH_STATE_MINUTES)))
    db.commit()
    return raw


def consume_oauth_state(db: Session, raw_state: str, kind: str = GOOGLE_KIND) -> OAuthState | None:
    if not raw_state:
        return None
    h = hashlib.sha256(raw_state.encode()).hexdigest()
    st = db.scalar(select(OAuthState).where(OAuthState.state_hash == h, OAuthState.kind == kind))
    if st is None or st.used or _aware(st.expires_at) < utcnow():
        return None
    # Vérifie que l'utilisateur est toujours membre actif de l'entreprise au moment du callback.
    membership = db.scalar(select(CompanyMember).where(CompanyMember.user_id == st.user_id, CompanyMember.company_id == st.company_id))
    company = db.get(Company, st.company_id)
    if membership is None or company is None or not company.is_active:
        return None
    st.used = True
    db.commit()
    return st


# ---------------------------------------------------------------------------
# Établissements
# ---------------------------------------------------------------------------

def _format_address(address: dict | None) -> str | None:
    if not address:
        return None
    lines = list(address.get("addressLines") or [])
    for key in ("locality", "administrativeArea", "postalCode"):
        if address.get(key):
            lines.append(str(address[key]))
    return ", ".join(str(x) for x in lines if x)[:300] or None


def store_locations(db: Session, company_id: int, data_source: DataSource, remote_locations: list[dict]) -> list[DataSourceLocation]:
    existing = {loc.external_id: loc for loc in db.scalars(select(DataSourceLocation).where(DataSourceLocation.data_source_id == data_source.id))}
    for remote in remote_locations:
        external_id = str(remote.get("name") or "").strip()
        if not external_id:
            continue
        account_id = external_id.split("/locations/")[0] if "/locations/" in external_id else None
        loc = existing.get(external_id)
        if loc is None:
            loc = DataSourceLocation(company_id=company_id, data_source_id=data_source.id, external_id=external_id,
                                     account_id=account_id, title=(remote.get("title") or "Établissement Google")[:200],
                                     address=_format_address(remote.get("storefrontAddress")), is_selected=False)
            db.add(loc)
            existing[external_id] = loc
        else:
            loc.title = (remote.get("title") or loc.title)[:200]
            loc.address = _format_address(remote.get("storefrontAddress")) or loc.address
            loc.account_id = account_id or loc.account_id
    db.commit()
    return list_locations(db, company_id)


def list_locations(db: Session, company_id: int) -> list[DataSourceLocation]:
    return list(db.scalars(select(DataSourceLocation).where(DataSourceLocation.company_id == company_id).order_by(DataSourceLocation.title)))


def selected_locations(db: Session, company_id: int) -> list[DataSourceLocation]:
    return list(db.scalars(select(DataSourceLocation).where(DataSourceLocation.company_id == company_id, DataSourceLocation.is_selected.is_(True)).order_by(DataSourceLocation.id)))


def refresh_locations(db: Session, company_id: int) -> tuple[list[DataSourceLocation], int]:
    cred = get_credential(db, company_id)
    if cred is None or cred.status != "connected":
        raise NotConnected("Connectez d'abord votre compte Google.")
    ds = get_or_create_data_source(db, company_id)
    token = ensure_access_token(db, cred)

    def fetch(access_token: str) -> tuple[list[dict], int]:
        accounts = gb.list_accounts(access_token)
        remotes: list[dict] = []
        for account in accounts:
            account_name = str(account.get("name") or "").strip()
            if not account_name:
                continue
            remotes.extend(gb.list_locations(access_token, account_name))
        return remotes, len(accounts)

    try:
        remotes, account_count = fetch(token)
    except gb.GoogleAuthError:
        token = ensure_access_token(db, cred, force=True)
        remotes, account_count = fetch(token)

    locations = store_locations(db, company_id, ds, remotes)
    audit(db, "connector.google_locations_refreshed", None, company_id, {"accounts": account_count, "locations": len(locations)})
    db.commit()
    return locations, account_count


# ---------------------------------------------------------------------------
# Synchronisation des avis
# ---------------------------------------------------------------------------

def create_sync_run(db: Session, company_id: int, user_id: int, run_analysis_flag: bool = True) -> ConnectorSyncRun:
    cred = get_credential(db, company_id)
    if cred is None or cred.status != "connected":
        raise NotConnected("Connectez d'abord votre compte Google.")
    ds = get_data_source(db, company_id)
    if ds is None:
        raise NotConnected("Aucune source Google Business Profile associée à cette entreprise.")
    if not selected_locations(db, company_id):
        raise ConnectorError("Sélectionnez au moins un établissement à synchroniser.")
    run = ConnectorSyncRun(company_id=company_id, data_source_id=ds.id, kind=GOOGLE_KIND, status="running",
                           triggered_by=user_id, report={"run_analysis": run_analysis_flag})
    db.add(run)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise SyncAlreadyRunning("Une synchronisation est déjà en cours pour ce connecteur.")
    ds.status = "syncing"
    audit(db, "connector.google_sync_started", user_id, company_id, {"run_id": run.id})
    db.commit()
    db.refresh(run)
    return run


def queue_sync(db: Session, company_id: int, user_id: int, background_tasks, run_analysis_flag: bool = True) -> ConnectorSyncRun:
    """Crée le run (verrou base) puis planifie l'exécution en tâche de fond FastAPI."""
    run = create_sync_run(db, company_id, user_id, run_analysis_flag)
    background_tasks.add_task(execute_sync, run.id, run_analysis_flag)
    return run


def _hash_for(content: str, external_id: str) -> str:
    # Un avis sans commentaire (note seule) n'a pas de texte : on dérive un hash stable de l'ID externe
    # afin de respecter la colonne NOT NULL sans inventer de contenu.
    return text_hash(content) if content else hashlib.sha256(external_id.encode("utf-8")).hexdigest()


def _upsert_review(db: Session, *, company_id: int, data_source_id: int, location: DataSourceLocation, normalized: dict) -> str:
    """Retourne 'imported', 'updated' ou 'duplicate'. Ne supprime jamais un avis existant."""
    content = normalized["content"]
    external_id = normalized["external_id"]
    existing = db.scalar(select(Feedback).where(Feedback.company_id == company_id, Feedback.source == GOOGLE_KIND,
                                                Feedback.external_id == external_id))
    values = {
        "business_id": normalized["business_id"],
        "author_name": normalized["author_name"],
        "rating": normalized["rating"],
        "source_metadata": normalized["source_metadata"],
    }
    if existing is None:
        db.add(Feedback(company_id=company_id, data_source_id=data_source_id, data_source_location_id=location.id,
                        source=GOOGLE_KIND, external_id=external_id, original_text=content,
                        text_hash=_hash_for(content, external_id), feedback_date=normalized["published_at"],
                        language=normalized["language"], status="pending" if content else "no_text",
                        **values))
        return "imported"

    changed = False
    if existing.original_text != content:
        existing.original_text = content
        existing.text_hash = _hash_for(content, external_id)
        existing.status = "pending" if content else "no_text"
        changed = True
    if existing.rating != normalized["rating"]:
        existing.rating = normalized["rating"]
        changed = True
    if existing.author_name != normalized["author_name"]:
        existing.author_name = normalized["author_name"]
        changed = True
    existing.feedback_date = normalized["published_at"] or existing.feedback_date
    existing.source_metadata = normalized["source_metadata"]
    existing.business_id = normalized["business_id"]
    existing.data_source_location_id = location.id
    return "updated" if changed else "duplicate"


def execute_sync(run_id: int, run_analysis_flag: bool = True) -> None:
    """Exécutée en arrière-plan (BackgroundTasks). Ouvre sa propre session."""
    db = SessionLocal()
    run = db.get(ConnectorSyncRun, run_id)
    if run is None or run.status != "running":
        db.close()
        return
    company_id = run.company_id
    user_id = run.triggered_by
    ds = db.get(DataSource, run.data_source_id) if run.data_source_id else None
    counts = {"fetched": 0, "imported": 0, "updated": 0, "duplicates": 0}
    location_titles: list[str] = []
    try:
        cred = get_credential(db, company_id)
        if cred is None:
            raise NotConnected("Compte Google déconnecté.")
        locations = selected_locations(db, company_id)
        if not locations:
            raise ConnectorError("Aucun établissement sélectionné.")
        # Conservé en mémoire (chaînes) : utilisable même après rollback, pour l'historique.
        location_titles = [loc.title for loc in locations]
        token = ensure_access_token(db, cred)

        for location in locations:
            try:
                data = gb.list_reviews(token, location.external_id)
            except gb.GoogleAuthError:
                token = ensure_access_token(db, cred, force=True)
                data = gb.list_reviews(token, location.external_id)
            reviews = data.get("reviews") or []
            counts["fetched"] += len(reviews)
            for raw in reviews:
                normalized = gb.normalize_review(raw, location.external_id)
                result = _upsert_review(db, company_id=company_id, data_source_id=ds.id, location=location, normalized=normalized)
                if result == "imported":
                    counts["imported"] += 1
                elif result == "updated":
                    counts["updated"] += 1
                else:
                    counts["duplicates"] += 1
            db.flush()

        run.total_fetched = counts["fetched"]
        run.imported = counts["imported"]
        run.updated = counts["updated"]
        run.duplicates = counts["duplicates"]
        run.status = "completed"
        run.finished_at = utcnow()
        run.report = {**(run.report or {}), **counts, "locations": len(locations), "location_titles": location_titles}
        if ds is not None:
            ds.last_sync_at = utcnow()
            ds.status = "connected"
        audit(db, "connector.google_sync_completed", user_id, company_id, {"run_id": run.id, **counts})
        db.commit()

        if run_analysis_flag and (counts["imported"] or counts["updated"]):
            try:
                result = run_analysis(db, company_id, user_id)
                run = db.get(ConnectorSyncRun, run_id)
                run.report = {**(run.report or {}), "analysis": {"status": result.status, "run_id": result.id, "error": result.error}}
                db.commit()
            except Exception as exc:  # l'analyse ne doit pas invalider la collecte déjà enregistrée
                log.exception("Analyse post-synchronisation échouée")
                run = db.get(ConnectorSyncRun, run_id)
                run.report = {**(run.report or {}), "analysis_error": f"{type(exc).__name__}: {exc}"[:500]}
                db.commit()
    except Exception as exc:
        log.exception("Synchronisation Google échouée")
        db.rollback()
        run = db.get(ConnectorSyncRun, run_id)
        if run is not None:
            run.status = "failed"
            message = str(exc)
            if isinstance(exc, gb.GoogleAPIError) and exc.status_code == 403:
                message += (" — Vérifiez que l'accès à la Google Business Profile API est approuvé pour ce projet Google Cloud "
                            "(quota 0 QPM = projet non approuvé).")
            run.error = f"{type(exc).__name__}: {message}"[:1000]
            run.finished_at = utcnow()
            run.total_fetched = counts["fetched"]
            run.imported = counts["imported"]
            run.updated = counts["updated"]
            run.duplicates = counts["duplicates"]
            run.report = {**(run.report or {}), "error_type": type(exc).__name__}
            if location_titles:
                run.report["location_titles"] = location_titles
                run.report["locations"] = len(location_titles)
            ds = db.get(DataSource, run.data_source_id) if run.data_source_id else None
            if ds is not None:
                ds.status = "expired" if isinstance(exc, gb.GoogleAuthError) else "error"
            audit(db, "connector.google_sync_failed", user_id, company_id, {"run_id": run.id, "error": run.error[:300]})
            db.commit()
    finally:
        db.close()


def latest_sync_run(db: Session, company_id: int, kind: str = GOOGLE_KIND) -> ConnectorSyncRun | None:
    return db.scalar(select(ConnectorSyncRun).where(ConnectorSyncRun.company_id == company_id, ConnectorSyncRun.kind == kind)
                     .order_by(ConnectorSyncRun.started_at.desc()).limit(1))


def sync_history(db: Session, company_id: int, kind: str = GOOGLE_KIND, limit: int = 30) -> list[ConnectorSyncRun]:
    return list(db.scalars(select(ConnectorSyncRun).where(ConnectorSyncRun.company_id == company_id, ConnectorSyncRun.kind == kind)
                           .order_by(ConnectorSyncRun.started_at.desc()).limit(limit)))


def run_payload(run: ConnectorSyncRun | None) -> dict | None:
    if run is None:
        return None
    report = run.report or {}
    return {"id": run.id, "status": run.status, "total_fetched": run.total_fetched, "imported": run.imported,
            "updated": run.updated, "duplicates": run.duplicates, "error": run.error,
            "report": run.report, "location_titles": report.get("location_titles") or [],
            "started_at": run.started_at, "finished_at": run.finished_at}


def connector_counts(db: Session, company_id: int) -> tuple[int, int]:
    total = db.scalar(select(func.count()).select_from(DataSourceLocation).where(DataSourceLocation.company_id == company_id)) or 0
    selected = db.scalar(select(func.count()).select_from(DataSourceLocation)
                         .where(DataSourceLocation.company_id == company_id, DataSourceLocation.is_selected.is_(True))) or 0
    return int(total), int(selected)
