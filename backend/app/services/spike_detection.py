"""Détection statistique des pics d'insatisfaction (Phase A — Spike Detection).

Principe
--------
On ne détecte PAS une hausse du *nombre* de commentaires négatifs (qui suit mécaniquement le volume),
mais une hausse anormale du *taux* de négatifs d'une période par rapport à une période de référence
qui EXCLUT la période testée.

Pour chaque période t (jour ou semaine) :
    n_t = feedbacks analysés,  x_t = feedbacks négatifs,  p̂_t = x_t / n_t

Référence B_t : les `baseline_days` jours (28 par défaut) précédant immédiatement t, période t exclue,
ainsi que les périodes déjà signalées comme pics (sinon un épisode de plusieurs jours se masquerait lui-même).
    N_B = Σ n,  X_B = Σ x   (somme des comptes, pas moyenne des taux : un jour vide pèse 0, un gros jour pèse plus)
    p₀  = (X_B + 0,5) / (N_B + 1)   — taux de référence lissé par un prior de Jeffreys Beta(½, ½),
                                       ce qui évite p₀ = 0 quand l'historique ne contient aucun négatif.

La période t est un pic si et seulement si TOUTES les conditions sont vraies :
    1. n_t ≥ min_period_n                      (5)    sinon statut « insufficient_volume »
    2. N_B ≥ min_baseline_n                    (30)   ┐ sinon statut « insufficient_baseline »
       jours actifs dans B_t ≥ min_active_days (7)    ┘
    3. x_t ≥ min_negatives                     (3)    évite qu'1 négatif sur 1 (100 %) déclenche une alerte
    4. p̂_t − p₀ ≥ min_delta                    (0,15) effet pratique, pas seulement statistique
    5. P(X ≥ x_t | X ~ Binomiale(n_t, p₀)) ≤ α,  avec α = 1 − Φ(alert_z)   (z = 2 → α ≈ 0,0228)

Le test binomial exact (unilatéral) est préféré à l'approximation normale, trop permissive sur les petits n.
Un z de deux proportions est aussi calculé, uniquement pour l'affichage (cohérence avec `stats.alerts`).

Ce module est PUR : aucune dépendance à SQLAlchemy ni à la base. Il reçoit des comptes journaliers déjà agrégés
(issus des résultats NLP enregistrés) et ne refait aucune analyse de sentiment.
Seules les bibliothèques standard (`math`) et pandas (déjà dans requirements.txt) sont utilisées.
"""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass
from datetime import date, datetime, timedelta
from typing import Iterable, Literal

import pandas as pd

Granularity = Literal["day", "week"]

STATUS_SPIKE = "spike"
STATUS_NORMAL = "normal"
STATUS_INSUFFICIENT_VOLUME = "insufficient_volume"
STATUS_INSUFFICIENT_BASELINE = "insufficient_baseline"

DEFAULT_ALERT_Z = 2.0
JEFFREYS_PRIOR = 0.5  # pseudo-comptes ajoutés aux négatifs ET aux non-négatifs (Beta(½, ½))
_PERIOD_DAYS = {"day": 1, "week": 7}


@dataclass(frozen=True)
class SpikeParams:
    """Paramètres validés du détecteur (valeurs par défaut = décisions de la Phase A)."""
    min_period_n: int = 5          # feedbacks minimum dans la période testée
    min_negatives: int = 3         # négatifs minimum dans la période testée
    min_baseline_n: int = 30       # feedbacks minimum dans la référence
    min_active_days: int = 7       # jours distincts avec au moins un feedback dans la référence
    baseline_days: int = 28        # longueur de la fenêtre de référence, en jours
    min_delta: float = 0.15        # hausse minimale du taux (15 points de pourcentage)
    alert_z: float = DEFAULT_ALERT_Z  # seuil z de l'entreprise, converti en alpha

    def __post_init__(self):
        for name in ("min_period_n", "min_negatives", "min_baseline_n", "min_active_days", "baseline_days"):
            if getattr(self, name) < 0:
                raise ValueError(f"{name} doit être positif ou nul")
        if not 0 <= self.min_delta <= 1:
            raise ValueError("min_delta doit être compris entre 0 et 1")
        if not math.isfinite(self.alert_z):
            raise ValueError("alert_z doit être un nombre fini")

    @property
    def alpha(self) -> float:
        return alpha_from_z(self.alert_z)


# --------------------------------------------------------------------------- fonctions statistiques

