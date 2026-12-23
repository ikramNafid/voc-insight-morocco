from conftest import import_sample, register
from app.api import imports as imports_api
from app.core.config import settings
from app.core.db import SessionLocal
from app.models import ImportJob


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_register_login_and_duplicates(client):
    h = register(client, "Acme", "owner@acme.ma")
    me = client.get("/api/v1/auth/me", headers=h).json()
    assert me["role"] == "owner" and me["company"]["name"] == "Acme"
    dup = client.post("/api/v1/auth/register", json={"company_name": "Acme2", "full_name": "X Y", "email": "owner@acme.ma", "password": "Passw0rd123", "confirm_password": "Passw0rd123", "accept_terms": True})
    assert dup.status_code == 409
    assert client.post("/api/v1/auth/login", json={"email": "owner@acme.ma", "password": "bad"}).status_code == 401
    assert client.post("/api/v1/auth/login", json={"email": "owner@acme.ma", "password": "Passw0rd123"}).status_code == 200
    weak = client.post("/api/v1/auth/register", json={"company_name": "W", "full_name": "W W", "email": "w@w.ma", "password": "abc", "confirm_password": "abc", "accept_terms": True})
    assert weak.status_code == 422


def test_private_routes_need_auth(client):
    assert client.get("/api/v1/dashboard/kpis").status_code == 401
    assert client.get("/api/v1/admin/dashboard").status_code == 401

"""
def test_password_reset_flow(client, monkeypatch):
    # Simuler le mode développement pour ce test uniquement
    monkeypatch.setattr(settings, "DEV_EXPOSE_RESET_TOKEN", True)

    # Simuler un échec d'envoi e-mail sans contacter Gmail
    monkeypatch.setattr(
        auth_api,
        "_send_reset_email",
        lambda to, link: False
    )

    register(client, "ResetCo", "reset@co.ma")

    r = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "reset@co.ma"}
    ).json()

    token = r["dev_reset_token"]

    assert client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "NewPass456"}
    ).status_code == 200

    assert client.post(
        "/api/v1/auth/reset-password",
        json={"token": token, "password": "Another789"}
    ).status_code == 400

    assert client.post(
        "/api/v1/auth/login",
        json={"email": "reset@co.ma", "password": "NewPass456"}
    ).status_code == 200

    unknown = client.post(
        "/api/v1/auth/forgot-password",
        json={"email": "nobody@x.ma"}
    ).json()

    assert "dev_reset_token" not in unknown
"""
def test_full_journey_and_dashboard(client):
    h = register(client, "Journey", "j@journey.ma")
    s = client.put("/api/v1/companies/settings", json={"complete_onboarding": True, "custom_aspects": [{"name": "Ambiance", "keywords": ["ambiance"]}]}, headers=h).json()
    assert s["onboarding_done"] and any(a["name"] == "Ambiance" for a in s["aspects"])
    body = import_sample(client, h)
    assert body["detected_mapping"]["text"] == "commentaire" and body["detected_mapping"]["date"] == "date"
    hist = client.get("/api/v1/import/history", headers=h).json()
    assert hist[0]["status"] == "completed" and hist[0]["imported"] > 0
    k = client.get("/api/v1/dashboard/kpis", headers=h).json()
    assert k["total"] == hist[0]["imported"] and k["analyzed"] == k["total"] and k["satisfaction_score"] is not None
    assert k["positive"] + k["negative"] + k["neutral"] == k["analyzed"]
    assert len(client.get("/api/v1/dashboard/trends?granularity=week", headers=h).json()) > 3
    asp = {a["aspect"]: a for a in client.get("/api/v1/dashboard/aspects", headers=h).json()}
    assert "Livraison" in asp and asp["Livraison"]["mentions"] > 0
    assert {l["language"] for l in client.get("/api/v1/dashboard/languages", headers=h).json()} >= {"french", "darija"}
    assert client.get("/api/v1/recommendations", headers=h).status_code == 200
    assert client.get("/api/v1/history", headers=h).json()[0]["status"] == "completed"
    fb = client.get("/api/v1/feedbacks?sentiment=negative&page_size=5", headers=h).json()
    assert fb["total"] > 0 and all(i["sentiment"] == "negative" for i in fb["items"])
    assert client.get("/api/v1/feedbacks/export", headers=h).status_code == 200
    # ré-import du même fichier : tout est détecté comme doublon
    import_sample(client, h)
    again = client.get("/api/v1/import/history", headers=h).json()[0]
    assert again["imported"] == 0 and again["duplicates"] > 0


