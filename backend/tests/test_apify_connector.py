"""Tests connecteur Apify - mockés, sans collecte réelle."""
from __future__ import annotations

from app.core.config import settings
from app.integrations import apify
from conftest import register


def _unique(prefix: str) -> str:
    import uuid
    return f"{prefix}_{uuid.uuid4().hex[:8]}@test.ma"


def _mock_run(run_id="run_1", status="SUCCEEDED", dataset_id="ds_1"):
    return {
        "run_id": run_id,
        "status": status,
        "dataset_id": dataset_id,
        "started_at": "2026-12-01T10:00:00Z",
        "finished_at": "2026-12-01T10:01:00Z" if status == "SUCCEEDED" else None,
        "actor_id": "eRE62A9SG55MOA3Rk",
    }


def _mock_items():
    return [
        {
            "reviewId": "r1",
            "name": "Alice",
            "stars": 5,
            "text": "Excellent service",
            "publishedAtDate": "2026-11-30T12:00:00Z",
            "title": "Cafe Test",
            "placeId": "ChIJ123",
            "reviewUrl": "https://maps.google.com/?review=r1",
        },
        {
            "reviewId": "r2",
            "name": "Bob",
            "stars": 2,
            "text": "Trop lent",
            "publishedAtDate": "2026-11-29T12:00:00Z",
            "title": "Cafe Test",
            "placeId": "ChIJ123",
        },
    ]


