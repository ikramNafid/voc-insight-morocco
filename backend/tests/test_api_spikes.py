"""Tests API de GET /api/v1/dashboard/spikes (service app/services/spikes.py).

Les données sont insérées directement en base (Feedback + AnalysisResult déjà « analysés ») afin d'être
déterministes et indépendantes du modèle de sentiment : c'est exactement la situation réelle de l'endpoint,
qui ne lit que des résultats NLP enregistrés. Chaque test crée ses propres entreprises (e-mails uniques).

Protection des données
----------------------
* Garde-fou : avant toute écriture, la base doit être une base de TEST (SQLite dans le dossier temporaire du
  système, comme le crée conftest, ou PostgreSQL dont le nom se termine par « _test », comme en CI).
* Registre : les identifiants EXACTS de chaque entreprise, utilisateur (propriétaires et analystes) et ligne d'audit
  créés par ce module sont enregistrés ; aucune écriture n'est faite dans une entreprise non enregistrée.
* Nettoyage : en fin de module (fixture `yield`, exécutée même si un test échoue), suppression explicite dans l'ordre
  des clés étrangères, filtrée UNIQUEMENT par ces identifiants — jamais par nom ou motif. L'ordre explicite est
  nécessaire car SQLite n'applique pas les ON DELETE CASCADE (PRAGMA foreign_keys désactivé) et car, sous
  PostgreSQL, les utilisateurs ne sont pas supprimés avec l'entreprise. Une vérification finale échoue s'il reste
  la moindre ligne liée à ces identifiants.
"""
import math
import os
import tempfile
import uuid
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction

import pytest
from sqlalchemy import delete, func, or_, select

from conftest import register
from app.core.db import SessionLocal, engine
from app.models import (AnalysisHistory, AnalysisResult, Aspect, AuditLog, Company, CompanyMember, DataSource, Feedback,
                        FeedbackAspect, ImportJob, Notification, PasswordResetToken, Recommendation, Sentiment, Topic, User)

URL = "/api/v1/dashboard/spikes"
REPORT_KEYS = {"params", "window", "excluded_without_date", "series", "spikes", "episodes"}
WINDOW_KEYS = {"days", "granularity", "anchor", "latest_feedback_date", "start", "end", "history_start"}
UTC = timezone.utc

# Jeu « pic » : 40 jours à partir du 01/08/2026, 10 avis/jour dont 2 négatifs, pic le 05/09 (20 avis, 14 négatifs).
SPIKE_START = datetime(2026, 8, 1, tzinfo=UTC)
SPIKE_ROWS = [(10, 2)] * 35 + [(20, 14)] + [(10, 2)] * 4
SPIKE_DAY = "2026-09-05"
SPIKE_ANCHOR = date(2026, 9, 9)


# --------------------------------------------------------------------------- garde-fou et nettoyage ciblé

# Identifiants exacts créés par ce module (et seulement eux) : base du nettoyage.
CREATED: dict[str, set[int]] = {"companies": set(), "users": set(), "audit_logs": set()}


def assert_test_database():
    """Échoue si la base n'est pas une base de test. Appelée avant toute écriture."""
    url = engine.url
    backend, name = url.get_backend_name(), url.database or ""
    if backend == "sqlite":
        tmp_root = os.path.normcase(os.path.realpath(tempfile.gettempdir()))
        db_path = os.path.normcase(os.path.realpath(name)) if name not in ("", ":memory:") else ""
        try:
            inside_tmp = bool(db_path) and os.path.commonpath([tmp_root, db_path]) == tmp_root
        except ValueError:  # lecteurs différents sous Windows
            inside_tmp = False
        if inside_tmp:
            return
    elif backend == "postgresql" and name.endswith("_test"):
        return
    pytest.fail(f"Base refusée pour les tests de pics (ni SQLite temporaire, ni PostgreSQL *_test) : {url.render_as_string(hide_password=True)}",
                pytrace=False)


def _user_id_by_email(email: str) -> int | None:
    db = SessionLocal()
    try:
        return db.scalar(select(User.id).where(User.email == email.lower()))
    finally:
        db.close()


def assert_email_is_new(email: str):
    """Refuse de continuer si l'e-mail existe déjà : sinon un compte PRÉEXISTANT pourrait être enregistré puis supprimé."""
    if _user_id_by_email(email) is not None:
        pytest.fail(f"L'e-mail {email} existe déjà en base : création refusée pour protéger les données existantes", pytrace=False)


