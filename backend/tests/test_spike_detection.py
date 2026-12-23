"""Tests unitaires du détecteur de pics d'insatisfaction (app/services/spike_detection.py).

Toutes les données sont synthétiques et déterministes. Aucun accès à la base : le module testé est pur.
Les valeurs de référence sont recalculées indépendamment (arithmétique exacte avec fractions.Fraction,
constantes tabulées de la loi normale), sans scipy.
"""
import json
import math
import random
import sys
from datetime import date, datetime, timedelta
from fractions import Fraction
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.services.spike_detection import (STATUS_INSUFFICIENT_BASELINE, STATUS_INSUFFICIENT_VOLUME, STATUS_NORMAL, STATUS_SPIKE,
                                          SpikeParams, alpha_from_z, binom_sf, detect_spikes, group_episodes, params_dict,
                                          smoothed_rate, two_proportion_z)

D0 = date(2026, 8, 1)


def days(rows, start=D0):
    """[(n, negatives), ...] -> comptes journaliers consécutifs à partir de `start`."""
    return [{"date": start + timedelta(days=i), "n": n, "negatives": x} for i, (n, x) in enumerate(rows)]


def spike_indexes(series):
    return [i for i, r in enumerate(series) if r["status"] == STATUS_SPIKE]


def exact_sf(k, n, p: Fraction) -> float:
    """Référence indépendante : P(X ≥ k) en arithmétique rationnelle exacte."""
    return float(sum(Fraction(math.comb(n, i)) * p ** i * (1 - p) ** (n - i) for i in range(max(k, 0), n + 1)))


# =========================================================================== alpha_from_z

class TestAlphaFromZ:
    @pytest.mark.parametrize("z, expected", [(1.0, 0.15865525393145707), (2.0, 0.022750131948179195),
                                             (2.5, 0.006209665325776132), (3.0, 0.0013498980316301035)])
    def test_tabulated_normal_tail(self, z, expected):
        assert alpha_from_z(z) == pytest.approx(expected, rel=1e-12)

    def test_zero_and_symmetry(self):
        assert alpha_from_z(0) == pytest.approx(0.5, abs=1e-15)
        for z in (0.5, 1.7, 2.0, 3.3):
            assert alpha_from_z(z) + alpha_from_z(-z) == pytest.approx(1.0, abs=1e-15)

    def test_none_means_default_z2(self):
        assert alpha_from_z(None) == alpha_from_z(2.0)

    def test_strictly_decreasing_and_precise_for_large_z(self):
        values = [alpha_from_z(z) for z in (1, 2, 3, 4, 5, 8)]
        assert values == sorted(values, reverse=True) and len(set(values)) == len(values)
        assert alpha_from_z(8) == pytest.approx(6.22096057427178e-16, rel=1e-9)  # erfc garde la précision

    @pytest.mark.parametrize("bad", [math.inf, -math.inf, math.nan])
    def test_rejects_non_finite(self, bad):
        with pytest.raises(ValueError):
            alpha_from_z(bad)


# =========================================================================== binom_sf

