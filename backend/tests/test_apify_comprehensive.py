import pytest

from datetime import datetime, timedelta, timezone
import re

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


def test_import_only_queues_job_and_never_calls_apify_in_request(monkeypatch):
    class FakeDB:
        def __init__(self):
            self.job = None
            self.commits = 0
            self.rollbacks = 0

        def add(self, job):
            self.job = job

        def flush(self):
            self.job.id = 7

        def scalar(self, statement):
            return None

        def rollback(self):
            self.rollbacks += 1

    fake_db = FakeDB()
    started = []
    monkeypatch.setattr(apify, "_start_run", lambda *args: (started.append(args), {"id": "run-mocked"})[1])
    job = apify.import_google_maps(fake_db, 1, 2, "https://google.com/maps/place/Cafe")

    assert job is fake_db.job
    assert started == []
    assert job.total_rows == 0
    assert "apify_max_reviews" not in job.report
    assert job.report["queue_kind"] == "manual"
    assert "apify_run_id" not in job.report
    assert fake_db.commits == 0
    assert fake_db.rollbacks == 0


def test_actor_request_omits_max_reviews_to_use_official_all_reviews_default(monkeypatch):
    monkeypatch.setattr(apify.settings, "APIFY_API_TOKEN", "mock-token")
    sent = {}

    class FakeResponse:
        def json(self):
            return {"data": {"id": "run-mocked"}}

    def fake_request(method, url, operation, **kwargs):
        sent.update(kwargs)
        return FakeResponse()

    monkeypatch.setattr(apify, "_request", fake_request)

    result = apify._start_run("https://google.com/maps/place/Cafe")

    assert result["id"] == "run-mocked"
    assert sent["json"]["startUrls"] == [{"url": "https://google.com/maps/place/Cafe"}]
    assert "maxReviews" not in sent["json"]
    assert "reviewsStartDate" not in sent["json"]


def test_actor_request_uses_newest_and_optional_incremental_cutoff(monkeypatch):
    monkeypatch.setattr(apify.settings, "APIFY_API_TOKEN", "mock-token")
    sent = {}
    class FakeResponse:
        def json(self):
            return {"data": {"id": "run-mocked"}}
    monkeypatch.setattr(apify, "_request", lambda method, url, operation, **kwargs: (sent.update(kwargs) or FakeResponse()))
    apify._start_run("https://google.com/maps/place/Cafe", "fr", "2026-12-01T00:00:00+00:00")
    assert sent["json"]["reviewsSort"] == "newest"
    assert sent["json"]["reviewsStartDate"] == "2026-12-01T00:00:00Z"
    assert "+00:00" not in sent["json"]["reviewsStartDate"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", sent["json"]["reviewsStartDate"])


def test_reviews_start_date_converts_offset_to_utc_and_keeps_two_day_overlap():
    last_run = datetime(2026, 12, 21, 12, 30, 45, tzinfo=timezone(timedelta(hours=2)))
    cutoff = last_run - timedelta(days=2)
    formatted = apify.format_reviews_start_date(cutoff)
    assert formatted == "2026-12-19T10:30:45Z"
    assert "+00:00" not in formatted
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", formatted)


def test_reviews_start_date_preserves_apify_relative_duration():
    assert apify.format_reviews_start_date("2 days") == "2 days"


def test_dataset_retrieval_paginates_using_offset(monkeypatch):
    requests = []
    monkeypatch.setattr(
    apify,
    "_auth_headers",
    lambda: {"Authorization": "Bearer test-token"}
)
    class FakeResponse:
        def __init__(self, page):
            self.page = page
        def json(self):
            return self.page
    def fake_request(method, url, operation, **kwargs):
        requests.append(url)
        return FakeResponse([{"row": 1}] * (1000 if "offset=0" in url else 3))
    monkeypatch.setattr(apify, "_request", fake_request)
    rows = apify._fetch_dataset("dataset")
    assert len(rows) == 1003
    assert "offset=0" in requests[0]
    assert "offset=1000" in requests[1]


def test_import_rejects_invalid_url_without_starting_run(monkeypatch):
    monkeypatch.setattr(apify, "_start_run", lambda *args: pytest.fail("must not start Apify"))
    with pytest.raises(Exception) as exc:
        apify.import_google_maps(object(), 1, 2, "https://example.com")
    assert getattr(exc.value, "status_code", None) == 422
