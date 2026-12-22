"""Couche base de données du détecteur de pics : lit les résultats NLP déjà enregistrés et appelle le calcul pur.

Séparation des responsabilités
------------------------------
* `app/services/spike_detection.py` : statistique pure (aucun import SQLAlchemy) — inchangé.
* ce module : requêtes SQLAlchemy, isolation multi-entreprise, fenêtre temporelle UTC, mise en forme du rapport.

Règles appliquées
-----------------
* Seuls les feedbacks ayant un `AnalysisResult` sont comptés : aucune analyse de sentiment n'est refaite.
* Les feedbacks sans `feedback_date` sont EXCLUS (et comptés à part) ; on n'utilise jamais
  `coalesce(feedback_date, created_at)`, car `created_at` est la date d'import, pas la date de l'avis.
* Chaque requête filtre `Feedback.company_id` ET `AnalysisResult.company_id` avec le même identifiant,
  fourni par le serveur (`Ctx.company_id`), jamais par le client.
* Toutes les bornes sont des datetimes UTC « aware » ; le regroupement par jour est fait en UTC côté Python
  (portable SQLite / PostgreSQL, indépendant du paramètre TimeZone de la session PostgreSQL).
"""
from __future__ import annotations

import math
from datetime import date, datetime, time, timedelta, timezone

from sqlalchemy import case, func, select
from sqlalchemy.orm import Session

from app.models import AnalysisResult, Company, Feedback, Sentiment
from app.services.spike_detection import (DEFAULT_ALERT_Z, STATUS_SPIKE, SpikeParams, detect_spikes, group_episodes,
                                          params_dict)

GRANULARITIES = ("day", "week")
MIN_DAYS, MAX_DAYS, DEFAULT_DAYS = 7, 365, 90
WEEK_ALIGNMENT_MARGIN_DAYS = 6  # report_from est ramené au lundi en granularité semaine : jusqu'à 6 jours plus tôt


def _as_utc(dt: datetime) -> datetime:
    """Rend un datetime « aware » en UTC. SQLite renvoie des datetimes naïfs, déjà en UTC (cf. parse_date, utc=True)."""
    return dt.replace(tzinfo=timezone.utc) if dt.tzinfo is None else dt.astimezone(timezone.utc)


def _midnight_utc(d: date) -> datetime:
    return datetime.combine(d, time.min, tzinfo=timezone.utc)


def _scoped(q, company_id: int):
    """Filtre d'isolation commun : même company_id sur Feedback ET AnalysisResult (défense en profondeur)."""
    return q.where(Feedback.company_id == company_id, AnalysisResult.company_id == company_id)


def latest_feedback_date(db: Session, company_id: int) -> datetime | None:
    """Date (UTC) du feedback analysé et daté le plus récent de l'entreprise, ou None s'il n'y en a aucun.

    Sert d'ancrage à la fenêtre (comme `stats.alerts`) : des données importées qui s'arrêtent il y a un mois
    restent analysables, au lieu d'une fenêtre « 90 derniers jours depuis aujourd'hui » vide.
    """
    q = (select(func.max(Feedback.feedback_date))
         .join(AnalysisResult, AnalysisResult.feedback_id == Feedback.id)
         .where(Feedback.feedback_date.is_not(None)))
    value = db.scalar(_scoped(q, company_id))
    return _as_utc(value) if value is not None else None


def load_daily_counts(db: Session, company_id: int, start: datetime, end: datetime) -> list[dict]:
    """Comptes d'avis analysés et négatifs par valeur de `feedback_date`, sur [start, end[ (bornes UTC).

    Le GROUP BY porte sur la valeur brute de `feedback_date` (et non sur un `date_trunc`) :
    * portable SQLite / PostgreSQL ;
    * l'index (company_id, feedback_date) reste utilisable (pas de fonction appliquée à la colonne) ;
    * pour des dates sans heure (cas des imports CSV), cela donne déjà une ligne par jour.
    `detect_spikes` ramène ensuite chaque valeur à son jour UTC et additionne les lignes d'un même jour.
    """
    start, end = _as_utc(start), _as_utc(end)
    negatives = func.sum(case((Sentiment.label == "negative", 1), else_=0))
    q = (select(Feedback.feedback_date, func.count(AnalysisResult.id), negatives)
         .join(AnalysisResult, AnalysisResult.feedback_id == Feedback.id)   # 1:1 — uniquement les feedbacks analysés
         .join(Sentiment, Sentiment.id == AnalysisResult.sentiment_id)      # sentiment déjà prédit et enregistré
         .where(Feedback.feedback_date.is_not(None),
                Feedback.feedback_date >= start,
                Feedback.feedback_date < end)
         .group_by(Feedback.feedback_date))
    return [{"date": _as_utc(d), "n": int(n), "negatives": int(x or 0)} for d, n, x in db.execute(_scoped(q, company_id)).all()]


