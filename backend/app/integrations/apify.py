import hashlib
import logging
import re
import time
from datetime import datetime, timezone
from typing import Any, Callable
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import Company, GoogleMapsSync, ImportJob

APIFY_API = "https://api.apify.com/v2"
logger = logging.getLogger(__name__)


def format_reviews_start_date(value: datetime | str) -> str:
    """Format an incremental cutoff as the UTC timestamp accepted by the Actor."""
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            # Apify also accepts date-only values and relative durations (e.g. "2 days").
            return value
    if value.tzinfo is None:
        value = value.replace(tzinfo=timezone.utc)
    else:
        value = value.astimezone(timezone.utc)
    return value.strftime("%Y-%m-%dT%H:%M:%SZ")


def _unwrap_data(payload: Any) -> Any:
    """Apify API v2 wraps resource responses in a top-level `data` object."""
    if isinstance(payload, dict) and isinstance(payload.get("data"), dict):
        return payload["data"]
    return payload


def _check_apify_token() -> None:
    if not settings.APIFY_API_TOKEN:
        raise HTTPException(status_code=503, detail="Apify integration is not configured")


def _is_valid_google_maps_url(url: str) -> bool:
    try:
        parsed = urlsplit(url)
        host = (parsed.hostname or "").lower()
    except ValueError:
        return False
    if parsed.scheme.lower() not in {"http", "https"} or parsed.username or parsed.password:
        return False
    if host == "maps.app.goo.gl":
        return True
    if host == "goo.gl":
        return parsed.path.startswith("/maps")
    if host == "maps.google.com":
        return True
    google_domain = re.fullmatch(r"(?:www\.)?google\.(?:com|[a-z]{2,3}|co\.[a-z]{2})", host)
    return bool(google_domain and parsed.path.startswith("/maps"))


def _compute_text_hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _auth_headers() -> dict[str, str]:
    _check_apify_token()
    return {"Authorization": f"Bearer {settings.APIFY_API_TOKEN}"}


def _request(method: str, url: str, operation: str, **kwargs) -> httpx.Response:
    try:
        with httpx.Client(timeout=settings.APIFY_TIMEOUT_SECONDS) as client:
            response = getattr(client, method)(url, **kwargs)
            response.raise_for_status()
            return response
    except httpx.HTTPStatusError as exc:
        response = exc.response
        logger.error(
            "Apify %s returned HTTP %s; response body (first 2000 chars): %s",
            operation,
            response.status_code,
            response.text[:2000],
        )
        raise HTTPException(
            status_code=response.status_code,
            detail=f"Apify {operation} failed with HTTP {response.status_code}",
        ) from exc
    except httpx.RequestError as exc:
        logger.error("Network error during Apify %s (%s): %s", operation, type(exc).__name__, exc)
        raise HTTPException(status_code=502, detail=f"Could not reach Apify during {operation}") from exc
    except Exception as exc:
        logger.exception("Unexpected error during Apify %s", operation)
        raise HTTPException(status_code=502, detail=f"Unexpected error during Apify {operation}") from exc


def _response_json(response: httpx.Response, operation: str) -> Any:
    try:
        return response.json()
    except Exception as exc:
        logger.exception("Apify returned invalid JSON during %s", operation)
        raise HTTPException(status_code=502, detail=f"Apify returned an invalid response during {operation}") from exc


def _start_run(url: str, language: str = "fr", reviews_start_date: str | None = None) -> dict[str, Any]:
    # Apify's official Actor schema uses its default (10,000,000) when
    # maxReviews is omitted; its documentation says omission requests all.
    payload = {"startUrls": [{"url": url}], "language": language, "reviewsSort": "newest"}
    if reviews_start_date:
        payload["reviewsStartDate"] = format_reviews_start_date(reviews_start_date)
    actor_id = settings.APIFY_ACTOR_ID.replace("/", "~")
    response = _request(
        "post",
        f"{APIFY_API}/acts/{actor_id}/runs",
        "run start",
        json=payload,
        headers=_auth_headers(),
    )
    return _unwrap_data(_response_json(response, "run start"))


def get_run(run_id: str) -> dict[str, Any]:
    response = _request("get", f"{APIFY_API}/actor-runs/{run_id}", "run status check", headers=_auth_headers())
    data = _unwrap_data(_response_json(response, "run status check"))
    if not isinstance(data, dict):
        raise HTTPException(status_code=502, detail="Apify returned an invalid run status response")
    return data