class TestBinomSf:
    def test_hand_computed_value(self):
        # P(X ≥ 3 | n=5, p=0,2) = 10·0,2³·0,8² + 5·0,2⁴·0,8 + 0,2⁵ = 0,0512 + 0,0064 + 0,00032
        assert binom_sf(3, 5, 0.2) == pytest.approx(0.05792, rel=1e-12)

    @pytest.mark.parametrize("k, n, p", [(14, 20, Fraction(1, 5)), (1, 1, Fraction(1, 2)), (6, 10, Fraction(201, 1000)),
                                         (7, 50, Fraction(3, 100)), (50, 50, Fraction(9, 10)), (300, 1000, Fraction(1, 4))])
    def test_matches_exact_rational_reference(self, k, n, p):
        assert binom_sf(k, n, float(p)) == pytest.approx(exact_sf(k, n, p), rel=1e-10, abs=1e-300)

    def test_bounds_and_degenerate_probabilities(self):
        assert binom_sf(0, 10, 0.3) == 1.0
        assert binom_sf(-2, 10, 0.3) == 1.0
        assert binom_sf(11, 10, 0.3) == 0.0
        assert binom_sf(3, 5, 0.0) == 0.0
        assert binom_sf(3, 5, 1.0) == 1.0
        assert binom_sf(0, 0, 0.4) == 1.0

    def test_consecutive_differences_are_pmf(self):
        n, p = 12, 0.35
        for k in range(n + 1):
            pmf = math.comb(n, k) * p ** k * (1 - p) ** (n - k)
            assert binom_sf(k, n, p) - binom_sf(k + 1, n, p) == pytest.approx(pmf, abs=1e-14)

    def test_large_n_without_overflow(self):
        # n = 5000 : C(5000, 2500) dépasse largement 1e308, le calcul en log doit rester stable.
        v = binom_sf(2500, 5000, 0.5)  # ≈ 0,5 + P(X = 2500)/2 ≈ 0,5 + 0,01128/2
        assert v == pytest.approx(0.50564, abs=1e-4)
        assert binom_sf(5000, 5000, 0.5) == 0.0 or 0.0 <= binom_sf(5000, 5000, 0.5) < 1e-300

    @pytest.mark.parametrize("k, n, p", [(1, -1, 0.5), (1, 5, -0.1), (1, 5, 1.1)])
    def test_invalid_arguments(self, k, n, p):
        with pytest.raises(ValueError):
            binom_sf(k, n, p)


# =========================================================================== smoothed_rate / two_proportion_z

class TestSmoothedRate:
    def test_jeffreys_formula(self):
        assert smoothed_rate(56, 280) == pytest.approx(56.5 / 281)
        assert smoothed_rate(0, 0) == 0.5
        assert smoothed_rate(0, 280) == pytest.approx(0.5 / 281)
        assert smoothed_rate(280, 280) == pytest.approx(280.5 / 281)

    def test_always_strictly_between_0_and_1(self):
        for x, n in [(0, 1), (1, 1), (0, 10_000), (10_000, 10_000)]:
            assert 0 < smoothed_rate(x, n) < 1


class TestTwoProportionZ:
    def test_formula(self):
        x1, n1, x2, n2 = 14, 20, 56, 280
        p = (x1 + x2) / (n1 + n2)
        expected = (x1 / n1 - x2 / n2) / math.sqrt(p * (1 - p) * (1 / n1 + 1 / n2))
        assert two_proportion_z(x1, n1, x2, n2) == pytest.approx(expected)
        assert two_proportion_z(x1, n1, x2, n2) == pytest.approx(5.1075, abs=1e-4)

    def test_sign_and_equal_rates(self):
        assert two_proportion_z(2, 10, 20, 100) == pytest.approx(0.0)
        assert two_proportion_z(1, 10, 50, 100) < 0

    @pytest.mark.parametrize("args", [(0, 0, 5, 10), (5, 10, 0, 0), (0, 10, 0, 10), (10, 10, 20, 20)])
    def test_undefined_returns_none(self, args):
        assert two_proportion_z(*args) is None


# =========================================================================== detect_spikes

