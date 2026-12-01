"""Client HTTP de la Google Business Profile API.

Ce module ne contient aucune donnée simulée : tous les appels partent vers les endpoints
officiels de Google. Il est isolé du reste de l'application pour être testable avec
`httpx.MockTransport` (aucun compte Google réel n'est nécessaire en test).

Références :
- OAuth 2.0 : https://developers.google.com/identity/protocols/oauth2/web-server
- Account Management API : https://developers.google.com/my-business/reference/accountmanagement/rest
- Business Information API : https://developers.google.com/my-business/reference/businessinformation/rest
- Reviews API (v4) : https://developers.google.com/my-business/reference/rest/v4/accounts.locations.reviews/list
"""
from __future__ import annotations

import logging
import time
from datetime import datetime, timezone
from urllib.parse import urlencode

import httpx

from app.core.config import settings

log = logging.getLogger("voc.google")

AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_URL = "https://oauth2.googleapis.com/token"
REVOKE_URL = "https://oauth2.googleapis.com/revoke"
ACCOUNTS_URL = "https://mybusinessaccountmanagement.googleapis.com/v1/accounts"
LOCATIONS_URL = "https://mybusinessbusinessinformation.googleapis.com/v1/{account_name}/locations"
REVIEWS_URL = "https://mybusiness.googleapis.com/v4/{location_name}/reviews"

SCOPE = "https://www.googleapis.com/auth/business.manage"
STAR_RATINGS = {"ONE": 1.0, "TWO": 2.0, "THREE": 3.0, "FOUR": 4.0, "FIVE": 5.0}
MAX_PAGES = 100


class GoogleError(Exception):
    """Erreur fonctionnelle du connecteur Google (message affichable à l'utilisateur)."""


class GoogleConfigError(GoogleError):
    """Les identifiants OAuth de l'application ne sont pas configurés."""


class GoogleAuthError(GoogleError):
    """Jeton refusé par Google (expiré, révoqué ou scopes insuffisants)."""

    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


class GoogleAPIError(GoogleError):
    """Réponse d'erreur renvoyée par une API Google."""

    def __init__(self, message: str, status_code: int | None = None, payload: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


def http_client() -> httpx.Client:
    """Fabrique remplaçable en test (monkeypatch) par un client MockTransport."""
    return httpx.Client(timeout=settings.GOOGLE_API_TIMEOUT_SECONDS)


def ensure_configured() -> None:
    if not settings.GOOGLE_CLIENT_ID or not settings.GOOGLE_CLIENT_SECRET:
        raise GoogleConfigError("Google Business Profile n'est pas configuré côté serveur (GOOGLE_CLIENT_ID / GOOGLE_CLIENT_SECRET).")


def authorization_url(state: str) -> str:
    ensure_configured()
    params = {
        "client_id": settings.GOOGLE_CLIENT_ID,
        "redirect_uri": settings.GOOGLE_REDIRECT_URI,
        "response_type": "code",
        "scope": SCOPE,
        "access_type": "offline",
        "prompt": "consent",
        "include_granted_scopes": "true",
        "state": state,
    }
    return f"{AUTH_URL}?{urlencode(params)}"


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:300] or f"HTTP {resp.status_code}"
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        return str(err.get("message") or err.get("status") or f"HTTP {resp.status_code}")
    if isinstance(err, str):
        desc = body.get("error_description")
        return f"{err}: {desc}" if desc else err
    return str(body.get("message") or f"HTTP {resp.status_code}")


def _request(client: httpx.Client, method: str, url: str, *, token: str | None = None, params: dict | None = None,
             data: dict | None = None) -> dict:
    """Appel HTTP avec retry limité sur 429/5xx et remontée d'erreurs explicites."""
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    last_exc: Exception | None = None
    for attempt in range(3):
        try:
            resp = client.request(method, url, params=params, data=data, headers=headers)
        except httpx.HTTPError as exc:
            last_exc = exc
            if attempt < 2:
                time.sleep(2 ** attempt)
                continue
            raise GoogleAPIError(f"Réseau indisponible vers Google : {exc}") from exc

        if resp.status_code in (429, 500, 502, 503, 504) and attempt < 2:
            retry_after = resp.headers.get("Retry-After")
            try:
                delay = min(float(retry_after), 5.0) if retry_after else float(2 ** attempt)
            except ValueError:
                delay = float(2 ** attempt)
            log.warning("Google %s -> %s, nouvel essai dans %.1fs", url, resp.status_code, delay)
            time.sleep(delay)
            continue

        if resp.status_code == 401:
            raise GoogleAuthError("Jeton Google expiré ou révoqué.", 401)
        if resp.status_code >= 400:
            payload = {}
            try:
                payload = resp.json()
            except ValueError:
                pass
            raise GoogleAPIError(_error_message(resp), resp.status_code, payload if isinstance(payload, dict) else {})
        if not resp.content:
            return {}
        try:
            return resp.json()
        except ValueError as exc:
            raise GoogleAPIError("Réponse Google illisible (JSON attendu).", resp.status_code) from exc
    raise GoogleAPIError(f"Échec de l'appel Google : {last_exc or 'inconnu'}")


