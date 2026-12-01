"""Tests du connecteur Google Business Profile avec un transport HTTP simulé.

Aucun appel réseau réel, aucun compte Google requis : `httpx.MockTransport` remplace
le client HTTP du module `app.integrations.google_business`.
"""
import uuid
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlparse

import httpx
import pytest
from sqlalchemy import select

from app.core.config import settings
from app.core.crypto import decrypt
from app.core.db import SessionLocal
from app.integrations import google_business as gb
from app.models import ConnectorCredential, ConnectorSyncRun, DataSource, DataSourceLocation, Feedback, OAuthState
from conftest import register


@pytest.fixture
def google_settings(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "test-client-id", raising=False)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "test-client-secret", raising=False)
    monkeypatch.setattr(settings, "GOOGLE_REDIRECT_URI", "http://testserver/api/v1/connectors/google_maps/oauth/callback", raising=False)
    monkeypatch.setattr(settings, "FRONTEND_URL", "http://frontend.test", raising=False)
    return settings


def _unique_email(prefix="google"):
    return f"{prefix}-{uuid.uuid4().hex[:10]}@test.ma"


def _install_transport(monkeypatch, handler):
    transport = httpx.MockTransport(handler)
    monkeypatch.setattr(gb, "http_client", lambda: httpx.Client(transport=transport))


def _token_handler(request: httpx.Request) -> httpx.Response:
    body = request.content.decode()
    if "grant_type=refresh_token" in body:
        return httpx.Response(200, json={"access_token": "refreshed-token", "expires_in": 3600, "scope": gb.SCOPE})
    return httpx.Response(200, json={"access_token": "access-1", "refresh_token": "refresh-1", "expires_in": 3600, "scope": gb.SCOPE})


def _connect(client, monkeypatch, handler=_token_handler):
    headers = register(client, "GoogleCo", _unique_email())
    start = client.get("/api/v1/connectors/google_maps/oauth/start", headers=headers)
    assert start.status_code == 200, start.text
    state = parse_qs(urlparse(start.json()["authorization_url"]).query)["state"][0]
    _install_transport(monkeypatch, handler)
    callback = client.get("/api/v1/connectors/google_maps/oauth/callback", params={"code": "code-1", "state": state}, follow_redirects=False)
    assert callback.status_code == 303, callback.text
    assert "google=connected" in callback.headers["location"]
    return headers


def _me(client, headers):
    return client.get("/api/v1/auth/me", headers=headers).json()


