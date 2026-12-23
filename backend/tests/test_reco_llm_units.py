"""Tests unitaires du moteur de recommandations Gemini (sans base de données ni réseau).

Couvre : prompt (aucun texte client, aucun identifiant interne), validation stricte des réponses, sélection
déterministe sans changement de priorité, correspondance des erreurs du SDK, plafond de temps et annulation réelle,
nouvelles tentatives bornées, fermeture des ressources (y compris avec le vrai SDK, hors réseau), boucle privée qui
n'attend pas un thread bloqué, sémaphore global, absence de secret dans repr/exceptions/journaux.
"""
import ast
import asyncio
import json
import logging
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.nlp.recommendations import gemini_client as gc
from app.nlp.recommendations.gemini_client import GeminiClient, GeminiConfig, build_llm_client, map_api_error, run_in_private_loop
from app.nlp.recommendations.llm_schemas import (LLMAuthError, LLMError, LLMInvalidResponse, LLMNotConfigured, LLMTimeout, LLMUnavailable,
                                                 parse_and_validate, validate_item)
from app.nlp.recommendations.prompt_builder import PROMPT_VERSION, Issue, build_prompt, context_payload
from app.services.recommendation_generation import select_issues

SECRET = "AIza-TEST-SECRET-0123456789"


class BaseBoom(BaseException):
    """Erreur grave hors `Exception` (le sémaphore et les ressources doivent quand même être libérés)."""


def good_item(issue_id=1, **over):
    item = {"issue_id": issue_id, "title": "Réduire les délais de livraison", "action": "Renégocier les créneaux avec le transporteur.",
            "steps": ["Analyser les retards par zone", "Mettre en place un suivi proactif"], "kpi": "Délai moyen de livraison",
            "owner": "Responsable logistique", "horizon": "1 mois"}
    item.update(over)
    return item


def raw(*items):
    return json.dumps({"recommendations": list(items)}, ensure_ascii=False)


# --------------------------------------------------------------------------- prompt

class TestPrompt:
    def test_only_aggregated_stats_no_customer_text_no_internal_ids(self):
        customer = "Le livreur était très impoli, jamais je ne recommanderai"
        ev = {"mentions": 40, "negative_ratio": 0.55, "positive_ratio": 0.2, "previous_negative_ratio": 0.3, "delta_negative": 0.25,
              "excerpt": customer, "examples": [customer], "company_id": 987654}
        p = build_prompt([Issue(1, "Livraison", "alert", "high", ev)], context_payload("Retail", ["Thé", "Café"]))
        assert customer not in p and "987654" not in p and "excerpt" not in p and "examples" not in p
        data = json.loads(p.split("DONNÉES:\n", 1)[1])
        assert data["prompt_version"] == PROMPT_VERSION
        assert data["issues"] == [{"issue_id": 1, "aspect": "Livraison", "kind": "alert", "priority": "high",
                                   "stats": {"mentions": 40, "negative_ratio": 0.55, "positive_ratio": 0.2, "previous_negative_ratio": 0.3,
                                             "delta_negative": 0.25}}]
        assert data["context"] == {"sector": "Retail", "products": ["Thé", "Café"]}

    def test_topics_only_when_explicitly_given_and_spike_is_global_context(self):
        ctx = context_payload("Retail", None, {"date": "2026-09-05", "rate": 0.7, "baseline_rate": 0.2, "severity": "high", "delta": 0.5})
        assert "topics" not in ctx and ctx["products"] == []
        assert ctx["recent_negative_spike"] == {"scope": "global", "date": "2026-09-05", "rate": 0.7, "baseline_rate": 0.2, "severity": "high"}
        ctx2 = context_payload(None, None, None, [{"label": "retard colis", "keywords": ["retard", "colis"], "size": 12, "negative_ratio": 0.8}])
        assert ctx2["topics"][0]["keywords"] == ["retard", "colis"]

    def test_labels_are_truncated_and_non_text_ignored(self):
        ctx = context_payload("x" * 500, ["p" * 200, 42, None, "  "] + ["q"] * 20)
        assert len(ctx["sector"]) == 60 and ctx["products"][0] == "p" * 60 and len(ctx["products"]) <= 10


