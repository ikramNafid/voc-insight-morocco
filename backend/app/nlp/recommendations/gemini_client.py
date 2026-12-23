"""Client Gemini (seul module qui importe `google.genai`).

Garanties (voir l'analyse technique validée) :

* Aucune base de données ici : ce module reçoit une chaîne (prompt) et renvoie une chaîne (JSON brut).
  Il n'importe ni SQLAlchemy ni les modèles ; un test le vérifie.
* Plafond strict de la phase Gemini : TOTAL_BUDGET_SECONDS = CALL_BUDGET (essais + attentes) + CLOSE_BUDGET
  (fermeture des connexions). Chaque essai a SON PROPRE `asyncio.timeout` et une date limite globale est
  vérifiée avant chaque nouvel essai ; les nouvelles tentatives du SDK sont désactivées (`retry_options=None`).
* Annulation réelle : l'appel asynchrone est annulé à l'expiration, httpx ferme la connexion ; rien ne continue
  en arrière-plan. La boucle d'événements est privée et fermée SANS attendre son pool de threads (pas
  d'`asyncio.run()`, qui attendrait une résolution DNS bloquée : sans limite en 3.11, jusqu'à 300 s en 3.12+).
* Ressources : client httpx fourni par l'application et fermé par nous ; client SDK fermé (`aio.aclose()` ne
  ferme pas un client httpx fourni, et `close()` ferme le client synchrone créé automatiquement par le SDK).
* Concurrence : sémaphore global borné, pris sans attente (saturé → `LLMUnavailable` immédiat), libéré dans
  un `finally`.
* Secrets : la clé n'apparaît ni dans `repr`, ni dans les exceptions, ni dans les journaux.
"""
from __future__ import annotations

import asyncio
import logging
import random
import threading
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from typing import Protocol

from app.nlp.recommendations.llm_schemas import (GeminiOutput, LLMAuthError, LLMError, LLMInvalidResponse, LLMNotConfigured,
                                                 LLMTimeout, LLMUnavailable)

log = logging.getLogger("voc.llm")

TOTAL_BUDGET_SECONDS = 45.0
CLOSE_BUDGET_SECONDS = 2.0
CALL_BUDGET_SECONDS = TOTAL_BUDGET_SECONDS - CLOSE_BUDGET_SECONDS
MIN_ATTEMPT_SECONDS = 5.0          # pas de nouvel essai s'il reste moins que cela
RETRY_INITIAL_DELAY = 1.0
RETRY_MAX_DELAY = 2.0
RETRY_JITTER = 1.0
RETRYABLE_STATUS = frozenset({408, 429, 500, 502, 503, 504})
MAX_CONCURRENT_CALLS = 4
MAX_OUTPUT_TOKENS = 4096

_SEMAPHORE = threading.BoundedSemaphore(MAX_CONCURRENT_CALLS)


class LLMClient(Protocol):
    model: str

    def generate(self, system: str, prompt: str) -> str: ...


@dataclass(frozen=True)
class GeminiConfig:
    api_key: str = field(repr=False)
    model: str
    timeout_seconds: float = 20
    max_retries: int = 1
    temperature: float = 0.3
    max_output_tokens: int = MAX_OUTPUT_TOKENS
    # Budgets internes (non configurables par variable d'environnement ; réduits uniquement par les tests)
    call_budget: float = CALL_BUDGET_SECONDS
    close_budget: float = CLOSE_BUDGET_SECONDS
    retry_initial_delay: float = RETRY_INITIAL_DELAY
    retry_max_delay: float = RETRY_MAX_DELAY
    retry_jitter: float = RETRY_JITTER
    min_attempt_seconds: float = MIN_ATTEMPT_SECONDS


def map_api_error(exc: Exception) -> tuple[LLMError, bool]:
    """Convertit une erreur du SDK en (erreur typée, nouvel essai autorisé). Jamais le message brut du fournisseur."""
    code = getattr(exc, "code", None)
    status = str(getattr(exc, "status", "") or "")
    if code in (401, 403) or (code == 400 and ("API_KEY" in status.upper() or "api key" in str(exc).lower())):
        return LLMAuthError(), False
    if code in RETRYABLE_STATUS:
        return LLMUnavailable(), True
    return LLMUnavailable(), False


