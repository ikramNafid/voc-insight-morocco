"""Génération des recommandations reformulées par Gemini (ajout seul, transactionnel).

Principes (plan validé) :

* Base : les recommandations À RÈGLES du run_id exact de la dernière analyse `completed` de l'entreprise
  (R = max(analysis_history.id)). Le NLP n'est jamais relancé : seules des lignes déjà en base sont lues.
* Gemini ne fait que rédiger : priorité, problème et statistiques sont copiés du moteur de règles. Les pics
  (portée globale) sont un contexte informatif uniquement.
* Ajout seul : une génération = un nouvel ensemble complet de lignes (copie de toutes les règles de R, texte Gemini
  quand il est valide). Aucune ligne n'est jamais modifiée ni supprimée.
* Atomicité : insertions + audit dans la même transaction, un seul commit, rollback sur toute exception.
* Échec Gemini : AUCUNE écriture ; la réponse renvoie les règles existantes (`rules_fallback`) et indique la vue
  courante (génération précédente ou règles), qui reste inchangée. L'échec est consigné dans les journaux seulement.
* Concurrence : verrou Python non bloquant par entreprise (+ verrou PostgreSQL transactionnel), libérés dans tous
  les cas. Le company_id vient toujours du contexte authentifié.
"""
from __future__ import annotations

import logging
import threading
import time
import uuid
from datetime import datetime, timezone

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from app.core.config import settings
from app.models import AnalysisHistory, Company, Recommendation, Topic
from app.nlp.recommendations.gemini_client import TOTAL_BUDGET_SECONDS, LLMClient
from app.nlp.recommendations.llm_schemas import LLMError, LLMNotConfigured, LLMTimeout, parse_and_validate
from app.nlp.recommendations.prompt_builder import PROMPT_VERSION, SYSTEM_INSTRUCTION, Issue, build_prompt, context_payload
from app.services import spikes as spike_service
from app.services.common import audit

log = logging.getLogger("voc.reco")

DEFAULT_MAX_ITEMS = 8
MAX_ITEMS_LIMIT = 10
ADVISORY_NAMESPACE = 734201  # espace de verrous consultatifs PostgreSQL réservé à cette fonctionnalité
PRIORITY_ORDER = {"high": 0, "medium": 1, "low": 2}
ISSUE_KINDS = ("alert", "risk")
AUDIT_ACTION = "recommendations.generated"

_locks_guard = threading.Lock()
_company_locks: dict[int, threading.Lock] = {}


class GenerationConflict(Exception):
    """Génération impossible pour l'instant (→ HTTP 409)."""


def company_lock(company_id: int) -> threading.Lock:
    with _locks_guard:
        return _company_locks.setdefault(company_id, threading.Lock())


# --------------------------------------------------------------------------- lecture et vue courante

def generator_of(r: Recommendation) -> dict | None:
    g = (r.evidence or {}).get("generator") if isinstance(r.evidence, dict) else None
    return g if isinstance(g, dict) else None


def is_rule_row(r: Recommendation) -> bool:
    return generator_of(r) is None


def serialize(r: Recommendation) -> dict:
    """Format de GET /recommendations, étendu (ajouts) : source, generation_id, details."""
    g = generator_of(r)
    ev = r.evidence if isinstance(r.evidence, dict) else {}
    return {"id": r.id, "aspect": r.aspect, "kind": r.kind, "problem": r.problem, "evidence": r.evidence, "priority": r.priority, "action": r.action,
            "period_start": r.period_start, "period_end": r.period_end, "created_at": r.created_at, "run_id": r.run_id,
            "source": (g or {}).get("source", "rules"), "generation_id": (g or {}).get("generation_id"),
            "details": ev.get("details") if g else None}


def select_current_view(db: Session, company_id: int) -> tuple[list[Recommendation], str | None]:
    """Vue courante, rattachée UNIQUEMENT à la dernière analyse `completed` de l'entreprise (même règle que la
    génération) : jamais les lignes d'une analyse en cours ou en échec, jamais celles d'une analyse plus ancienne
    (liste vide si la dernière analyse terminée n'a produit aucune recommandation). Sans analyse terminée : seules
    les lignes orphelines (run_id NULL). Parmi ces lignes : la génération qui contient la ligne d'id le plus élevé
    (la plus récente, l'insertion étant atomique et en ajout seul), sinon les lignes à règles."""
    q = select(Recommendation).where(Recommendation.company_id == company_id)
    completed = latest_completed_run_id(db, company_id)
    q = q.where(Recommendation.run_id == completed) if completed is not None else q.where(Recommendation.run_id.is_(None))
    rows = db.scalars(q.order_by(Recommendation.id)).all()
    generated = [r for r in rows if not is_rule_row(r)]
    if generated:
        gid = generator_of(max(generated, key=lambda r: r.id)).get("generation_id")
        return [r for r in generated if generator_of(r).get("generation_id") == gid], gid
    return [r for r in rows if is_rule_row(r)], None


