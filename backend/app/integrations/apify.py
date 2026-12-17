import hashlib
import logging
import re
import time
from datetime import datetime
from typing import Any
from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import ImportJob

APIFY_API = "https://api.apify.com/v2"
MAX_GOOGLE_MAPS_REVIEWS = 99_999
logger = logging.getLogger(__name__)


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
            status_code=502,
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


def _start_run(url: str, max_reviews: int, language: str = "fr") -> dict[str, Any]:
    payload = {"startUrls": [{"url": url}], "maxReviews": max_reviews, "language": language}
    actor_id = settings.APIFY_ACTOR_ID.replace("/", "~")
    response = _request(
        "post",
        f"{APIFY_API}/acts/{actor_id}/runs",
        "run start",
        json=payload,
        headers=_auth_headers(),
    )
    return _unwrap_data(_response_json(response, "run start"))


def _poll_run(run_id: str, timeout_seconds: int | None = None, poll_interval: int | None = None) -> dict[str, Any]:
    timeout = timeout_seconds or settings.APIFY_TIMEOUT_SECONDS
    interval = poll_interval or settings.APIFY_POLL_INTERVAL_SECONDS
    deadline = time.time() + timeout
    while time.time() < deadline:
        response = _request(
            "get",
            f"{APIFY_API}/actor-runs/{run_id}",
            "run status check",
            headers=_auth_headers(),
        )
        data = _unwrap_data(_response_json(response, "run status check"))
        if not isinstance(data, dict):
            raise HTTPException(status_code=502, detail="Apify returned an invalid run status response")
        if data.get("status") in ("SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT", "succeeded", "failed", "cancelled"):
            return data
        time.sleep(interval)
    raise HTTPException(status_code=408, detail=f"Apify run timeout after {timeout}s")


def _fetch_dataset(dataset_id: str) -> list[dict[str, Any]]:
    response = _request(
        "get",
        f"{APIFY_API}/datasets/{dataset_id}/items?format=json",
        "dataset retrieval",
        headers=_auth_headers(),
    )
    items = _response_json(response, "dataset retrieval")
    if not isinstance(items, list) or any(not isinstance(item, dict) for item in items):
        logger.error("Apify returned an invalid dataset structure for dataset %s", dataset_id)
        raise HTTPException(status_code=502, detail="Apify returned an invalid dataset response")
    return items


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
    return {
        "original_text": text,
        "cleaned_text": text or None,
        "feedback_date": raw_date,
        "rating": item.get("rating") or item.get("stars") or None,
        "language": item.get("language") or item.get("originalLanguage") or "fr",
        "source": "google_maps",
        "text_hash": _compute_text_hash(text),
    }


def import_google_maps(db: Session, company_id: int, user_id: int, url: str, max_reviews: int, language: str = "fr") -> ImportJob:
    if not _is_valid_google_maps_url(url):
        raise HTTPException(status_code=422, detail="Invalid Google Maps URL")
    if max_reviews <= 0:
        raise HTTPException(status_code=422, detail="max_reviews must be positive")
    if max_reviews > MAX_GOOGLE_MAPS_REVIEWS:
        raise HTTPException(status_code=422, detail=f"max_reviews must not exceed {MAX_GOOGLE_MAPS_REVIEWS}")

    job = ImportJob(
        company_id=company_id,
        user_id=user_id,
        filename=url[:300],
        file_type="google_maps",
        status="pending",
        total_rows=max_reviews,
        report={"apify_url": url, "apify_max_reviews": max_reviews, "apify_language": language},
    )
    db.add(job)
    db.flush()
    try:
        run_data = _start_run(url, max_reviews, language)
        run_id = run_data.get("id")
        if not run_id:
            raise HTTPException(status_code=502, detail="Apify did not return a run ID")
        job.report = {**(job.report or {}), "apify_run_id": run_id}
    except HTTPException:
        db.rollback()
        raise
    except Exception as exc:
        db.rollback()
        logger.exception("Unexpected error while creating the Apify import job")
        raise HTTPException(status_code=502, detail="Unexpected error while starting the Apify import") from exc
    return job