def alpha_from_z(z: float | None) -> float:
    """Convertit un seuil z (unilatéral) en niveau alpha : α = 1 − Φ(z) = P(Z ≥ z), Z ~ N(0, 1).

    Φ s'exprime avec la fonction d'erreur complémentaire : 1 − Φ(z) = ½·erfc(z / √2).
    `erfc` est utilisée plutôt que `1 − erf` pour garder de la précision quand z est grand.
    Exemples : z = 2 → 0,02275 ; z = 3 → 0,00135. `None` → seuil par défaut (z = 2).
    """
    if z is None:
        z = DEFAULT_ALERT_Z
    z = float(z)
    if not math.isfinite(z):
        raise ValueError("alert_z doit être un nombre fini")
    return 0.5 * math.erfc(z / math.sqrt(2.0))


def binom_sf(k: int, n: int, p: float) -> float:
    """Queue droite de la loi binomiale : P(X ≥ k) avec X ~ Binomiale(n, p).

    C'est la p-value unilatérale du test « le taux observé est-il anormalement élevé par rapport à p ? ».

    Calcul : Σ_{i=k}^{n} C(n, i) · p^i · (1−p)^(n−i), chaque terme étant évalué en espace logarithmique
    (log C(n, i) = lgamma(n+1) − lgamma(i+1) − lgamma(n−i+1)) pour éviter tout dépassement de capacité
    quand n est grand (granularité semaine, gros volumes). `math.fsum` limite les erreurs d'arrondi.
    """
    if n < 0:
        raise ValueError("n doit être positif ou nul")
    if not 0.0 <= p <= 1.0:
        raise ValueError("p doit être compris entre 0 et 1")
    if k <= 0:
        return 1.0
    if k > n:
        return 0.0
    if p == 0.0:
        return 0.0  # aucun succès possible, or k ≥ 1
    if p == 1.0:
        return 1.0  # X = n ≥ k avec certitude
    log_p, log_q = math.log(p), math.log1p(-p)
    log_n_fact = math.lgamma(n + 1)
    terms = (math.exp(log_n_fact - math.lgamma(i + 1) - math.lgamma(n - i + 1) + i * log_p + (n - i) * log_q)
             for i in range(k, n + 1))
    return min(1.0, max(0.0, math.fsum(terms)))


def two_proportion_z(x1: int, n1: int, x2: int, n2: int) -> float | None:
    """Statistique z de deux proportions (variance poolée), pour l'AFFICHAGE uniquement.

    z = (x1/n1 − x2/n2) / √(p·(1−p)·(1/n1 + 1/n2)),  p = (x1 + x2) / (n1 + n2).
    Même formule que `stats._z_two_prop`, recopiée ici pour que ce module reste indépendant de l'ORM.
    Retourne None si la statistique n'est pas définie (effectif nul ou variance nulle).
    """
    if n1 <= 0 or n2 <= 0:
        return None
    p = (x1 + x2) / (n1 + n2)
    if p <= 0.0 or p >= 1.0:
        return None
    se = math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
    return (x1 / n1 - x2 / n2) / se


def smoothed_rate(negatives: int, total: int) -> float:
    """Taux de négatifs de la référence lissé par un prior de Jeffreys : (X + ½) / (N + 1).

    Avec N = 0 on obtient 0,5 (prior non informatif) ; avec N grand l'effet du lissage disparaît.
    Garantit 0 < p₀ < 1, donc un test binomial toujours défini.
    """
    return (negatives + JEFFREYS_PRIOR) / (total + 2 * JEFFREYS_PRIOR)


# --------------------------------------------------------------------------- préparation des données

def _to_day(value) -> date:
    """Normalise une date/datetime (naïve ou avec fuseau) en date calendaire UTC."""
    ts = pd.Timestamp(value)
    if ts.tzinfo is not None:
        ts = ts.tz_convert("UTC").tz_localize(None)
    return ts.normalize().date()


def _bucket_start(d: date, granularity: Granularity) -> date:
    """Début de la période contenant d : le jour lui-même, ou le lundi de la semaine ISO (comme `stats.trends`)."""
    return d if granularity == "day" else d - timedelta(days=d.weekday())


