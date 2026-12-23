from datetime import datetime, timedelta, timezone
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock
from types import SimpleNamespace

import pytest
from fastapi import HTTPException
from sqlalchemy import select

from app.core.db import SessionLocal, engine
from app.integrations import apify
from app.models import CompanyMember, Feedback, GoogleMapsSync, ImportJob, Role, User
from app.services import google_maps_sync
from app.api import google_maps_sync as google_maps_sync_api
from conftest import register


def _review(text="avis test", date="2026-12-18T10:00:00Z"):
    return {"review": text, "publishedAtDate": date, "rating": 5, "reviewId": "review-" + text}


def _queue_manual(client, email):
    headers = register(client, email.split("@")[0], email)
    response = client.post("/api/v1/import/google-maps", params={
        "url": "https://www.google.com/maps/place/Test",
    }, headers=headers)
    assert response.status_code == 202, response.text
    return headers, response.json()["job"]["id"]


def _queue_again(client, headers):
    response = client.post("/api/v1/import/google-maps", params={
        "url": "https://www.google.com/maps/place/Test",
    }, headers=headers)
    assert response.status_code == 202, response.text
    return response.json()["job"]["id"]


def _set_role(headers, email, role_name):
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.email == email))
        membership = db.scalar(select(CompanyMember).where(CompanyMember.user_id == user.id))
        membership.role_id = db.scalar(select(Role.id).where(Role.name == role_name))
        db.commit()
    finally:
        db.close()


def _mock_actor(monkeypatch, items, run_id="apify-mock"):
    starts = []
    monkeypatch.setattr(apify, "_start_run", lambda *args: (starts.append(args), {"id": run_id})[1])
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", lambda *args, **kwargs: items)
    monkeypatch.setattr(google_maps_sync, "run_analysis", lambda *args, **kwargs: SimpleNamespace(status="completed", failed=0))
    return starts


def test_manual_import_is_persisted_then_processed_by_worker(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-manual@test.ma")
    assert client.get(f"/api/v1/import/{job_id}", headers=headers).json()["status"] == "pending"
    db = SessionLocal()
    try:
        pending_ids = list(db.scalars(select(ImportJob.id).where(
            ImportJob.file_type == "google_maps",
            ImportJob.status == "pending",
        ).order_by(ImportJob.created_at, ImportJob.id)))
        assert pending_ids == [job_id], f"FIFO worker would claim these jobs in order: {pending_ids}"
    finally:
        db.close()
    starts = _mock_actor(monkeypatch, [_review()])
    assert google_maps_sync.process_one_google_maps_job()
    result = client.get(f"/api/v1/import/{job_id}", headers=headers).json()
    assert result["status"] == "completed"
    assert (result["imported"], result["duplicates"]) == (1, 0)
    assert len(starts) == 1
    assert starts[0][2] is None


def test_first_manual_import_persists_establishment_url(client, monkeypatch):
    headers, _ = _queue_manual(client, "queue-persist-url@test.ma")
    config = client.get("/api/v1/google-maps-sync", headers=headers)
    assert config.status_code == 200
    assert config.json()["url"] == "https://www.google.com/maps/place/Test"
    assert config.json()["enabled"] is False
    _mock_actor(monkeypatch, [_review()])
    google_maps_sync.process_one_google_maps_job()


def test_due_sync_runs_apify_with_saved_url_and_reschedules_weekly(client, monkeypatch):
    headers = register(client, "DueSync", "queue-due-sync@test.ma")
    client.put("/api/v1/google-maps-sync", json={
        "url": "https://www.google.com/maps/place/Saved", "enabled": True,
    }, headers=headers)
    # Complete the initial import, then simulate a persisted overdue schedule.
    _mock_actor(monkeypatch, [_review("initial")])
    google_maps_sync.process_one_google_maps_job()
    db = SessionLocal()
    try:
        sync = db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.url.endswith("Saved")))
        sync.next_run_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        expected_cutoff = google_maps_sync.apify.format_reviews_start_date(
            sync.last_run_at - timedelta(days=2)
        )
        db.commit()
    finally:
        db.close()
    starts = _mock_actor(monkeypatch, [_review("weekly")])
    google_maps_sync.run_due_syncs()
    assert google_maps_sync.process_one_google_maps_job()
    assert starts[0][0] == "https://www.google.com/maps/place/Saved"
    assert starts[0][2] == expected_cutoff
    assert "+00:00" not in starts[0][2]
    db = SessionLocal()
    try:
        sync = db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.url.endswith("Saved")))
        assert sync.next_run_at >= sync.last_run_at + timedelta(days=7) - timedelta(seconds=2)
    finally:
        db.close()


