"""Tests API de POST /api/v1/recommendations/generate, GET /api/v1/recommendations/engine et de la vue courante
de GET /api/v1/recommendations.

Les analyses terminées et les recommandations « à règles » sont insérées directement en base (comme si
`run_analysis` les avait produites) : aucun modèle NLP n'est appelé. Gemini est TOUJOURS simulé
(`app.dependency_overrides[get_llm_client]`, restauré après chaque test) : aucun appel réseau.

Protection des données (même stratégie que tests/test_api_spikes.py) : garde-fou « base de test » avant toute
écriture, registre des identifiants EXACTS créés par ce module, nettoyage ciblé dans l'ordre des clés étrangères en
fin de module (même en cas d'échec), vérification finale qu'il ne reste rien.
"""
import asyncio
import json
import logging
import os
import tempfile
import threading
import uuid
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import delete, event, func, or_, select, text
from sqlalchemy.orm import Session

from conftest import register
from app.api.recommendations import get_llm_client
from app.core.db import SessionLocal, engine
from app.main import app
from app.models import (AnalysisHistory, AnalysisResult, Aspect, AuditLog, Company, CompanyMember, DataSource, Feedback, FeedbackAspect,
                        ImportJob, Notification, PasswordResetToken, Recommendation, Topic, User)
from app.nlp.recommendations import gemini_client as gc
from app.nlp.recommendations.gemini_client import GeminiClient, GeminiConfig
from app.nlp.recommendations.llm_schemas import LLMAuthError, LLMInvalidResponse, LLMTimeout, LLMUnavailable
from app.services import recommendation_generation as service

GEN = "/api/v1/recommendations/generate"
ENGINE = "/api/v1/recommendations/engine"
LIST = "/api/v1/recommendations"
UTC = timezone.utc
SECRET = "AIza-API-TEST-SECRET-987654321"
FRONT_KEYS = {"id", "aspect", "kind", "problem", "evidence", "priority", "action", "period_start", "period_end", "created_at", "run_id"}

# (aspect, kind, priority, negative_ratio, mentions)
RULES = [("Livraison", "alert", "high", 0.55, 40), ("Prix", "risk", "medium", 0.45, 30), ("Qualité", "strength", "low", 0.1, 50)]


# --------------------------------------------------------------------------- garde-fou et nettoyage ciblé

CREATED: dict[str, set[int]] = {"companies": set(), "users": set(), "audit_logs": set()}


def assert_test_database():
    url = engine.url
    backend, name = url.get_backend_name(), url.database or ""
    if backend == "sqlite":
        tmp_root = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
        db_path = os.path.normcase(os.path.realpath(name)) if name not in ("", ":memory:") else ""
        try:
            inside_tmp = bool(db_path) and os.path.commonpath([tmp_root, db_path]) == tmp_root
        except ValueError:
            inside_tmp = False
        if inside_tmp:
            return
    elif backend == "postgresql" and name.endswith("_test"):
        return
    pytest.fail(f"Base refusée pour les tests de génération (ni SQLite temporaire, ni PostgreSQL *_test) : "
                f"{url.render_as_string(hide_password=True)}", pytrace=False)


def assert_email_is_new(email: str):
    db = SessionLocal()
    try:
        if db.scalar(select(User.id).where(User.email == email.lower())) is not None:
            pytest.fail(f"L'e-mail {email} existe déjà en base : création refusée", pytrace=False)
    finally:
        db.close()


def record_created_by_email(email: str) -> int | None:
    db = SessionLocal()
    try:
        uid = db.scalar(select(User.id).where(User.email == email.lower()))
        if uid is not None:
            CREATED["users"].add(uid)
            CREATED["companies"].update(db.scalars(select(CompanyMember.company_id).where(CompanyMember.user_id == uid)))
        return uid
    finally:
        db.close()


def _created_filters(company_ids, user_ids, audit_ids):
    cids, uids, aids = list(company_ids) or [-1], list(user_ids) or [-1], list(audit_ids) or [-1]
    fb_of_created = select(Feedback.id).where(Feedback.company_id.in_(cids))
    return [
        (AnalysisResult, or_(AnalysisResult.company_id.in_(cids), AnalysisResult.feedback_id.in_(fb_of_created))),
        (FeedbackAspect, or_(FeedbackAspect.company_id.in_(cids), FeedbackAspect.feedback_id.in_(fb_of_created))),
        (Feedback, Feedback.company_id.in_(cids)),
        (ImportJob, or_(ImportJob.company_id.in_(cids), ImportJob.user_id.in_(uids))),
        (Topic, Topic.company_id.in_(cids)),
        (Recommendation, Recommendation.company_id.in_(cids)),
        (AnalysisHistory, or_(AnalysisHistory.company_id.in_(cids), AnalysisHistory.user_id.in_(uids))),
        (Aspect, Aspect.company_id.in_(cids)),
        (Notification, Notification.company_id.in_(cids)),
        (DataSource, DataSource.company_id.in_(cids)),
        (AuditLog, or_(AuditLog.company_id.in_(cids), AuditLog.user_id.in_(uids), AuditLog.id.in_(aids))),
        (CompanyMember, or_(CompanyMember.company_id.in_(cids), CompanyMember.user_id.in_(uids))),
        (PasswordResetToken, PasswordResetToken.user_id.in_(uids)),
        (User, User.id.in_(uids)),
        (Company, Company.id.in_(cids)),
    ]


def purge_created(company_ids, user_ids, audit_ids) -> dict[str, int]:
    deleted = {}
    db = SessionLocal()
    try:
        for model, cond in _created_filters(company_ids, user_ids, audit_ids):
            deleted[model.__tablename__] = db.execute(delete(model).where(cond).execution_options(synchronize_session=False)).rowcount
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return deleted


def remaining_created(company_ids, user_ids, audit_ids) -> dict[str, int]:
    db = SessionLocal()
    try:
        counts = {m.__tablename__: db.scalar(select(func.count()).select_from(m).where(c)) for m, c in _created_filters(company_ids, user_ids, audit_ids)}
    finally:
        db.close()
    return {k: v for k, v in counts.items() if v}


