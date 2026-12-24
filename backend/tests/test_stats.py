
from datetime import datetime, timedelta, timezone
from unittest.mock import MagicMock

import pandas as pd
import pytest

from app.services import stats


# ==========================================
# Helpers
# ==========================================

def make_db():
    return MagicMock()


# ==========================================
# _z_two_prop
# ==========================================

def test_z_two_prop_significant_difference():
    z = stats._z_two_prop(8, 8, 0, 28)
    assert z > 2


def test_z_two_prop_no_difference():
    z = stats._z_two_prop(5, 10, 5, 10)
    assert z == 0


def test_z_two_prop_zero_variance():
    assert stats._z_two_prop(10, 10, 10, 10) == 0


def test_z_two_prop_opposite_difference():
    z = stats._z_two_prop(0, 10, 10, 10)
    assert z < 0


# ==========================================
# sentiment_distribution
# ==========================================

def test_sentiment_distribution_success(monkeypatch):
    db = make_db()

    db.execute.return_value.all.return_value = [
        ("positive", 10),
        ("negative", 5),
        ("neutral", 3),
    ]

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    result = stats.sentiment_distribution(db, company_id=1)

    assert result == {
        "positive": 10,
        "negative": 5,
        "neutral": 3,
    }


def test_sentiment_distribution_empty(monkeypatch):
    db = make_db()
    db.execute.return_value.all.return_value = []

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    result = stats.sentiment_distribution(db, company_id=1)

    assert result == {
        "positive": 0,
        "negative": 0,
        "neutral": 0,
    }


# ==========================================
# aspect_counts
# ==========================================

def test_aspect_counts_success(monkeypatch):
    db = make_db()

    db.execute.return_value.all.return_value = [
        ("Service", "positive", 5),
        ("Service", "negative", 2),
        ("Price", "negative", 4),
        ("Price", "neutral", 1),
    ]

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    result = stats.aspect_counts(db, company_id=1)

    assert result == {
        "Service": {"pos": 5, "neg": 2, "neu": 0},
        "Price": {"pos": 0, "neg": 4, "neu": 1},
    }


def test_aspect_counts_empty(monkeypatch):
    db = make_db()
    db.execute.return_value.all.return_value = []

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    assert stats.aspect_counts(db, company_id=1) == {}


# ==========================================
# aspects_summary
# ==========================================

def test_aspects_summary_success(monkeypatch):
    monkeypatch.setattr(
        stats,
        "aspect_counts",
        lambda *args: {
            "Service": {"pos": 8, "neg": 2, "neu": 0},
            "Price": {"pos": 1, "neg": 4, "neu": 1},
        },
    )

    result = stats.aspects_summary(make_db(), company_id=1)

    assert len(result) == 2
    assert result[0]["aspect"] == "Service"
    assert result[0]["mentions"] == 10
    assert result[0]["score"] == 80.0

    assert result[1]["aspect"] == "Price"
    assert result[1]["score"] == 25.0


def test_aspects_summary_empty(monkeypatch):
    monkeypatch.setattr(stats, "aspect_counts", lambda *args: {})

    assert stats.aspects_summary(make_db(), 1) == []


# ==========================================
# kpis
# ==========================================

def test_kpis_success(monkeypatch):
    db = make_db()
    db.scalar.side_effect = [20, 15, 4, 3]

    monkeypatch.setattr(
        stats,
        "sentiment_distribution",
        lambda *args: {
            "positive": 10,
            "negative": 5,
            "neutral": 3,
        },
    )

    result = stats.kpis(db, company_id=1)

    assert result["total"] == 20
    assert result["analyzed"] == 15
    assert result["positive"] == 10
    assert result["negative"] == 5
    assert result["neutral"] == 3
    assert result["satisfaction_score"] == 63.9
    assert result["aspects_identified"] == 4
    assert result["new_feedbacks"] == 3


def test_kpis_without_sentiments(monkeypatch):
    db = make_db()
    db.scalar.side_effect = [0, 0, 0, 0]

    monkeypatch.setattr(
        stats,
        "sentiment_distribution",
        lambda *args: {
            "positive": 0,
            "negative": 0,
            "neutral": 0,
        },
    )

    result = stats.kpis(db, company_id=1)

    assert result["total"] == 0
    assert result["analyzed"] == 0
    assert result["satisfaction_score"] is None


# ==========================================
# trends
# ==========================================

def test_trends_empty(monkeypatch):
    monkeypatch.setattr(
        stats,
        "_frame",
        lambda *args: pd.DataFrame(
            columns=["d", "sentiment", "id"]
        ),
    )

    assert stats.trends(make_db(), 1) == []


def test_trends_daily(monkeypatch):
    dates = pd.to_datetime([
        "2026-12-20T10:00:00Z",
        "2026-12-20T12:00:00Z",
        "2026-12-21T10:00:00Z",
    ])

    df = pd.DataFrame({
        "d": dates,
        "sentiment": ["positive", "negative", "positive"],
        "id": [1, 2, 3],
    })

    monkeypatch.setattr(stats, "_frame", lambda *args: df.copy())

    result = stats.trends(make_db(), 1, granularity="day")

    assert len(result) == 2
    assert result[0]["date"] == "2026-12-20"
    assert result[0]["positive"] == 1
    assert result[0]["negative"] == 1
    assert result[0]["neutral"] == 0
    assert result[0]["total"] == 2
    assert result[0]["score"] == 50.0