# --------------------------------------------------------------------------- validation

class TestValidation:
    def test_valid_response(self):
        rep = parse_and_validate(raw(good_item(1), good_item(2, horizon="immédiat")), {1, 2})
        assert set(rep.valid) == {1, 2} and not rep.rejected and rep.valid[2]["horizon"] == "immédiat"

    @pytest.mark.parametrize("payload", [None, "", "   ", "pas du json", "[]", '{"recommendations": {}}', '{"autre": []}', "42"])
    def test_unusable_response_raises(self, payload):
        with pytest.raises(LLMInvalidResponse):
            parse_and_validate(payload, {1})

    def test_unknown_and_duplicate_ids_are_ignored(self):
        rep = parse_and_validate(raw(good_item(1), good_item(1, title="Autre"), good_item(99), good_item(True), "x"), {1})
        assert set(rep.valid) == {1} and rep.valid[1]["title"] == "Réduire les délais de livraison" and rep.ignored_unknown == 3

    def test_no_valid_item_means_invalid_response(self):
        with pytest.raises(LLMInvalidResponse):
            parse_and_validate(raw(good_item(99)), {1})
        with pytest.raises(LLMInvalidResponse):
            parse_and_validate(raw(good_item(1, title="")), {1})

    @pytest.mark.parametrize("over,reason", [
        ({"title": ""}, "title_empty"), ({"title": "   "}, "title_empty"), ({"title": "t" * 121}, "title_too_long"),
        ({"action": "a" * 601}, "action_too_long"), ({"action": "Baisser de 20% les prix"}, "action_percentage"),
        ({"action": "Voir https://exemple.ma"}, "action_url"), ({"action": "Voir www.exemple.ma"}, "action_url"),
        ({"title": "<b>Gras</b>"}, "title_html"), ({"steps": []}, "steps_count"), ({"steps": ["a"] * 6}, "steps_count"),
        ({"steps": "une étape"}, "steps_count"), ({"steps": ["s" * 201]}, "step_too_long"), ({"steps": [3]}, "step_not_text"),
        ({"kpi": "k" * 151}, "kpi_too_long"), ({"owner": "o" * 61}, "owner_too_long"), ({"horizon": "6 mois"}, "horizon_invalid"),
        ({"horizon": None}, "horizon_invalid"), ({"title": None}, "title_not_text"),
    ])
    def test_invalid_item_is_rejected_with_reason(self, over, reason):
        with pytest.raises(ValueError, match=reason):
            validate_item(good_item(**over))
        rep = parse_and_validate(raw(good_item(1), good_item(2, **over)), {1, 2})
        assert set(rep.valid) == {1} and rep.rejected == {2: reason}

    def test_whitespace_is_normalised(self):
        assert validate_item(good_item(title="  Titre \n  propre  "))["title"] == "Titre propre"


# --------------------------------------------------------------------------- sélection (priorités inchangées)

def rule(i, kind, priority, neg, n):
    return SimpleNamespace(id=i, kind=kind, priority=priority, evidence={"negative_ratio": neg, "mentions": n})


class TestSelection:
    def test_deterministic_order_strengths_excluded_priorities_untouched(self):
        rows = [rule(1, "strength", "low", 0.0, 99), rule(2, "risk", "medium", 0.5, 10), rule(3, "alert", "high", 0.3, 50),
                rule(4, "risk", "high", 0.7, 10), rule(5, "risk", "medium", 0.5, 30)]
        before = [(r.id, r.priority) for r in rows]
        sel = select_issues(rows, 8)
        assert [r.id for r in sel] == [3, 4, 5, 2]          # high (0.3×50=15 > 0.7×10=7), puis medium (15 > 5)
        assert [(r.id, r.priority) for r in rows] == before
        assert [r.id for r in select_issues(rows, 2)] == [3, 4]
        assert select_issues([rule(1, "strength", "low", 0, 5)], 8) == []