@pytest.fixture(scope="module", autouse=True)
def isolated_reco_data(client):
    assert_test_database()
    yield
    ids = {k: set(v) for k, v in CREATED.items()}
    deleted = purge_created(ids["companies"], ids["users"], ids["audit_logs"])
    left = remaining_created(ids["companies"], ids["users"], ids["audit_logs"])
    for v in CREATED.values():
        v.clear()
    print(f"\n[test_api_reco_generation] nettoyage : {len(ids['companies'])} entreprises, {len(ids['users'])} utilisateurs ; "
          f"lignes supprimées = { {k: v for k, v in deleted.items() if v} }")
    assert not left, f"Nettoyage incomplet, lignes restantes : {left}"


@pytest.fixture(autouse=True)
def restore_llm_override():
    """Gemini simulé : la surcharge de dépendance est toujours restaurée, même si le test échoue."""
    had, previous = get_llm_client in app.dependency_overrides, app.dependency_overrides.get(get_llm_client)
    try:
        yield
    finally:
        if had:
            app.dependency_overrides[get_llm_client] = previous
        else:
            app.dependency_overrides.pop(get_llm_client, None)


# --------------------------------------------------------------------------- helpers

def new_company(client, tag: str):
    assert_test_database()
    email = f"{tag}-{uuid.uuid4().hex[:8]}@reco.ma"
    assert_email_is_new(email)
    try:
        h = register(client, f"Reco {tag}", email)
    finally:
        uid = record_created_by_email(email)
    db = SessionLocal()
    try:
        company_id = db.scalar(select(CompanyMember.company_id).where(CompanyMember.user_id == uid))
    finally:
        db.close()
    assert company_id in CREATED["companies"]
    return h, company_id


def seed_run(company_id: int, status: str = "completed", rules=RULES) -> int:
    """Insère une analyse (statut donné) et ses recommandations à règles. Renvoie l'id de l'analyse."""
    assert_test_database()
    assert company_id in CREATED["companies"], "seed_run() n'écrit que dans une entreprise créée par ce module"
    db = SessionLocal()
    try:
        run = AnalysisHistory(company_id=company_id, status=status, total=100, analyzed=100)
        db.add(run)
        db.flush()
        end = datetime(2026, 9, 30, tzinfo=UTC)
        for aspect, kind, prio, neg, n in rules:
            ev = {"mentions": n, "negative_ratio": neg, "positive_ratio": round(1 - neg - 0.1, 3), "previous_negative_ratio": 0.3,
                  "delta_negative": round(neg - 0.3, 3)}
            db.add(Recommendation(company_id=company_id, run_id=run.id, aspect=aspect, kind=kind, priority=prio, evidence=ev,
                                  problem=f"Problème règle {aspect}", action=f"Action règle {aspect}",
                                  period_start=end - timedelta(days=30), period_end=end))
        db.commit()
        return run.id
    finally:
        db.close()


def fingerprint(company_id: int):
    """Empreinte complète des recommandations et des audits d'une entreprise."""
    db = SessionLocal()
    try:
        recos = [(r.id, r.run_id, r.aspect, r.kind, r.priority, r.problem, r.action, json.dumps(r.evidence, sort_keys=True, default=str))
                 for r in db.scalars(select(Recommendation).where(Recommendation.company_id == company_id).order_by(Recommendation.id))]
        audits = [(a.id, a.action) for a in db.scalars(select(AuditLog).where(AuditLog.company_id == company_id).order_by(AuditLog.id))]
        return recos, audits
    finally:
        db.close()


def generation_audits(company_id: int):
    db = SessionLocal()
    try:
        return db.scalars(select(AuditLog).where(AuditLog.company_id == company_id, AuditLog.action == service.AUDIT_ACTION)).all()
    finally:
        db.close()


def issue_ids(prompt: str) -> list[int]:
    return [i["issue_id"] for i in json.loads(prompt.split("DONNÉES:\n", 1)[1])["issues"]]


class FakeLLM:
    """Gemini simulé. mode : ok | invalid_json | partial | une instance d'exception à lever."""

    def __init__(self, mode="ok", model="gemini-fake"):
        self.mode, self.model, self.calls, self.prompts = mode, model, 0, []

    def generate(self, system, prompt):
        self.calls += 1
        self.prompts.append(prompt)
        if isinstance(self.mode, BaseException):
            raise self.mode
        if self.mode == "invalid_json":
            return "désolé, je ne peux pas"
        items = [{"issue_id": i, "title": f"Titre {i}", "action": f"Action Gemini {i}", "steps": ["Étape A", "Étape B"],
                  "kpi": "Taux de réclamations", "owner": "Responsable qualité", "horizon": "1 mois"} for i in issue_ids(prompt)]
        if self.mode == "partial" and items:
            items[-1]["action"] = "Réduire de 50% les retards"   # pourcentage interdit → élément rejeté
        return json.dumps({"recommendations": items}, ensure_ascii=False)


def use_llm(llm):
    app.dependency_overrides[get_llm_client] = lambda: llm
    return llm


def generate(client, h, **body):
    return client.post(GEN, json=body or None, headers=h)


# --------------------------------------------------------------------------- authentification, entrée, moteur

class TestAuthAndInput:
    def test_requires_authentication(self, client):
        assert client.post(GEN).status_code == 401
        assert client.get(ENGINE).status_code == 401

    @pytest.mark.parametrize("body", [{"company_id": 1}, {"max_items": 0}, {"max_items": 11}, {"max_items": "x"}])
    def test_invalid_body_rejected_and_nothing_written(self, client, body):
        h, cid = new_company(client, "input")
        seed_run(cid)
        llm = use_llm(FakeLLM())
        before = fingerprint(cid)
        assert client.post(GEN, json=body, headers=h).status_code == 422
        assert fingerprint(cid) == before and llm.calls == 0

    def test_engine_exposes_no_secret(self, client, monkeypatch):
        from pydantic import SecretStr
        from app.core.config import settings
        h, _ = new_company(client, "engine")
        monkeypatch.setattr(settings, "GEMINI_API_KEY", SecretStr(SECRET))
        monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-x")
        monkeypatch.setattr(settings, "LLM_RECOMMENDATIONS_ENABLED", True)
        r = client.get(ENGINE, headers=h)
        assert r.status_code == 200 and SECRET not in r.text
        body = r.json()
        assert body["configured"] is True and body["api_key_configured"] is True and body["model"] == "gemini-x"
        assert body["timeout_seconds"] == 20 and body["max_retries"] == 1 and body["total_budget_seconds"] == 45
        assert body["send_excerpts"] is False and body["prompt_version"] == "reco-v1"

    def test_engine_default_is_disabled(self, client):
        h, _ = new_company(client, "engine0")
        body = client.get(ENGINE, headers=h).json()
        assert body["enabled"] is False and body["configured"] is False and body["api_key_configured"] is False