class TestDetectSpikesCore:
    def test_constant_rate_with_volume_x10_is_not_a_spike(self):
        s = detect_spikes(days([(10, 2)] * 40 + [(100, 20)] * 5))
        assert spike_indexes(s) == []
        assert s[40]["status"] == STATUS_NORMAL and s[40]["n"] == 100 and s[40]["rate"] == 0.2
        assert s[40]["volume_ratio"] == 10.0  # le volume est signalé comme contexte, jamais comme déclencheur

    def test_clear_artificial_spike(self):
        s = detect_spikes(days([(10, 2)] * 35 + [(20, 14)] + [(10, 2)] * 5))
        assert spike_indexes(s) == [35]
        t = s[35]
        assert t["date"] == "2026-09-05" and t["period_end"] == "2026-09-05"
        assert t["rate"] == 0.7
        assert t["baseline_rate"] == pytest.approx(56.5 / 281, abs=1e-4)
        assert t["delta"] == pytest.approx(0.7 - 56.5 / 281, abs=1e-4)
        assert t["p_value"] == pytest.approx(exact_sf(14, 20, Fraction(565, 2810)), rel=1e-9)
        assert t["p_value"] < t["alpha"] / 10
        assert t["z"] == pytest.approx(5.11, abs=0.01)
        assert t["severity"] == "high"
        assert t["checks"] == {"min_negatives": True, "min_delta": True, "significant": True}

    def test_tested_period_is_excluded_from_its_own_baseline(self):
        s = detect_spikes(days([(10, 2)] * 35 + [(20, 14)]))
        t = s[35]
        # 28 jours précédents uniquement : 28 × 10 feedbacks, 28 × 2 négatifs ; le jour testé (20, 14) n'y est pas.
        assert (t["baseline_n"], t["baseline_negatives"], t["baseline_periods"], t["baseline_active_days"]) == (280, 56, 28, 28)
        assert t["baseline_raw_rate"] == 0.2

    def test_previous_spikes_are_excluded_from_later_baselines(self):
        s = detect_spikes(days([(10, 2)] * 30 + [(15, 10), (15, 10)] + [(10, 2)] * 3 + [(15, 11)]))
        assert spike_indexes(s) == [30, 31, 35]
        # Jour 31 : fenêtre = jours 3..30 ; le jour 30 (pic) est retiré → 27 jours normaux.
        assert (s[31]["baseline_n"], s[31]["baseline_negatives"], s[31]["baseline_periods"]) == (270, 54, 27)
        # Jour 35 : fenêtre = jours 7..34 ; les pics 30 et 31 sont retirés → 26 jours normaux.
        assert (s[35]["baseline_n"], s[35]["baseline_periods"]) == (260, 26)
        # Le jour suivant un pic, sans pic, ne contient pas non plus le pic.
        assert s[32]["baseline_n"] == 260

    def test_insufficient_volume_even_at_100_percent_negative(self):
        s = detect_spikes(days([(10, 2)] * 35 + [(3, 3), (4, 4), (0, 0)]))
        for i in (35, 36, 37):
            assert s[i]["status"] == STATUS_INSUFFICIENT_VOLUME
            assert s[i]["p_value"] is None and s[i]["checks"] is None and s[i]["severity"] is None
        assert s[35]["rate"] == 1.0 and s[37]["rate"] is None

    def test_insufficient_baseline_by_size_then_by_active_days(self):
        s = detect_spikes(days([(10, 2)] * 10))
        assert s[0]["status"] == STATUS_INSUFFICIENT_BASELINE and s[0]["baseline_n"] == 0
        assert s[2]["status"] == STATUS_INSUFFICIENT_BASELINE and s[2]["baseline_n"] == 20       # 20 < 30
        assert s[3]["status"] == STATUS_INSUFFICIENT_BASELINE and s[3]["baseline_n"] == 30       # 30 ≥ 30 …
        assert s[3]["baseline_active_days"] == 3                                                  # … mais 3 < 7 jours actifs
        assert s[7]["status"] == STATUS_NORMAL and s[7]["baseline_active_days"] == 7

    def test_insufficient_baseline_when_concentrated_on_one_day(self):
        s = detect_spikes(days([(100, 10)] + [(0, 0)] * 10 + [(10, 8)]))
        assert s[11]["baseline_n"] == 100 and s[11]["baseline_active_days"] == 1
        assert s[11]["status"] == STATUS_INSUFFICIENT_BASELINE

    def test_history_without_negatives(self):
        s = detect_spikes(days([(10, 0)] * 30 + [(10, 2), (10, 5)]))
        # Jour 30 : 2 négatifs seulement → normal malgré une hausse forte et significative.
        assert s[30]["baseline_negatives"] == 0 and s[30]["baseline_rate"] == pytest.approx(0.5 / 281, abs=1e-4)
        assert s[30]["status"] == STATUS_NORMAL
        assert s[30]["checks"] == {"min_negatives": False, "min_delta": True, "significant": True}
        # Jour 31 : référence 280 feedbacks dont 2 négatifs (jour 30, non-pic) → p₀ lissé > 0, pic.
        assert (s[31]["baseline_n"], s[31]["baseline_negatives"]) == (280, 2)
        assert s[31]["baseline_rate"] == pytest.approx(2.5 / 281, abs=1e-4)
        assert s[31]["status"] == STATUS_SPIKE

    def test_significant_increase_below_15_points_is_not_a_spike(self):
        s = detect_spikes(days([(200, 40)] * 30 + [(2000, 560)]))  # 28 % contre 20 % : +8 points
        t = s[30]
        assert t["delta"] == pytest.approx(0.28 - 1120.5 / 5601, abs=1e-4)
        assert t["checks"] == {"min_negatives": True, "min_delta": False, "significant": True}
        assert t["status"] == STATUS_NORMAL

    @pytest.mark.parametrize("negatives, passes", [(3501, False), (3502, True)])
    def test_15_points_threshold_boundary(self, negatives, passes):
        # Référence : 28 × 100 feedbacks dont 560 négatifs → p₀ = 560,5 / 2801 ≈ 0,200107.
        # Sur n = 10 000, un négatif de plus ou de moins fait passer la hausse de part et d'autre de 0,15 :
        #   3501 → 0,35010 − 0,200107 = 0,149993 (refusé) ; 3502 → 0,150093 (accepté).
        s = detect_spikes(days([(100, 20)] * 28 + [(10_000, negatives)]))
        p0 = 560.5 / 2801
        assert s[28]["delta"] == pytest.approx(negatives / 10_000 - p0, abs=1e-4)
        assert s[28]["checks"]["min_delta"] is passes
        assert s[28]["checks"]["significant"] is True
        assert s[28]["status"] == (STATUS_SPIKE if passes else STATUS_NORMAL)

    def test_small_sample_z_above_2_but_exact_test_not_significant(self):
        s = detect_spikes(days([(10, 2)] * 30 + [(5, 3)]))
        t = s[30]
        assert t["z"] >= 2.0                                     # l'approximation normale aurait alerté
        assert t["p_value"] == pytest.approx(exact_sf(3, 5, Fraction(565, 2810)), rel=1e-9)
        assert t["p_value"] > t["alpha"] and t["status"] == STATUS_NORMAL

    def test_medium_severity(self):
        s = detect_spikes(days([(10, 2)] * 30 + [(10, 6)]))     # p ≈ 0,0064 : significatif mais > α/10
        assert s[30]["status"] == STATUS_SPIKE and s[30]["severity"] == "medium"