# --------------------------------------------------------------------------- erreurs du SDK

class TestErrorMapping:
    @pytest.mark.parametrize("code,cls,retry", [(401, LLMAuthError, False), (403, LLMAuthError, False), (404, LLMUnavailable, False),
                                                (400, LLMUnavailable, False), (408, LLMUnavailable, True), (429, LLMUnavailable, True),
                                                (500, LLMUnavailable, True), (503, LLMUnavailable, True), (504, LLMUnavailable, True)])
    def test_api_error_codes(self, code, cls, retry):
        from google.genai import errors
        mapped, retryable = map_api_error(errors.APIError(code, {"error": {"code": code, "message": f"boom {SECRET}", "status": "X"}}))
        assert isinstance(mapped, cls) and retryable is retry
        assert SECRET not in str(mapped)

    def test_invalid_api_key_400_is_auth(self):
        from google.genai import errors
        mapped, retryable = map_api_error(errors.APIError(400, {"error": {"code": 400, "message": "API key not valid", "status": "INVALID_ARGUMENT"}}))
        assert isinstance(mapped, LLMAuthError) and not retryable

    def test_reasons(self):
        assert [c.reason for c in (LLMNotConfigured, LLMAuthError, LLMUnavailable, LLMTimeout, LLMInvalidResponse)] == \
               ["llm_disabled", "llm_auth", "llm_unavailable", "llm_timeout", "llm_invalid_response"]


# --------------------------------------------------------------------------- client : temps, annulation, ressources

class FakeResources:
    def __init__(self):
        self.closed = False
        self.attempts = 0
        self.cancelled = 0
        self.finished = 0


class ScriptedClient(GeminiClient):
    """Vrai GeminiClient (boucle, délais, essais, fermeture) avec `_open/_attempt/_close` simulés (aucun réseau)."""

    def __init__(self, script, **cfg):
        base = dict(api_key=SECRET, model="gemini-test", timeout_seconds=1, max_retries=1, call_budget=2.0, close_budget=0.5,
                    retry_initial_delay=0.01, retry_max_delay=0.02, retry_jitter=0.0, min_attempt_seconds=0.05)
        base.update(cfg)
        super().__init__(GeminiConfig(**base))
        self.script = list(script)
        self.res = FakeResources()
        self.close_delay = 0.0

    async def _open(self):
        return self.res

    async def _attempt(self, res, system, prompt):
        res.attempts += 1
        step = self.script.pop(0) if self.script else "ok"
        try:
            if step == "hang":
                await asyncio.sleep(3600)
            if isinstance(step, BaseException):
                raise step
            return '{"recommendations": []}' if step == "ok" else step
        except asyncio.CancelledError:
            res.cancelled += 1
            raise
        finally:
            res.finished += 1

    async def _close(self, res):
        if self.close_delay:
            await asyncio.sleep(self.close_delay)
        res.closed = True


def api_error(code):
    from google.genai import errors
    return errors.APIError(code, {"error": {"code": code, "message": f"m {SECRET}", "status": "S"}})


def semaphore_fully_available() -> bool:
    got = [gc._SEMAPHORE.acquire(blocking=False) for _ in range(gc.MAX_CONCURRENT_CALLS)]
    for ok in got:
        if ok:
            gc._SEMAPHORE.release()
    return all(got)