# --------------------------------------------------------------------------- conflits (409) et absence de problème

class TestConflicts:
    def test_no_completed_analysis(self, client):
        h, cid = new_company(client, "nocomp")
        seed_run(cid, status="failed")
        llm = use_llm(FakeLLM())
        r = generate(client, h)
        assert r.status_code == 409 and "Aucune analyse terminée" in r.json()["detail"] and llm.calls == 0

    def test_running_analysis(self, client):
        h, cid = new_company(client, "running")
        seed_run(cid)
        seed_run(cid, status="running", rules=[])
        llm = use_llm(FakeLLM())
        before = fingerprint(cid)
        r = generate(client, h)
        assert r.status_code == 409 and "analyse est en cours" in r.json()["detail"]
        assert fingerprint(cid) == before and llm.calls == 0

    def test_generation_already_in_progress_python_lock(self, client):
        h, cid = new_company(client, "inprog")
        seed_run(cid)
        llm = use_llm(FakeLLM())
        lock = service.company_lock(cid)
        assert lock.acquire(blocking=False)
        try:
            r = generate(client, h)
            assert r.status_code == 409 and "déjà en cours" in r.json()["detail"] and llm.calls == 0
        finally:
            lock.release()
        assert generate(client, h).status_code == 200

    @pytest.mark.skipif(engine.dialect.name != "postgresql", reason="verrou consultatif PostgreSQL uniquement")
    def test_generation_already_in_progress_postgres_advisory_lock(self, client):
        h, cid = new_company(client, "advisory")
        seed_run(cid)
        llm = use_llm(FakeLLM())
        with engine.connect() as conn:
            trans = conn.begin()
            conn.execute(text("SELECT pg_advisory_xact_lock(:ns, :cid)"), {"ns": service.ADVISORY_NAMESPACE, "cid": cid})
            r = generate(client, h)
            assert r.status_code == 409 and llm.calls == 0
            trans.rollback()
        assert generate(client, h).status_code == 200  # verrou libéré à la fin de la transaction

    def test_completed_run_without_rule_rows_is_no_issues(self, client):
        h, cid = new_company(client, "noissue")
        seed_run(cid, rules=[])
        llm = use_llm(FakeLLM())
        before = fingerprint(cid)
        r = generate(client, h)
        assert r.status_code == 200 and r.json()["status"] == "no_issues" and r.json()["llm_generated"] is False
        assert fingerprint(cid) == before and llm.calls == 0

    def test_strengths_only_is_no_issues(self, client):
        h, cid = new_company(client, "strength")
        seed_run(cid, rules=[RULES[2]])
        llm = use_llm(FakeLLM())
        before = fingerprint(cid)
        r = generate(client, h)
        assert r.json()["status"] == "no_issues" and len(r.json()["recommendations"]) == 1
        assert fingerprint(cid) == before and llm.calls == 0

    def test_newer_failed_run_is_ignored(self, client):
        h, cid = new_company(client, "failed")
        good = seed_run(cid)
        seed_run(cid, status="failed", rules=[("Prix", "risk", "high", 0.9, 10)])
        use_llm(FakeLLM())
        r = generate(client, h)
        assert r.status_code == 200 and r.json()["run_id"] == good


# --------------------------------------------------------------------------- succès