def record_created_by_email(email: str) -> int | None:
    """Enregistre l'utilisateur créé par un test (e-mail unique généré par le test, vérifié neuf AVANT l'appel API)
    et les entreprises dont il est membre. À appeler dans un `finally` : couvre aussi une création validée en base
    dont la réponse HTTP aurait échoué. Ne fait rien si l'utilisateur n'a pas été créé."""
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
    """(modèle, condition) dans l'ordre de suppression compatible avec les clés étrangères (enfants d'abord)."""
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
    """Supprime, dans une seule transaction, uniquement les lignes liées aux identifiants enregistrés."""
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
    """Lignes encore présentes et liées aux identifiants enregistrés (doit être vide après le nettoyage)."""
    db = SessionLocal()
    try:
        counts = {m.__tablename__: db.scalar(select(func.count()).select_from(m).where(c)) for m, c in _created_filters(company_ids, user_ids, audit_ids)}
    finally:
        db.close()
    return {k: v for k, v in counts.items() if v}


@pytest.fixture(scope="module", autouse=True)
def isolated_spike_data(client):
    """Garde-fou avant toute insertion + nettoyage garanti en fin de module (même après un échec)."""
    assert_test_database()
    yield
    ids = {k: set(v) for k, v in CREATED.items()}
    deleted = purge_created(ids["companies"], ids["users"], ids["audit_logs"])
    left = remaining_created(ids["companies"], ids["users"], ids["audit_logs"])
    for v in CREATED.values():
        v.clear()
    print(f"\n[test_api_spikes] nettoyage : {len(ids['companies'])} entreprises, {len(ids['users'])} utilisateurs ; "
          f"lignes supprimées = { {k: v for k, v in deleted.items() if v} }")
    assert not left, f"Nettoyage incomplet, lignes restantes : {left}"


# --------------------------------------------------------------------------- helpers

def new_company(client, tag: str):
    """Inscrit une entreprise (fixture/convention conftest.register) et renvoie (headers, company_id).

    Les identifiants exacts de l'entreprise et de son propriétaire sont enregistrés dans un `finally`, directement
    depuis la base : même si l'inscription échoue après avoir été validée, rien ne peut fuir.
    """
    assert_test_database()
    email = f"{tag}-{uuid.uuid4().hex[:8]}@spikes.ma"
    assert_email_is_new(email)
    try:
        h = register(client, f"Spikes {tag}", email)
    finally:
        uid = record_created_by_email(email)
    db = SessionLocal()
    try:
        company_id = db.scalar(select(CompanyMember.company_id).where(CompanyMember.user_id == uid))
    finally:
        db.close()
    assert company_id in CREATED["companies"]
    return h, company_id


def seed(company_id: int, rows=(), start: datetime = SPIKE_START, *, undated: int = 0, undated_unanalyzed: int = 0,
         unanalyzed_at: datetime | None = None, unanalyzed: int = 0, extra: tuple = ()):
    """Insère des feedbacks déjà analysés.

    rows       : [(n, negatives), ...] un élément par jour consécutif à partir de `start` (minuit UTC)
    undated    : feedbacks ANALYSÉS sans feedback_date (négatifs)
    undated_unanalyzed : feedbacks sans date ET sans AnalysisResult
    unanalyzed : feedbacks datés à `unanalyzed_at`, négatifs mais SANS AnalysisResult (statut pending)
    extra      : [(datetime, label), ...] feedbacks analysés supplémentaires
    """
    assert_test_database()
    assert company_id in CREATED["companies"], "seed() n'écrit que dans une entreprise créée par ce module"
    db = SessionLocal()
    try:
        sid = {s.label: s.id for s in db.scalars(select(Sentiment))}
        prefix = uuid.uuid4().hex
        counter = iter(range(10**9))

        def fb(when, label=None):
            k = next(counter)
            f = Feedback(company_id=company_id, original_text=f"avis synthétique {k}", text_hash=f"{prefix}-{k}", feedback_date=when,
                         source="manual", status="analyzed" if label else "pending")
            if label:
                f.result = AnalysisResult(company_id=company_id, sentiment_id=sid[label], confidence=0.9, scores={label: 0.9})
            db.add(f)

        for i, (n, x) in enumerate(rows):
            day = start + timedelta(days=i)
            for j in range(n):
                fb(day, "negative" if j < x else ("neutral" if j % 2 else "positive"))
        for _ in range(undated):
            fb(None, "negative")
        for _ in range(undated_unanalyzed):
            fb(None)
        for _ in range(unanalyzed):
            fb(unanalyzed_at)
        for when, label in extra:
            fb(when, label)
        db.commit()
    finally:
        db.close()