def test_status_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", False, raising=False)
    headers = register(client, "ApifyNoCfg", _unique("apify-nocfg"))
    res = client.get("/api/v1/connectors/apify/status", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["kind"] == "apify"
    assert body["configured"] is False
    assert body["rights_acknowledged"] is False
    assert body["collection_enabled"] is False
    assert "APIFY_API_TOKEN" in body["missing_env"]


def test_status_configured_rights_blocked(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", False, raising=False)
    headers = register(client, "ApifyBlocked", _unique("apify-blocked"))
    res = client.get("/api/v1/connectors/apify/status", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["configured"] is True
    assert body["rights_acknowledged"] is False
    assert body["collection_enabled"] is False


def test_start_run_blocked_by_rights(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", False, raising=False)
    headers = register(client, "ApifyRights", _unique("apify-rights"))
    res = client.post("/api/v1/connectors/apify/runs", json={"url": "https://www.google.com/maps/place/?q=place_id:ChIJ123"}, headers=headers)
    assert res.status_code == 403
    assert "droits" in res.json()["detail"].lower() or "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION" in res.json()["detail"]


def test_start_run_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyNoToken", _unique("apify-notoken"))
    res = client.post("/api/v1/connectors/apify/runs", json={"url": "https://www.google.com/maps/place/?q=place_id:ChIJ123"}, headers=headers)
    assert res.status_code == 409


def test_start_run_success_mocked(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyRun", _unique("apify-run"))

    called = {}

    def fake_start(payload):
        called["payload"] = payload
        return _mock_run()

    monkeypatch.setattr(apify, "start_run", fake_start)
    res = client.post("/api/v1/connectors/apify/runs", json={
        "url": "https://www.google.com/maps/place/?q=place_id:ChIJ123",
        "max_reviews": 5,
    }, headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["run"]["run_id"] == "run_1"
    assert body["storage"] == "no_durable_review_storage"
    assert called["payload"]["urls"][0].startswith("https://")
    assert called["payload"]["maxReviewsPerPlace"] == 5
    assert called["payload"]["sort"] == "newest"
    assert called["payload"]["language"] == "fr"
    assert called["payload"]["reviewerDetails"] is False


def test_get_run_and_results_mocked(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyRes", _unique("apify-res"))

    monkeypatch.setattr(apify, "get_run", lambda run_id: _mock_run(run_id=run_id))
    monkeypatch.setattr(apify, "get_dataset_items", lambda dataset_id, limit=100, offset=0: _mock_items())

    res = client.get("/api/v1/connectors/apify/runs/run_1", headers=headers)
    assert res.status_code == 200
    assert res.json()["run"]["status"] == "SUCCEEDED"

    res = client.get("/api/v1/connectors/apify/runs/run_1/results", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 2
    assert body["items"][0]["author"] == "Alice"
    assert body["items"][0]["external_review_id"] == "r1"
    assert body["storage"] == "no_durable_review_storage"


def test_results_blocked_by_rights(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", False, raising=False)
    headers = register(client, "ApifyResBlk", _unique("apify-resblk"))
    res = client.get("/api/v1/connectors/apify/runs/run_1/results", headers=headers)
    assert res.status_code == 403


def test_export_csv_blocked_by_rights(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", False, raising=False)
    headers = register(client, "ApifyCsvBlk", _unique("apify-csvblk"))
    res = client.get("/api/v1/connectors/apify/runs/run_1/export.csv", headers=headers)
    assert res.status_code == 403


def test_export_csv_blocked_even_when_rights_acknowledged_until_storage_rights(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyCsvBlocked", _unique("apify-csvblocked"))
    monkeypatch.setattr(apify, "get_run", lambda run_id: _mock_run(run_id=run_id))
    monkeypatch.setattr(apify, "get_dataset_items", lambda dataset_id, limit=1000, offset=0: _mock_items())

    res = client.get("/api/v1/connectors/apify/runs/run_1/export.csv", headers=headers)
    assert res.status_code == 403
    assert "stockage" in res.json().get("detail", "").lower()


def test_normalize_review_maps_actor_fields():
    item = {
        "reviewId": "abc",
        "name": "Jean",
        "stars": 4,
        "text": "Bon",
        "publishedAtDate": "2026-01-02T00:00:00Z",
        "title": "Resto",
        "placeId": "ChIJ999",
        "reviewUrl": "https://maps.google.com/review/abc",
    }
    r = apify.normalize_review(item)
    assert r["external_review_id"] == "abc"
    assert r["author"] == "Jean"
    assert r["rating"] == 4.0
    assert r["business_name"] == "Resto"
    assert r["source"] == "apify_google_maps"


def test_apify_csv_import_compatible(client):
    headers = register(client, "ApifyImport", _unique("apify-import"))
    csv_content = (
        "review_text,rating,review_date,author,source,external_review_id,business_name\n"
        "Super service,5,2026-11-01,Alice,apify_google_maps,rev-1,Cafe Test\n"
        "Moyen,3,2026-11-02,Bob,apify_google_maps,rev-2,Cafe Test\n"
    ).encode("utf-8")
    up = client.post("/api/v1/import/upload", files={"file": ("apify.csv", csv_content, "text/csv")}, headers=headers)
    assert up.status_code == 201, up.text
    body = up.json()
    mapping = body["detected_mapping"]
    assert mapping.get("text")
    assert mapping.get("external_id")
    confirm = client.post(f"/api/v1/import/{body['job']['id']}/confirm", json={
        "mapping": {k: v for k, v in mapping.items() if v},
        "default_source": "apify_google_maps",
        "run_analysis": False,
    }, headers=headers)
    assert confirm.status_code == 200, confirm.text

    # wait/poll job
    import time
    job_id = body["job"]["id"]
    for _ in range(30):
        j = client.get(f"/api/v1/import/{job_id}", headers=headers)
        assert j.status_code == 200
        if j.json()["status"] in ("completed", "failed"):
            break
        time.sleep(0.2)
    job = j.json()
    assert job["status"] == "completed", job
    assert job["imported"] == 2

    fb = client.get("/api/v1/feedbacks", params={"source": "apify_google_maps", "page_size": 10}, headers=headers)
    assert fb.status_code == 200
    items = fb.json()["items"]
    assert len(items) == 2
    by_ext = {i["external_id"]: i for i in items}
    assert by_ext["rev-1"]["author"] == "Alice"
    assert by_ext["rev-1"]["source"] == "apify_google_maps"


def test_build_run_input_maps_to_keklik_schema():
    payload = apify.build_run_input(url="ChIJ123", max_reviews=15, reviews_sort="most_relevant", language="fr", include_personal_data=True)
    assert payload["urls"] == ["https://www.google.com/maps/place/?q=place_id:ChIJ123"]
    assert payload["maxReviewsPerPlace"] == 15
    assert payload["sort"] == "most_relevant"
    assert payload["language"] == "fr"
    assert payload["reviewerDetails"] is True


def test_build_run_input_accepts_name_and_url():
    by_name = apify.build_run_input(url="Cafe Test Oujda", max_reviews=5)
    assert by_name["urls"][0].startswith("https://www.google.com/maps/search/")
    by_url = apify.build_run_input(url="https://www.google.com/maps/place/?q=place_id:ChIJ123")
    assert by_url["urls"][0] == "https://www.google.com/maps/place/?q=place_id:ChIJ123"


def test_get_actor_metadata_mocked(monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(apify, "_request", lambda method, url, **kw: {"data": {"id": "eRE62A9SG55MOA3Rk", "name": "google-maps-reviews-scraper", "username": "keklik", "title": "Google Maps Reviews Scraper"}})
    actor = apify.get_actor("eRE62A9SG55MOA3Rk")
    assert actor["id"] == "eRE62A9SG55MOA3Rk"
    assert actor["name"] == "google-maps-reviews-scraper"
    assert actor["username"] == "keklik"
    assert "Google Maps Reviews Scraper" in (actor["title"] or "")


def test_get_actor_input_schema_mocked(monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    schema = {"type": "object", "properties": {"urls": {"type": "array"}, "maxReviewsPerPlace": {"type": "integer"}, "sort": {"type": "string"}}}
    monkeypatch.setattr(apify, "_request", lambda method, url, **kw: {"data": {"actorDefinition": {"inputSchema": schema}}})
    got = apify.get_actor_input_schema("eRE62A9SG55MOA3Rk")
    assert got is not None
    assert "urls" in got["properties"]
    assert "maxReviewsPerPlace" in got["properties"]


def test_actor_metadata_requires_token(monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "", raising=False)
    try:
        apify.get_actor("eRE62A9SG55MOA3Rk")
        assert False, "expected ApifyConfigError"
    except apify.ApifyConfigError:
        pass


def test_apify_api_error_on_auth_failure(monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "bad-token", raising=False)

    def fake_request(method, url, **kw):
        raise apify.ApifyAPIError("Unauthorized", status_code=401)

    monkeypatch.setattr(apify, "_request", fake_request)
    try:
        apify.get_actor("eRE62A9SG55MOA3Rk")
        assert False, "expected ApifyAPIError"
    except apify.ApifyAPIError as e:
        assert e.status_code == 401


def test_connection_success_mocked(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    headers = register(client, "ApifyConnOk", _unique("apify-conn-ok"))
    monkeypatch.setattr(apify, "get_actor", lambda aid=None: {"id": "eRE62A9SG55MOA3Rk", "name": "google-maps-reviews-scraper", "username": "keklik", "title": "Google Maps Reviews Scraper"})
    res = client.post("/api/v1/connectors/apify/test-connection", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["status"] == "connected"
    assert body["actor_id"] == "eRE62A9SG55MOA3Rk"


def test_connection_not_configured(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "", raising=False)
    headers = register(client, "ApifyConnNoCfg", _unique("apify-conn-nocfg"))
    res = client.post("/api/v1/connectors/apify/test-connection", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "not_configured"


def test_connection_auth_failed(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "bad", raising=False)
    headers = register(client, "ApifyConnAuth", _unique("apify-conn-auth"))
    monkeypatch.setattr(apify, "get_actor", lambda aid=None: (_ for _ in ()).throw(apify.ApifyAPIError("Unauthorized", status_code=401)))
    res = client.post("/api/v1/connectors/apify/test-connection", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "auth_failed"


def test_connection_actor_inaccessible(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    headers = register(client, "ApifyConn404", _unique("apify-conn-404"))
    monkeypatch.setattr(apify, "get_actor", lambda aid=None: (_ for _ in ()).throw(apify.ApifyAPIError("Not found", status_code=404)))
    res = client.post("/api/v1/connectors/apify/test-connection", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "actor_inaccessible"


def test_connection_network_error(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    headers = register(client, "ApifyConnNet", _unique("apify-conn-net"))
    monkeypatch.setattr(apify, "get_actor", lambda aid=None: (_ for _ in ()).throw(apify.ApifyAPIError("Erreur réseau Apify: timeout", status_code=None)))
    res = client.post("/api/v1/connectors/apify/test-connection", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is False
    assert body["status"] == "network_error"


def test_run_schema_rejects_more_than_5(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyMax5", _unique("apify-max5"))
    res = client.post("/api/v1/connectors/apify/runs", json={"url": "https://maps.google.com/?q=x", "max_reviews": 6}, headers=headers)
    assert res.status_code == 422


def test_results_limited_to_5(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyLimit5", _unique("apify-limit5"))
    monkeypatch.setattr(apify, "get_run", lambda run_id: _mock_run(run_id=run_id))
    many = [{**_mock_items()[0], "reviewId": f"r{i}", "name": f"U{i}"} for i in range(10)]
    monkeypatch.setattr(apify, "get_dataset_items", lambda dataset_id, limit=5, offset=0: many[:limit])
    res = client.get("/api/v1/connectors/apify/runs/run_1/results?limit=5", headers=headers)
    assert res.status_code == 200
    body = res.json()
    assert body["count"] == 5
    assert len(body["items"]) == 5


def test_run_polling_status_mocked(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyPoll", _unique("apify-poll"))
    statuses = iter(["RUNNING", "SUCCEEDED"])
    def fake_get(run_id):
        st = next(statuses, "SUCCEEDED")
        return _mock_run(run_id=run_id, status=st, dataset_id="ds_1" if st == "SUCCEEDED" else None)
    monkeypatch.setattr(apify, "get_run", fake_get)
    r1 = client.get("/api/v1/connectors/apify/runs/run_1", headers=headers)
    assert r1.status_code == 200
    assert r1.json()["run"]["status"] == "RUNNING"
    r2 = client.get("/api/v1/connectors/apify/runs/run_1", headers=headers)
    assert r2.status_code == 200
    assert r2.json()["run"]["status"] == "SUCCEEDED"


def test_run_actor_error_mocked(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "test-token", raising=False)
    monkeypatch.setattr(settings, "APIFY_ALLOW_GOOGLE_REVIEWS_COLLECTION", True, raising=False)
    headers = register(client, "ApifyRunErr", _unique("apify-runerr"))
    monkeypatch.setattr(apify, "start_run", lambda payload: (_ for _ in ()).throw(apify.ApifyAPIError("Actor failed", status_code=500)))
    res = client.post("/api/v1/connectors/apify/runs", json={"url": "https://maps.google.com/?q=x", "max_reviews": 5}, headers=headers)
    assert res.status_code == 500
    assert "Actor failed" in res.json().get("detail", "")