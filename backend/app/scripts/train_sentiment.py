"""Entraîne un modèle de sentiment (TF-IDF caractères + régression logistique) sur VOTRE jeu annoté et l'installe dans weights/sentiment/.

  python -m app.scripts.train_sentiment --csv data/raw/annotated.csv --text-col text --label-col label

Le CSV doit contenir des labels positive / negative / neutral. Les métriques sont calculées sur un jeu de test tenu à l'écart
et enregistrées dans metadata.json (affichées ensuite dans la page Modèles). Ce n'est pas un modèle « final » : c'est le point de départ
pour remplacer par vos propres modèles (PyTorch / Transformers : voir docs/NLP.md).
"""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

import joblib
import pandas as pd
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.pipeline import make_pipeline

from app.nlp.preprocessing.text_normalizer import preprocess
from app.nlp.sentiment.evaluator import evaluate


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--csv", required=True)
    ap.add_argument("--text-col", default="text")
    ap.add_argument("--label-col", default="label")
    ap.add_argument("--out", default=str(Path(__file__).resolve().parents[1] / "nlp" / "weights" / "sentiment"))
    ap.add_argument("--version", default=datetime.now(timezone.utc).strftime("%Y%m%d"))
    a = ap.parse_args()
    df = pd.read_csv(a.csv).dropna(subset=[a.text_col, a.label_col])
    X = [preprocess(str(t)).normalized for t in df[a.text_col]]  # même prétraitement qu'en production
    y = df[a.label_col].astype(str).str.lower()
    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y if y.value_counts().min() >= 2 else None)
    pipe = make_pipeline(TfidfVectorizer(analyzer="char_wb", ngram_range=(2, 5), min_df=1, sublinear_tf=True), LogisticRegression(max_iter=2000, class_weight="balanced"))
    pipe.fit(Xtr, ytr)
    metrics = evaluate(list(yte), list(pipe.predict(Xte)))
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    joblib.dump(pipe, out / "model.joblib")
    meta = {"name": "tfidf-char-logreg", "version": a.version, "trained_at": datetime.now(timezone.utc).isoformat(), "metrics": {k: metrics[k] for k in ("n", "accuracy", "macro_precision", "macro_recall", "macro_f1")},
            "train_size": len(Xtr), "test_size": len(Xte)}
    (out / "metadata.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    print("Modèle installé dans", out, "\nMétriques (jeu de test) :", json.dumps(meta["metrics"]))


if __name__ == "__main__":
    main()