def latest_completed_run_id(db: Session, company_id: int) -> int | None:
    return db.scalar(select(func.max(AnalysisHistory.id)).where(AnalysisHistory.company_id == company_id, AnalysisHistory.status == "completed"))


def select_issues(rules: list[Recommendation], max_items: int) -> list[Recommendation]:
    """Sélection déterministe des problèmes envoyés à Gemini (priorité des règles, puis négatifs × mentions).
    Ne modifie aucune priorité : sert uniquement à choisir quoi reformuler."""
    def weight(r):
        ev = r.evidence if isinstance(r.evidence, dict) else {}
        neg, n = ev.get("negative_ratio") or 0, ev.get("mentions") or 0
        return float(neg) * float(n)
    candidates = [r for r in rules if r.kind in ISSUE_KINDS]
    return sorted(candidates, key=lambda r: (PRIORITY_ORDER.get(r.priority, 3), -weight(r), r.id))[:max_items]


def _recent_spike(db: Session, company_id: int) -> dict | None:
    report = spike_service.spike_report(db, company_id)
    spikes = report.get("spikes") or []
    if not spikes:
        return None
    s = max(spikes, key=lambda x: str(x.get("date")))
    return {"scope": "global", "date": str(s.get("date")), "rate": s.get("rate"), "baseline_rate": s.get("baseline_rate"),
            "delta": s.get("delta"), "severity": s.get("severity")}


def _topics(db: Session, company_id: int) -> list[dict]:
    rows = db.scalars(select(Topic).where(Topic.company_id == company_id).order_by(Topic.size.desc()).limit(5)).all()
    return [{"label": t.label, "keywords": t.keywords, "size": t.size, "negative_ratio": t.negative_ratio} for t in rows]


# --------------------------------------------------------------------------- génération

def _try_advisory_lock(db: Session, company_id: int) -> bool:
    if db.get_bind().dialect.name != "postgresql":
        return True  # SQLite (tests / dev, un seul processus) : le verrou Python suffit
    return bool(db.execute(text("SELECT pg_try_advisory_xact_lock(:ns, :cid)"), {"ns": ADVISORY_NAMESPACE, "cid": company_id}).scalar())


def _fallback(reason: str, message: str, run_id: int, rules: list[Recommendation], view_gid: str | None) -> dict:
    return {"status": "fallback", "source": "rules_fallback", "llm_generated": False, "fallback_reason": reason, "message": message,
            "recommendations_unchanged": True, "generation_id": None, "run_id": run_id,
            "current_view": "previous_generation" if view_gid else "rules", "current_generation_id": view_gid,
            "recommendations": [serialize(r) for r in rules]}


def generate_recommendations(db: Session, company: Company, user_id: int, llm: LLMClient | None, max_items: int = DEFAULT_MAX_ITEMS) -> dict:
    """Point d'entrée. Lève GenerationConflict (409). Ne lève jamais pour un échec Gemini (repli sans écriture)."""
    if not (1 <= int(max_items) <= MAX_ITEMS_LIMIT):
        raise ValueError("max_items hors bornes")
    company_id = company.id
    lock = company_lock(company_id)
    if not lock.acquire(blocking=False):
        raise GenerationConflict("Une génération de recommandations est déjà en cours pour cette entreprise")
    try:
        try:
            return _generate_locked(db, company, company_id, user_id, llm, int(max_items))
        except BaseException:
            db.rollback()
            raise
        finally:
            if db.in_transaction():
                db.rollback()  # repli / conflit / no_issues : fin de la transaction de lecture → verrou PostgreSQL libéré
    finally:
        lock.release()