def _prepare_daily(daily_counts) -> pd.DataFrame:
    """Valide et agrège l'entrée en une ligne par jour : colonnes date (date), n (int), negatives (int)."""
    if isinstance(daily_counts, pd.DataFrame):
        df = daily_counts.copy()
    else:
        df = pd.DataFrame(list(daily_counts))
    if df.empty:
        return pd.DataFrame(columns=["date", "n", "negatives"])
    missing = {"date", "n", "negatives"} - set(df.columns)
    if missing:
        raise ValueError(f"Colonnes manquantes : {sorted(missing)}")
    df = df[["date", "n", "negatives"]].copy()
    if df["date"].isna().any():
        raise ValueError("Les dates nulles doivent être exclues en amont (feedback_date IS NULL)")
    df["date"] = [_to_day(v) for v in df["date"]]
    df["n"] = pd.to_numeric(df["n"], errors="raise").astype(int)
    df["negatives"] = pd.to_numeric(df["negatives"], errors="raise").astype(int)
    if (df["n"] < 0).any() or (df["negatives"] < 0).any():
        raise ValueError("Les comptes doivent être positifs ou nuls")
    df = df.groupby("date", as_index=False)[["n", "negatives"]].sum()  # plusieurs lignes pour un même jour
    if (df["negatives"] > df["n"]).any():
        raise ValueError("negatives ne peut pas dépasser n")
    return df.sort_values("date").reset_index(drop=True)


def _build_periods(daily: pd.DataFrame, granularity: Granularity) -> list[dict]:
    """Construit la grille calendaire COMPLÈTE des périodes (périodes vides incluses, n = 0).

    Remplir les trous est indispensable : sans cela, la « fenêtre des 28 jours précédents » serait
    mesurée en nombre de lignes et non en jours calendaires.
    `active_days` = nombre de jours distincts ayant au moins un feedback (utile au critère des 7 jours actifs,
    y compris en granularité semaine).
    """
    step = _PERIOD_DAYS[granularity]
    agg: dict[date, dict] = {}
    for d, n, x in daily.itertuples(index=False):
        b = agg.setdefault(_bucket_start(d, granularity), {"n": 0, "negatives": 0, "active_days": 0})
        b["n"] += int(n)
        b["negatives"] += int(x)
        b["active_days"] += 1 if n > 0 else 0
    first, last = min(agg), max(agg)
    periods, cur = [], first
    while cur <= last:
        b = agg.get(cur, {"n": 0, "negatives": 0, "active_days": 0})
        periods.append({"start": cur, "end": cur + timedelta(days=step - 1), **b})
        cur += timedelta(days=step)
    return periods


# --------------------------------------------------------------------------- détection

def detect_spikes(daily_counts, granularity: Granularity = "day", params: SpikeParams | None = None,
                  report_from: date | datetime | None = None) -> list[dict]:
    """Détecte les pics d'insatisfaction période par période. Fonction pure (aucun accès base).

    Paramètres
    ----------
    daily_counts : DataFrame ou itérable de dicts avec les colonnes
        `date` (jour, feedback_date non nulle), `n` (feedbacks analysés ce jour), `negatives` (dont négatifs).
        Les jours absents sont considérés comme sans feedback.
    granularity : "day" ou "week" (semaine ISO commençant le lundi). Les jours sont agrégés avant le test.
    params : seuils du détecteur (SpikeParams par défaut = décisions validées).
    report_from : si fourni, les périodes antérieures servent de référence mais ne sont pas retournées
        (permet d'afficher 90 jours tout en disposant des 28 jours de référence qui les précèdent).

    Retour
    ------
    Liste chronologique d'une entrée par période (périodes vides comprises), prête à sérialiser en JSON :
        date, period_end, n, negatives, rate, active_days,
        baseline_n, baseline_negatives, baseline_active_days, baseline_periods, baseline_rate (p₀ lissé),
        baseline_raw_rate, delta, z, p_value, alpha, volume_ratio, status, severity, checks
    """
    if granularity not in _PERIOD_DAYS:
        raise ValueError("granularity doit valoir 'day' ou 'week'")
    params = params or SpikeParams()
    alpha = params.alpha
    daily = _prepare_daily(daily_counts)
    if daily.empty:
        return []
    periods = _build_periods(daily, granularity)

    step = _PERIOD_DAYS[granularity]
    # Nombre de périodes couvertes par la fenêtre de référence : 28 jours → 28 jours ou 4 semaines.
    window = max(1, math.ceil(params.baseline_days / step))
    is_spike = [False] * len(periods)
    out: list[dict] = []

    # Traitement CHRONOLOGIQUE obligatoire : un pic détecté en t est exclu des références de t+1, t+2…
    for i, per in enumerate(periods):
        n_t, x_t = per["n"], per["negatives"]
        rate = x_t / n_t if n_t else None

        # Référence : les `window` périodes calendaires qui précèdent t (t exclue), moins les pics déjà détectés.
        ref = [periods[j] for j in range(max(0, i - window), i) if not is_spike[j]]
        N_B = sum(p["n"] for p in ref)
        X_B = sum(p["negatives"] for p in ref)
        active_B = sum(p["active_days"] for p in ref)

        row = {
            "date": per["start"].isoformat(), "period_end": per["end"].isoformat(),
            "n": n_t, "negatives": x_t, "rate": _r(rate, 4), "active_days": per["active_days"],
            "baseline_n": N_B, "baseline_negatives": X_B, "baseline_active_days": active_B, "baseline_periods": len(ref),
            "baseline_rate": None, "baseline_raw_rate": _r(X_B / N_B, 4) if N_B else None,
            "delta": None, "z": None, "p_value": None, "alpha": alpha,
            # Contexte uniquement (jamais un déclencheur) : volume de t / volume moyen par période de la référence.
            "volume_ratio": _r(n_t / (N_B / len(ref)), 2) if ref and N_B else None,
            "status": None, "severity": None, "checks": None,
        }

        # Condition 1 : volume suffisant dans la période testée.
        if n_t < params.min_period_n:
            row["status"] = STATUS_INSUFFICIENT_VOLUME
        # Condition 2 : référence suffisante (effectif ET étalement dans le temps).
        elif N_B < params.min_baseline_n or active_B < params.min_active_days:
            row["status"] = STATUS_INSUFFICIENT_BASELINE
        else:
            p0 = smoothed_rate(X_B, N_B)
            delta = rate - p0
            # Condition 5 : p-value exacte = probabilité d'observer au moins x_t négatifs sur n_t
            # si le vrai taux était celui de la référence (p₀).
            p_value = binom_sf(x_t, n_t, p0)
            checks = {
                "min_negatives": x_t >= params.min_negatives,          # condition 3
                "min_delta": delta >= params.min_delta - 1e-12,         # condition 4 (tolérance flottante)
                "significant": p_value <= alpha,                        # condition 5
            }
            spike = all(checks.values())
            row.update({
                "baseline_rate": _r(p0, 4), "delta": _r(delta, 4), "p_value": p_value,
                "z": _r(two_proportion_z(x_t, n_t, X_B, N_B), 2), "checks": checks,
                "status": STATUS_SPIKE if spike else STATUS_NORMAL,
            })
            if spike:
                is_spike[i] = True
                # Gravité : « high » si très significatif (p ≤ α/10) ET hausse d'au moins 30 points.
                row["severity"] = "high" if p_value <= alpha / 10 and delta >= 0.30 else "medium"
        out.append(row)

    if report_from is not None:
        cutoff = _bucket_start(_to_day(report_from), granularity).isoformat()
        out = [r for r in out if r["date"] >= cutoff]
    return out