def test_initial_sync_enqueues_without_starting_actor_in_request(client, monkeypatch):
    headers = register(client, "InitialSync", "queue-initial@test.ma")
    starts = _mock_actor(monkeypatch, [_review("premier avis")])
    response = client.put("/api/v1/google-maps-sync", json={
        "url": "https://www.google.com/maps/place/Test", "enabled": True,
    }, headers=headers)
    assert response.status_code == 200
    assert response.json()["status"] == "queued"
    assert starts == []
    job_id = response.json()["active_job_id"]
    assert google_maps_sync.process_one_google_maps_job()
    assert client.get(f"/api/v1/import/{job_id}", headers=headers).json()["status"] == "completed"


def test_disabling_sync_without_url_does_not_validate_or_start_apify(client, monkeypatch):
    headers = register(client, "DisableSync", "queue-disable-sync@test.ma")
    starts = _mock_actor(monkeypatch, [])
    enabled = client.put("/api/v1/google-maps-sync", json={
        "url": "https://www.google.com/maps/place/Test", "enabled": True,
    }, headers=headers)
    assert enabled.status_code == 200
    pending_job_id = enabled.json()["active_job_id"]
    # The first import is queued by activation, but no actor is started in the request.
    response = client.put("/api/v1/google-maps-sync", json={"url": "", "enabled": False}, headers=headers)
    assert response.status_code == 200, response.text
    assert response.json()["enabled"] is False
    assert client.get(f"/api/v1/import/{pending_job_id}", headers=headers).json()["status"] == "failed"
    assert response.json()["url"] == "https://www.google.com/maps/place/Test"
    assert starts == []


def test_invalid_url_is_rejected_when_activation_is_requested(client):
    headers = register(client, "InvalidSync", "queue-invalid-sync@test.ma")
    response = client.put("/api/v1/google-maps-sync", json={"url": "", "enabled": True}, headers=headers)
    assert response.status_code == 422


def test_only_admin_and_owner_can_change_weekly_sync(client):
    email = "sync-role@test.ma"
    headers = register(client, "SyncRole", email)
    config = {"url": "https://www.google.com/maps/place/SyncRole", "enabled": True}
    assert client.put("/api/v1/google-maps-sync", json=config, headers=headers).status_code == 200
    analyst_headers = headers
    _set_role(analyst_headers, email, "analyst")
    assert client.get("/api/v1/google-maps-sync", headers=analyst_headers).status_code == 200
    denied = client.put("/api/v1/google-maps-sync", json={**config, "enabled": False}, headers=analyst_headers)
    assert denied.status_code == 403
    _set_role(analyst_headers, email, "admin")
    accepted = client.put("/api/v1/google-maps-sync", json={**config, "enabled": False}, headers=analyst_headers)
    assert accepted.status_code == 200
    db = SessionLocal()
    try:
        sync = db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.url == config["url"]))
        assert sync.enabled is False
    finally:
        db.close()


def test_activation_and_first_job_are_rolled_back_together(client, monkeypatch):
    headers = register(client, "AtomicActivation", "sync-atomic@test.ma")
    monkeypatch.setattr(google_maps_sync_api, "enqueue_sync_job", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("queue unavailable")))
    response = client.put("/api/v1/google-maps-sync", json={
        "url": "https://www.google.com/maps/place/Atomic", "enabled": True,
    }, headers=headers)
    assert response.status_code == 409
    assert client.get("/api/v1/google-maps-sync", headers=headers).json() is None
    db = SessionLocal()
    try:
        assert db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.url.endswith("Atomic"))) is None
        assert db.scalar(select(ImportJob).where(ImportJob.filename.endswith("Atomic"))) is None
    finally:
        db.close()