class TestDetectSpikesDates:
    def test_missing_dates_are_filled_with_empty_periods(self):
        rows = [{"date": D0 + timedelta(days=2 * i), "n": 10, "negatives": 2} for i in range(20)]
        s = detect_spikes(rows)
        assert len(s) == 39                                       # 01/08 → 08/09, calendrier complet
        assert s[1]["n"] == 0 and s[1]["active_days"] == 0 and s[1]["status"] == STATUS_INSUFFICIENT_VOLUME
        # Dernier jour : fenêtre calendaire de 28 jours (jours 10..37) → 14 jours actifs seulement.
        assert (s[-1]["baseline_n"], s[-1]["baseline_active_days"], s[-1]["baseline_periods"]) == (140, 14, 28)

    def test_null_dates_must_be_excluded_upstream(self):
        with pytest.raises(ValueError, match="feedback_date"):
            detect_spikes([{"date": D0, "n": 5, "negatives": 1}, {"date": None, "n": 5, "negatives": 1}])

    def test_empty_input(self):
        assert detect_spikes([]) == []
        assert detect_spikes(pd.DataFrame(columns=["date", "n", "negatives"])) == []
        assert group_episodes([]) == []

    def test_duplicate_dates_are_summed_and_timezones_normalised_to_utc(self):
        s = detect_spikes([
            {"date": "2026-08-01", "n": 4, "negatives": 1},
            {"date": "2026-08-01T23:30:00+00:00", "n": 3, "negatives": 1},
            {"date": "2026-08-02T00:30:00+01:00", "n": 2, "negatives": 2},   # = 01/08 23:30 UTC
            {"date": datetime(2026, 8, 2, 9, 0), "n": 6, "negatives": 0},
        ])
        assert [(r["date"], r["n"], r["negatives"]) for r in s] == [("2026-08-01", 9, 4), ("2026-08-02", 6, 0)]

    def test_dataframe_input_and_unsorted_rows(self):
        rows = days([(10, 2)] * 35 + [(20, 14)])
        df = pd.DataFrame(list(reversed(rows)))
        assert detect_spikes(df) == detect_spikes(rows)

    def test_output_is_json_serialisable(self):
        json.dumps(detect_spikes(days([(10, 2)] * 35 + [(20, 14)])))