class TestClientDeadlines:
    def test_success_closes_resources(self):
        c = ScriptedClient(["ok"])
        assert c.generate("s", "p") == '{"recommendations": []}'
        assert c.res.closed and c.res.attempts == 1 and semaphore_fully_available()

    def test_hang_is_cancelled_at_per_attempt_timeout_then_global_deadline(self):
        threads_before = threading.active_count()
        c = ScriptedClient(["hang"] * 5, timeout_seconds=0.3, call_budget=0.8, max_retries=2)
        t0 = time.monotonic()
        with pytest.raises(LLMTimeout):
            c.generate("s", "p")
        elapsed = time.monotonic() - t0
        assert elapsed < 0.8 + 0.5 + 0.5, elapsed               # plafond (essais) + fermeture + marge
        assert c.res.cancelled == c.res.attempts == c.res.finished >= 2   # chaque essai réellement annulé et terminé
        assert c.res.closed and semaphore_fully_available()
        time.sleep(0.05)
        assert threading.active_count() <= threads_before          # aucun thread laissé derrière

    def test_global_deadline_stops_retries(self):
        c = ScriptedClient(["hang", "hang", "hang"], timeout_seconds=1, call_budget=0.4, max_retries=2, min_attempt_seconds=0.3)
        t0 = time.monotonic()
        with pytest.raises(LLMTimeout):
            c.generate("s", "p")
        assert time.monotonic() - t0 < 1.0 and c.res.attempts == 1 and c.res.closed

    def test_retry_on_503_then_success(self):
        c = ScriptedClient([api_error(503), "ok"])
        assert c.generate("s", "p") == '{"recommendations": []}' and c.res.attempts == 2 and c.res.closed

    def test_retry_exhausted(self):
        c = ScriptedClient([api_error(429), api_error(503), "ok"], max_retries=1)
        with pytest.raises(LLMUnavailable):
            c.generate("s", "p")
        assert c.res.attempts == 2 and c.res.closed and semaphore_fully_available()

    def test_no_retry_when_max_retries_zero(self):
        c = ScriptedClient([api_error(503), "ok"], max_retries=0)
        with pytest.raises(LLMUnavailable):
            c.generate("s", "p")
        assert c.res.attempts == 1

    @pytest.mark.parametrize("code", [401, 403])
    def test_auth_error_not_retried(self, code):
        c = ScriptedClient([api_error(code), "ok"], max_retries=2)
        with pytest.raises(LLMAuthError) as ei:
            c.generate("s", "p")
        assert c.res.attempts == 1 and c.res.closed and SECRET not in str(ei.value)

    def test_unexpected_error_and_empty_response(self):
        c = ScriptedClient([RuntimeError(f"bug {SECRET}")])
        with pytest.raises(LLMUnavailable) as ei:
            c.generate("s", "p")
        assert SECRET not in str(ei.value) and c.res.closed and semaphore_fully_available()
        c2 = ScriptedClient([LLMInvalidResponse()])
        with pytest.raises(LLMInvalidResponse):
            c2.generate("s", "p")
        assert c2.res.attempts == 1 and c2.res.closed

    def test_httpx_transient_errors_are_retried(self):
        import httpx
        c = ScriptedClient([httpx.ConnectError("x"), httpx.ReadTimeout("x"), "ok"], max_retries=2)
        assert c.generate("s", "p") == '{"recommendations": []}' and c.res.attempts == 3

    def test_slow_close_is_bounded(self):
        c = ScriptedClient(["ok"], close_budget=0.2)
        c.close_delay = 5
        t0 = time.monotonic()
        assert c.generate("s", "p") == '{"recommendations": []}'      # le résultat n'est pas masqué
        assert time.monotonic() - t0 < 1.0 and not c.res.closed

    def test_default_budgets_respect_frontend_timeout(self):
        assert gc.TOTAL_BUDGET_SECONDS == 45 and gc.CALL_BUDGET_SECONDS + gc.CLOSE_BUDGET_SECONDS == 45
        assert gc.TOTAL_BUDGET_SECONDS < 60