def count_undated(db: Session, company_id: int) -> int:
    """Nombre de feedbacks ANALYSÉS exclus de la détection faute de `feedback_date` (transparence pour l'utilisateur)."""
    q = (select(func.count(Feedback.id))
         .join(AnalysisResult, AnalysisResult.feedback_id == Feedback.id)
         .where(Feedback.feedback_date.is_(None)))
    return int(db.scalar(_scoped(q, company_id)) or 0)


def params_for_company(company: Company | None) -> SpikeParams:
    """Paramètres du détecteur pour une entreprise.

    Seul `alert_z` est personnalisable : il est lu dans `Company.settings["alert_z"]` uniquement s'il existe
    et est un nombre fini strictement positif ; sinon on utilise 2.0. Les autres seuils sont les valeurs validées.
    """
    settings = company.settings if company is not None and isinstance(company.settings, dict) else {}
    raw = settings.get("alert_z")
    alert_z = DEFAULT_ALERT_Z
    if raw is not None and not isinstance(raw, bool):
        try:
            value = float(raw)
        except (TypeError, ValueError):
            value = None
        if value is not None and math.isfinite(value) and value > 0:
            alert_z = value
    return SpikeParams(alert_z=alert_z)


def spike_report(db: Session, company_id: int, days: int = DEFAULT_DAYS, granularity: str = "day") -> dict:
    """Rapport complet des pics d'insatisfaction pour une entreprise.

    Fenêtre (UTC) :
        anchor_day     = jour UTC du dernier feedback analysé et daté
        end (exclu)    = minuit UTC du lendemain d'anchor_day  → le dernier feedback est toujours inclus
        report_start   = anchor_day − (days − 1)               → `days` jours affichés, anchor_day compris
        history_start  = report_start − (baseline_days + 6)    → 28 jours de référence + 6 jours d'alignement hebdo
    Les périodes antérieures à report_start servent uniquement de référence (`report_from`).

    Retourne toujours un dict valide (listes vides si aucune donnée datée), avec les clés :
    params, window, excluded_without_date, series, spikes, episodes.
    """
    if granularity not in GRANULARITIES:
        raise ValueError("granularity doit valoir 'day' ou 'week'")
    if not MIN_DAYS <= int(days) <= MAX_DAYS:
        raise ValueError(f"days doit être compris entre {MIN_DAYS} et {MAX_DAYS}")
    days = int(days)

    params = params_for_company(db.get(Company, company_id))
    report = {
        "params": params_dict(params, granularity),
        "window": {"days": days, "granularity": granularity, "anchor": "latest_feedback_date",
                   "latest_feedback_date": None, "start": None, "end": None, "history_start": None},
        "excluded_without_date": count_undated(db, company_id),
        "series": [], "spikes": [], "episodes": [],
    }

    latest = latest_feedback_date(db, company_id)
    if latest is None:
        return report  # aucune donnée datée et analysée : rapport vide, pas d'erreur

    anchor_day = latest.date()
    report_start = anchor_day - timedelta(days=days - 1)
    history_start = report_start - timedelta(days=params.baseline_days + WEEK_ALIGNMENT_MARGIN_DAYS)
    rows = load_daily_counts(db, company_id, _midnight_utc(history_start), _midnight_utc(anchor_day + timedelta(days=1)))

    series = detect_spikes(rows, granularity=granularity, params=params, report_from=report_start)
    report["window"].update({"latest_feedback_date": latest.isoformat(), "start": report_start.isoformat(),
                             "end": anchor_day.isoformat(), "history_start": history_start.isoformat()})
    report["series"] = series
    report["spikes"] = [r for r in series if r["status"] == STATUS_SPIKE]
    report["episodes"] = group_episodes(series, granularity)
    return report
