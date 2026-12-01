"""Tests Google Maps Places API (New) — consultation en direct, sans stockage durable des avis."""
from __future__ import annotations

import httpx

from app.core.config import settings
from app.core.db import SessionLocal
from app.integrations import google_places as gp
from app.models import DataSource, Feedback
from conftest import register


def _unique(prefix: str) -> str:
    import uuid
    return f"{prefix}_{uuid.uuid4().hex[:8]}@test.ma"


def _install_transport(monkeypatch, handler):
    class _Client(httpx.Client):
        def __init__(self, *args, **kwargs):
            kwargs.setdefault("transport", httpx.MockTransport(handler))
            super().__init__(*args, **kwargs)

    monkeypatch.setattr(gp, "_client", lambda: _Client())


def _search_payload():
    return {
        "places": [
            {
                "id": "places/ChIJ123",
                "displayName": {"text": "Café Oujda", "languageCode": "fr"},
                "formattedAddress": "Bd Mohammed V, Oujda, Maroc",
                "rating": 4.4,
                "userRatingCount": 128,
                "googleMapsUri": "https://maps.google.com/?cid=123",
            }
        ]
    }


def _details_payload(review_count=2):
    reviews = []
    for i in range(review_count):
        reviews.append({
            "name": f"places/ChIJ123/reviews/{i}",
            "rating": 5 - (i % 5),
            "text": {"text": f"Très bon endroit {i}", "languageCode": "fr"},
            "publishTime": "2026-11-01T10:00:00Z",
            "relativePublishTimeDescription": "il y a 2 jours",
            "authorAttribution": {
                "displayName": f"Auteur {i}",
                "uri": f"https://google.com/maps/contrib/{i}",
                "photoUri": f"https://lh3.googleusercontent.com/a/{i}",
            },
            "googleMapsUri": f"https://maps.google.com/?cid=123&review={i}",
            "flagContentUri": f"https://www.google.com/local/review/rap/report?reviewId={i}",
        })
    return {
        "id": "places/ChIJ123",
        "displayName": {"text": "Café Oujda", "languageCode": "fr"},
        "formattedAddress": "Bd Mohammed V, Oujda, Maroc",
        "rating": 4.4,
        "userRatingCount": 128,
        "googleMapsUri": "https://maps.google.com/?cid=123",
        "reviews": reviews,
    }


def test_status_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "", raising=False)
    headers = register(client, "PlacesNoCfg", _unique("places-nocfg"))
    res = client.get("/api/v1/connectors/google_places/status", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["configured"] is False
    assert body["status"] == "not_configured"
    assert body["missing_env"] == ["GOOGLE_MAPS_API_KEY"]
    assert body["storage_policy"] == "temporary_consultation"
    assert body["mode"] == "api_key"


def test_search_requires_configuration(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "", raising=False)
    headers = register(client, "PlacesNoKey", _unique("places-nokey"))
    res = client.post("/api/v1/connectors/google_places/search", json={"query": "cafe", "city": "Oujda"}, headers=headers)
    assert res.status_code == 409
    assert "GOOGLE_MAPS_API_KEY" in res.json()["detail"]


def test_search_success_mocked(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesSearch", _unique("places-search"))
    seen = {}

    def handler(request: httpx.Request):
        seen["url"] = str(request.url)
        seen["key"] = request.headers.get("X-Goog-Api-Key")
        seen["mask"] = request.headers.get("X-Goog-FieldMask")
        seen["body"] = request.read().decode()
        return httpx.Response(200, json=_search_payload())

    _install_transport(monkeypatch, handler)
    res = client.post("/api/v1/connectors/google_places/search", json={"query": "cafe", "city": "Oujda"}, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["count"] == 1
    assert body["results"][0]["place_id"] == "ChIJ123"
    assert body["results"][0]["name"] == "Café Oujda"
    assert seen["key"] == "test-key"
    assert "places.id" in seen["mask"]
    assert "places:searchText" in seen["url"]
    assert "Oujda" in seen["body"]


def test_search_no_results(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesEmpty", _unique("places-empty"))
    _install_transport(monkeypatch, lambda r: httpx.Response(200, json={}))
    res = client.post("/api/v1/connectors/google_places/search", json={"query": "lieu introuvable xyz"}, headers=headers)
    assert res.status_code == 200
    assert res.json()["results"] == []
    assert res.json()["count"] == 0


def test_search_google_error(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesErr", _unique("places-err"))
    _install_transport(monkeypatch, lambda r: httpx.Response(429, json={"error": {"status": "RESOURCE_EXHAUSTED", "message": "Quota exceeded"}}))
    res = client.post("/api/v1/connectors/google_places/search", json={"query": "cafe"}, headers=headers)
    assert res.status_code == 429
    assert "Quota" in res.json()["detail"]


def test_details_returns_reviews_with_attribution_fields(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesDetails", _unique("places-details"))
    _install_transport(monkeypatch, lambda r: httpx.Response(200, json=_details_payload(2)))
    res = client.get("/api/v1/connectors/google_places/ChIJ123", headers=headers)
    assert res.status_code == 200, res.text
    place = res.json()["place"]
    assert place["place_id"] == "ChIJ123"
    assert len(place["reviews"]) == 2
    r0 = place["reviews"][0]
    assert r0["author_name"] == "Auteur 0"
    assert r0["author_uri"]
    assert r0["google_maps_uri"]
    assert r0["flag_content_uri"]
    assert "consultés en direct" in res.json()["attribution"]["reviews_notice"]


def test_details_caps_reviews_at_five(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesCap", _unique("places-cap"))
    _install_transport(monkeypatch, lambda r: httpx.Response(200, json=_details_payload(7)))
    res = client.get("/api/v1/connectors/google_places/ChIJ123", headers=headers)
    assert res.status_code == 200
    assert len(res.json()["place"]["reviews"]) == 5
    assert res.json()["place"]["reviews_count"] == 5


def test_import_reviews_temporary_consultation_no_durable_storage(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesImport", _unique("places-import"))
    _install_transport(monkeypatch, lambda r: httpx.Response(200, json=_details_payload(2)))
    res = client.post("/api/v1/connectors/google_places/ChIJ123/import-reviews", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["storage"] == "temporary_consultation"
    assert body["persisted"]["selected_place_id"] == "ChIJ123"
    assert "stocké durablement" in body["message"].lower()

    me = client.get("/api/v1/auth/me", headers=headers).json()
    company_id = me["company"]["id"]
    with SessionLocal() as db:
        # Aucun avis Places stocké en feedbacks
        fb_count = db.query(Feedback).filter(Feedback.company_id == company_id, Feedback.source == "google_places").count()
        assert fb_count == 0
        # Seul l'identifiant de place sélectionné est stocké
        ds = db.query(DataSource).filter(DataSource.company_id == company_id, DataSource.kind == "google_places").first()
        assert ds is not None
        assert ds.config.get("selected_place_id") == "ChIJ123"
        # Pas de contenu d'avis dans la config
        cfg_str = str(ds.config)
        assert "Très bon endroit" not in cfg_str
        assert "Auteur 0" not in cfg_str


def test_import_reviews_invalid_place_id(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesBadId", _unique("places-badid"))
    res = client.post("/api/v1/connectors/google_places/bad%20id/import-reviews", headers=headers)
    assert res.status_code == 422


def test_search_validation(client, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_MAPS_API_KEY", "test-key", raising=False)
    headers = register(client, "PlacesVal", _unique("places-val"))
    res = client.post("/api/v1/connectors/google_places/search", json={"query": "", "city": "Oujda"}, headers=headers)
    assert res.status_code == 422