def set_company_settings(company_id: int, settings):
    assert_test_database()
    assert company_id in CREATED["companies"], "set_company_settings() ne modifie qu'une entreprise créée par ce module"
    db = SessionLocal()
    try:
        db.get(Company, company_id).settings = settings
        db.commit()
    finally:
        db.close()


def get_report(client, headers, **params):
    r = client.get(URL, headers=headers, params=params)
    assert r.status_code == 200, r.text
    return r.json()


def exact_sf(k: int, n: int, p: Fraction) -> float:
    """P(X ≥ k), X ~ Binomiale(n, p), en arithmétique rationnelle exacte (référence indépendante, sans scipy)."""
    return float(sum(Fraction(math.comb(n, i)) * p ** i * (1 - p) ** (n - i) for i in range(k, n + 1)))


def by_date(report):
    return {r["date"]: r for r in report["series"]}


# --------------------------------------------------------------------------- fixtures (portée module : lecture seule)

@pytest.fixture(scope="module")
def spike_co(client):
    """Entreprise avec un pic net, un avis à 23 h 30 UTC le dernier jour et des feedbacks à exclure."""
    h, cid = new_company(client, "pic")
    seed(cid, SPIKE_ROWS,
         undated=3,                                                   # analysés mais sans date → excluded_without_date
         undated_unanalyzed=2,                                        # ni date ni analyse → ignorés partout
         unanalyzed_at=datetime(2026, 9, 5, 12, 0, tzinfo=UTC), unanalyzed=5,  # le jour du pic, sans AnalysisResult
         extra=((datetime(2026, 9, 9, 23, 30, tzinfo=UTC), "positive"),))
    return h, cid


@pytest.fixture(scope="module")
def stable_co(client):
    """Entreprise au taux de négatifs constant (20 %) sur 130 jours."""
    h, cid = new_company(client, "stable")
    start = datetime(2026, 5, 1, tzinfo=UTC)
    seed(cid, [(10, 2)] * 130, start)
    return h, cid, (start + timedelta(days=129)).date()


# =========================================================================== 1. Authentification