class TestSemaphore:
    def test_saturated_semaphore_fails_fast_without_calling(self):
        held = [gc._SEMAPHORE.acquire(blocking=False) for _ in range(gc.MAX_CONCURRENT_CALLS)]
        try:
            assert all(held)
            c = ScriptedClient(["ok"])
            t0 = time.monotonic()
            with pytest.raises(LLMUnavailable):
                c.generate("s", "p")
            assert time.monotonic() - t0 < 0.2 and c.res.attempts == 0
        finally:
            for _ in held:
                gc._SEMAPHORE.release()
        assert semaphore_fully_available()

    @pytest.mark.parametrize("script,exc", [(["ok"], None), (["hang"] * 5, LLMTimeout), ([api_error(500)] * 3, LLMUnavailable),
                                            ([api_error(401)], LLMAuthError), ([], BaseBoom)])
    def test_released_in_every_case(self, script, exc):
        c = ScriptedClient(script, timeout_seconds=0.2, call_budget=0.5)
        if exc is BaseBoom:
            c._attempt = _raise_base  # BaseException hors Exception (erreur inattendue grave)
        if exc:
            with pytest.raises(exc):
                c.generate("s", "p")
        else:
            c.generate("s", "p")
        assert semaphore_fully_available()

    def test_concurrent_calls_are_capped(self):
        started, release = threading.Barrier(gc.MAX_CONCURRENT_CALLS + 1, timeout=5), threading.Event()

        class Blocking(ScriptedClient):
            async def _attempt(self, res, system, prompt):
                started.wait()
                while not release.is_set():
                    await asyncio.sleep(0.01)
                return "ok"

        clients = [Blocking([], timeout_seconds=5, call_budget=5) for _ in range(gc.MAX_CONCURRENT_CALLS)]
        threads = [threading.Thread(target=cl.generate, args=("s", "p")) for cl in clients]
        for t in threads:
            t.start()
        try:
            started.wait()
            extra = ScriptedClient(["ok"])
            with pytest.raises(LLMUnavailable):
                extra.generate("s", "p")
        finally:
            release.set()
            for t in threads:
                t.join(5)
        assert semaphore_fully_available()


async def _raise_base(*a, **k):
    raise BaseBoom()


class TestPrivateLoop:
    def test_close_does_not_wait_for_blocked_executor_thread(self):
        """Simule une résolution DNS bloquée (thread du pool par défaut) : l'appel annulé rend la main sans l'attendre,
        ce que `asyncio.run()` ne garantit pas (attente illimitée en 3.11, jusqu'à 300 s en 3.12+)."""
        gate = threading.Event()

        async def main():
            loop = asyncio.get_running_loop()
            async with asyncio.timeout(0.2):
                await loop.run_in_executor(None, gate.wait, 30)

        t0 = time.monotonic()
        with pytest.raises(TimeoutError):
            run_in_private_loop(main())
        assert time.monotonic() - t0 < 1.0
        gate.set()  # libère le thread simulé

    def test_returns_result_and_closes_loop(self):
        async def main():
            return 7
        assert run_in_private_loop(main()) == 7


class TestRealSdkWiringOffline:
    """Vrai SDK, sans aucun appel réseau : options transmises et fermeture des trois ressources."""

    def test_open_options_and_close_all(self):
        import httpx
        c = GeminiClient(GeminiConfig(api_key=SECRET, model="gemini-test", timeout_seconds=20))

        async def scenario():
            res = await c._open()
            api = res["client"]._api_client
            opts = api._http_options
            assert opts.timeout == 20000 and opts.retry_options is None
            assert api._async_httpx_client is res["http"] and isinstance(res["http"], httpx.AsyncClient)
            sync_http = api._httpx_client
            await c._close(res)
            return res["http"].is_closed, sync_http.is_closed

        assert run_in_private_loop(scenario()) == (True, True)

    def test_attempt_builds_expected_request(self):
        c = GeminiClient(GeminiConfig(api_key=SECRET, model="gemini-test", temperature=0.3))
        seen = {}

        class Models:
            async def generate_content(self, model, contents, config):
                seen.update(model=model, contents=contents, config=config)
                return SimpleNamespace(text='{"recommendations": []}')

        res = {"client": SimpleNamespace(aio=SimpleNamespace(models=Models()))}
        assert run_in_private_loop(c._attempt(res, "SYS", "PROMPT")) == '{"recommendations": []}'
        cfg = seen["config"]
        assert seen["model"] == "gemini-test" and seen["contents"] == "PROMPT" and cfg.system_instruction == "SYS"
        assert cfg.response_mime_type == "application/json" and cfg.temperature == 0.3 and cfg.max_output_tokens == gc.MAX_OUTPUT_TOKENS


