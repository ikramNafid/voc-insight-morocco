import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import pandas as pd

from app.core.config import settings
from app.nlp.model_loader.loader import registry


def test_baseline_without_weights_is_labelled_baseline(tmp_path, monkeypatch):
    monkeypatch.setattr(settings, "WEIGHTS_DIR", str(tmp_path))
    registry.reload()

    try:
        d = {x["task"]: x for x in registry.describe()}
        assert d["sentiment"]["status"] == "baseline"
        assert d["sentiment"]["weights_present"] is False
    finally:
        monkeypatch.undo()
        registry.reload()

def test_trained_weights_are_loaded_and_reported(tmp_path, monkeypatch):
    from app.scripts import train_sentiment
    rows = [("excellent produit, très bonne qualité", "positive"), ("livraison rapide, super service", "positive"), ("mzyan bzaf hamdullah", "positive"), ("المنتوج زوين بزاف", "positive"),
            ("service nul, très décevant", "negative"), ("livraison lente et colis abîmé", "negative"), ("khayb bzaf ma3jbnich", "negative"), ("التوصيل بطيء وخايب", "negative"),
            ("colis reçu ce matin", "neutral"), ("commande reçue hier", "neutral"), ("question sur le délai", "neutral"), ("je n'ai pas encore testé", "neutral")] * 4
    csv = tmp_path / "a.csv"
    pd.DataFrame(rows, columns=["text", "label"]).to_csv(csv, index=False)
    w = tmp_path / "weights"
    monkeypatch.setattr(sys, "argv", ["x", "--csv", str(csv), "--out", str(w / "sentiment"), "--version", "t1"])
    train_sentiment.main()
    monkeypatch.setattr(settings, "WEIGHTS_DIR", str(w))
    registry.reload()
    try:
        m = registry.sentiment()
        assert m.status == "trained" and m.version == "t1"
        assert m.predict("service nul et très décevant").label == "negative"
        d = {x["task"]: x for x in registry.describe()}
        assert d["sentiment"]["status"] == "trained" and d["sentiment"]["metrics"]["n"] > 0
    finally:
        monkeypatch.undo()
        registry.reload()


def test_corrupt_weights_fall_back_to_baseline(tmp_path, monkeypatch):
    d = tmp_path / "sentiment"
    d.mkdir()
    (d / "model.joblib").write_bytes(b"not a model")
    monkeypatch.setattr(settings, "WEIGHTS_DIR", str(tmp_path))
    registry.reload()
    try:
        assert registry.sentiment().status == "baseline"
        assert "sentiment" in registry.errors  # l'échec est visible (monitoring), pas silencieux
    finally:
        monkeypatch.undo()
        registry.reload()