class TestSuccess:
    def test_full_set_appended_priorities_and_problems_unchanged(self, client):
        h, cid = new_company(client, "ok")
        run_id = seed_run(cid)
        rules_before = client.get(LIST, headers=h).json()
        assert {r["source"] for r in rules_before} == {"rules"} and len(rules_before) == 3
        llm = use_llm(FakeLLM())
        r = generate(client, h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "generated" and body["source"] == "gemini" and body["llm_generated"] is True
        assert body["run_id"] == run_id and body["model"] == "gemini-fake" and body["prompt_version"] == "reco-v1"
        assert body["counts"] == {"gemini": 2, "rules": 1} and llm.calls == 1
        by_aspect = {x["aspect"]: x for x in body["recommendations"]}
        rule_by_aspect = {x["aspect"]: x for x in rules_before}
        for aspect, rule in rule_by_aspect.items():
            g = by_aspect[aspect]
            assert g["priority"] == rule["priority"] and g["problem"] == rule["problem"] and g["kind"] == rule["kind"]
            assert g["run_id"] == run_id and g["generation_id"] == body["generation_id"]
            for k in ("mentions", "negative_ratio", "positive_ratio", "previous_negative_ratio", "delta_negative"):
                assert g["evidence"][k] == rule["evidence"][k]
            assert g["evidence"]["generator"]["based_on_recommendation_id"] == rule["id"]
        assert by_aspect["Livraison"]["source"] == "gemini" and by_aspect["Livraison"]["action"].startswith("Action Gemini")
        assert by_aspect["Livraison"]["details"]["horizon"] == "1 mois" and len(by_aspect["Livraison"]["details"]["steps"]) == 2
        assert by_aspect["Qualité"]["source"] == "rules" and by_aspect["Qualité"]["action"] == "Action règle Qualité"
        assert by_aspect["Qualité"]["details"] is None
        # Les règles d'origine sont intactes (ajout seul)
        hist = client.get(LIST, params={"history": "true"}, headers=h).json()
        assert len(hist) == 6
        originals = {x["id"]: x for x in hist if x["source"] == "rules" and x["generation_id"] is None}
        assert {i: (o["action"], o["priority"]) for i, o in originals.items()} == {x["id"]: (x["action"], x["priority"]) for x in rules_before}

    def test_current_view_is_latest_generation_without_duplicates(self, client):
        h, cid = new_company(client, "view")
        seed_run(cid)
        use_llm(FakeLLM())
        gid = generate(client, h).json()["generation_id"]
        view = client.get(LIST, headers=h).json()
        assert len(view) == 3 and {v["generation_id"] for v in view} == {gid}
        assert [v["priority"] for v in view] == ["high", "medium", "low"]

    def test_audit_in_same_transaction_without_secret(self, client):
        h, cid = new_company(client, "audit")
        run_id = seed_run(cid)
        use_llm(FakeLLM())
        body = generate(client, h).json()
        audits = generation_audits(cid)
        assert len(audits) == 1
        d = audits[0].detail
        assert d["generation_id"] == body["generation_id"] and d["run_id"] == run_id and d["counts"] == {"gemini": 2, "rules": 1}
        assert d["based_on_count"] == 3 and d["prompt_version"] == "reco-v1" and isinstance(d["duration_ms"], int)
        assert set(d) == {"generation_id", "run_id", "model", "prompt_version", "counts", "based_on_count", "duration_ms"}

    def test_partial_invalid_item_keeps_rule_text(self, client):
        h, cid = new_company(client, "partial")
        seed_run(cid)
        use_llm(FakeLLM("partial"))
        body = generate(client, h).json()
        assert body["status"] == "generated" and body["counts"] == {"gemini": 1, "rules": 2}
        prix = next(x for x in body["recommendations"] if x["aspect"] == "Prix")
        assert prix["source"] == "rules" and prix["action"] == "Action règle Prix" and prix["evidence"]["item_fallback_reason"] == "action_percentage"

    def test_two_successive_generations(self, client):
        h, cid = new_company(client, "twice")
        seed_run(cid)
        use_llm(FakeLLM())
        a = generate(client, h).json()["generation_id"]
        b = generate(client, h).json()["generation_id"]
        assert a != b
        assert {v["generation_id"] for v in client.get(LIST, headers=h).json()} == {b}
        hist = client.get(LIST, params={"history": "true"}, headers=h).json()
        per_gen = {}
        for x in hist:
            per_gen[x["generation_id"]] = per_gen.get(x["generation_id"], 0) + 1
        assert per_gen == {None: 3, a: 3, b: 3}          # chaque génération est complète (jamais partielle)
        assert len(generation_audits(cid)) == 2

    def test_new_analysis_after_generation_shows_its_rules(self, client):
        h, cid = new_company(client, "newrun")
        seed_run(cid)
        use_llm(FakeLLM())
        generate(client, h)
        run2 = seed_run(cid, rules=[("Prix", "risk", "high", 0.7, 20)])
        view = client.get(LIST, headers=h).json()
        assert [(v["run_id"], v["source"], v["aspect"]) for v in view] == [(run2, "rules", "Prix")]

    def test_prompt_contains_no_customer_text_and_no_ids(self, client, monkeypatch):
        from app.core.config import settings
        h, cid = new_company(client, "prompt")
        seed_run(cid)
        db = SessionLocal()
        try:
            db.add(Feedback(company_id=cid, original_text="AVIS-CLIENT-SECRET très mauvais service", cleaned_text="avis-client-secret",
                            text_hash=uuid.uuid4().hex, feedback_date=datetime(2026, 9, 20, tzinfo=UTC)))
            db.add(Topic(company_id=cid, label="THEME-AVIS", keywords=["MOTCLE-AVIS"], size=5, negative_ratio=0.6))
            db.commit()
        finally:
            db.close()
        llm = use_llm(FakeLLM())
        generate(client, h)
        p = llm.prompts[0]
        assert "AVIS-CLIENT-SECRET" not in p and "avis-client-secret" not in p and "company_id" not in p and "Problème règle" not in p
        assert "THEME-AVIS" not in p and "MOTCLE-AVIS" not in p          # LLM_SEND_EXCERPTS=false par défaut
        assert issue_ids(p) == [1, 2]
        # Avec LLM_SEND_EXCERPTS=true : thèmes agrégés seulement, jamais le texte d'un avis
        monkeypatch.setattr(settings, "LLM_SEND_EXCERPTS", True)
        generate(client, h)
        p2 = llm.prompts[1]
        assert "MOTCLE-AVIS" in p2 and "AVIS-CLIENT-SECRET" not in p2 and "avis-client-secret" not in p2


# --------------------------------------------------------------------------- échecs Gemini : aucune écriture

FAILURES = [(None, "llm_disabled"), (LLMAuthError(), "llm_auth"), (LLMUnavailable(), "llm_unavailable"), (LLMTimeout(), "llm_timeout"),
            (LLMInvalidResponse(), "llm_invalid_response"), ("invalid_json", "llm_invalid_response")]


class TestFallback:
    @pytest.mark.parametrize("mode,reason", FAILURES)
    def test_fallback_writes_nothing_and_returns_rules(self, client, mode, reason):
        h, cid = new_company(client, "fb")
        run_id = seed_run(cid)
        use_llm(None if mode is None else FakeLLM(mode))
        before, view_before = fingerprint(cid), client.get(LIST, headers=h).json()
        r = generate(client, h)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "fallback" and body["source"] == "rules_fallback" and body["llm_generated"] is False
        assert body["fallback_reason"] == reason and body["recommendations_unchanged"] is True and body["generation_id"] is None
        assert body["run_id"] == run_id and body["current_view"] == "rules" and "Gemini n'a rien généré" in body["message"]
        assert [x["id"] for x in body["recommendations"]] == [x["id"] for x in sorted(view_before, key=lambda v: v["id"])]
        assert fingerprint(cid) == before
        assert client.get(LIST, headers=h).json() == view_before

    @pytest.mark.parametrize("mode,reason", FAILURES[1:3])
    def test_failure_keeps_previous_generation_as_current_view(self, client, mode, reason):
        h, cid = new_company(client, "keep")
        seed_run(cid)
        use_llm(FakeLLM())
        a = generate(client, h).json()["generation_id"]
        view_a, before = client.get(LIST, headers=h).json(), fingerprint(cid)
        use_llm(FakeLLM(mode))
        body = generate(client, h).json()
        assert body["source"] == "rules_fallback" and body["current_view"] == "previous_generation" and body["current_generation_id"] == a
        assert fingerprint(cid) == before and client.get(LIST, headers=h).json() == view_a

    def test_fallback_logged_without_secret(self, client, caplog):
        h, cid = new_company(client, "log")
        seed_run(cid)
        caplog.set_level(logging.DEBUG)
        use_llm(FakeLLM(LLMAuthError(f"détail {SECRET}")))
        r = generate(client, h)
        assert r.json()["fallback_reason"] == "llm_auth" and SECRET not in r.text
        assert "repli sur les règles reason=llm_auth" in caplog.text and SECRET not in caplog.text


# --------------------------------------------------------------------------- vrai client : délai, annulation, sémaphore

class HangingClient(GeminiClient):
    """Vrai GeminiClient (boucle privée, délais, fermeture) dont l'essai ne répond jamais. Aucun réseau."""

    def __init__(self, **cfg):
        base = dict(api_key=SECRET, model="gemini-hang", timeout_seconds=0.3, max_retries=1, call_budget=0.6, close_budget=0.3,
                    retry_initial_delay=0.01, retry_max_delay=0.02, retry_jitter=0.0, min_attempt_seconds=0.05)
        base.update(cfg)
        super().__init__(GeminiConfig(**base))
        self.cancelled, self.closed = 0, False

    async def _open(self):
        return {}

    async def _attempt(self, res, system, prompt):
        try:
            await asyncio.sleep(3600)
        except asyncio.CancelledError:
            self.cancelled += 1
            raise

    async def _close(self, res):
        self.closed = True


class TestRealClientThroughApi:
    def test_timeout_cancels_and_writes_nothing(self, client):
        h, cid = new_company(client, "hang")
        seed_run(cid)
        llm = use_llm(HangingClient())
        before = fingerprint(cid)
        import time
        t0 = time.monotonic()
        body = generate(client, h).json()
        assert time.monotonic() - t0 < 5
        assert body["fallback_reason"] == "llm_timeout" and llm.cancelled >= 1 and llm.closed
        assert fingerprint(cid) == before
        assert self._semaphore_free()
        assert generate(client, h).json()["fallback_reason"] == "llm_timeout"   # verrou entreprise libéré

    def test_saturated_semaphore_falls_back_without_writing(self, client):
        h, cid = new_company(client, "sema")
        seed_run(cid)
        llm = use_llm(HangingClient())
        before = fingerprint(cid)
        held = [gc._SEMAPHORE.acquire(blocking=False) for _ in range(gc.MAX_CONCURRENT_CALLS)]
        try:
            body = generate(client, h).json()
        finally:
            for ok in held:
                if ok:
                    gc._SEMAPHORE.release()
        assert body["fallback_reason"] == "llm_unavailable" and llm.cancelled == 0
        assert fingerprint(cid) == before and self._semaphore_free()

    def test_auth_error_from_real_client_is_not_logged_with_key(self, client, caplog):
        from google.genai import errors

        class AuthFail(HangingClient):
            async def _attempt(self, res, system, prompt):
                raise errors.APIError(401, {"error": {"code": 401, "message": f"bad key {SECRET}", "status": "UNAUTHENTICATED"}})

        h, cid = new_company(client, "authreal")
        seed_run(cid)
        caplog.set_level(logging.DEBUG)
        use_llm(AuthFail())
        r = generate(client, h)
        assert r.json()["fallback_reason"] == "llm_auth" and SECRET not in r.text and SECRET not in caplog.text

    @staticmethod
    def _semaphore_free():
        got = [gc._SEMAPHORE.acquire(blocking=False) for _ in range(gc.MAX_CONCURRENT_CALLS)]
        for ok in got:
            if ok:
                gc._SEMAPHORE.release()
        return all(got)


# --------------------------------------------------------------------------- atomicité : jamais de génération partielle

class TestAtomicity:
    def test_audit_failure_rolls_back_everything(self, client, monkeypatch):
        h, cid = new_company(client, "atom1")
        seed_run(cid)
        use_llm(FakeLLM())
        before = fingerprint(cid)

        def boom(*a, **k):
            raise RuntimeError("panne simulée pendant l'audit")
        monkeypatch.setattr(service, "audit", boom)
        with pytest.raises(RuntimeError):
            generate(client, h)
        assert fingerprint(cid) == before
        monkeypatch.undo()
        assert generate(client, h).json()["status"] == "generated"   # verrous libérés après l'échec

    def test_flush_failure_mid_insert_rolls_back(self, client):
        h, cid = new_company(client, "atom2")
        seed_run(cid)
        use_llm(FakeLLM())
        before = fingerprint(cid)

        def fail_on_new_reco(session, ctx, instances):
            if any(isinstance(o, Recommendation) for o in session.new):
                raise RuntimeError("panne simulée pendant l'insertion")
        event.listen(Session, "before_flush", fail_on_new_reco)
        try:
            with pytest.raises(RuntimeError):
                generate(client, h)
        finally:
            event.remove(Session, "before_flush", fail_on_new_reco)
        assert fingerprint(cid) == before

    def test_commit_failure_after_flush_rolls_back(self, client):
        """Les lignes ont été envoyées à la base (flush) puis le commit échoue : rien ne doit rester."""
        h, cid = new_company(client, "atom3")
        seed_run(cid)
        use_llm(FakeLLM())
        before = fingerprint(cid)
        state = {"flushed": 0}

        def after_flush(session, ctx):
            state["flushed"] += sum(1 for o in session.identity_map.values()
                                    if isinstance(o, Recommendation) and isinstance(o.evidence, dict) and "generator" in o.evidence)

        def fail_commit(session):
            if state["flushed"]:
                raise RuntimeError("panne simulée au commit")
        event.listen(Session, "after_flush_postexec", after_flush)
        event.listen(Session, "before_commit", fail_commit)
        try:
            with pytest.raises(RuntimeError):
                generate(client, h)
        finally:
            event.remove(Session, "after_flush_postexec", after_flush)
            event.remove(Session, "before_commit", fail_commit)
        assert state["flushed"] >= 3
        assert fingerprint(cid) == before
        assert generate(client, h).json()["status"] == "generated"


# --------------------------------------------------------------------------- isolation, NLP, compatibilité frontend

class TestIsolationAndCompat:
    def test_multi_tenant_isolation(self, client):
        ha, a = new_company(client, "isoA")
        hb, b = new_company(client, "isoB")
        seed_run(a)
        seed_run(b, rules=[("Emballage", "risk", "high", 0.8, 25)])
        b_before, b_view = fingerprint(b), client.get(LIST, headers=hb).json()
        use_llm(FakeLLM())
        body = generate(client, ha).json()
        assert body["status"] == "generated" and fingerprint(b) == b_before and client.get(LIST, headers=hb).json() == b_view
        a_ids = {x["id"] for x in client.get(LIST, params={"history": "true"}, headers=ha).json()}
        b_ids = {x["id"] for x in client.get(LIST, params={"history": "true"}, headers=hb).json()}
        assert not (a_ids & b_ids)
        db = SessionLocal()
        try:
            new = db.scalars(select(Recommendation).where(Recommendation.id.in_([x["id"] for x in body["recommendations"]]))).all()
        finally:
            db.close()
        assert {r.company_id for r in new} == {a}

    def test_no_nlp_is_run(self, client, monkeypatch):
        from app.nlp.model_loader.loader import registry
        import app.services.analysis as analysis_service

        def forbidden(*a, **k):
            raise AssertionError("le NLP ne doit pas être appelé")
        monkeypatch.setattr(registry, "sentiment", forbidden)
        monkeypatch.setattr(registry, "absa", forbidden)
        monkeypatch.setattr(analysis_service, "run_analysis", forbidden)
        h, cid = new_company(client, "nonlp")
        seed_run(cid)
        use_llm(FakeLLM())
        assert generate(client, h).json()["status"] == "generated"

    def test_frontend_compatible_fields(self, client):
        h, cid = new_company(client, "front")
        seed_run(cid)
        use_llm(FakeLLM())
        generate(client, h)
        for path, params in ((LIST, None), (LIST, {"history": "true"})):
            for x in client.get(path, params=params, headers=h).json():
                assert FRONT_KEYS <= set(x)
                assert x["kind"] in ("alert", "risk", "strength") and x["priority"] in ("high", "medium", "low")
                assert isinstance(x["problem"], str) and isinstance(x["action"], str) and x["action"]
                for k in ("mentions", "negative_ratio", "positive_ratio", "previous_negative_ratio"):
                    assert isinstance(x["evidence"][k], (int, float))

    def test_legacy_view_unchanged_without_generation(self, client):
        h, cid = new_company(client, "legacy")
        run_id = seed_run(cid)
        view = client.get(LIST, headers=h).json()
        assert [(v["aspect"], v["priority"], v["run_id"], v["source"], v["generation_id"], v["details"]) for v in view] == \
               [("Livraison", "high", run_id, "rules", None, None), ("Prix", "medium", run_id, "rules", None, None),
                ("Qualité", "low", run_id, "rules", None, None)]


# --------------------------------------------------------------------------- vue courante = dernière analyse completed (R1)

def seed_orphans(company_id: int, aspects=("Emballage",)) -> list[int]:
    """Recommandations orphelines (run_id NULL), comme après la suppression de leur analyse."""
    assert_test_database()
    assert company_id in CREATED["companies"], "seed_orphans() n'écrit que dans une entreprise créée par ce module"
    db = SessionLocal()
    try:
        rows = [Recommendation(company_id=company_id, run_id=None, aspect=a, kind="risk", priority="medium", problem=f"Orpheline {a}",
                               action=f"Action orpheline {a}", evidence={"mentions": 10, "negative_ratio": 0.5, "positive_ratio": 0.3,
                                                                         "previous_negative_ratio": None, "delta_negative": None})
                for a in aspects]
        db.add_all(rows)
        db.commit()
        return [r.id for r in rows]
    finally:
        db.close()


def company_reco_ids(company_id: int) -> set[int]:
    db = SessionLocal()
    try:
        return set(db.scalars(select(Recommendation.id).where(Recommendation.company_id == company_id)))
    finally:
        db.close()


B_RULES = [("Prix", "risk", "high", 0.9, 12), ("Emballage", "alert", "high", 0.7, 20)]


class TestCurrentViewUsesLatestCompletedRun:
    def test_failed_run_with_recommendations_is_not_shown(self, client):
        h, cid = new_company(client, "r1fail")
        a = seed_run(cid)
        b = seed_run(cid, status="failed", rules=B_RULES)
        assert b > a
        view = client.get(LIST, headers=h).json()
        assert {v["run_id"] for v in view} == {a} and [v["aspect"] for v in view] == ["Livraison", "Prix", "Qualité"]
        assert all(v["source"] == "rules" for v in view)

    def test_running_run_with_recommendations_is_not_shown(self, client):
        h, cid = new_company(client, "r1run")
        a = seed_run(cid)
        seed_run(cid, status="running", rules=B_RULES)
        view = client.get(LIST, headers=h).json()
        assert {v["run_id"] for v in view} == {a} and len(view) == 3

    def test_generation_on_a_becomes_view_despite_failed_b(self, client):
        h, cid = new_company(client, "r1gen")
        a = seed_run(cid)
        seed_run(cid, status="failed", rules=B_RULES)
        use_llm(FakeLLM())
        body = generate(client, h).json()
        assert body["status"] == "generated" and body["run_id"] == a
        view = client.get(LIST, headers=h).json()
        assert {v["generation_id"] for v in view} == {body["generation_id"]} and {v["run_id"] for v in view} == {a}

    def test_generation_on_a_stays_visible_after_b_fails(self, client):
        h, cid = new_company(client, "r1after")
        a = seed_run(cid)
        use_llm(FakeLLM())
        gid = generate(client, h).json()["generation_id"]
        seed_run(cid, status="failed", rules=B_RULES)
        view = client.get(LIST, headers=h).json()
        assert {v["generation_id"] for v in view} == {gid} and {v["run_id"] for v in view} == {a} and len(view) == 3

    @pytest.mark.parametrize("mode,reason", [(LLMUnavailable(), "llm_unavailable"), (None, "llm_disabled")])
    def test_fallback_reports_previous_generation_of_a(self, client, mode, reason):
        h, cid = new_company(client, "r1fb")
        a = seed_run(cid)
        use_llm(FakeLLM())
        gid = generate(client, h).json()["generation_id"]
        seed_run(cid, status="failed", rules=B_RULES)
        before, view_before = fingerprint(cid), client.get(LIST, headers=h).json()
        use_llm(None if mode is None else FakeLLM(mode))
        body = generate(client, h).json()
        assert body["source"] == "rules_fallback" and body["fallback_reason"] == reason and body["run_id"] == a
        assert body["current_view"] == "previous_generation" and body["current_generation_id"] == gid
        assert {x["run_id"] for x in body["recommendations"]} == {a} and all(x["source"] == "rules" for x in body["recommendations"])
        assert fingerprint(cid) == before and client.get(LIST, headers=h).json() == view_before

    def test_no_completed_run_shows_only_orphans(self, client):
        h, cid = new_company(client, "r1orph")
        seed_run(cid, status="failed", rules=B_RULES)
        seed_run(cid, status="running", rules=[("Qualité", "risk", "medium", 0.5, 10)])
        orphan_ids = seed_orphans(cid, ("Emballage", "Disponibilité"))
        view = client.get(LIST, headers=h).json()
        assert sorted(v["id"] for v in view) == sorted(orphan_ids) and all(v["run_id"] is None for v in view)

    def test_no_completed_run_and_no_orphans_is_empty(self, client):
        h, cid = new_company(client, "r1none")
        seed_run(cid, status="failed", rules=B_RULES)
        assert client.get(LIST, headers=h).json() == []

    def test_latest_completed_without_recommendations_is_empty(self, client):
        h, cid = new_company(client, "r1empty")
        seed_run(cid)                       # ancienne analyse avec recommandations
        seed_orphans(cid)
        seed_run(cid, rules=[])             # dernière analyse terminée : aucune recommandation
        assert client.get(LIST, headers=h).json() == []

    def test_history_unchanged_returns_every_row(self, client):
        h, cid = new_company(client, "r1hist")
        seed_run(cid)
        use_llm(FakeLLM())
        gid = generate(client, h).json()["generation_id"]
        b = seed_run(cid, status="failed", rules=B_RULES)
        orphan_ids = seed_orphans(cid)
        before = fingerprint(cid)
        hist = client.get(LIST, params={"history": "true"}, headers=h).json()
        assert {x["id"] for x in hist} == company_reco_ids(cid) and len(hist) == 3 + 3 + 2 + 1
        assert {x["run_id"] for x in hist if x["generation_id"] is None and x["id"] not in orphan_ids} >= {b}
        assert sum(1 for x in hist if x["generation_id"] == gid) == 3
        # ordre historique inchangé : created_at décroissant, puis priorité
        order = {"high": 0, "medium": 1, "low": 2}
        keys = [(x["created_at"], -order[x["priority"]]) for x in hist]
        assert keys == sorted(keys, reverse=True)
        assert fingerprint(cid) == before


# --------------------------------------------------------------------------- permissions

def new_analyst(client, owner_headers) -> tuple[dict, int]:
    """Crée un analyste dans l'entreprise du propriétaire (API /companies/members) et renvoie (headers, user_id).
    L'e-mail est vérifié neuf AVANT la création et l'utilisateur est enregistré pour nettoyage dans un `finally`."""
    assert_test_database()
    email = f"analyste-{uuid.uuid4().hex[:8]}@reco.ma"
    assert_email_is_new(email)
    try:
        r = client.post("/api/v1/companies/members", headers=owner_headers,
                        json={"email": email, "full_name": "Ana Lyst", "role": "analyst", "password": "Passw0rd123"})
    finally:
        uid = record_created_by_email(email)
    assert r.status_code == 201, r.text
    token = client.post("/api/v1/auth/login", json={"email": email, "password": "Passw0rd123"}).json()["token"]
    return {"Authorization": f"Bearer {token}"}, uid


def business_counts() -> tuple[int, int]:
    """Nombre total de recommandations et d'audits de génération (toutes entreprises)."""
    db = SessionLocal()
    try:
        return (db.scalar(select(func.count()).select_from(Recommendation)),
                db.scalar(select(func.count()).select_from(AuditLog).where(AuditLog.action == service.AUDIT_ACTION)))
    finally:
        db.close()


class TestPermissions:
    def test_superadmin_forbidden_on_generate_and_engine(self, client):
        # Le super-admin est un compte PRÉEXISTANT : jamais supprimé. On restaure son last_login et on n'enregistre pour
        # nettoyage que les lignes d'audit créées par cette connexion (identifiants exacts), comme dans test_api_spikes.
        llm = use_llm(FakeLLM())
        db = SessionLocal()
        try:
            admin = db.scalar(select(User).where(User.email == "admin@test.ma"))
            admin_id, last_login_before = admin.id, admin.last_login
            max_audit_before = db.scalar(select(func.max(AuditLog.id))) or 0
        finally:
            db.close()
        before = business_counts()
        try:
            token = client.post("/api/v1/auth/login", json={"email": "admin@test.ma", "password": "AdminPass123"}).json()["token"]
            h = {"Authorization": f"Bearer {token}"}
            r_gen = client.post(GEN, headers=h)
            r_eng = client.get(ENGINE, headers=h)
            assert r_gen.status_code == 403, r_gen.text
            assert r_eng.status_code == 403, r_eng.text
            assert llm.calls == 0
            assert business_counts() == before
        finally:
            db = SessionLocal()
            try:
                CREATED["audit_logs"].update(db.scalars(select(AuditLog.id).where(AuditLog.id > max_audit_before, AuditLog.user_id == admin_id)))
                db.get(User, admin_id).last_login = last_login_before
                db.commit()
            finally:
                db.close()

    def test_analyst_can_generate(self, client):
        h_owner, cid = new_company(client, "analyst")
        run_id = seed_run(cid)
        h_analyst, analyst_id = new_analyst(client, h_owner)
        llm = use_llm(FakeLLM())
        r = generate(client, h_analyst)
        assert r.status_code == 200, r.text
        body = r.json()
        assert body["status"] == "generated" and body["run_id"] == run_id and llm.calls == 1
        audits = generation_audits(cid)
        assert len(audits) == 1 and audits[0].user_id == analyst_id and audits[0].detail["generation_id"] == body["generation_id"]
        view = client.get(LIST, headers=h_analyst).json()
        assert {v["generation_id"] for v in view} == {body["generation_id"]}

    def test_analyst_can_read_engine(self, client, monkeypatch):
        from pydantic import SecretStr
        from app.core.config import settings
        h_owner, _ = new_company(client, "analyst-engine")
        h_analyst, _ = new_analyst(client, h_owner)
        monkeypatch.setattr(settings, "GEMINI_API_KEY", SecretStr(SECRET))
        monkeypatch.setattr(settings, "GEMINI_MODEL", "gemini-x")
        monkeypatch.setattr(settings, "LLM_RECOMMENDATIONS_ENABLED", True)
        r = client.get(ENGINE, headers=h_analyst)
        assert r.status_code == 200 and SECRET not in r.text
        body = r.json()
        assert body["api_key_configured"] is True and body["configured"] is True
        assert not {k for k in body if "key" in k.lower() and k != "api_key_configured"}
        assert all(not isinstance(v, str) or SECRET not in v for v in body.values())


# --------------------------------------------------------------------------- verrous : PostgreSQL et requêtes concurrentes

requires_postgres = pytest.mark.skipif(engine.dialect.name != "postgresql",
                                       reason="PostgreSQL requis (pg_try_advisory_xact_lock) : la base de test locale est SQLite")


def probe_advisory_lock(company_id: int) -> bool:
    """Essaie de prendre le verrou de génération depuis une connexion SÉPARÉE, puis le relâche immédiatement."""
    with engine.connect() as conn:
        got = bool(conn.execute(text("SELECT pg_try_advisory_xact_lock(:ns, :cid)"),
                                {"ns": service.ADVISORY_NAMESPACE, "cid": company_id}).scalar())
        conn.rollback()
    return got


class ProbingLLM(FakeLLM):
    """Gemini simulé qui, PENDANT l'appel, tente de prendre le verrou depuis une autre connexion."""

    def __init__(self, company_id: int, fail_with: BaseException | None = None):
        super().__init__()
        self.company_id, self.fail_with, self.lock_free_during_call = company_id, fail_with, None

    def generate(self, system, prompt):
        self.lock_free_during_call = probe_advisory_lock(self.company_id)
        if self.fail_with is not None:
            self.calls += 1
            raise self.fail_with
        return super().generate(system, prompt)


class BlockingLLM(FakeLLM):
    """Gemini simulé qui reste « en cours » jusqu'à ce que le test le libère."""

    def __init__(self):
        super().__init__()
        self.started, self.release = threading.Event(), threading.Event()

    def generate(self, system, prompt):
        self.started.set()
        assert self.release.wait(15), "BlockingLLM jamais libéré"
        return super().generate(system, prompt)


def run_concurrent_pair(client, h, llm: BlockingLLM):
    """Lance une génération bloquée dans un thread, puis une seconde requête HTTP pendant qu'elle est en cours."""
    first = {}

    def call():
        first["response"] = client.post(GEN, headers=h)

    t = threading.Thread(target=call, daemon=True)
    t.start()
    try:
        assert llm.started.wait(15), "la première génération n'a pas démarré"
        second = client.post(GEN, headers=h)
    finally:
        llm.release.set()
        t.join(30)
    assert not t.is_alive(), "la première requête ne s'est pas terminée"
    return first["response"], second


class TestLocksAndConcurrency:
    def test_concurrent_http_second_generation_gets_409(self, client):
        """Deux requêtes HTTP réellement simultanées (verrou Python + PostgreSQL le cas échéant)."""
        h, cid = new_company(client, "concurrent")
        seed_run(cid)
        llm = use_llm(BlockingLLM())
        first, second = run_concurrent_pair(client, h, llm)
        assert second.status_code == 409 and "déjà en cours" in second.json()["detail"]
        assert first.status_code == 200 and first.json()["status"] == "generated"
        assert llm.calls == 1 and len(generation_audits(cid)) == 1
        assert generate(client, h).status_code == 200          # verrous libérés après la première requête

    @requires_postgres
    def test_concurrent_http_postgres_advisory_lock_alone_gets_409(self, client, monkeypatch):
        """Verrou Python neutralisé : seul le verrou consultatif PostgreSQL protège, et suffit."""
        monkeypatch.setattr(service, "company_lock", lambda company_id: threading.Lock())
        h, cid = new_company(client, "concurrent-pg")
        seed_run(cid)
        llm = use_llm(BlockingLLM())
        first, second = run_concurrent_pair(client, h, llm)
        assert second.status_code == 409 and "déjà en cours" in second.json()["detail"]
        assert first.status_code == 200 and llm.calls == 1 and len(generation_audits(cid)) == 1

    @requires_postgres
    def test_advisory_lock_held_during_call_and_released_after_commit(self, client):
        h, cid = new_company(client, "advisory-commit")
        seed_run(cid)
        llm = use_llm(ProbingLLM(cid))
        assert probe_advisory_lock(cid) is True                 # libre avant
        r = generate(client, h)
        assert r.status_code == 200 and r.json()["status"] == "generated"
        assert llm.lock_free_during_call is False               # détenu pendant l'appel Gemini
        assert probe_advisory_lock(cid) is True                 # libéré après le commit

    @requires_postgres
    def test_advisory_lock_released_after_fallback_rollback(self, client):
        h, cid = new_company(client, "advisory-fallback")
        seed_run(cid)
        before = fingerprint(cid)
        llm = use_llm(ProbingLLM(cid, fail_with=LLMUnavailable()))
        r = generate(client, h)
        assert r.status_code == 200 and r.json()["source"] == "rules_fallback"
        assert llm.lock_free_during_call is False
        assert probe_advisory_lock(cid) is True                 # libéré après le rollback
        assert fingerprint(cid) == before