class TestSecretsAndIsolation:
    def test_secret_never_in_repr_or_errors(self):
        cfg = GeminiConfig(api_key=SECRET, model="m")
        assert SECRET not in repr(cfg) and SECRET not in repr(GeminiClient(cfg))
        for cls in (LLMError, LLMNotConfigured, LLMAuthError, LLMUnavailable, LLMTimeout, LLMInvalidResponse):
            assert SECRET not in str(cls())

    def test_secret_not_logged_on_failures(self, caplog):
        caplog.set_level(logging.DEBUG)
        for script in ([api_error(401)], [api_error(503)] * 3, [RuntimeError(SECRET)]):
            with pytest.raises(LLMError):
                ScriptedClient(script).generate("s", "p")
        assert SECRET not in caplog.text

    def test_not_configured(self):
        with pytest.raises(LLMNotConfigured):
            GeminiClient(GeminiConfig(api_key="", model="m"))
        from pydantic import SecretStr
        s = SimpleNamespace(LLM_RECOMMENDATIONS_ENABLED=True, GEMINI_API_KEY=SecretStr(SECRET), GEMINI_MODEL=" ", GEMINI_TIMEOUT_SECONDS=20,
                            GEMINI_MAX_RETRIES=1, GEMINI_TEMPERATURE=0.3)
        assert build_llm_client(s) is None
        s.GEMINI_MODEL = "gemini-x"
        assert isinstance(build_llm_client(s), GeminiClient)
        s.LLM_RECOMMENDATIONS_ENABLED = False
        assert build_llm_client(s) is None

    def test_settings_hide_key_and_bound_values(self):
        from pydantic import ValidationError
        from app.core.config import Settings
        st = Settings(GEMINI_API_KEY=SECRET)
        assert SECRET not in repr(st) and SECRET not in str(st.model_dump())
        assert st.GEMINI_TIMEOUT_SECONDS == 20 and st.GEMINI_MAX_RETRIES == 1 and st.LLM_SEND_EXCERPTS is False
        for bad in ({"GEMINI_TIMEOUT_SECONDS": 26}, {"GEMINI_TIMEOUT_SECONDS": 0}, {"GEMINI_MAX_RETRIES": 3}, {"GEMINI_TEMPERATURE": 2}):
            with pytest.raises(ValidationError):
                Settings(**bad)

    def test_gemini_module_has_no_database_access(self):
        """Le module de l'appel Gemini n'importe ni SQLAlchemy, ni la session, ni les modèles."""
        for name in ("gemini_client.py", "llm_schemas.py", "prompt_builder.py"):
            tree = ast.parse((Path(gc.__file__).parent / name).read_text(encoding="utf-8"))
            mods = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)} | \
                   {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
            bad = {m for m in mods if m and (m.startswith("sqlalchemy") or m.startswith("app.core.db") or m.startswith("app.models")
                                             or m.startswith("app.services"))}
            assert not bad, (name, bad)

    def test_only_gemini_client_imports_google_genai(self):
        root = Path(gc.__file__).resolve().parents[2]
        users = sorted(str(p.relative_to(root)) for p in root.rglob("*.py") if "google.genai" in p.read_text(encoding="utf-8")
                       or "from google import genai" in p.read_text(encoding="utf-8"))
        assert users == [str(Path("nlp/recommendations/gemini_client.py"))]