def test_import_validation(client):
    h = register(client, "Valid", "v@valid.ma")
    bad = client.post("/api/v1/import/upload", files={"file": ("x.exe", b"MZ", "application/octet-stream")}, headers=h)
    assert bad.status_code == 400
    fake = client.post("/api/v1/import/upload", files={"file": ("x.pdf", b"not a pdf", "application/pdf")}, headers=h)
    assert fake.status_code == 400
    docx_bad = client.post("/api/v1/import/upload", files={"file": ("x.docx", b"PK\x03\x04garbage", "application/zip")}, headers=h)
    assert docx_bad.status_code == 400


def test_docx_and_pdf_import(client, tmp_path):
    import docx
    d = docx.Document()
    d.add_paragraph("Livraison très lente et colis abîmé, je suis déçu.")
    d.add_paragraph("Produit excellent, qualité au rendez-vous.")
    p = tmp_path / "a.docx"
    d.save(p)
    h = register(client, "DocCo", "d@doc.ma")
    up = client.post("/api/v1/import/upload", files={"file": ("a.docx", p.read_bytes(), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}, headers=h)
    assert up.status_code == 201 and len(up.json()["preview"]) == 2
    job = up.json()["job"]["id"]
    assert client.post(f"/api/v1/import/{job}/confirm", json={"mapping": up.json()["detected_mapping"]}, headers=h).status_code == 200
    assert client.get("/api/v1/dashboard/kpis", headers=h).json()["analyzed"] == 2


def test_multi_tenant_isolation(client):
    a = register(client, "TenantA", "a@tenant.ma")
    b = register(client, "TenantB", "b@tenant.ma")
    import_sample(client, a)
    assert client.get("/api/v1/dashboard/kpis", headers=b).json()["total"] == 0
    assert client.get("/api/v1/feedbacks", headers=b).json()["total"] == 0
    fid = client.get("/api/v1/feedbacks?page_size=1", headers=a).json()["items"][0]["id"]
    assert client.get(f"/api/v1/feedbacks/{fid}", headers=a).status_code == 200
    assert client.get(f"/api/v1/feedbacks/{fid}", headers=b).status_code == 404
    job = client.get("/api/v1/import/history", headers=a).json()[0]["id"]
    assert client.get(f"/api/v1/import/{job}", headers=b).status_code == 404
    assert client.get("/api/v1/recommendations", headers=b).json() == []


def test_roles_and_members(client):
    h = register(client, "Roles", "o@roles.ma")
    r = client.post("/api/v1/companies/members", json={"email": "an@roles.ma", "full_name": "Ana Lyst", "role": "analyst", "password": "Passw0rd123"}, headers=h)
    assert r.status_code == 201
    an = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "an@roles.ma", "password": "Passw0rd123"}).json()["token"]}
    assert client.put("/api/v1/companies/profile", json={"name": "Hack"}, headers=an).status_code == 403
    assert client.post("/api/v1/companies/members", json={"email": "z@roles.ma", "full_name": "Z Z", "role": "analyst", "password": "Passw0rd123"}, headers=an).status_code == 403
    assert client.get("/api/v1/dashboard/kpis", headers=an).status_code == 200


def test_admin_space(client):
    register(client, "AdminSees", "x@adminsees.ma")
    owner = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "x@adminsees.ma", "password": "Passw0rd123"}).json()["token"]}
    assert client.get("/api/v1/admin/companies", headers=owner).status_code == 403  # une entreprise n'accède pas à l'admin
    adm = {"Authorization": "Bearer " + client.post("/api/v1/auth/login", json={"email": "admin@test.ma", "password": "AdminPass123"}).json()["token"]}
    assert client.get("/api/v1/dashboard/kpis", headers=adm).status_code == 403  # l'admin n'a pas de contexte entreprise
    d = client.get("/api/v1/admin/dashboard", headers=adm).json()
    assert d["companies"] >= 1
    cs = client.get("/api/v1/admin/companies?q=AdminSees", headers=adm).json()
    cid = cs["items"][0]["id"]
    assert client.patch(f"/api/v1/admin/companies/{cid}", json={"is_active": False}, headers=adm).status_code == 200
    assert client.post("/api/v1/auth/login", json={"email": "x@adminsees.ma", "password": "Passw0rd123"}).status_code == 403
    assert client.get("/api/v1/admin/monitoring", headers=adm).json()["database"]["status"] == "ok"
    assert any(m["task"] == "sentiment" for m in client.get("/api/v1/admin/models", headers=adm).json())
    logs = client.get("/api/v1/admin/audit-logs?action=admin.", headers=adm).json()
    assert logs["total"] >= 1


