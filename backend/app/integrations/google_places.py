"""Client HTTP Google Maps Platform — Places API (New).

Appels exclusivement backend. La clé API ne doit jamais être exposée au frontend.
Aucune donnée simulée : en cas d'erreur ou d'absence de résultat, on remonte l'état réel.
"""
from __future__ import annotations

import logging
from typing import Any

import httpx

from app.core.config import settings

log = logging.getLogger("voc.google_places")

BASE_URL = "https://places.googleapis.com/v1"
SEARCH_FIELD_MASK = (
    "places.id,places.displayName,places.formattedAddress,places.rating,"
    "places.userRatingCount,places.googleMapsUri"
)
DETAIL_FIELD_MASK = (
    "id,displayName,formattedAddress,rating,userRatingCount,googleMapsUri,"
    "reviews.rating,reviews.text,reviews.originalText,reviews.publishTime,"
    "reviews.relativePublishTimeDescription,reviews.authorAttribution,"
    "reviews.googleMapsUri,reviews.flagContentUri,reviews.name"
)
MAX_REVIEWS = 5


class GooglePlacesError(Exception):
    """Erreur métier affichable."""


class GooglePlacesConfigError(GooglePlacesError):
    pass


class GooglePlacesAPIError(GooglePlacesError):
    def __init__(self, message: str, status_code: int | None = None, payload: dict | None = None):
        super().__init__(message)
        self.status_code = status_code
        self.payload = payload or {}


def is_configured() -> bool:
    return bool((settings.GOOGLE_MAPS_API_KEY or "").strip())


def missing_env() -> list[str]:
    return [] if is_configured() else ["GOOGLE_MAPS_API_KEY"]


def ensure_configured() -> None:
    if not is_configured():
        raise GooglePlacesConfigError(
            "Google Maps Places API n'est pas configuré côté serveur (GOOGLE_MAPS_API_KEY)."
        )


def _client() -> httpx.Client:
    return httpx.Client(timeout=settings.GOOGLE_PLACES_TIMEOUT_SECONDS)


def _error_message(resp: httpx.Response) -> str:
    try:
        body = resp.json()
    except ValueError:
        return resp.text[:300] or f"HTTP {resp.status_code}"
    err = body.get("error") if isinstance(body, dict) else None
    if isinstance(err, dict):
        msg = err.get("message") or err.get("status") or f"HTTP {resp.status_code}"
        status = str(err.get("status") or "")
        if resp.status_code == 429 or status == "RESOURCE_EXHAUSTED":
            return f"Quota Google Maps Platform atteint : {msg}"
        if resp.status_code in (401, 403) or status in {"PERMISSION_DENIED", "UNAUTHENTICATED"}:
            return f"Clé API Google Maps refusée : {msg}"
        return str(msg)
    return str(body)[:300] if body else f"HTTP {resp.status_code}"


def _request(method: str, url: str, *, field_mask: str, json_body: dict | None = None,
             params: dict | None = None) -> dict[str, Any]:
    ensure_configured()
    headers = {
        "X-Goog-Api-Key": settings.GOOGLE_MAPS_API_KEY.strip(),
        "X-Goog-FieldMask": field_mask,
    }
    try:
        with _client() as client:
            resp = client.request(method, url, headers=headers, json=json_body, params=params)
    except httpx.TimeoutException as exc:
        raise GooglePlacesAPIError("Délai dépassé lors de l'appel à Google Maps Places API.", payload={"error": str(exc)}) from exc
    except httpx.HTTPError as exc:
        raise GooglePlacesAPIError(f"Erreur réseau lors de l'appel à Google Maps Places API : {exc}") from exc

    if resp.status_code >= 400:
        raise GooglePlacesAPIError(_error_message(resp), status_code=resp.status_code,
                                   payload=resp.json() if resp.headers.get("content-type", "").startswith("application/json") else None)
    try:
        data = resp.json()
    except ValueError as exc:
        raise GooglePlacesAPIError("Réponse Google Maps invalide (JSON attendu).", status_code=resp.status_code) from exc
    if not isinstance(data, dict):
        raise GooglePlacesAPIError("Réponse Google Maps inattendue.", status_code=resp.status_code)
    return data


