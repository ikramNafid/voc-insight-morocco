"""Modèles de sentiment : baseline lexicale multilingue + enveloppes pour modèles entraînés (sklearn / HF)."""
import re
from dataclasses import dataclass, field

from app.nlp.preprocessing.arabizi_normalizer import canon_token
from app.nlp.preprocessing.cleaner import fold
from app.nlp.sentiment import lexicon as L

LABELS = ["negative", "neutral", "positive"]
TOK = re.compile(r"[\u0600-\u06FF]+|[A-Za-z0-9']+")
AR_RE = re.compile(r"[\u0600-\u06FF]")


@dataclass
class SentimentPrediction:
    label: str
    confidence: float
    scores: dict
    model_name: str
    model_version: str
    status: str
    evidence: list = field(default_factory=list)


def _lookup(tok: str):
    if AR_RE.search(tok):
        return L.AR.get(tok)
    f = fold(tok)
    if f in L.FR_EN:
        return L.FR_EN[f]
    return L.AZ.get(canon_token(f))


def _negated_stem(tok: str):
    """ma3jbnich / ما عجبنيش -> polarité du radical, inversée."""
    if AR_RE.search(tok):
        if tok.endswith("ش") and len(tok) > 3:
            v = L.AR.get(tok[:-1])
            if v:
                return -v
        return None
    f = canon_token(fold(tok))
    if f.startswith("ma") and f.endswith("ch") and len(f) > 5:
        v = L.AZ.get(f[2:-2]) or L.AZ.get(f[2:-2] + "i")
        if v:
            return -v
    return None


class BaselineSentiment:
    name = "lexicon-baseline"
    version = "1.0"
    status = "baseline"

    def predict(self, text: str) -> SentimentPrediction:
        toks = TOK.findall(text.lower()) if text else []
        pos = neg = 0.0
        evidence = []
        i = 0
        while i < len(toks):
            t = toks[i]
            # "pas mal" => positif
            if fold(t) == "pas" and i + 1 < len(toks) and fold(toks[i + 1]) == "mal":
                pos += 0.8
                evidence.append("pas mal")
                i += 2
                continue
            v = _negated_stem(t)
            if v is None:
                v = _lookup(t)
                if v:
                    # négation dans les 2 mots précédents
                    window = [fold(x) for x in toks[max(0, i - 2):i]]
                    if any(w in L.NEGATORS and w not in ("ne",) for w in window):
                        v = -v * 0.8
                    elif i > 0 and toks[i - 1] in ("ما",):
                        v = -v
            if v:
                prev = fold(toks[i - 1]) if i > 0 else ""
                nxt = fold(toks[i + 1]) if i + 1 < len(toks) else ""
                if prev in L.INTENSIFIERS_FOLD or nxt in L.INTENSIFIERS_FOLD:
                    v *= 1.4
                evidence.append(t)
                if v > 0:
                    pos += v
                else:
                    neg += -v
            i += 1
        total = pos + neg
        if total == 0:
            scores = {"negative": 0.2, "neutral": 0.6, "positive": 0.2}
            return SentimentPrediction("neutral", 0.55, scores, self.name, self.version, self.status, [])
        net = (pos - neg) / total
        strength = min(1.0, total / 2.0)
        if abs(net) < 0.25:
            label, conf = "neutral", 0.5 + 0.1 * (1 - abs(net))
        else:
            label = "positive" if net > 0 else "negative"
            conf = 0.55 + 0.4 * abs(net) * strength
        conf = round(min(conf, 0.95), 3)
        rest = (1 - conf) / 2
        scores = {k: rest for k in LABELS}
        scores[label] = conf
        return SentimentPrediction(label, conf, scores, self.name, self.version, self.status, evidence)


class SklearnSentiment:
    """Pipeline scikit-learn entraîné (TF-IDF + LR/SVM, etc.) exposant predict_proba et classes_ ⊂ {positive,negative,neutral}."""
    status = "trained"

    def __init__(self, pipeline, meta: dict):
        self.pipe = pipeline
        self.name = meta.get("name", "sentiment-sklearn")
        self.version = str(meta.get("version", "custom"))

    def predict(self, text: str) -> SentimentPrediction:
        proba = self.pipe.predict_proba([text])[0]
        scores = {str(c): float(p) for c, p in zip(self.pipe.classes_, proba)}
        label = max(scores, key=scores.get)
        return SentimentPrediction(label, round(scores[label], 4), scores, self.name, self.version, self.status, [])


class HFSentiment:
    """Modèle Hugging Face (dossier avec config.json) — requiert torch + transformers installés."""
    status = "trained"

    def __init__(self, path: str, meta: dict):
        from transformers import pipeline  # import tardif : dépendance optionnelle
        self.pipe = pipeline("text-classification", model=path, tokenizer=path, top_k=None, truncation=True, max_length=256)
        self.name = meta.get("name", "sentiment-hf")
        self.version = str(meta.get("version", "custom"))
        self.label_map = {k.lower(): v for k, v in meta.get("label_map", {}).items()}

    def _norm(self, lab: str) -> str:
        lab = lab.lower()
        if lab in self.label_map:
            return self.label_map[lab]
        if lab in ("positive", "pos", "label_2"):
            return "positive"
        if lab in ("negative", "neg", "label_0"):
            return "negative"
        return "neutral"

    def predict(self, text: str) -> SentimentPrediction:
        out = self.pipe(text)[0]
        scores = {"negative": 0.0, "neutral": 0.0, "positive": 0.0}
        for o in out:
            scores[self._norm(o["label"])] += float(o["score"])
        label = max(scores, key=scores.get)
        return SentimentPrediction(label, round(scores[label], 4), scores, self.name, self.version, self.status, [])