def test_connectors_never_simulate(client, monkeypatch):
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", "")
    h = register(client, "Conn", "c@conn.ma")
    cs = client.get("/api/v1/connectors", headers=h).json()
    assert {c["kind"] for c in cs} == {"google_maps", "facebook", "instagram", "tiktok"}
    assert all(c["status"] == "not_configured" for c in cs)
    assert client.post("/api/v1/connectors/facebook/sync", headers=h).status_code == 409


def test_google_maps_connector_uses_apify_configuration_without_exposing_token(client, monkeypatch):
    token = "test-apify-token-never-return-this"
    monkeypatch.setattr(settings, "APIFY_API_TOKEN", token)
    headers = register(client, "ApifyConn", "apify-connector@test.ma")

    response = client.get("/api/v1/connectors", headers=headers)

    assert response.status_code == 200
    connector = next(item for item in response.json() if item["kind"] == "google_maps")
    assert connector["credentials_configured"] is True
    assert connector["status"] == "ready"
    assert connector["sync_implemented"] is False
    assert token not in response.text
    assert client.post("/api/v1/connectors/google_maps/sync", headers=headers).status_code == 501


def test_google_maps_import_route_persists_job_without_starting_apify(client, monkeypatch):
    assert ImportJob.__table__.c.file_type.type.length == 50
    headers = register(client, "ApifyImport", "apify-import@test.ma")
    def fake_start(db, company_id, user_id, url, language):
        job = ImportJob(
            company_id=company_id,
            user_id=user_id,
            filename=url[:300],
            file_type="google_maps",
            status="pending",
            total_rows=0,
            report={"queue_kind": "manual", "apify_url": url, "apify_language": language},
        )
        db.add(job)
        db.flush()
        return job

    monkeypatch.setattr(imports_api, "start_google_maps_import", fake_start)

    response = client.post(
        "/api/v1/import/google-maps",
        params={"url": "https://www.google.com/maps/place/Test"},
        headers=headers,
    )

    assert response.status_code == 202
    job_id = response.json()["job"]["id"]
    assert response.json()["job"]["total_rows"] == 0
    assert "queue_kind" not in response.text
    detail = client.get(f"/api/v1/import/{job_id}", headers=headers)
    assert detail.status_code == 200
    assert detail.json()["status"] == "pending"
    assert detail.json()["type"] == "google_maps"
    assert "queue_kind" not in detail.json()["report"]
    db = SessionLocal()
    try:
        persisted = db.get(ImportJob, job_id)
        assert persisted.report["queue_kind"] == "manual"
        assert persisted.report["apify_url"] == "https://www.google.com/maps/place/Test"
        # This API-only test must not leave a Google Maps job ahead of worker tests.
        persisted.status = "failed"
        db.commit()
    finally:
        db.close()


def test_pdf_import_one_feedback_per_sentence_line(client, tmp_path):
    from reportlab.pdfgen import canvas
    p = tmp_path / "a.pdf"
    c = canvas.Canvas(str(p))
    y = 800
    for line in ["Livraison tres lente et colis abime, je suis decu.", "Produit excellent, qualite au rendez-vous.", "Service client nul, personne ne repond."]:
        c.drawString(60, y, line)
        y -= 24
    c.save()
    h = register(client, "PdfCo", "p@pdf.ma")
    up = client.post("/api/v1/import/upload", files={"file": ("a.pdf", p.read_bytes(), "application/pdf")}, headers=h)
    assert up.status_code == 201 and up.json()["job"]["total_rows"] == 3