def run_in_private_loop(coro):
    """Exécute `coro` dans une boucle d'événements privée au thread courant.

    Contrairement à `asyncio.run()`, la fermeture n'attend pas le pool de threads par défaut (résolution DNS) :
    `loop.close()` appelle `executor.shutdown(wait=False)`. Un thread de résolution DNS bloqué (1 au plus par
    boucle) se termine seul au délai du résolveur système ; il n'a accès à aucune ressource applicative.
    """
    loop = asyncio.new_event_loop()
    loop.set_default_executor(ThreadPoolExecutor(max_workers=1, thread_name_prefix="gemini-dns"))
    try:
        return loop.run_until_complete(coro)
    finally:
        try:
            pending = [t for t in asyncio.all_tasks(loop) if not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            loop.run_until_complete(loop.shutdown_asyncgens())
        finally:
            loop.close()


class GeminiClient:
    """Implémentation réelle. `_open`, `_attempt` et `_close` sont isolés pour être remplacés dans les tests."""

    def __init__(self, config: GeminiConfig):
        if not config.api_key or not config.model:
            raise LLMNotConfigured()
        self.config = config
        self.model = config.model

    def __repr__(self) -> str:
        return f"GeminiClient(model={self.model!r})"

    # ------------------------------------------------------------------ API publique (synchrone)
    def generate(self, system: str, prompt: str) -> str:
        if not _SEMAPHORE.acquire(blocking=False):
            log.warning("Gemini : capacité saturée (%s appels simultanés)", MAX_CONCURRENT_CALLS)
            raise LLMUnavailable("capacité saturée")
        try:
            return run_in_private_loop(self._generate_async(system, prompt))
        finally:
            _SEMAPHORE.release()

    # ------------------------------------------------------------------ cœur asynchrone
    async def _generate_async(self, system: str, prompt: str) -> str:
        cfg = self.config
        loop = asyncio.get_running_loop()
        deadline = loop.time() + cfg.call_budget
        resources = None
        try:
            resources = await self._open()
            attempt = 0
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise LLMTimeout()
                try:
                    async with asyncio.timeout(min(cfg.timeout_seconds, remaining)):
                        return await self._attempt(resources, system, prompt)
                except TimeoutError:
                    error, retryable = LLMTimeout(), True
                except LLMError:
                    raise
                except Exception as exc:  # erreurs du SDK / réseau
                    error, retryable = self._classify(exc)
                attempt += 1
                if not retryable or attempt > cfg.max_retries:
                    raise error
                delay = min(cfg.retry_max_delay, cfg.retry_initial_delay * (2 ** (attempt - 1)) + random.uniform(0, cfg.retry_jitter))
                if loop.time() + delay + cfg.min_attempt_seconds > deadline:
                    raise error
                log.info("Gemini : nouvel essai %s/%s dans %.1fs (%s)", attempt, cfg.max_retries, delay, error.reason)
                await asyncio.sleep(delay)
        finally:
            if resources is not None:
                await self._close_bounded(resources)

    def _classify(self, exc: Exception) -> tuple[LLMError, bool]:
        import httpx
        from google.genai import errors
        if isinstance(exc, errors.APIError):
            mapped, retryable = map_api_error(exc)
            log.warning("Gemini : erreur API code=%s", getattr(exc, "code", None))
            return mapped, retryable
        if isinstance(exc, httpx.TimeoutException):
            return LLMTimeout(), True
        if isinstance(exc, (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadError, httpx.WriteError)):
            return LLMUnavailable(), True
        log.warning("Gemini : erreur inattendue %s", type(exc).__name__)
        return LLMUnavailable(), False

    async def _close_bounded(self, resources) -> None:
        try:
            async with asyncio.timeout(self.config.close_budget):
                await self._close(resources)
        except Exception as exc:  # la fermeture ne doit jamais masquer le résultat ni bloquer (TimeoutError inclus)
            log.warning("Gemini : fermeture des ressources incomplète (%s)", type(exc).__name__)

    # ------------------------------------------------------------------ points d'extension (remplacés en test)
    async def _open(self):
        import httpx
        from google import genai
        from google.genai import types
        http = httpx.AsyncClient(limits=httpx.Limits(max_connections=1, max_keepalive_connections=0))
        try:
            client = genai.Client(api_key=self.config.api_key, http_options=types.HttpOptions(
                timeout=int(self.config.timeout_seconds * 1000),   # indispensable : sinon aucun délai côté httpx
                retry_options=None,                                # nouvelles tentatives gérées ici
                httpx_async_client=http))
        except Exception:
            await http.aclose()
            log.warning("Gemini : initialisation du client impossible")
            raise LLMUnavailable() from None
        return {"client": client, "http": http}

    async def _attempt(self, resources, system: str, prompt: str) -> str:
        from google.genai import types
        response = await resources["client"].aio.models.generate_content(
            model=self.model, contents=prompt,
            config=types.GenerateContentConfig(system_instruction=system, response_mime_type="application/json",
                                               response_schema=GeminiOutput, temperature=self.config.temperature,
                                               max_output_tokens=self.config.max_output_tokens))
        text = getattr(response, "text", None)
        if not text:
            raise LLMInvalidResponse("réponse vide")
        return text

    async def _close(self, resources) -> None:
        client, http = resources["client"], resources["http"]
        try:
            await client.aio.aclose()      # ne ferme PAS le client httpx fourni (choix du SDK)
        finally:
            try:
                client.close()             # client httpx synchrone créé automatiquement par le SDK
            finally:
                await http.aclose()        # notre client httpx asynchrone


def build_llm_client(settings) -> LLMClient | None:
    """Client réel si la génération est activée ET configurée, sinon None (repli « llm_disabled »)."""
    key = settings.GEMINI_API_KEY.get_secret_value() if hasattr(settings.GEMINI_API_KEY, "get_secret_value") else settings.GEMINI_API_KEY
    if not settings.LLM_RECOMMENDATIONS_ENABLED or not key or not settings.GEMINI_MODEL.strip():
        return None
    return GeminiClient(GeminiConfig(api_key=key, model=settings.GEMINI_MODEL.strip(), timeout_seconds=settings.GEMINI_TIMEOUT_SECONDS,
                                     max_retries=settings.GEMINI_MAX_RETRIES, temperature=settings.GEMINI_TEMPERATURE))