def _text(value: Any) -> str | None:
    if isinstance(value, dict):
        # LocalizedText
        text = value.get("text")
        if isinstance(text, str) and text.strip():
            return text.strip()
        return None
    if isinstance(value, str) and value.strip():
        return value.strip()
    return None


def normalize_place(place: dict[str, Any]) -> dict[str, Any]:
    display_name = place.get("displayName")
    raw_id = str(place.get("id") or "").strip()
    if raw_id.startswith("places/"):
        raw_id = raw_id.split("/", 1)[1].strip()
    return {
        "place_id": raw_id,
        "name": _text(display_name),
        "address": _text(place.get("formattedAddress")),
        "rating": place.get("rating") if isinstance(place.get("rating"), (int, float)) else None,
        "user_rating_count": place.get("userRatingCount") if isinstance(place.get("userRatingCount"), int) else None,
        "google_maps_uri": _text(place.get("googleMapsUri")),
    }


def normalize_review(review: dict[str, Any]) -> dict[str, Any]:
    author = review.get("authorAttribution") if isinstance(review.get("authorAttribution"), dict) else {}
    text = _text(review.get("text"))
    original = _text(review.get("originalText"))
    # Préférer le texte traduit/localisé fourni par Google, sinon texte original.
    body = text or original
    return {
        "rating": review.get("rating") if isinstance(review.get("rating"), (int, float)) else None,
        "text": body,
        "language_code": (review.get("text") or {}).get("languageCode") if isinstance(review.get("text"), dict) else None,
        "publish_time": _text(review.get("publishTime")),
        "relative_publish_time": _text(review.get("relativePublishTimeDescription")),
        "author_name": _text(author.get("displayName")),
        "author_uri": _text(author.get("uri")),
        "author_photo_uri": _text(author.get("photoUri")),
        "google_maps_uri": _text(review.get("googleMapsUri")),
        "flag_content_uri": _text(review.get("flagContentUri")),
        "review_name": _text(review.get("name")),
    }


def search_places(query: str, city: str | None = None, *, language_code: str = "fr",
                  region_code: str = "MA", max_results: int = 10) -> list[dict[str, Any]]:
    q = (query or "").strip()
    c = (city or "").strip()
    if not q:
        raise GooglePlacesError("Le nom ou la catégorie de l'établissement est obligatoire.")
    text_query = f"{q} {c}".strip() if c else q
    size = max(1, min(int(max_results or 10), 20))
    body = {
        "textQuery": text_query,
        "languageCode": language_code or "fr",
        "regionCode": region_code or "MA",
        "pageSize": size,
    }
    data = _request("POST", f"{BASE_URL}/places:searchText", field_mask=SEARCH_FIELD_MASK, json_body=body)
    places = data.get("places") or []
    if not isinstance(places, list):
        return []
    return [normalize_place(p) for p in places if isinstance(p, dict)]


def get_place_details(place_id: str, *, language_code: str = "fr") -> dict[str, Any]:
    pid = (place_id or "").strip()
    if pid.startswith("places/"):
        pid = pid.split("/", 1)[1].strip()
    if not pid:
        raise GooglePlacesError("Identifiant d'établissement manquant.")
    # Garde-fou : identifiant opaque, sans segment de chemin.
    if "/" in pid or "\\" in pid or len(pid) > 300 or any(c.isspace() for c in pid):
        raise GooglePlacesError("Identifiant d'établissement invalide.")
    data = _request("GET", f"{BASE_URL}/places/{pid}", field_mask=DETAIL_FIELD_MASK,
                    params={"languageCode": language_code or "fr"})
    place = normalize_place(data)
    raw_reviews = data.get("reviews") or []
    reviews = [normalize_review(r) for r in raw_reviews if isinstance(r, dict)][:MAX_REVIEWS]
    place["reviews"] = reviews
    place["reviews_count"] = len(reviews)
    return place