class TestDetectSpikesWeekly:
    @staticmethod
    def _rows():
        start = date(2026, 6, 1)                                   # lundi
        assert start.weekday() == 0
        rows = [{"date": start + timedelta(days=i), "n": 2, "negatives": 1 if i % 5 == 0 else 0} for i in range(70)]
        rows += [{"date": date(2026, 8, 10) + timedelta(days=i), "n": 2, "negatives": 2} for i in range(7)]
        return rows

    def test_iso_weeks_start_on_monday(self):
        s = detect_spikes(self._rows(), granularity="week")
        assert len(s) == 11
        assert all(date.fromisoformat(r["date"]).weekday() == 0 for r in s)
        assert all(date.fromisoformat(r["period_end"]) - date.fromisoformat(r["date"]) == timedelta(days=6) for r in s)

    def test_mid_week_dates_are_bucketed_to_their_monday(self):
        s = detect_spikes([{"date": "2026-08-12", "n": 3, "negatives": 1}, {"date": "2026-08-16", "n": 4, "negatives": 2}],
                          granularity="week")                      # mercredi + dimanche de la même semaine
        assert [(r["date"], r["period_end"], r["n"], r["negatives"], r["active_days"]) for r in s] == [("2026-08-10", "2026-08-16", 7, 3, 2)]

    def test_weekly_spike_on_low_daily_volume(self):
        s = detect_spikes(self._rows(), granularity="week")
        t = s[-1]
        assert (t["date"], t["n"], t["negatives"], t["rate"]) == ("2026-08-10", 14, 14, 1.0)
        # 28 jours = 4 semaines de référence ; jours actifs comptés en jours (4 × 7).
        assert (t["baseline_periods"], t["baseline_n"], t["baseline_negatives"], t["baseline_active_days"]) == (4, 56, 5, 28)
        assert t["baseline_rate"] == pytest.approx(5.5 / 57, abs=1e-4)
        assert t["status"] == STATUS_SPIKE
        # En granularité jour, ces mêmes données (2 avis/jour) ne sont jamais testables.
        daily = detect_spikes(self._rows(), granularity="day")
        assert {r["status"] for r in daily} == {STATUS_INSUFFICIENT_VOLUME}


