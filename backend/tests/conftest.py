import os
import sys
import tempfile
from pathlib import Path

_tmp = tempfile.mkdtemp()
os.environ["DATABASE_URL"] = os.environ.get("VOC_TEST_DATABASE_URL") or f"sqlite:///{_tmp}/test.db"
os.environ["UPLOAD_DIR"] = f"{_tmp}/uploads"
os.environ["SECRET_KEY"] = "test-secret"
os.environ["SUPERADMIN_EMAIL"] = "admin@test.ma"
os.environ["SUPERADMIN_PASSWORD"] = "AdminPass123"
os.environ["LLM_RECOMMENDATIONS_ENABLED"] = "false"
os.environ["GEMINI_API_KEY"] = ""
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import pytest
from fastapi.testclient import TestClient

from app.main import app

SAMPLE = Path(__file__).resolve().parents[2] / "data" / "samples" / "sample_feedbacks.csv"


@pytest.fixture(scope="session")
def client():
    with TestClient(app) as c:
        yield c


def register(client, name, email):
    r = client.post("/api/v1/auth/register", json={"company_name": name, "full_name": "Resp " + name, "email": email, "password": "Passw0rd123", "confirm_password": "Passw0rd123",
                                                    "sector": "Retail", "city": "Oujda", "accept_terms": True})
    assert r.status_code == 201, r.text
    return {"Authorization": f"Bearer {r.json()['token']}"}


def import_sample(client, headers):
    with open(SAMPLE, "rb") as f:
        up = client.post("/api/v1/import/upload", files={"file": ("sample.csv", f, "text/csv")}, headers=headers)
    assert up.status_code == 201, up.text
    body = up.json()
    r = client.post(f"/api/v1/import/{body['job']['id']}/confirm", json={"mapping": body["detected_mapping"], "run_analysis": True}, headers=headers)
    assert r.status_code == 200, r.text
    return body