class TestAuth:
    def test_401_without_token(self, client):
        assert client.get(URL).status_code == 401

    def test_401_with_invalid_token(self, client):
        assert client.get(URL, headers={"Authorization": "Bearer pas-un-jeton"}).status_code == 401

    def test_owner_and_analyst_are_allowed(self, client):
        h, _ = new_company(client, "auth")
        assert client.get(URL, headers=h).status_code == 200
        email = f"analyste-{uuid.uuid4().hex[:8]}@spikes.ma"
        assert_email_is_new(email)
        try:
            r = client.post("/api/v1/companies/members", headers=h,
                            json={"email": email, "full_name": "Ana Lyst", "role": "analyst", "password": "Passw0rd123"})
        finally:
            record_created_by_email(email)                              # analyste enregistré, même si la réponse échoue
        assert r.status_code == 201, r.text
        token = client.post("/api/v1/auth/login", json={"email": email, "password": "Passw0rd123"}).json()["token"]
        assert client.get(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 200

    def test_superadmin_has_no_company_context(self, client):
        # Le super-admin est un compte PRÉEXISTANT : on ne le supprime pas. On restaure son last_login et on
        # n'enregistre pour suppression que les lignes d'audit créées par cette connexion (identifiants exacts).
        db = SessionLocal()
        try:
            admin = db.scalar(select(User).where(User.email == "admin@test.ma"))
            admin_id, last_login_before = admin.id, admin.last_login
            max_audit_before = db.scalar(select(func.max(AuditLog.id))) or 0
        finally:
            db.close()
        try:
            token = client.post("/api/v1/auth/login", json={"email": "admin@test.ma", "password": "AdminPass123"}).json()["token"]
            assert client.get(URL, headers={"Authorization": f"Bearer {token}"}).status_code == 403
        finally:
            db = SessionLocal()
            try:
                CREATED["audit_logs"].update(db.scalars(select(AuditLog.id).where(AuditLog.id > max_audit_before, AuditLog.user_id == admin_id)))
                db.get(User, admin_id).last_login = last_login_before
                db.commit()
            finally:
                db.close()


# =========================================================================== 2. Rapport vide

class TestEmptyReport:
    def test_company_without_any_feedback(self, client):
        h, _ = new_company(client, "vide")
        body = get_report(client, h)
        assert set(body) == REPORT_KEYS
        assert set(body["window"]) == WINDOW_KEYS
        assert body["series"] == [] and body["spikes"] == [] and body["episodes"] == []
        assert body["excluded_without_date"] == 0
        assert body["window"] == {"days": 90, "granularity": "day", "anchor": "latest_feedback_date",
                                  "latest_feedback_date": None, "start": None, "end": None, "history_start": None}
        assert body["params"]["alert_z"] == 2.0 and body["params"]["granularity"] == "day"

    def test_company_with_only_undated_feedbacks(self, client):
        h, cid = new_company(client, "sansdate")
        seed(cid, undated=4, undated_unanalyzed=1)
        body = get_report(client, h, granularity="week", days=30)
        assert body["series"] == [] and body["spikes"] == [] and body["episodes"] == []
        assert body["excluded_without_date"] == 4                    # seuls les avis analysés sont comptés
        assert body["window"]["start"] is None and body["window"]["granularity"] == "week" and body["window"]["days"] == 30


# =========================================================================== 3. Détection

class TestDetection:
    def test_stable_rate_produces_no_spike(self, client, stable_co):
        h, _, _ = stable_co
        body = get_report(client, h)
        assert body["spikes"] == [] and body["episodes"] == []
        assert {r["status"] for r in body["series"]} == {"normal"}
        assert all((r["n"], r["negatives"], r["rate"]) == (10, 2, 0.2) for r in body["series"])

    def test_clear_spike_is_detected(self, client, spike_co):
        h, _ = spike_co
        body = get_report(client, h, days=30)
        assert [s["date"] for s in body["spikes"]] == [SPIKE_DAY]
        s = body["spikes"][0]
        assert (s["n"], s["negatives"], s["rate"], s["status"], s["severity"]) == (20, 14, 0.7, "spike", "high")
        assert s["checks"] == {"min_negatives": True, "min_delta": True, "significant": True}
        assert body["episodes"] == [{"start": SPIKE_DAY, "end": SPIKE_DAY, "periods": 1, "n": 20, "negatives": 14, "rate": 0.7,
                                     "peak_date": SPIKE_DAY, "peak_rate": 0.7, "peak_p_value": s["p_value"], "severity": "high"}]
        # Aucune autre période n'est un pic : le reste de l'historique est stable.
        assert {r["status"] for r in body["series"] if r["date"] != SPIKE_DAY} <= {"normal"}

    def test_baseline_counts_and_exact_p_value(self, client, spike_co):
        h, _ = spike_co
        s = by_date(get_report(client, h, days=30))[SPIKE_DAY]
        # Référence = les 28 jours précédents (08/08 → 04/09), jour testé exclu.
        assert (s["baseline_n"], s["baseline_negatives"], s["baseline_periods"], s["baseline_active_days"]) == (280, 56, 28, 28)
        p0 = Fraction(565, 2810)                                       # (56 + ½) / (280 + 1)
        assert s["baseline_rate"] == pytest.approx(float(p0), abs=1e-4)
        assert s["p_value"] == pytest.approx(exact_sf(14, 20, p0), rel=1e-9)
        assert s["alpha"] == pytest.approx(0.022750131948179195, rel=1e-12)
        assert s["p_value"] < s["alpha"] / 10

    def test_day_after_spike_excludes_it_from_baseline(self, client, spike_co):
        h, _ = spike_co
        nxt = by_date(get_report(client, h, days=30))["2026-09-06"]
        assert (nxt["baseline_n"], nxt["baseline_periods"], nxt["status"]) == (270, 27, "normal")

    def test_feedback_at_2330_utc_on_last_day_is_included(self, client, spike_co):
        h, _ = spike_co
        body = get_report(client, h, days=30)
        last = body["series"][-1]
        assert last["date"] == SPIKE_ANCHOR.isoformat()
        assert (last["n"], last["negatives"]) == (11, 2)                # 10 avis à minuit + 1 avis positif à 23 h 30
        assert body["window"]["latest_feedback_date"] == "2026-09-09T23:30:00+00:00"


# =========================================================================== 4. Exclusions

class TestExclusions:
    def test_undated_analyzed_feedbacks_are_counted_as_excluded(self, client, spike_co):
        h, _ = spike_co
        assert get_report(client, h)["excluded_without_date"] == 3   # les 2 non datés ET non analysés ne comptent pas

    def test_undated_feedbacks_are_not_in_series(self, client, spike_co):
        h, _ = spike_co
        body = get_report(client, h, days=365)
        assert sum(r["n"] for r in body["series"]) == sum(n for n, _ in SPIKE_ROWS) + 1   # 420 datés + avis de 23 h 30

    def test_feedbacks_without_analysis_result_are_ignored(self, client, spike_co):
        h, _ = spike_co
        s = by_date(get_report(client, h, days=30))[SPIKE_DAY]
        assert (s["n"], s["negatives"]) == (20, 14)                    # les 5 avis « pending » du 05/09 sont absents


# =========================================================================== 5. Isolation multi-entreprise

@pytest.fixture(scope="module")
def other_co(client):
    """Entreprise B : 10 jours en mars 2026 (6 avis/jour, 1 négatif) + 1 avis analysé sans date."""
    h, cid = new_company(client, "autre")
    seed(cid, [(6, 1)] * 10, datetime(2026, 3, 1, tzinfo=UTC), undated=1)
    return h, cid


class TestIsolation:
    @staticmethod
    def _assert_only_b_data(body):
        assert body["window"]["latest_feedback_date"] == "2026-03-10T00:00:00+00:00"
        assert body["excluded_without_date"] == 1
        assert body["spikes"] == [] and body["episodes"] == []
        assert all(r["date"].startswith("2026-03") for r in body["series"])
        assert sum(r["n"] for r in body["series"]) == 60

    def test_b_never_sees_a(self, client, spike_co, other_co):
        hb, _ = other_co
        self._assert_only_b_data(get_report(client, hb, days=365))

    def test_client_company_id_parameter_cannot_bypass_isolation(self, client, spike_co, other_co):
        _, cid_a = spike_co
        hb, _ = other_co
        for params in ({"company_id": cid_a}, {"company_id": cid_a, "days": 365}, {"company": cid_a, "days": 365}):
            self._assert_only_b_data(get_report(client, hb, **{"days": 365, **params}))

    def test_a_keeps_its_own_data_even_when_naming_b(self, client, spike_co, other_co):
        ha, _ = spike_co
        _, cid_b = other_co
        body = get_report(client, ha, company_id=cid_b, days=30)
        assert [s["date"] for s in body["spikes"]] == [SPIKE_DAY] and body["excluded_without_date"] == 3


# =========================================================================== 6. Paramètres

class TestParams:
    def test_default_days_and_granularity(self, client, spike_co):
        h, _ = spike_co
        body = get_report(client, h)
        assert body["window"]["days"] == 90 and body["window"]["granularity"] == "day" and body["params"]["granularity"] == "day"

    @pytest.mark.parametrize("days", [7, 365])
    def test_days_bounds_are_accepted(self, client, stable_co, days):
        h, _, _ = stable_co
        body = get_report(client, h, days=days)
        assert body["window"]["days"] == days
        assert len(body["series"]) == min(days, 130)                   # 130 jours de données au total

    @pytest.mark.parametrize("params", [{"days": 6}, {"days": 366}, {"days": 0}, {"days": "abc"},
                                        {"granularity": "month"}, {"granularity": "Day"}, {"granularity": ""}])
    def test_invalid_parameters_are_rejected(self, client, spike_co, params):
        h, _ = spike_co
        assert client.get(URL, headers=h, params=params).status_code == 422

    def test_day_and_week_granularities(self, client, spike_co):
        h, _ = spike_co
        day = get_report(client, h, days=30, granularity="day")
        week = get_report(client, h, days=30, granularity="week")
        assert all(r["date"] == r["period_end"] for r in day["series"])
        assert week["params"]["granularity"] == "week" and week["window"]["granularity"] == "week"
        assert all(date.fromisoformat(r["date"]).weekday() == 0 for r in week["series"])

    def test_alert_z_read_from_company_settings(self, client):
        h, cid = new_company(client, "alertz")
        seed(cid, [(10, 2)] * 30 + [(10, 6)])                           # p-value du dernier jour ≈ 0,0064
        assert get_report(client, h)["spikes"][0]["date"] == "2026-08-31"
        assert client.put("/api/v1/companies/settings", headers=h, json={"alert_z": 3.0}).status_code == 200
        body = get_report(client, h)
        assert body["params"]["alert_z"] == 3.0
        assert body["params"]["alpha"] == pytest.approx(0.0013498980316301035, rel=1e-9)
        assert body["spikes"] == [] and body["series"][-1]["checks"]["significant"] is False

    @pytest.mark.parametrize("settings", [None, {}, {"languages": ["french"]}, {"alert_z": None}, {"alert_z": "abc"},
                                          {"alert_z": "inf"}, {"alert_z": 0}, {"alert_z": -2}, {"alert_z": True},
                                          {"alert_z": [3]}, ["pas", "un", "dict"]])
    def test_alert_z_defaults_to_2_when_absent_or_invalid(self, client, settings):
        h, cid = new_company(client, "defaultz")
        set_company_settings(cid, settings)
        body = get_report(client, h)
        assert body["params"]["alert_z"] == 2.0
        assert body["params"]["alpha"] == pytest.approx(0.022750131948179195, rel=1e-12)


# =========================================================================== 7. Fenêtre temporelle

class TestWindow:
    def test_latest_feedback_date_is_the_anchor(self, client, spike_co):
        h, _ = spike_co
        w = get_report(client, h)["window"]
        assert w["anchor"] == "latest_feedback_date"
        assert w["end"] == SPIKE_ANCHOR.isoformat()
        assert w["latest_feedback_date"] == "2026-09-09T23:30:00+00:00"

    def test_default_window_is_90_days_with_28_day_history(self, client, stable_co):
        h, _, anchor = stable_co
        body = get_report(client, h)
        w = body["window"]
        start = anchor - timedelta(days=89)
        assert (w["start"], w["end"]) == (start.isoformat(), anchor.isoformat())
        assert w["history_start"] == (start - timedelta(days=28 + 6)).isoformat()
        assert len(body["series"]) == 90
        assert (body["series"][0]["date"], body["series"][-1]["date"]) == (start.isoformat(), anchor.isoformat())
        # Le premier jour affiché dispose déjà d'une référence complète, chargée avant la période demandée.
        first = body["series"][0]
        assert (first["baseline_periods"], first["baseline_n"], first["baseline_active_days"], first["status"]) == (28, 280, 28, "normal")

    def test_series_starts_at_first_data_when_window_is_larger(self, client, spike_co):
        h, _ = spike_co
        body = get_report(client, h)                                   # 90 jours demandés, 40 jours de données
        assert body["window"]["start"] == (SPIKE_ANCHOR - timedelta(days=89)).isoformat()
        assert body["series"][0]["date"] == "2026-08-01" and len(body["series"]) == 40
        assert body["series"][0]["status"] == "insufficient_baseline"

    def test_iso_week_alignment(self, client, stable_co):
        h, _, anchor = stable_co
        body = get_report(client, h, granularity="week")
        start = anchor - timedelta(days=89)
        monday = start - timedelta(days=start.weekday())
        series = body["series"]
        assert series[0]["date"] == monday.isoformat()                 # semaine ISO contenant le début de fenêtre
        assert all(date.fromisoformat(r["date"]).weekday() == 0 for r in series)
        assert all(date.fromisoformat(r["period_end"]) - date.fromisoformat(r["date"]) == timedelta(days=6) for r in series)
        assert series[-1]["date"] == (anchor - timedelta(days=anchor.weekday())).isoformat()
        # Les 6 jours de marge suffisent : la première semaine a ses 4 semaines (28 jours) de référence complètes.
        assert (series[0]["baseline_periods"], series[0]["baseline_n"], series[0]["baseline_active_days"]) == (4, 280, 28)
        full_weeks = [r for r in series if r["active_days"] == 7]
        assert full_weeks and all((r["n"], r["status"]) == (70, "normal") for r in full_weeks)


# =========================================================================== 8. Pas de recalcul NLP

def test_endpoint_never_calls_nlp_models(client, spike_co, monkeypatch):
    from app.nlp.model_loader import loader

    def boom(*args, **kwargs):
        raise AssertionError("Le modèle NLP ne doit pas être appelé par /dashboard/spikes")

    for name in ("sentiment", "absa", "language_detector"):
        monkeypatch.setattr(loader.registry, name, boom)
    monkeypatch.setattr("app.nlp.preprocessing.text_normalizer.preprocess", boom)
    h, _ = spike_co
    for params in ({}, {"granularity": "week"}, {"days": 7}):
        assert client.get(URL, headers=h, params=params).status_code == 200
    assert [s["date"] for s in get_report(client, h, days=30)["spikes"]] == [SPIKE_DAY]