def test_due_scheduler_skips_uncertain_sync_without_repeated_enqueue(client, monkeypatch):
    headers = register(client, "UncertainDue", "sync-uncertain-due@test.ma")
    response = client.put("/api/v1/google-maps-sync", json={
        "url": "https://www.google.com/maps/place/Uncertain", "enabled": True,
    }, headers=headers)
    assert response.status_code == 200
    db = SessionLocal()
    try:
        sync = db.scalar(select(GoogleMapsSync).where(GoogleMapsSync.url.endswith("Uncertain")))
        job = db.get(ImportJob, sync.active_job_id)
        job.status = "failed"
        job.apify_start_uncertain = True
        sync.active_job_id = None
        sync.run_uncertain = True
        sync.next_run_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    called = []
    original_enqueue = google_maps_sync.enqueue_sync_job
    monkeypatch.setattr(google_maps_sync, "enqueue_sync_job", lambda *args, **kwargs: (called.append(True), original_enqueue(*args, **kwargs))[1])
    google_maps_sync.run_due_syncs()
    assert called == []
    assert client.get("/api/v1/google-maps-sync", headers=headers).json()["run_uncertain"] is True


def test_job_survives_session_restart_and_reuses_existing_apify_run(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-restart@test.ma")
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        job.status = "processing"
        job.lease_token = "old-lease"
        job.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        job.report = {**job.report, "apify_start_intent": True, "apify_run_id": "existing-run"}
        db.commit()
    finally:
        db.close()
    starts = _mock_actor(monkeypatch, [_review("reprise")])
    observed = []
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", lambda *args, **kwargs: (observed.append(kwargs["run_id"]) or [_review("reprise")]))
    assert google_maps_sync.process_one_google_maps_job()
    assert observed == ["existing-run"]
    assert starts == []
    assert client.get(f"/api/v1/import/{job_id}", headers=headers).json()["status"] == "completed"


def test_duplicate_review_uses_atomic_conflict_and_counts_exactly(client, monkeypatch):
    headers, first_id = _queue_manual(client, "queue-dedupe@test.ma")
    _mock_actor(monkeypatch, [_review("same review")])
    google_maps_sync.process_one_google_maps_job()
    second_id = _queue_again(client, headers)
    _mock_actor(monkeypatch, [_review("same review")])
    google_maps_sync.process_one_google_maps_job()
    first = client.get(f"/api/v1/import/{first_id}", headers=headers).json()
    second = client.get(f"/api/v1/import/{second_id}", headers=headers).json()
    assert (first["imported"], first["duplicates"]) == (1, 0)
    assert (second["imported"], second["duplicates"]) == (0, 1)


def test_overlapping_reviews_keep_new_reviews_without_duplicates(client, monkeypatch):
    headers, first_id = _queue_manual(client, "queue-overlap@test.ma")
    _mock_actor(monkeypatch, [_review("old review")])
    google_maps_sync.process_one_google_maps_job()
    second_id = _queue_again(client, headers)
    _mock_actor(monkeypatch, [_review("old review"), _review("new review")])
    google_maps_sync.process_one_google_maps_job()
    second = client.get(f"/api/v1/import/{second_id}", headers=headers).json()
    assert (second["imported"], second["duplicates"]) == (1, 1)
    feedbacks = client.get("/api/v1/feedbacks", headers=headers).json()["items"]
    assert {row["text"] for row in feedbacks} == {"old review", "new review"}


def test_large_dataset_is_inserted_in_batches_and_deduplicated(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-large-dataset@test.ma")
    items = [_review(f"batch review {index}") for index in range(1200)]
    items.extend([_review("batch review 10"), _review("batch review 1199")])
    _mock_actor(monkeypatch, items)
    assert google_maps_sync.process_one_google_maps_job()
    job = client.get(f"/api/v1/import/{job_id}", headers=headers).json()
    assert job["status"] == "completed"
    assert (job["imported"], job["duplicates"]) == (1200, 2)


def test_second_active_import_is_rejected(client):
    headers, job_id = _queue_manual(client, "queue-concurrent@test.ma")
    duplicate = client.post("/api/v1/import/google-maps", params={
        "url": "https://www.google.com/maps/place/Test",
    }, headers=headers)
    assert duplicate.status_code == 409
    # Leave no unrelated pending job ahead of later worker tests in the
    # session-scoped SQLite queue.
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        job.status = "failed"
        job.finished_at = datetime.now(timezone.utc)
        db.commit()
    finally:
        db.close()


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires PostgreSQL row locks")
def test_two_workers_cannot_run_google_maps_jobs_for_one_company_concurrently(client, monkeypatch):
    headers = register(client, "WorkerRace", "queue-worker-race@test.ma")
    company_id = client.get("/api/v1/auth/me", headers=headers).json()["company"]["id"]
    db = SessionLocal()
    job_ids = []
    try:
        for idx in range(2):
            job = ImportJob(company_id=company_id, user_id=None, filename=f"race-{idx}", file_type="google_maps",
                            status="pending", total_rows=1, report={
                                 "apify_url": "https://www.google.com/maps/place/Test",
                                 "apify_language": "fr", "queue_kind": "manual",
                            })
            db.add(job)
            db.flush()
            job_ids.append(job.id)
        db.commit()
    finally:
        db.close()
    started, release = Event(), Event()
    actor_starts = []
    monkeypatch.setattr(apify, "_start_run", lambda *args: (actor_starts.append(args), {"id": "race-run"})[1])
    monkeypatch.setattr(apify, "get_run", lambda run_id: {"id": run_id, "status": "RUNNING"})
    def slow_fetch(*args, **kwargs):
        started.set()
        assert release.wait(timeout=10)
        return []
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", slow_fetch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(google_maps_sync.process_one_google_maps_job)
        assert started.wait(timeout=10)
        second = pool.submit(google_maps_sync.process_one_google_maps_job)
        assert second.result(timeout=10) is False
        release.set()
        assert first.result(timeout=10) is True
    assert len(actor_starts) == 1
    db = SessionLocal()
    try:
        for job_id in job_ids:
            job = db.get(ImportJob, job_id)
            if job and job.status == "pending":
                job.status = "failed"
        db.commit()
    finally:
        db.close()


@pytest.mark.skipif(engine.dialect.name != "postgresql", reason="requires PostgreSQL row locks")
def test_workers_can_process_different_companies_concurrently(client, monkeypatch):
    company_ids = []
    for index in range(2):
        headers = register(client, f"WorkerIndependent{index}", f"queue-worker-independent-{index}@test.ma")
        company_ids.append(client.get("/api/v1/auth/me", headers=headers).json()["company"]["id"])
    db = SessionLocal()
    try:
        for index, company_id in enumerate(company_ids):
            db.add(ImportJob(company_id=company_id, user_id=None, filename=f"independent-{index}", file_type="google_maps",
                             status="pending", total_rows=1, report={
                                 "apify_url": f"https://www.google.com/maps/place/Independent{index}",
                                 "apify_language": "fr", "queue_kind": "manual",
                             }))
        db.commit()
    finally:
        db.close()

    first_started, second_started, release = Event(), Event(), Event()
    starts = []
    def start(url, *args):
        starts.append(url)
        return {"id": f"independent-run-{len(starts)}"}
    fetch_count = [0]
    fetch_lock = Lock()
    def slow_fetch(url, *args, **kwargs):
        with fetch_lock:
            fetch_count[0] += 1
            current = fetch_count[0]
        if current == 1:
            first_started.set()
        else:
            second_started.set()
        assert release.wait(timeout=10)
        return []
    monkeypatch.setattr(apify, "_start_run", start)
    monkeypatch.setattr(apify, "get_run", lambda run_id: {"id": run_id, "status": "RUNNING"})
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", slow_fetch)
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(google_maps_sync.process_one_google_maps_job)
        assert first_started.wait(timeout=10)
        second = pool.submit(google_maps_sync.process_one_google_maps_job)
        assert second_started.wait(timeout=10)
        assert set(starts) == {
            "https://www.google.com/maps/place/Independent0",
            "https://www.google.com/maps/place/Independent1",
        }
        release.set()
        assert first.result(timeout=10) is True
        assert second.result(timeout=10) is True


def test_heartbeat_renews_job_and_sync_lease(client, monkeypatch):
    headers = register(client, "Heartbeat", "queue-heartbeat@test.ma")
    config = client.put("/api/v1/google-maps-sync", json={
        "url": "https://www.google.com/maps/place/Test", "enabled": True,
    }, headers=headers).json()
    job_id = config["active_job_id"]
    old_expiry = []
    _mock_actor(monkeypatch, [])
    def fetch(*args, heartbeat, **kwargs):
        heartbeat()
        db = SessionLocal()
        try:
            job = db.get(ImportJob, job_id)
            sync = db.get(GoogleMapsSync, job.google_maps_sync_id)
            old_expiry.append((job.lease_expires_at, sync.run_started_at))
        finally:
            db.close()
        return []
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", fetch)
    assert google_maps_sync.process_one_google_maps_job()
    renewed = old_expiry[0][0]
    if renewed.tzinfo is None:
        renewed = renewed.replace(tzinfo=timezone.utc)
    assert renewed > datetime.now(timezone.utc)
    assert old_expiry[0][1] is not None


def test_expired_lease_does_not_start_second_actor_while_remote_run_active(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-active-apify@test.ma")
    starts = _mock_actor(monkeypatch, [])
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", lambda *args, **kwargs: (_ for _ in ()).throw(TimeoutError()))
    monkeypatch.setattr(apify, "get_run", lambda run_id: {"id": run_id, "status": "RUNNING"})
    google_maps_sync.process_one_google_maps_job()
    db = SessionLocal()
    try:
        persisted = db.get(ImportJob, job_id)
        assert persisted.status == "processing"
        assert persisted.report["apify_run_id"] == "apify-mock"
        persisted.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
        db.commit()
    finally:
        db.close()
    google_maps_sync.process_one_google_maps_job()
    job = client.get(f"/api/v1/import/{job_id}", headers=headers).json()
    assert len(starts) == 1
    assert job["status"] == "processing"


def test_company_isolation_allows_same_text_in_different_companies(client, monkeypatch):
    h1, id1 = _queue_manual(client, "queue-tenant-a@test.ma")
    _mock_actor(monkeypatch, [_review("same text")])
    google_maps_sync.process_one_google_maps_job()
    h2, id2 = _queue_manual(client, "queue-tenant-b@test.ma")
    _mock_actor(monkeypatch, [_review("same text")])
    google_maps_sync.process_one_google_maps_job()
    assert client.get(f"/api/v1/import/{id1}", headers=h1).json()["imported"] == 1
    assert client.get(f"/api/v1/import/{id2}", headers=h2).json()["imported"] == 1


def test_apify_error_can_be_retried_only_when_remote_state_is_known(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-apify-error@test.ma")
    monkeypatch.setattr(apify, "_start_run", lambda *args: (_ for _ in ()).throw(RuntimeError("offline")))
    google_maps_sync.process_one_google_maps_job()
    job = client.get(f"/api/v1/import/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["report"]["apify_start_uncertain"] is True
    assert client.post(f"/api/v1/import/{job_id}/retry", headers=headers).status_code == 409
    assert client.post("/api/v1/import/google-maps", params={
        "url": "https://www.google.com/maps/place/Test",
    }, headers=headers).status_code == 409
    monkeypatch.setattr(apify, "_start_run", lambda *args: {"id": "verified-retry"})
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", lambda *args, **kwargs: [])
    confirmed = client.post(f"/api/v1/import/{job_id}/retry?confirm_apify_stopped=true", headers=headers)
    assert confirmed.status_code == 200
    google_maps_sync.process_one_google_maps_job()
    assert client.get(f"/api/v1/import/{job_id}", headers=headers).json()["status"] == "completed"


def test_explicit_http_400_is_a_confirmed_rejection_and_can_be_retried(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-apify-http400@test.ma")
    monkeypatch.setattr(apify, "_start_run", lambda *args: (_ for _ in ()).throw(
        HTTPException(status_code=400, detail="Field input.reviewsStartDate must match pattern")
    ))
    assert google_maps_sync.process_one_google_maps_job()
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        assert job.status == "failed"
        assert job.apify_start_uncertain is False
        assert "HTTP 400" in job.report["error"]
        assert "reviewsStartDate" in job.report["error"]
    finally:
        db.close()
    retry = client.post(f"/api/v1/import/{job_id}/retry", headers=headers)
    assert retry.status_code == 200
    assert retry.json()["status"] == "pending"
    db = SessionLocal()
    try:
        retried_job = db.get(ImportJob, job_id)
        retried_job.status = "failed"
        db.commit()
    finally:
        db.close()


def test_confirmed_http_400_resolves_legacy_uncertainty_without_starting_actor(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-apify-legacy400@test.ma")
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        sync = db.get(GoogleMapsSync, job.google_maps_sync_id)
        job.status = "failed"
        job.apify_start_uncertain = True
        job.report = {**job.report, "apify_start_intent": True, "error": "Ancien échec de lancement"}
        sync.run_uncertain = True
        db.commit()
    finally:
        db.close()
    starts = []
    monkeypatch.setattr(apify, "_start_run", lambda *args: (starts.append(args), {"id": "must-not-start"})[1])
    before = client.get("/api/v1/google-maps-sync", headers=headers).json()
    assert before["run_uncertain"] is True
    assert before["rejected_start_confirmable"] is True
    resolved = client.post("/api/v1/google-maps-sync/resolve-start-rejection", json={
        "rejected_status_code": 400,
    }, headers=headers)
    assert resolved.status_code == 200, resolved.text
    assert resolved.json()["run_uncertain"] is False
    assert resolved.json()["enabled"] is False
    assert resolved.json()["next_run_at"] is None
    after = client.get("/api/v1/google-maps-sync", headers=headers).json()
    assert after["rejected_start_confirmable"] is False
    db = SessionLocal()
    try:
        job = db.get(ImportJob, job_id)
        sync = db.get(GoogleMapsSync, job.google_maps_sync_id)
        assert job.apify_start_uncertain is False
        assert job.report["apify_start_rejected_status"] == 400
        assert sync.run_uncertain is False
    finally:
        db.close()
    assert starts == []


def test_nlp_error_keeps_imported_feedback_and_is_visible(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-nlp-error@test.ma")
    _mock_actor(monkeypatch, [_review("saved before analysis")])
    monkeypatch.setattr(google_maps_sync, "run_analysis", lambda *args, **kwargs: (_ for _ in ()).throw(RuntimeError("nlp")))
    google_maps_sync.process_one_google_maps_job()
    job = client.get(f"/api/v1/import/{job_id}", headers=headers).json()
    assert job["status"] == "completed"
    assert job["imported"] == 1
    assert "analysis_error" in job["report"]
    feedbacks = client.get("/api/v1/feedbacks", headers=headers).json()["items"]
    assert any(row["text"] == "saved before analysis" for row in feedbacks)


def test_dataset_download_failure_after_actor_success_is_not_reported_as_success(client, monkeypatch):
    headers, job_id = _queue_manual(client, "queue-dataset-error@test.ma")
    monkeypatch.setattr(apify, "_start_run", lambda *args: {"id": "dataset-error-run"})
    monkeypatch.setattr(apify, "fetch_google_maps_reviews", lambda *args, **kwargs: (_ for _ in ()).throw(
        HTTPException(status_code=502, detail="dataset unavailable")
    ))
    monkeypatch.setattr(apify, "get_run", lambda run_id: {"id": run_id, "status": "SUCCEEDED"})
    assert google_maps_sync.process_one_google_maps_job()
    job = client.get(f"/api/v1/import/{job_id}", headers=headers).json()
    assert job["status"] == "failed"
    assert job["imported"] == 0
    assert job["report"]["error"].startswith("Impossible de")
    assert job["report"].get("analysis_status") is None
