"""Schémas et validation des réponses Gemini pour la reformulation des recommandations.

Gemini ne fait que rédiger : les statistiques et les priorités viennent exclusivement du moteur de règles.
La validation est donc stricte et locale (aucune confiance dans le format renvoyé par le modèle) :

* niveau réponse : JSON objet avec une liste `recommendations` → sinon `LLMInvalidResponse` (repli complet) ;
* niveau élément : identifiant connu et unique, textes non vides, longueurs bornées, horizon autorisé,
  aucun pourcentage / URL / HTML (pour éviter toute statistique inventée ou contenu actif).
  Un élément invalide est simplement écarté : la recommandation correspondante garde le texte des règles.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass, field

from pydantic import BaseModel

TITLE_MAX = 120
ACTION_MAX = 600
STEP_MAX = 200
STEPS_MIN, STEPS_MAX = 1, 5
KPI_MAX = 150
OWNER_MAX = 60
HORIZONS = ("immédiat", "1 mois", "3 mois")

_URL_RE = re.compile(r"(https?://|www\.)", re.IGNORECASE)
_HTML_RE = re.compile(r"<[^>]*>|&[a-z]+;", re.IGNORECASE)


class GeminiRecommendation(BaseModel):
    """Forme demandée à Gemini (`response_schema`). Volontairement simple : les contraintes sont vérifiées localement."""
    issue_id: int
    title: str
    action: str
    steps: list[str]
    kpi: str
    owner: str
    horizon: str


class GeminiOutput(BaseModel):
    recommendations: list[GeminiRecommendation]


# --------------------------------------------------------------------------- erreurs typées (messages génériques :
# jamais la clé API, le prompt ni le message brut du fournisseur)

class LLMError(Exception):
    reason = "llm_unavailable"
    message = "Le service Gemini est indisponible."

    def __init__(self, detail: str = ""):
        super().__init__(detail or self.message)


class LLMNotConfigured(LLMError):
    reason = "llm_disabled"
    message = "La génération par Gemini n'est pas activée ou pas configurée."


class LLMAuthError(LLMError):
    reason = "llm_auth"
    message = "Gemini a refusé l'authentification (clé API invalide ou non autorisée)."


class LLMUnavailable(LLMError):
    reason = "llm_unavailable"
    message = "Le service Gemini est indisponible ou saturé."


class LLMTimeout(LLMError):
    reason = "llm_timeout"
    message = "Gemini n'a pas répondu dans le délai imparti."


class LLMInvalidResponse(LLMError):
    """Réponse inexploitable dans son ensemble (repli complet sur les règles, aucune écriture)."""
    reason = "llm_invalid_response"
    message = "La réponse de Gemini est invalide ou inexploitable."


@dataclass
class ValidationReport:
    valid: dict[int, dict] = field(default_factory=dict)        # issue_id -> détails validés
    rejected: dict[int, str] = field(default_factory=dict)      # issue_id -> motif
    ignored_unknown: int = 0                                    # identifiants inconnus (ignorés)


def _clean_text(value, max_len: int, name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{name}_not_text")
    text = " ".join(value.split())
    if not text:
        raise ValueError(f"{name}_empty")
    if len(text) > max_len:
        raise ValueError(f"{name}_too_long")
    if "%" in text:
        raise ValueError(f"{name}_percentage")
    if _URL_RE.search(text):
        raise ValueError(f"{name}_url")
    if _HTML_RE.search(text):
        raise ValueError(f"{name}_html")
    return text


def validate_item(item: dict) -> dict:
    """Valide un élément (hors identifiant) et renvoie les champs nettoyés. Lève ValueError(motif) sinon."""
    steps = item.get("steps")
    if not isinstance(steps, list) or not (STEPS_MIN <= len(steps) <= STEPS_MAX):
        raise ValueError("steps_count")
    horizon = item.get("horizon")
    if not isinstance(horizon, str) or horizon.strip() not in HORIZONS:
        raise ValueError("horizon_invalid")
    return {
        "title": _clean_text(item.get("title"), TITLE_MAX, "title"),
        "action": _clean_text(item.get("action"), ACTION_MAX, "action"),
        "steps": [_clean_text(s, STEP_MAX, "step") for s in steps],
        "kpi": _clean_text(item.get("kpi"), KPI_MAX, "kpi"),
        "owner": _clean_text(item.get("owner"), OWNER_MAX, "owner"),
        "horizon": horizon.strip(),
    }


def parse_and_validate(raw: str | None, allowed_ids: set[int]) -> ValidationReport:
    """Analyse la réponse brute de Gemini. Lève LLMInvalidResponse si rien n'est exploitable."""
    if not isinstance(raw, str) or not raw.strip():
        raise LLMInvalidResponse("réponse vide")
    try:
        data = json.loads(raw)
    except (ValueError, TypeError):
        raise LLMInvalidResponse("JSON invalide") from None
    if not isinstance(data, dict) or not isinstance(data.get("recommendations"), list):
        raise LLMInvalidResponse("structure inattendue")
    report = ValidationReport()
    for item in data["recommendations"]:
        if not isinstance(item, dict):
            continue
        issue_id = item.get("issue_id")
        if isinstance(issue_id, bool) or not isinstance(issue_id, int) or issue_id not in allowed_ids:
            report.ignored_unknown += 1
            continue
        if issue_id in report.valid or issue_id in report.rejected:
            # doublon : on garde la première occurrence, la suivante est ignorée
            report.ignored_unknown += 1
            continue
        try:
            report.valid[issue_id] = validate_item(item)
        except ValueError as exc:
            report.rejected[issue_id] = str(exc)
    if not report.valid:
        raise LLMInvalidResponse("aucun élément valide")
    return report