def _generate_locked(db: Session, company: Company, company_id: int, user_id: int, llm: LLMClient | None, max_items: int) -> dict:
    started = time.monotonic()
    if not _try_advisory_lock(db, company_id):
        raise GenerationConflict("Une génération de recommandations est déjà en cours pour cette entreprise")
    if db.scalar(select(AnalysisHistory.id).where(AnalysisHistory.company_id == company_id, AnalysisHistory.status == "running").limit(1)):
        raise GenerationConflict("Une analyse est en cours : relancez la génération une fois l'analyse terminée")
    run_id = latest_completed_run_id(db, company_id)
    if run_id is None:
        raise GenerationConflict("Aucune analyse terminée : lancez d'abord une analyse")

    rows = db.scalars(select(Recommendation).where(Recommendation.company_id == company_id, Recommendation.run_id == run_id)
                      .order_by(Recommendation.id)).all()
    rules = [r for r in rows if is_rule_row(r)]
    selected = select_issues(rules, max_items)
    if not selected:
        return {"status": "no_issues", "source": "rules", "llm_generated": False, "generation_id": None, "run_id": run_id,
                "message": "La dernière analyse n'a produit aucun problème (risque ou alerte) à reformuler.",
                "recommendations": [serialize(r) for r in rules]}
    _, view_gid = select_current_view(db, company_id)

    issue_of = {i + 1: r for i, r in enumerate(selected)}
    spike = _recent_spike(db, company_id)
    context = context_payload(company.sector, company.products, spike, _topics(db, company_id) if settings.LLM_SEND_EXCERPTS else None)
    prompt = build_prompt([Issue(i, r.aspect, r.kind, r.priority, r.evidence or {}) for i, r in issue_of.items()], context)

    try:
        if llm is None:
            raise LLMNotConfigured()
        raw = llm.generate(SYSTEM_INSTRUCTION, prompt)
        if time.monotonic() - started > TOTAL_BUDGET_SECONDS + 1:
            raise LLMTimeout("plafond global dépassé")
        report = parse_and_validate(raw, set(issue_of))
    except LLMError as exc:
        log.warning("Recommandations : repli sur les règles reason=%s company_id=%s run_id=%s duration_ms=%s",
                    exc.reason, company_id, run_id, int((time.monotonic() - started) * 1000))
        return _fallback(exc.reason, f"{exc.message} Les recommandations existantes sont conservées, Gemini n'a rien généré.",
                         run_id, rules, view_gid)

    # ----------------------------------------------------------------- persistance (ajout seul, atomique)
    generation_id = uuid.uuid4().hex
    now = datetime.now(timezone.utc)
    id_of_rule = {r.id: i for i, r in issue_of.items()}
    context_ev = {"recent_spike": spike} if spike else {}
    new_rows, n_gemini = [], 0
    for r in rules:
        issue_id = id_of_rule.get(r.id)
        details = report.valid.get(issue_id) if issue_id is not None else None
        source = "gemini" if details else "rules"
        evidence = dict(r.evidence or {})
        evidence["generator"] = {"generation_id": generation_id, "source": source, "model": getattr(llm, "model", None),
                                 "prompt_version": PROMPT_VERSION, "generated_at": now.isoformat(), "based_on_recommendation_id": r.id}
        evidence["context"] = context_ev
        if details:
            n_gemini += 1
            evidence["details"] = {k: details[k] for k in ("title", "steps", "kpi", "owner", "horizon")}
        elif issue_id is not None:
            evidence["item_fallback_reason"] = report.rejected.get(issue_id, "missing")
        new_rows.append(Recommendation(company_id=company_id, run_id=r.run_id, aspect=r.aspect, problem=r.problem, evidence=evidence,
                                       priority=r.priority, action=details["action"] if details else r.action, kind=r.kind,
                                       period_start=r.period_start, period_end=r.period_end, created_at=now))
    counts = {"gemini": n_gemini, "rules": len(new_rows) - n_gemini}
    duration_ms = int((time.monotonic() - started) * 1000)
    db.add_all(new_rows)
    audit(db, AUDIT_ACTION, user_id, company_id, {"generation_id": generation_id, "run_id": run_id, "model": getattr(llm, "model", None),
                                                  "prompt_version": PROMPT_VERSION, "counts": counts, "based_on_count": len(rules),
                                                  "duration_ms": duration_ms})
    db.flush()
    db.commit()
    log.info("Recommandations générées generation_id=%s company_id=%s run_id=%s gemini=%s rules=%s duration_ms=%s",
             generation_id, company_id, run_id, counts["gemini"], counts["rules"], duration_ms)
    order = PRIORITY_ORDER
    return {"status": "generated", "source": "gemini", "llm_generated": True, "generation_id": generation_id, "run_id": run_id,
            "model": getattr(llm, "model", None), "prompt_version": PROMPT_VERSION, "generated_at": now, "counts": counts,
            "recommendations": [serialize(r) for r in sorted(new_rows, key=lambda r: (order.get(r.priority, 3), r.id))]}