@pytest.mark.parametrize("granularity", ["week", "month", "invalid"])
def test_trends_granularity(monkeypatch, granularity):
    df = pd.DataFrame({
        "d": pd.to_datetime([
    "2026-12-22T10:00:00Z",
    "2026-12-23T10:00:00Z",
]),
        "sentiment": ["positive", "positive"],
        "id": [1, 2],
    })

    monkeypatch.setattr(stats, "_frame", lambda *args: df.copy())

    result = stats.trends(
        make_db(),
        1,
        granularity=granularity,
    )

    if granularity == "invalid":
        assert len(result) == 2
        assert result[0]["positive"] == 1
    else:
        assert len(result) == 1
        assert result[0]["positive"] == 2
        assert result[0]["total"] == 2
        assert result[0]["score"] == 100.0


# ==========================================
# languages
# ==========================================

def test_languages_success(monkeypatch):
    db = make_db()

    db.execute.return_value.all.return_value = [
        ("fr", 10),
        ("ar", 5),
        ("darija", 8),
    ]

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    result = stats.languages(db, company_id=1)

    assert result == [
        {"language": "fr", "count": 10},
        {"language": "ar", "count": 5},
        {"language": "darija", "count": 8},
    ]


def test_languages_empty(monkeypatch):
    db = make_db()
    db.execute.return_value.all.return_value = []

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    assert stats.languages(db, 1) == []


# ==========================================
# sources
# ==========================================

def test_sources_success(monkeypatch):
    db = make_db()

    db.execute.return_value.all.return_value = [
        ("google_maps", 15),
        ("manual", 5),
    ]

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    result = stats.sources(db, company_id=1)

    assert result == [
        {"source": "google_maps", "count": 15},
        {"source": "manual", "count": 5},
    ]


def test_sources_empty(monkeypatch):
    db = make_db()
    db.execute.return_value.all.return_value = []

    monkeypatch.setattr(stats, "_filters", lambda q, *args: q)

    assert stats.sources(db, 1) == []


# ==========================================
# aspect_evolution
# ==========================================

def test_aspect_evolution_no_feedback():
    db = make_db()
    db.execute.return_value.one.return_value = (None, None)

    assert stats.aspect_evolution(db, 1) == []


def test_aspect_evolution_improving(monkeypatch):
    db = make_db()

    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    later = now + timedelta(days=10)

    db.execute.return_value.one.return_value = (now, later)

    calls = [
        {
            "Service": {"pos": 1, "neg": 3, "neu": 0},
        },
        {
            "Service": {"pos": 4, "neg": 0, "neu": 0},
        },
    ]

    monkeypatch.setattr(
        stats,
        "aspect_counts",
        lambda *args: calls.pop(0),
    )

    result = stats.aspect_evolution(db, 1)

    assert len(result) == 1
    assert result[0]["aspect"] == "Service"
    assert result[0]["trend"] == "improving"
    assert result[0]["delta"] > 0


def test_aspect_evolution_insufficient_data(monkeypatch):
    db = make_db()

    now = datetime(2026, 12, 20, tzinfo=timezone.utc)
    later = now + timedelta(days=10)

    db.execute.return_value.one.return_value = (now, later)

    calls = [
        {"Service": {"pos": 1, "neg": 0, "neu": 0}},
        {"Service": {"pos": 1, "neg": 0, "neu": 0}},
    ]

    monkeypatch.setattr(
        stats,
        "aspect_counts",
        lambda *args: calls.pop(0),
    )

    result = stats.aspect_evolution(db, 1)

    assert result[0]["trend"] == "insufficient_data"
    assert result[0]["delta"] is None


# ==========================================
# alerts
# ==========================================

def test_alerts_no_feedback():
    db = make_db()
    db.get.return_value = None
    db.scalar.return_value = None

    assert stats.alerts(db, 1) == []


def test_alerts_insufficient_sample(monkeypatch):
    db = make_db()
    db.get.return_value = None

    now = datetime.now(timezone.utc)
    db.scalar.return_value = now

    monkeypatch.setattr(
        stats,
        "sentiment_distribution",
        lambda *args: {
            "positive": 2,
            "negative": 1,
            "neutral": 1,
        },
    )

    monkeypatch.setattr(stats, "aspect_counts", lambda *args: {})

    result = stats.alerts(db, 1, min_n=8)

    assert result == []


def test_alerts_negative_spike(monkeypatch):
    db = make_db()
    db.get.return_value = MagicMock(settings={})

    now = datetime.now(timezone.utc)
    db.scalar.return_value = now

    distributions = [
        {"positive": 0, "negative": 8, "neutral": 0},
        {"positive": 28, "negative": 0, "neutral": 0},
    ]

    monkeypatch.setattr(
        stats,
        "sentiment_distribution",
        lambda *args: distributions.pop(0),
    )

    monkeypatch.setattr(stats, "aspect_counts", lambda *args: {})

    result = stats.alerts(db, 1, min_n=8)

    types = [alert["type"] for alert in result]

    assert "negative_spike" in types
    assert "satisfaction_drop" in types