class TestDetectSpikesParams:
    def test_alert_z_changes_the_decision(self):
        rows = days([(10, 2)] * 30 + [(10, 6)])                     # p-value ≈ 0,0064
        default = detect_spikes(rows)[30]
        strict = detect_spikes(rows, params=SpikeParams(alert_z=3.0))[30]
        assert default["status"] == STATUS_SPIKE and default["alpha"] == pytest.approx(0.0227501, rel=1e-5)
        assert strict["status"] == STATUS_NORMAL and strict["alpha"] == pytest.approx(0.0013499, rel=1e-4)
        assert strict["p_value"] == default["p_value"] and strict["checks"]["significant"] is False

    def test_report_from_hides_earlier_periods_but_keeps_them_as_baseline(self):
        s = detect_spikes(days([(10, 2)] * 40), report_from=D0 + timedelta(days=30))
        assert len(s) == 10 and s[0]["date"] == "2026-08-31"
        assert s[0]["baseline_n"] == 280 and s[0]["status"] == STATUS_NORMAL

    def test_report_from_accepts_datetime_and_aligns_to_week(self):
        s = detect_spikes(TestDetectSpikesWeekly._rows(), granularity="week", report_from=datetime(2026, 8, 5, 15, 0))
        assert [r["date"] for r in s] == ["2026-08-03", "2026-08-10"]

    def test_report_from_does_not_reintroduce_masked_spikes(self):
        rows = days([(10, 2)] * 30 + [(15, 10)] + [(10, 2)] * 3)
        s = detect_spikes(rows, report_from=D0 + timedelta(days=31))
        assert s[0]["baseline_n"] == 270                             # le pic du jour 30, non affiché, reste exclu

    def test_params_dict(self):
        d = params_dict(SpikeParams(alert_z=2.5), "week")
        assert d == {"min_period_n": 5, "min_negatives": 3, "min_baseline_n": 30, "min_active_days": 7, "baseline_days": 28,
                     "min_delta": 0.15, "alert_z": 2.5, "alpha": pytest.approx(0.0062097, rel=1e-4), "granularity": "week"}

    def test_default_params_match_validated_decisions(self):
        p = SpikeParams()
        assert (p.min_period_n, p.min_negatives, p.min_baseline_n, p.min_active_days, p.baseline_days, p.min_delta, p.alert_z) == (5, 3, 30, 7, 28, 0.15, 2.0)

    def test_false_alarm_rate_under_null_hypothesis(self):
        """Sans vrai pic (taux constant 20 %, volumes variables), le taux de fausses alertes reste sous α."""
        rng = random.Random(20261222)
        tested = spikes = 0
        for _ in range(100):
            rows = []
            for _ in range(120):
                n = rng.choice([0, 3, 5, 8, 12, 20, 40])
                rows.append((n, sum(rng.random() < 0.2 for _ in range(n))))
            s = detect_spikes(days(rows))
            tested += sum(r["status"] in (STATUS_SPIKE, STATUS_NORMAL) for r in s)
            spikes += sum(r["status"] == STATUS_SPIKE for r in s)
        assert tested > 5000
        assert spikes / tested < alpha_from_z(2.0)


# =========================================================================== group_episodes

def _spike(d, rate=0.7, p=1e-4, severity="medium", n=10, negatives=7, step=1, status=STATUS_SPIKE):
    end = (date.fromisoformat(d) + timedelta(days=step - 1)).isoformat()
    return {"date": d, "period_end": end, "n": n, "negatives": negatives, "rate": rate, "p_value": p, "severity": severity, "status": status}


