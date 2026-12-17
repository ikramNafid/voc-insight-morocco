import pytest

from app.integrations import apify


def test_google_maps_url_validation_and_review_mapping():
    assert apify._is_valid_google_maps_url("https://www.google.com/maps/place/Cafe")
    assert apify._is_valid_google_maps_url("https://maps.google.com/?q=Cafe")
    assert apify._is_valid_google_maps_url("https://maps.app.goo.gl/short-link")
    assert not apify._is_valid_google_maps_url("https://example.com/maps/place/Cafe")
    assert not apify._is_valid_google_maps_url("https://google.com.evil/maps/place/Cafe")

    mapped = apify._map_apify_review({"text": "Great service", "stars": 5, "originalLanguage": "en"})
    assert mapped["original_text"] == "Great service"
    assert mapped["text_hash"] == apify._compute_text_hash("Great service")
    assert mapped["source"] == "google_maps"
    assert mapped["rating"] == 5
    assert mapped["language"] == "en"


def test_apify_run_response_envelope_is_unwrapped():
    run = {"id": "run-123", "status": "SUCCEEDED", "defaultDatasetId": "dataset-123"}
    assert apify._unwrap_data({"data": run}) == run
    assert apify._unwrap_data(run) == run


def test_import_starts_run_without_committing_and_never_calls_real_apify(monkeypatch):
    class FakeDB:
        def __init__(self):
            self.job = None
            self.commits = 0
            self.rollbacks = 0

        def add(self, job):
            self.job = job

        def flush(self):
            self.job.id = 7

        def rollback(self):
            self.rollbacks += 1

    fake_db = FakeDB()
    started = []
    monkeypatch.setattr(apify, "_start_run", lambda *args: (started.append(args), {"id": "run-mocked"})[1])
    job = apify.import_google_maps(fake_db, 1, 2, "https://google.com/maps/place/Cafe", 99_999)

    assert job is fake_db.job
    assert started[0][1] == 99_999
    assert job.total_rows == 99_999
    assert job.report["apify_max_reviews"] == 99_999
    assert job.report["apify_run_id"] == "run-mocked"
    assert fake_db.commits == 0
    assert fake_db.rollbacks == 0


def test_actor_request_receives_max_reviews_without_reduction(monkeypatch):
    monkeypatch.setattr(apify.settings, "APIFY_API_TOKEN", "mock-token")
    sent = {}

    class FakeResponse:
        def json(self):
            return {"data": {"id": "run-mocked"}}

    def fake_request(method, url, operation, **kwargs):
        sent.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(apify, "_request", fake_request)

    result = apify._start_run("https://google.com/maps/place/Cafe", 99_999)

    assert result["id"] == "run-mocked"
    assert sent["json"]["maxReviews"] == 99_999


def test_import_rejects_review_limit_above_supported_maximum(monkeypatch):
    monkeypatch.setattr(apify, "_start_run", lambda *args: pytest.fail("must not start Apify"))

    with pytest.raises(Exception) as exc:
        apify.import_google_maps(object(), 1, 2, "https://google.com/maps/place/Cafe", 100_000)

    assert getattr(exc.value, "status_code", None) == 422


def test_import_rejects_invalid_url_without_starting_run(monkeypatch):
    monkeypatch.setattr(apify, "_start_run", lambda *args: pytest.fail("must not start Apify"))
    with pytest.raises(Exception) as exc:
        apify.import_google_maps(object(), 1, 2, "https://example.com", 10)
    assert getattr(exc.value, "status_code", None) == 422