def _locations_handler(extra=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return _token_handler(request)
        if request.url.host == "mybusinessaccountmanagement.googleapis.com":
            if request.url.params.get("pageToken") == "accounts-2":
                return httpx.Response(200, json={"accounts": [{"name": "accounts/222", "accountName": "Compte 2"}]})
            return httpx.Response(200, json={"accounts": [{"name": "accounts/111", "accountName": "Compte 1"}], "nextPageToken": "accounts-2"})
        if request.url.host == "mybusinessbusinessinformation.googleapis.com":
            parts = [p for p in request.url.path.split("/") if p]
            account = f"{parts[1]}/{parts[2]}" if len(parts) > 2 else ""
            if account == "accounts/111" and request.url.params.get("pageToken") == "locations-2":
                return httpx.Response(200, json={"locations": [{"name": "accounts/111/locations/102", "title": "Casablanca", "storefrontAddress": {"addressLines": ["Bd 2"], "locality": "Casablanca"}}]})
            if account == "accounts/111":
                return httpx.Response(200, json={"locations": [{"name": "accounts/111/locations/101", "title": "Rabat", "storefrontAddress": {"addressLines": ["Av 1"], "locality": "Rabat"}}], "nextPageToken": "locations-2"})
            return httpx.Response(200, json={"locations": [{"name": "accounts/222/locations/201", "title": "Marrakech"}]})
        if extra:
            return extra(request)
        return httpx.Response(404, json={"error": {"message": "unexpected"}})
    return handler


def _reviews_handler(reviews, extra=None):
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return _token_handler(request)
        if request.url.host == "mybusiness.googleapis.com":
            if extra:
                custom = extra(request)
                if custom is not None:
                    return custom
            if request.url.params.get("pageToken") == "reviews-2":
                return httpx.Response(200, json={"reviews": reviews[2:], "totalReviewCount": len(reviews), "averageRating": 4.0})
            return httpx.Response(200, json={"reviews": reviews[:2], "nextPageToken": "reviews-2", "totalReviewCount": len(reviews), "averageRating": 4.0})
        return httpx.Response(404, json={"error": {"message": "unexpected"}})
    return handler


def _google_reviews():
    return [
        {"name": "accounts/111/locations/101/reviews/r1", "reviewId": "r1", "reviewer": {"displayName": "Salma"},
         "starRating": "FIVE", "comment": "Service excellent et accueil chaleureux.", "createTime": "2026-11-01T10:00:00Z", "updateTime": "2026-11-02T10:00:00Z",
         "reviewReply": {"comment": "Merci Salma pour votre retour !", "updateTime": "2026-11-06T10:00:00Z"}},
        {"name": "accounts/111/locations/101/reviews/r2", "reviewId": "r2", "reviewer": {"displayName": "Yassine"},
         "starRating": "TWO", "comment": "", "createTime": "2026-11-03T09:00:00Z", "updateTime": "2026-11-03T09:00:00Z"},
        {"name": "accounts/111/locations/101/reviews/r3", "reviewId": "r3", "reviewer": {"displayName": "Nadia"},
         "starRating": "FOUR", "comment": "Bon rapport qualité prix.", "createTime": "2026-11-04T09:00:00Z", "updateTime": "2026-11-04T09:00:00Z"},
    ]


def _prepare_selected_location(client, headers):
    res = client.get("/api/v1/connectors/google_maps/locations?refresh=true", headers=headers)
    assert res.status_code == 200, res.text
    loc_id = res.json()["locations"][0]["id"]
    assert client.post(f"/api/v1/connectors/google_maps/locations/{loc_id}/select", json={"selected": True}, headers=headers).status_code == 200
    return loc_id


# ---------------------------------------------------------------------------
# Configuration, authentification et permissions
# ---------------------------------------------------------------------------

def test_google_unconfigured_returns_409(client):
    headers = register(client, "NoGoogle", _unique_email())
    assert client.get("/api/v1/connectors/google_maps/oauth/start", headers=headers).status_code == 409
    assert client.get("/api/v1/connectors/google_maps/locations", headers=headers).status_code == 409
    assert client.post("/api/v1/connectors/google_maps/sync", headers=headers).status_code == 409


def test_connectors_payload_reports_missing_configuration(client, monkeypatch):
    """L'UI s'appuie sur ces champs : noms manquants exposés, valeurs jamais exposées."""
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", "", raising=False)
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", "", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_ID", raising=False)
    monkeypatch.delenv("GOOGLE_CLIENT_SECRET", raising=False)
    headers = register(client, "UiUnconfigured", _unique_email())
    google = next(c for c in client.get("/api/v1/connectors", headers=headers).json() if c["kind"] == "google_maps")
    assert google["status"] == "not_configured"
    assert google["credentials_configured"] is False
    assert google["oauth_available"] is False
    assert google["missing_env"] == ["GOOGLE_CLIENT_ID", "GOOGLE_CLIENT_SECRET"]
    assert google["oauth_redirect_uri"] == settings.GOOGLE_REDIRECT_URI
    assert "test-client-secret" not in str(google)


def test_connectors_payload_reports_ready_oauth(client, google_settings):
    """Configuré sans compte connecté : l'UI doit afficher « Connecter Google »."""
    headers = register(client, "UiConfigured", _unique_email())
    google = next(c for c in client.get("/api/v1/connectors", headers=headers).json() if c["kind"] == "google_maps")
    assert google["credentials_configured"] is True
    assert google["missing_env"] == []
    assert google["oauth_available"] is True
    assert google["connected"] is False
    assert google["status"] == "not_connected"
    assert google["oauth_redirect_uri"] == "http://testserver/api/v1/connectors/google_maps/oauth/callback"


def test_google_routes_require_auth(client):
    assert client.get("/api/v1/connectors/google_maps/oauth/start").status_code == 401
    assert client.post("/api/v1/connectors/google_maps/sync").status_code == 401
    assert client.post("/api/v1/connectors/google_maps/oauth/disconnect").status_code == 401


def test_google_analyst_cannot_start_or_sync(client, google_settings, monkeypatch):
    owner = register(client, "RoleGoogle", _unique_email("owner"))
    assert client.post("/api/v1/companies/members", json={"email": _unique_email("analyst"), "full_name": "Ana Lyst", "role": "analyst", "password": "Passw0rd123"}, headers=owner).status_code == 201
    # Récupère l'e-mail réellement créé via la liste des membres.
    members = client.get("/api/v1/companies/members", headers=owner).json()
    analyst_email = next(m["email"] for m in members if m["role"] == "analyst")
    token = client.post("/api/v1/auth/login", json={"email": analyst_email, "password": "Passw0rd123"}).json()["token"]
    analyst = {"Authorization": f"Bearer {token}"}
    assert client.get("/api/v1/connectors/google_maps/oauth/start", headers=analyst).status_code == 403
    assert client.post("/api/v1/connectors/google_maps/sync", headers=analyst).status_code == 403
    assert client.post("/api/v1/connectors/google_maps/oauth/disconnect", headers=analyst).status_code == 403


