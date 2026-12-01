"""Client Apify (côté serveur uniquement).

Intégration indépendante des connecteurs Google existants. Aucun token exposé au frontend.
La collecte/export de données Google Maps via Apify est bloquée par défaut tant que
`APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION` n'est pas explicitement validé.
"""
from __future__ import annotations

import csv
import io
import logging
from datetime import datetime, timezone
from typing import Any

import httpx

from app.core.config import settings

log = logging.getLogger("voc.apify")

APIFY_API = "https://api.apify.com/v2"
DEFAULT_ACTOR = "eRE62A9SG55MOA3Rk"  # keklik/google-maps-reviews-scraper


class ApifyError(Exception):
    pass


class ApifyConfigError(ApifyError):
    pass


class ApifyRightsError(ApifyError):
    pass


class ApifyAPIError(ApifyError):
    def __init__(self, message: str, status_code: int | None = None):
        super().__init__(message)
        self.status_code = status_code


def configured() -> bool:
    return bool((settings.APIFY_API_TOKEN or "").strip())


def missing_env() -> list[str]:
    return [] if configured() else ["APIFY_API_TOKEN"]


def rights_acknowledged() -> bool:
    return bool(getattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", False))


def actor_id() -> str:
    raw = (settings.APIFY_ACTOR_ID or DEFAULT_ACTOR).strip() or DEFAULT_ACTOR
    # Apify API accepte "user~actor" ou "user/actor"; normaliser en chemin sûr.
    return raw.replace("/", "~") if "/" in raw else raw


def ensure_configured() -> None:
    if not configured():
        raise ApifyConfigError("Apify n'est pas configuré côté serveur (APIFY_API_TOKEN).")


def ensure_rights_acknowledged() -> None:
    if not rights_acknowledged():
        raise ApifyRightsError(
            "Collecte/export bloqué: les droits d'utilisation des données Google Maps via Apify "
            "ne sont pas validés. Vérifiez les conditions Apify/Google avant d'activer "
            "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION=true."
        )


def _headers() -> dict[str, str]:
    return {"Authorization": f"Bearer {settings.APIFY_API_TOKEN.strip()}", "Accept": "application/json"}


def _client() -> httpx.Client:
    return httpx.Client(timeout=settings.APIFY_API_TIMEOUT_SECONDS, follow_redirects=True)


def _request(method: str, url: str, **kwargs) -> dict[str, Any]:
    ensure_configured()
    headers = {**_headers(), **(kwargs.pop("headers", {}) or {})}
    try:
        with _client() as client:
            resp = client.request(method, url, headers=headers, **kwargs)
    except httpx.TimeoutException as exc:
        raise ApifyAPIError(f"Délai dépassé lors de l'appel Apify: {exc}") from exc
    except httpx.HTTPError as exc:
        raise ApifyAPIError(f"Erreur réseau Apify: {exc}") from exc
    if resp.status_code >= 400:
        msg = resp.text[:300] or f"HTTP {resp.status_code}"
        try:
            body = resp.json()
            err = body.get("error") if isinstance(body, dict) else None
            if isinstance(err, dict):
                msg = str(err.get("message") or err.get("type") or msg)
        except ValueError:
            pass
        raise ApifyAPIError(msg, status_code=resp.status_code)
    try:
        data = resp.json()
    except ValueError as exc:
        raise ApifyAPIError("Réponse Apify invalide (JSON attendu).", status_code=resp.status_code) from exc
    return data if isinstance(data, dict) else {"data": data}


def get_actor(aid: str | None = None) -> dict[str, Any]:
    """Lecture seule: métadonnées acteur (aucune collecte d'avis)."""
    ensure_configured()
    actor = (aid or actor_id()).strip()
    data = _request("GET", f"{APIFY_API}/acts/{actor}")
    actor_data = data.get("data") if isinstance(data.get("data"), dict) else data
    return {
        "id": str(actor_data.get("id") or actor).strip(),
        "name": actor_data.get("name"),
        "username": actor_data.get("username"),
        "title": actor_data.get("title"),
    }


def get_actor_input_schema(aid: str | None = None) -> dict[str, Any] | None:
    """Lecture seule: schéma d'entrée du build par défaut (aucune collecte)."""
    ensure_configured()
    actor = (aid or actor_id()).strip()
    data = _request("GET", f"{APIFY_API}/acts/{actor}/builds/default")
    build = data.get("data") if isinstance(data.get("data"), dict) else data
    schema = (build.get("actorDefinition") or {}).get("inputSchema") or build.get("inputSchema")
    if isinstance(schema, str):
        import json
        try:
            schema = json.loads(schema)
        except Exception:
            return None
    return schema if isinstance(schema, dict) else None


def build_run_input(*, url: str, max_reviews: int = 20, reviews_sort: str = "newest", language: str = "fr", include_personal_data: bool = False) -> dict[str, Any]:
    """Construit l'input pour keklik/google-maps-reviews-scraper (eRE62A9SG55MOA3Rk)."""
    raw = (url or "").strip()
    if raw.startswith("ChI") or raw.startswith("0x"):
        target = f"https://www.google.com/maps/place/?q=place_id:{raw}"
    elif raw.startswith("http://") or raw.startswith("https://"):
        target = raw
    else:
        from urllib.parse import quote_plus
        target = f"https://www.google.com/maps/search/{quote_plus(raw)}"

    sort_map = {
        "newest": "newest",
        "most_relevant": "most_relevant",
        "highest_rating": "highest_rating",
        "lowest_rating": "lowest_rating",
        "relevant": "most_relevant",
    }
    payload = {
        "urls": [target],
        "maxReviewsPerPlace": max(1, min(int(max_reviews), 200)),
        "sort": sort_map.get((reviews_sort or "newest").strip().lower(), "newest"),
        "language": (language or "en").strip() or "en",
        "reviewerDetails": bool(include_personal_data),
    }
    return payload


def start_run(input_payload: dict[str, Any]) -> dict[str, Any]:
    ensure_configured()
    ensure_rights_acknowledged()
    aid = actor_id()
    data = _request("POST", f"{APIFY_API}/acts/{aid}/runs", json=input_payload)
    run = data.get("data") if isinstance(data.get("data"), dict) else data
    return normalize_run(run)


def get_run(run_id: str) -> dict[str, Any]:
    ensure_configured()
    rid = (run_id or "").strip()
    if not rid or "/" in rid or len(rid) > 100:
        raise ApifyError("Identifiant d'exécution invalide.")
    data = _request("GET", f"{APIFY_API}/actor-runs/{rid}")
    run = data.get("data") if isinstance(data.get("data"), dict) else data
    return normalize_run(run)


def get_dataset_items(dataset_id: str, *, limit: int = 100, offset: int = 0) -> list[dict[str, Any]]:
    ensure_configured()
    ensure_rights_acknowledged()
    did = (dataset_id or "").strip()
    if not did or "/" in did or len(did) > 100:
        raise ApifyError("Identifiant dataset invalide.")
    params = {"clean": "true", "limit": max(1, min(int(limit), 1000)), "offset": max(0, int(offset))}
    url = f"{APIFY_API}/datasets/{did}/items"
    headers = _headers()
    try:
        with _client() as client:
            resp = client.get(url, headers=headers, params=params)
    except httpx.HTTPError as exc:
        raise ApifyAPIError(f"Erreur réseau Apify: {exc}") from exc
    if resp.status_code >= 400:
        raise ApifyAPIError(resp.text[:300] or f"HTTP {resp.status_code}", status_code=resp.status_code)
    try:
        items = resp.json()
    except ValueError as exc:
        raise ApifyAPIError("Réponse dataset Apify invalide.", status_code=resp.status_code) from exc
    if not isinstance(items, list):
        return []
    return [i for i in items if isinstance(i, dict)]


def normalize_run(run: dict[str, Any]) -> dict[str, Any]:
    return {
        "run_id": str(run.get("id") or "").strip(),
        "status": str(run.get("status") or "").strip().upper(),
        "dataset_id": str(run.get("defaultDatasetId") or "").strip() or None,
        "started_at": run.get("startedAt"),
        "finished_at": run.get("finishedAt"),
        "actor_id": str(run.get("actId") or "").strip() or None,
    }


def _first_str(*vals: Any) -> str | None:
    for v in vals:
        if isinstance(v, str) and v.strip():
            return v.strip()
    return None


def normalize_review(item: dict[str, Any]) -> dict[str, Any]:
    # Mapping tolérant basé sur le schéma public compass/google-maps-reviews-scraper.
    text = _first_str(item.get("text"), item.get("textTranslated"), item.get("comment"), item.get("reviewText"))
    author = _first_str(item.get("name"), item.get("reviewerName"), item.get("author"))
    rating = item.get("stars", item.get("rating"))
    try:
        rating_val = float(rating) if rating is not None and str(rating).strip() != "" else None
    except (TypeError, ValueError):
        rating_val = None
    date_raw = _first_str(item.get("publishedAtDate"), item.get("publishAt"), item.get("publishedAt"), item.get("date"))
    published = _parse_date(date_raw)
    external_id = _first_str(item.get("reviewId"), item.get("review_id"), item.get("id"))
    business = _first_str(item.get("title"), item.get("placeName"), item.get("locationName"))
    place_id = _first_str(item.get("placeId"), item.get("place_id"))
    url = _first_str(item.get("reviewUrl"), item.get("url"))
    return {
        "review_text": text,
        "rating": rating_val,
        "review_date": published.isoformat() if published else date_raw,
        "author": author,
        "source": "apify_google_maps",
        "external_review_id": external_id,
        "business_name": business,
        "place_id": place_id,
        "review_url": url,
    }


def _parse_date(value: str | None) -> datetime | None:
    if not value:
        return None
    raw = value.strip()
    if not raw:
        return None
    # ISO / datetime commun
    try:
        if raw.endswith("Z"):
            raw = raw[:-1] + "+00:00"
        dt = datetime.fromisoformat(raw)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%m/%d/%Y"):
        try:
            return datetime.strptime(raw[:10], fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def reviews_to_csv(items: list[dict[str, Any]]) -> str:
    ensure_rights_acknowledged()
    rows = [normalize_review(i) for i in items]
    # Dédup simple par external_review_id puis par texte+date+auteur
    seen: set[str] = set()
    deduped: list[dict[str, Any]] = []
    for r in rows:
        key = str(r.get("external_review_id") or "").strip()
        if not key:
            key = "|".join([str(r.get("review_text") or "").strip().lower(), str(r.get("review_date") or ""), str(r.get("author") or "").strip().lower()])
        if not key or key in seen:
            continue
        seen.add(key)
        deduped.append(r)

    fieldnames = ["review_text", "rating", "review_date", "author", "source", "external_review_id", "business_name", "place_id", "review_url"]
    buf = io.StringIO()
    writer = csv.DictWriter(buf, fieldnames=fieldnames, extrasaction="ignore")
    writer.writeheader()
    for r in deduped:
        clean = dict(r)
        # neutraliser formules CSV
        for k in ("review_text", "author", "business_name"):
            v = clean.get(k)
            if isinstance(v, str) and v[:1] in "=+-@":
                clean[k] = "'" + v
        writer.writerow(clean)
    return "\ufeff" + buf.getvalue()