def _poll_run(run_id: str, timeout_seconds: int | None = None, poll_interval: int | None = None,
              heartbeat: Callable[[], None] | None = None) -> dict[str, Any]:
    timeout = timeout_seconds or settings.APIFY_TIMEOUT_SECONDS
    interval = poll_interval or settings.APIFY_POLL_INTERVAL_SECONDS
    deadline = time.time() + timeout
    while time.time() < deadline:
        data = get_run(run_id)
        if data.get("status") in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT", "succeeded", "failed", "cancelled"):
            return data
        if heartbeat:
            heartbeat()
        time.sleep(interval)
    raise HTTPException(status_code=408, detail=f"Apify run timeout after {timeout}s")


def _fetch_dataset(dataset_id: str, heartbeat: Callable[[], None] | None = None) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    offset, limit = 0, 1000
    while True:
        response = _request(
            "get", f"{APIFY_API}/datasets/{dataset_id}/items?format=json&limit={limit}&offset={offset}",
            "dataset retrieval", headers=_auth_headers(),
        )
        page = _response_json(response, "dataset retrieval")
        if not isinstance(page, list) or any(not isinstance(item, dict) for item in page):
            logger.error("Apify returned an invalid dataset structure for dataset %s", dataset_id)
            raise HTTPException(status_code=502, detail="Apify returned an invalid dataset response")
        items.extend(page)
        if heartbeat:
            heartbeat()
        if len(page) < limit:
            return items
        offset += len(page)


def _map_apify_review(item: dict[str, Any]) -> dict[str, Any]:
    text = item.get("review") or item.get("text") or item.get("reviewText") or item.get("textTranslated") or ""
    raw_date = item.get("date") or item.get("publishedAtDate") or item.get("publishedAt")
    if isinstance(raw_date, str):
        try:
            raw_date = datetime.fromisoformat(raw_date.replace("Z", "+00:00"))
        except ValueError:
            raw_date = None
    if not isinstance(raw_date, datetime):
        raw_date = None
    elif raw_date.tzinfo is None:
        raw_date = raw_date.replace(tzinfo=timezone.utc)
    return {
        "original_text": text,
        "cleaned_text": text or None,
        "feedback_date": raw_date,
        "rating": item.get("rating") or item.get("stars") or None,
        "language": item.get("language") or item.get("originalLanguage") or "fr",
        "source": "google_maps",
        "text_hash": _compute_text_hash(text),
    }


def fetch_google_maps_reviews(url: str, language: str = "fr", run_id: str | None = None,
                              heartbeat: Callable[[], None] | None = None) -> list[dict[str, Any]]:
    """Run Apify synchronously for a durable worker or an explicit manual sync."""
    if not _is_valid_google_maps_url(url):
        raise HTTPException(status_code=422, detail="Invalid Google Maps URL")
    if not run_id:
        raise ValueError("An Apify run ID is required to resume a queued job")
    run_data = _poll_run(run_id, timeout_seconds=240, heartbeat=heartbeat)
    if str(run_data.get("status", "")).upper() != "SUCCEEDED":
        raise HTTPException(status_code=502, detail="Google Maps import failed. Please retry later.")
    dataset_id = run_data.get("defaultDatasetId")
    if not dataset_id:
        raise HTTPException(status_code=502, detail="Google Maps import returned no reviews.")
    return _fetch_dataset(dataset_id, heartbeat=heartbeat)


def import_google_maps(db: Session, company_id: int, user_id: int, url: str, language: str = "fr") -> ImportJob:
    if not _is_valid_google_maps_url(url):
        raise HTTPException(status_code=422, detail="Invalid Google Maps URL")

    db.scalar(select(Company.id).where(Company.id == company_id).with_for_update())
    uncertain_sync = db.scalar(select(GoogleMapsSync.id).where(
        GoogleMapsSync.company_id == company_id, GoogleMapsSync.run_uncertain.is_(True),
    ).limit(1))
    uncertain_job = db.scalar(select(ImportJob.id).where(
        ImportJob.company_id == company_id, ImportJob.file_type == "google_maps",
        ImportJob.status == "failed", ImportJob.apify_start_uncertain.is_(True),
    ).limit(1))
    if uncertain_sync or uncertain_job:
        raise HTTPException(status_code=409, detail="Un ancien run Apify peut encore être actif. Vérifiez son état avant tout nouvel import.")
    active = db.scalar(select(ImportJob).where(
        ImportJob.company_id == company_id,
        ImportJob.file_type == "google_maps",
        ImportJob.status.in_(("pending", "processing")),
    ).order_by(ImportJob.id.desc()).with_for_update().limit(1))
    if active:
        raise HTTPException(status_code=409, detail="Un import Google Maps est déjà en attente ou en cours.")

    job = ImportJob(
        company_id=company_id,
        user_id=user_id,
        filename=url[:300],
        file_type="google_maps",
        status="pending",
        total_rows=0,
        report={"apify_url": url, "apify_language": language, "queue_kind": "manual"},
    )
    db.add(job)
    db.flush()
    return job
