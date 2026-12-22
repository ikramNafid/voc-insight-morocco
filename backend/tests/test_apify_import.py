from types import SimpleNamespace

from app.api import imports


def _fake_job():
    return type("Job", (), {
        "id": 42,
        "company_id": 3,
        "user_id": 9,
        "report": {"apify_run_id": "run-mocked"},
        "status": "processing",
        "imported": 0,
        "duplicates": 0,
        "total_rows": 0,
        "finished_at": None,
    })()


class FakeDB:
    def __init__(self, job):
        self.job = job
        self.added = []
        self.commits = 0
        self.rollbacks = 0
        self.closed = False

    def get(self, model, job_id):
        return self.job

    def scalars(self, statement):
        return iter(())

    def add(self, row):
        self.added.append(row)

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1

    def close(self):
        self.closed = True


def _run_worker(monkeypatch, items):
    job = _fake_job()
    db = FakeDB(job)
    monkeypatch.setattr(imports, "SessionLocal", lambda: db)
    monkeypatch.setattr(imports, "_poll_run", lambda run_id: {"status": "SUCCEEDED", "defaultDatasetId": "dataset-mocked"})
    monkeypatch.setattr(imports, "_fetch_dataset", lambda dataset_id: items)
    monkeypatch.setattr(imports, "_map_apify_review", lambda item: {
        "original_text": item,
        "cleaned_text": item,
        "feedback_date": None,
        "rating": 5,
        "language": "fr",
        "source": "google_maps",
        "text_hash": item,
    })
    return job, db


def test_worker_imports_reviews_and_triggers_analysis_only_for_new_reviews(monkeypatch):
    calls = []
    job, db = _run_worker(monkeypatch, ["avis neuf"])
    monkeypatch.setattr(imports, "run_analysis", lambda *args: (calls.append(args), SimpleNamespace(status="completed"))[1])

    imports._process_google_maps_job(job.id)

    assert job.status == "completed"
    assert job.imported == 1
    assert job.duplicates == 0
    assert db.commits == 2
    assert db.closed
    assert calls == [(db, job.company_id, job.user_id)]
    feedbacks = [item for item in db.added if isinstance(item, imports.Feedback)]
    assert len(feedbacks) == 1
    assert feedbacks[0].text_hash == "avis neuf"


def test_worker_skips_analysis_when_dataset_is_empty(monkeypatch):
    calls = []
    job, db = _run_worker(monkeypatch, [])
    monkeypatch.setattr(imports, "run_analysis", lambda *args: (calls.append(args), SimpleNamespace(status="completed"))[1])

    imports._process_google_maps_job(job.id)

    assert job.status == "completed"
    assert job.imported == 0
    assert calls == []
    assert db.closed


def test_worker_records_failed_apify_run_without_ingesting(monkeypatch):
    job = _fake_job()
    db = FakeDB(job)
    monkeypatch.setattr(imports, "SessionLocal", lambda: db)
    monkeypatch.setattr(imports, "_poll_run", lambda run_id: {"status": "FAILED", "error": "actor failed"})
    monkeypatch.setattr(imports, "run_analysis", lambda *args: (_ for _ in ()).throw(AssertionError("analysis must not run")))

    imports._process_google_maps_job(job.id)

    assert job.status == "failed"
    assert "actor failed" in job.report["error"]
    assert db.commits == 2
    assert db.closed


def test_worker_keeps_import_completed_when_analysis_raises(monkeypatch):
    job, db = _run_worker(monkeypatch, ["avis importe"])
    monkeypatch.setattr(imports, "run_analysis", lambda *args: (_ for _ in ()).throw(RuntimeError("analysis unavailable")))

    imports._process_google_maps_job(job.id)

    assert job.status == "completed"
    assert "analysis_error" in job.report
    assert db.commits == 3
    assert db.rollbacks == 1
    assert db.closed