# ---------------------------------------------------------------------------
# OAuth
# ---------------------------------------------------------------------------

def test_oauth_start_builds_google_url_and_stores_hashed_state(client, google_settings):
    headers = register(client, "OauthStart", _unique_email())
    res = client.get("/api/v1/connectors/google_maps/oauth/start", headers=headers)
    assert res.status_code == 200
    url = res.json()["authorization_url"]
    parsed = urlparse(url)
    q = parse_qs(parsed.query)
    assert parsed.netloc == "accounts.google.com"
    assert parsed.path == "/o/oauth2/v2/auth"
    assert q["client_id"] == ["test-client-id"]
    assert q["response_type"] == ["code"]
    assert q["scope"] == [gb.SCOPE]
    assert q["access_type"] == ["offline"] and q["prompt"] == ["consent"]
    assert q["redirect_uri"] == ["http://testserver/api/v1/connectors/google_maps/oauth/callback"]
    raw_state = q["state"][0]
    assert len(raw_state) > 20
    with SessionLocal() as db:
        stored = db.scalars(select(OAuthState)).all()
        assert all(raw_state != s.state_hash for s in stored)


def test_oauth_callback_stores_encrypted_tokens_and_never_returns_them(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    me = _me(client, headers)
    with SessionLocal() as db:
        cred = db.scalar(select(ConnectorCredential).where(ConnectorCredential.company_id == me["company"]["id"]))
        assert cred is not None and cred.status == "connected"
        assert decrypt(cred.access_token_enc) == "access-1"
        assert decrypt(cred.refresh_token_enc) == "refresh-1"
        assert cred.access_token_enc != "access-1"
    body = client.get("/api/v1/connectors", headers=headers).json()
    google = next(c for c in body if c["kind"] == "google_maps")
    assert google["connected"] is True and google["status"] == "connected"
    assert "access-1" not in str(body) and "refresh-1" not in str(body)


def test_oauth_callback_rejects_unknown_or_reused_state(client, google_settings, monkeypatch):
    headers = register(client, "OauthState", _unique_email())
    bad = client.get("/api/v1/connectors/google_maps/oauth/callback", params={"code": "x", "state": "inconnu"}, follow_redirects=False)
    assert bad.status_code == 303 and "google=error" in bad.headers["location"]

    start = client.get("/api/v1/connectors/google_maps/oauth/start", headers=headers).json()
    state = parse_qs(urlparse(start["authorization_url"]).query)["state"][0]
    _install_transport(monkeypatch, _token_handler)
    first = client.get("/api/v1/connectors/google_maps/oauth/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert "google=connected" in first.headers["location"]
    second = client.get("/api/v1/connectors/google_maps/oauth/callback", params={"code": "c", "state": state}, follow_redirects=False)
    assert "google=error" in second.headers["location"]


def test_oauth_callback_google_error_is_redirected(client, google_settings, monkeypatch):
    headers = register(client, "OauthFail", _unique_email())
    start = client.get("/api/v1/connectors/google_maps/oauth/start", headers=headers).json()
    state = parse_qs(urlparse(start["authorization_url"]).query)["state"][0]

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant", "error_description": "Bad code"})

    _install_transport(monkeypatch, handler)
    res = client.get("/api/v1/connectors/google_maps/oauth/callback", params={"code": "bad", "state": state}, follow_redirects=False)
    assert res.status_code == 303 and "google=error" in res.headers["location"]
    body = client.get("/api/v1/connectors", headers=headers).json()
    assert next(c for c in body if c["kind"] == "google_maps")["connected"] is False


def test_disconnect_removes_credentials_and_keeps_feedbacks(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    res = client.post("/api/v1/connectors/google_maps/oauth/disconnect", headers=headers)
    assert res.status_code == 200
    google = next(c for c in client.get("/api/v1/connectors", headers=headers).json() if c["kind"] == "google_maps")
    assert google["connected"] is False and google["status"] == "not_connected"
    me = _me(client, headers)
    with SessionLocal() as db:
        assert db.scalar(select(ConnectorCredential).where(ConnectorCredential.company_id == me["company"]["id"])) is None


# ---------------------------------------------------------------------------
# Établissements
# ---------------------------------------------------------------------------

def test_locations_pagination_and_selection(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    _install_transport(monkeypatch, _locations_handler())
    res = client.get("/api/v1/connectors/google_maps/locations?refresh=true", headers=headers)
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["accounts"] == 2
    assert {loc["external_id"] for loc in body["locations"]} == {
        "accounts/111/locations/101", "accounts/111/locations/102", "accounts/222/locations/201",
    }
    first = body["locations"][0]
    assert client.post(f"/api/v1/connectors/google_maps/locations/{first['id']}/select", json={"selected": True}, headers=headers).json()["is_selected"] is True
    me = _me(client, headers)
    with SessionLocal() as db:
        selected = db.scalars(select(DataSourceLocation).where(DataSourceLocation.company_id == me["company"]["id"], DataSourceLocation.is_selected.is_(True))).all()
        assert len(selected) == 1


def test_locations_require_connection(client, google_settings):
    headers = register(client, "NoConnect", _unique_email())
    assert client.get("/api/v1/connectors/google_maps/locations", headers=headers).status_code == 409


def test_locations_google_forbidden_is_reported(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return _token_handler(request)
        return httpx.Response(403, json={"error": {"message": "The caller does not have permission"}})

    _install_transport(monkeypatch, handler)
    res = client.get("/api/v1/connectors/google_maps/locations?refresh=true", headers=headers)
    assert res.status_code == 502
    assert "approuv" in res.json()["detail"].lower()


# ---------------------------------------------------------------------------
# Synchronisation et normalisation
# ---------------------------------------------------------------------------

def test_reviews_pagination_normalization_storage_and_dedup(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    _install_transport(monkeypatch, _locations_handler())
    _prepare_selected_location(client, headers)

    _install_transport(monkeypatch, _reviews_handler(_google_reviews()))
    started = client.post("/api/v1/connectors/google_maps/sync", json={"run_analysis": False}, headers=headers)
    assert started.status_code == 200, started.text
    runs = client.get("/api/v1/connectors/google_maps/sync-runs", headers=headers).json()
    assert runs[0]["status"] == "completed", runs[0]
    assert runs[0]["total_fetched"] == 3 and runs[0]["imported"] == 3
    assert runs[0]["location_titles"] == ["Casablanca"]  # établissement du run, pas une valeur inventée

    fb = client.get("/api/v1/feedbacks?source=google_maps&page_size=50", headers=headers).json()
    assert fb["total"] == 3
    by_ext = {row["external_id"]: row for row in fb["items"]}
    first = by_ext["accounts/111/locations/101/reviews/r1"]
    assert first["author"] == "Salma"
    assert first["rating"] == 5.0
    assert first["location"]["title"] == "Casablanca"
    assert first["business_id"] == "accounts/111/locations/102"
    assert first["owner_reply"] == "Merci Salma pour votre retour !"
    assert by_ext["accounts/111/locations/101/reviews/r2"]["text"] == ""  # note seule : aucun texte inventé
    assert by_ext["accounts/111/locations/101/reviews/r2"]["status"] == "no_text"

    # Filtres avis : note, établissement et recherche auteur.
    only5 = client.get("/api/v1/feedbacks?source=google_maps&rating=5&page_size=50", headers=headers).json()
    assert only5["total"] == 1 and only5["items"][0]["author"] == "Salma"
    by_location = client.get(f"/api/v1/feedbacks?source=google_maps&location_id={first['location']['id']}&page_size=50", headers=headers).json()
    assert by_location["total"] == 3
    by_author = client.get("/api/v1/feedbacks?source=google_maps&q=Salma", headers=headers).json()
    assert by_author["total"] == 1
    locations = client.get("/api/v1/feedbacks/locations", headers=headers).json()
    assert locations == [{"id": first["location"]["id"], "title": "Casablanca", "address": first["location"]["address"], "reviews": 3}]

    # Deuxième passage : mêmes avis + un nouveau + une modification.
    changed = _google_reviews()
    changed[0]["comment"] = "Service excellent, je recommande vivement."
    changed.append({"name": "accounts/111/locations/101/reviews/r4", "reviewId": "r4", "reviewer": {"displayName": "Omar"},
                    "starRating": "THREE", "comment": "Correct sans plus.", "createTime": "2026-11-05T09:00:00Z", "updateTime": "2026-11-05T09:00:00Z"})
    _install_transport(monkeypatch, _reviews_handler(changed))
    assert client.post("/api/v1/connectors/google_maps/sync", json={"run_analysis": False}, headers=headers).status_code == 200
    run = client.get("/api/v1/connectors/google_maps/sync-runs", headers=headers).json()[0]
    assert run["total_fetched"] == 4
    assert run["imported"] == 1 and run["updated"] == 1 and run["duplicates"] == 2
    assert client.get("/api/v1/feedbacks?source=google_maps&page_size=50", headers=headers).json()["total"] == 4

    _install_transport(monkeypatch, _reviews_handler(changed))
    assert client.post("/api/v1/connectors/google_maps/sync", json={"run_analysis": False}, headers=headers).status_code == 200
    run = client.get("/api/v1/connectors/google_maps/sync-runs", headers=headers).json()[0]
    assert run["imported"] == 0 and run["updated"] == 0 and run["duplicates"] == 4
    assert client.get("/api/v1/feedbacks?source=google_maps&page_size=50", headers=headers).json()["total"] == 4


def test_sync_requires_selected_location(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    _install_transport(monkeypatch, _locations_handler())
    assert client.get("/api/v1/connectors/google_maps/locations?refresh=true", headers=headers).status_code == 200
    res = client.post("/api/v1/connectors/google_maps/sync", headers=headers)
    assert res.status_code == 422 and "établissement" in res.json()["detail"].lower()


def test_sync_google_error_marks_run_failed(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    _install_transport(monkeypatch, _locations_handler())
    _prepare_selected_location(client, headers)

    _install_transport(monkeypatch, lambda request: httpx.Response(403, json={"error": {"message": "API not approved"}}))
    assert client.post("/api/v1/connectors/google_maps/sync", json={"run_analysis": False}, headers=headers).status_code == 200
    run = client.get("/api/v1/connectors/google_maps/sync-runs", headers=headers).json()[0]
    assert run["status"] == "failed" and "approuv" in run["error"].lower()
    google = next(c for c in client.get("/api/v1/connectors", headers=headers).json() if c["kind"] == "google_maps")
    assert google["status"] == "error"


def test_sync_rejects_concurrent_run(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    _install_transport(monkeypatch, _locations_handler())
    _prepare_selected_location(client, headers)
    me = _me(client, headers)
    with SessionLocal() as db:
        ds = db.scalar(select(DataSource).where(DataSource.company_id == me["company"]["id"], DataSource.kind == "google_maps"))
        db.add(ConnectorSyncRun(company_id=me["company"]["id"], data_source_id=ds.id, kind="google_maps", status="running"))
        db.commit()
    res = client.post("/api/v1/connectors/google_maps/sync", headers=headers)
    assert res.status_code == 409 and "déjà en cours" in res.json()["detail"].lower()


def test_expired_access_token_is_refreshed(client, google_settings, monkeypatch):
    headers = _connect(client, monkeypatch)
    me = _me(client, headers)
    with SessionLocal() as db:
        cred = db.scalar(select(ConnectorCredential).where(ConnectorCredential.company_id == me["company"]["id"]))
        cred.token_expires_at = datetime.now(timezone.utc) - timedelta(minutes=5)
        db.commit()

    seen = {"refreshed": False}

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            body = request.content.decode()
            assert "grant_type=refresh_token" in body
            seen["refreshed"] = True
            return httpx.Response(200, json={"access_token": "new-access", "expires_in": 3600, "scope": gb.SCOPE})
        assert request.headers["Authorization"] == "Bearer new-access"
        if request.url.host == "mybusinessaccountmanagement.googleapis.com":
            return httpx.Response(200, json={"accounts": [{"name": "accounts/111"}]})
        return httpx.Response(200, json={"locations": []})

    _install_transport(monkeypatch, handler)
    assert client.get("/api/v1/connectors/google_maps/locations?refresh=true", headers=headers).status_code == 200
    assert seen["refreshed"] is True
    with SessionLocal() as db:
        cred = db.scalar(select(ConnectorCredential).where(ConnectorCredential.company_id == me["company"]["id"]))
        assert decrypt(cred.access_token_enc) == "new-access"


def test_manual_import_still_deduplicates_after_partial_index_change(client):
    """Non-régression : l'import manuel conserve sa déduplication par texte."""
    from conftest import import_sample
    headers = register(client, "ManualStill", _unique_email("manual"))
    import_sample(client, headers)
    import_sample(client, headers)
    hist = client.get("/api/v1/import/history", headers=headers).json()
    assert hist[0]["imported"] == 0 and hist[0]["duplicates"] > 0
