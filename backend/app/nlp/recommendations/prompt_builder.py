"""Construction du prompt Gemini à partir de statistiques AGRÉGÉES uniquement.

Ce module ne reçoit jamais de texte d'avis client : seules des valeurs numériques issues du moteur de règles,
le nom de l'aspect (configuré par l'entreprise), le secteur et les produits déclarés dans le profil, et un contexte
de pic global sont transmis. Aucun identifiant interne (company_id, id de ligne) n'est envoyé : chaque problème
reçoit un identifiant local 1..N. Les thèmes (mots-clés extraits des avis) ne sont inclus que si
LLM_SEND_EXCERPTS=true ; même dans ce cas, aucun avis complet n'est jamais transmis.
"""
from __future__ import annotations

import json
from dataclasses import dataclass

PROMPT_VERSION = "reco-v1"

# Clés numériques de `evidence` (moteur de règles) autorisées dans le prompt. Tout le reste est ignoré.
EVIDENCE_KEYS = ("mentions", "negative_ratio", "positive_ratio", "previous_negative_ratio", "delta_negative")
MAX_PRODUCTS = 10
MAX_LABEL = 60
MAX_TOPICS = 5
MAX_KEYWORDS = 5

SYSTEM_INSTRUCTION = (
    "Tu es un consultant en expérience client pour des entreprises marocaines. "
    "Tu rédiges en français des recommandations d'action concrètes, professionnelles et réalistes. "
    "Règles impératives : "
    "1) Tu ne modifies ni les priorités ni les statistiques fournies ; tu n'inventes aucun chiffre, "
    "aucun pourcentage, aucune donnée client. "
    "2) Tu n'utilises jamais le caractère %, aucune URL et aucun HTML. "
    "3) Tu produis exactement un objet par problème fourni, avec le même issue_id. "
    "4) horizon vaut exactement « immédiat », « 1 mois » ou « 3 mois ». "
    "5) title ≤ 120 caractères, action ≤ 600, entre 1 et 5 étapes (steps) de ≤ 200 caractères, "
    "kpi ≤ 150 (indicateur à suivre, sans valeur chiffrée inventée), owner ≤ 60 (fonction responsable). "
    "Réponds uniquement en JSON selon le schéma demandé."
)


@dataclass(frozen=True)
class Issue:
    issue_id: int
    aspect: str | None
    kind: str
    priority: str
    evidence: dict


def _num(v):
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return round(float(v), 3) if isinstance(v, float) else v


def _label(v) -> str | None:
    if not isinstance(v, str):
        return None
    t = " ".join(v.split())[:MAX_LABEL]
    return t or None


def issue_payload(issue: Issue) -> dict:
    ev = issue.evidence or {}
    return {"issue_id": issue.issue_id, "aspect": _label(issue.aspect), "kind": issue.kind, "priority": issue.priority,
            "stats": {k: _num(ev.get(k)) for k in EVIDENCE_KEYS}}


def context_payload(sector=None, products=None, recent_spike: dict | None = None, topics: list[dict] | None = None) -> dict:
    ctx: dict = {"sector": _label(sector)}
    if isinstance(products, list):
        ctx["products"] = [p for p in (_label(x) for x in products[:MAX_PRODUCTS]) if p]
    else:
        ctx["products"] = []
    if recent_spike:
        ctx["recent_negative_spike"] = {
            "scope": "global",
            "date": str(recent_spike.get("date")) if recent_spike.get("date") is not None else None,
            "rate": _num(recent_spike.get("rate")),
            "baseline_rate": _num(recent_spike.get("baseline_rate")),
            "severity": recent_spike.get("severity") if recent_spike.get("severity") in ("high", "medium") else None,
        }
    if topics:
        ctx["topics"] = [{"label": _label(t.get("label")),
                          "keywords": [k for k in (_label(x) for x in (t.get("keywords") or [])[:MAX_KEYWORDS]) if k],
                          "size": _num(t.get("size")), "negative_ratio": _num(t.get("negative_ratio"))}
                         for t in topics[:MAX_TOPICS]]
    return ctx


def build_prompt(issues: list[Issue], context: dict) -> str:
    payload = {"prompt_version": PROMPT_VERSION, "context": context, "issues": [issue_payload(i) for i in issues]}
    return (
        "Voici des problèmes détectés automatiquement à partir des retours clients d'une entreprise "
        "(statistiques agrégées, ratios entre 0 et 1). Le contexte « recent_negative_spike » concerne "
        "l'ensemble des avis (portée globale) : il sert uniquement de contexte, il ne change aucune priorité.\n"
        "Pour chaque problème, propose un titre, une action principale, des étapes concrètes, un indicateur à suivre, "
        "la fonction responsable et un horizon.\n\n"
        "DONNÉES:\n" + json.dumps(payload, ensure_ascii=False, sort_keys=True)
    )
