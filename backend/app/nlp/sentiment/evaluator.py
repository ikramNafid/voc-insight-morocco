"""Évaluation : Accuracy, Precision, Recall, Macro-F1."""
import pandas as pd
from sklearn.metrics import accuracy_score, precision_recall_fscore_support

LABELS = ["negative", "neutral", "positive"]


def evaluate(y_true, y_pred, labels=LABELS) -> dict:
    p, r, f, s = precision_recall_fscore_support(y_true, y_pred, labels=labels, zero_division=0)
    macro = precision_recall_fscore_support(y_true, y_pred, labels=labels, average="macro", zero_division=0)
    return {
        "n": len(y_true),
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "macro_precision": round(float(macro[0]), 4),
        "macro_recall": round(float(macro[1]), 4),
        "macro_f1": round(float(macro[2]), 4),
        "per_class": {lab: {"precision": round(float(p[i]), 4), "recall": round(float(r[i]), 4), "f1": round(float(f[i]), 4), "support": int(s[i])} for i, lab in enumerate(labels)},
    }


def evaluate_csv(path: str, text_col: str = "text", label_col: str = "label", predictor=None) -> dict:
    """Évalue un prédicteur sur un jeu annoté (CSV). Les labels doivent être positive/negative/neutral."""
    if predictor is None:
        from app.nlp.model_loader.loader import registry
        predictor = registry.sentiment()
    df = pd.read_csv(path).dropna(subset=[text_col, label_col])
    preds = [predictor.predict(str(t)).label for t in df[text_col]]
    return evaluate(df[label_col].astype(str).str.lower().tolist(), preds)