def exchange_code(code: str) -> dict:
    ensure_configured()
    with http_client() as client:
        return _request(client, "POST", TOKEN_URL, data={
            "code": code,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "redirect_uri": settings.GOOGLE_REDIRECT_URI,
            "grant_type": "authorization_code",
        })


def refresh_access_token(refresh_token: str) -> dict:
    ensure_configured()
    with http_client() as client:
        return _request(client, "POST", TOKEN_URL, data={
            "refresh_token": refresh_token,
            "client_id": settings.GOOGLE_CLIENT_ID,
            "client_secret": settings.GOOGLE_CLIENT_SECRET,
            "grant_type": "refresh_token",
        })


def revoke_token(token: str) -> None:
    """Révocation best-effort : un échec côté Google ne doit pas empêcher la déconnexion locale."""
    try:
        with http_client() as client:
            client.post(REVOKE_URL, params={"token": token})
    except httpx.HTTPError as exc:
        log.warning("Révocation Google impossible : %s", exc)


def list_accounts(token: str) -> list[dict]:
    accounts: list[dict] = []
    page_token: str | None = None
    with http_client() as client:
        for _ in range(MAX_PAGES):
            params: dict = {"pageSize": 20}
            if page_token:
                params["pageToken"] = page_token
            data = _request(client, "GET", ACCOUNTS_URL, token=token, params=params)
            accounts.extend(data.get("accounts") or [])
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    return accounts


def list_locations(token: str, account_name: str) -> list[dict]:
    locations: list[dict] = []
    page_token: str | None = None
    with http_client() as client:
        for _ in range(MAX_PAGES):
            params: dict = {"readMask": "name,title,storefrontAddress,metadata", "pageSize": 100}
            if page_token:
                params["pageToken"] = page_token
            data = _request(client, "GET", LOCATIONS_URL.format(account_name=account_name), token=token, params=params)
            locations.extend(data.get("locations") or [])
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    return locations


def list_reviews(token: str, location_name: str) -> dict:
    """Récupère tous les avis d'un établissement, page par page (max 50 par page côté Google)."""
    reviews: list[dict] = []
    total_count = None
    average_rating = None
    page_token: str | None = None
    with http_client() as client:
        for _ in range(MAX_PAGES):
            params: dict = {"pageSize": 50, "orderBy": "updateTime desc"}
            if page_token:
                params["pageToken"] = page_token
            data = _request(client, "GET", REVIEWS_URL.format(location_name=location_name), token=token, params=params)
            reviews.extend(data.get("reviews") or [])
            total_count = data.get("totalReviewCount", total_count)
            average_rating = data.get("averageRating", average_rating)
            page_token = data.get("nextPageToken")
            if not page_token:
                break
    return {"reviews": reviews, "total_review_count": total_count, "average_rating": average_rating}


def _as_utc(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        return None
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


def normalize_review(review: dict, location_external_id: str) -> dict:
    """Convertit un avis Google au format commun de VoC Insight (sans inventer de contenu)."""
    reviewer = review.get("reviewer") or {}
    name = str(review.get("name") or "").strip()
    review_id = str(review.get("reviewId") or (name.rsplit("/", 1)[-1] if name else "")).strip()
    external_id = name or f"{location_external_id}/reviews/{review_id}"
    comment = str(review.get("comment") or "").strip()
    reply = review.get("reviewReply") or {}
    metadata = {
        "provider": "google_business_profile",
        "location": location_external_id,
        "review_id": review_id,
        "create_time": review.get("createTime"),
        "update_time": review.get("updateTime"),
        "media_count": len(review.get("reviewMediaItems") or []),
    }
    if reply.get("comment"):
        metadata["reply_comment"] = reply.get("comment")
        metadata["reply_update_time"] = reply.get("updateTime")
    return {
        "external_id": external_id[:300],
        "business_id": location_external_id[:300],
        "author_name": (str(reviewer.get("displayName") or "").strip() or None),
        "content": comment[:5000],
        "rating": STAR_RATINGS.get(str(review.get("starRating") or "")),
        "published_at": _as_utc(review.get("createTime")) or _as_utc(review.get("updateTime")),
        "language": None,
        "source_metadata": metadata,
    }