def group_episodes(series: Iterable[dict], granularity: Granularity = "day") -> list[dict]:
    """Regroupe les périodes en pic CONSÉCUTIVES (écart d'exactement une période) en épisodes.

    Chaque épisode : start, end (fin de la dernière période), periods, n, negatives, rate (taux global),
    peak_date / peak_rate / peak_p_value (période au taux le plus élevé, ex æquo départagés par la p-value),
    severity (« high » si au moins une période l'est).
    """
    if granularity not in _PERIOD_DAYS:
        raise ValueError("granularity doit valoir 'day' ou 'week'")
    step = timedelta(days=_PERIOD_DAYS[granularity])
    spikes = sorted((r for r in series if r.get("status") == STATUS_SPIKE), key=lambda r: r["date"])
    groups: list[list[dict]] = []
    for r in spikes:
        d = date.fromisoformat(r["date"])
        if groups and d - date.fromisoformat(groups[-1][-1]["date"]) == step:
            groups[-1].append(r)
        else:
            groups.append([r])
    episodes = []
    for g in groups:
        peak = max(g, key=lambda r: (r["rate"] or 0.0, -(r["p_value"] if r["p_value"] is not None else 1.0)))
        n, x = sum(r["n"] for r in g), sum(r["negatives"] for r in g)
        episodes.append({
            "start": g[0]["date"], "end": g[-1]["period_end"], "periods": len(g), "n": n, "negatives": x,
            "rate": _r(x / n, 4) if n else None,
            "peak_date": peak["date"], "peak_rate": peak["rate"], "peak_p_value": peak["p_value"],
            "severity": "high" if any(r["severity"] == "high" for r in g) else "medium",
        })
    return episodes


def params_dict(params: SpikeParams | None = None, granularity: Granularity = "day") -> dict:
    """Paramètres effectifs, à renvoyer avec les résultats pour la transparence (alpha inclus)."""
    p = params or SpikeParams()
    return {**asdict(p), "alpha": p.alpha, "granularity": granularity}


def _r(v: float | None, nd: int) -> float | None:
    return None if v is None else round(v, nd)