class TestGroupEpisodes:
    def test_consecutive_and_separate_spikes(self):
        series = [
            _spike("2026-09-01", rate=0.6, n=10, negatives=6),
            _spike("2026-09-02", rate=0.8, n=10, negatives=8, severity="high"),
            _spike("2026-09-03", rate=0.7, n=20, negatives=14),
            _spike("2026-09-04", status=STATUS_NORMAL, severity=None),
            _spike("2026-09-06", rate=0.5, n=8, negatives=4),
        ]
        eps = group_episodes(series)
        assert len(eps) == 2
        assert eps[0] == {"start": "2026-09-01", "end": "2026-09-03", "periods": 3, "n": 40, "negatives": 28, "rate": 0.7,
                          "peak_date": "2026-09-02", "peak_rate": 0.8, "peak_p_value": 1e-4, "severity": "high"}
        assert (eps[1]["start"], eps[1]["end"], eps[1]["periods"], eps[1]["severity"]) == ("2026-09-06", "2026-09-06", 1, "medium")

    def test_one_day_gap_splits_episodes(self):
        eps = group_episodes([_spike("2026-09-01"), _spike("2026-09-03")])
        assert [e["start"] for e in eps] == ["2026-09-01", "2026-09-03"]

    def test_unsorted_input_and_peak_tie_broken_by_p_value(self):
        eps = group_episodes([_spike("2026-09-02", rate=0.7, p=1e-3), _spike("2026-09-01", rate=0.7, p=1e-6)])
        assert len(eps) == 1 and eps[0]["start"] == "2026-09-01" and eps[0]["peak_date"] == "2026-09-01"

    def test_weekly_step(self):
        series = [_spike("2026-08-03", step=7), _spike("2026-08-10", step=7), _spike("2026-08-24", step=7)]
        eps = group_episodes(series, "week")
        assert [(e["start"], e["end"], e["periods"]) for e in eps] == [("2026-08-03", "2026-08-16", 2), ("2026-08-24", "2026-08-30", 1)]
        assert len(group_episodes(series, "day")) == 3               # en pas journalier, 7 jours d'écart = séparés

    def test_no_spike_gives_no_episode(self):
        assert group_episodes([_spike("2026-09-01", status=STATUS_NORMAL)]) == []

    def test_end_to_end_with_detect_spikes(self):
        s = detect_spikes(days([(10, 2)] * 30 + [(15, 10), (15, 10)] + [(10, 2)] * 3 + [(15, 11)]))
        eps = group_episodes(s)
        assert [(e["start"], e["end"], e["periods"]) for e in eps] == [("2026-08-31", "2026-09-01", 2), ("2026-09-05", "2026-09-05", 1)]


# =========================================================================== entrées invalides

class TestInvalidInputs:
    @pytest.mark.parametrize("rows, match", [
        ([{"date": D0, "n": 5}], "Colonnes manquantes"),
        ([{"date": D0, "n": 3, "negatives": 4}], "dépasser"),
        ([{"date": D0, "n": -1, "negatives": 0}], "positifs"),
        ([{"date": D0, "n": 5, "negatives": -1}], "positifs"),
    ])
    def test_invalid_counts_or_columns(self, rows, match):
        with pytest.raises(ValueError, match=match):
            detect_spikes(rows)

    def test_non_numeric_counts(self):
        with pytest.raises(ValueError):
            detect_spikes([{"date": D0, "n": "beaucoup", "negatives": 1}])

    def test_unparseable_date(self):
        with pytest.raises(ValueError):
            detect_spikes([{"date": "pas-une-date", "n": 5, "negatives": 1}])

    def test_duplicates_exceeding_after_aggregation(self):
        with pytest.raises(ValueError, match="dépasser"):
            detect_spikes([{"date": D0, "n": 2, "negatives": 2}, {"date": D0, "n": 0, "negatives": 1}])

    @pytest.mark.parametrize("granularity", ["month", "Day", ""])
    def test_invalid_granularity(self, granularity):
        with pytest.raises(ValueError, match="granularity"):
            detect_spikes(days([(10, 2)]), granularity=granularity)
        with pytest.raises(ValueError, match="granularity"):
            group_episodes([], granularity)

    @pytest.mark.parametrize("kwargs", [{"min_delta": 1.5}, {"min_delta": -0.1}, {"min_period_n": -1}, {"baseline_days": -28},
                                        {"alert_z": math.inf}, {"alert_z": math.nan}])
    def test_invalid_params(self, kwargs):
        with pytest.raises(ValueError):
            SpikeParams(**kwargs)
