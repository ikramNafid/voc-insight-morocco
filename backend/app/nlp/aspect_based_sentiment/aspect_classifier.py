"""ABSA : segmentation en propositions, aspects par proposition, sentiment par proposition."""
import re
from dataclasses import dataclass

from app.nlp.aspect_based_sentiment.aspect_extractor import AspectExtractor

SPLIT_RE = re.compile(
    r"[.;!?\n,،؛]+|\b(?:mais|cependant|toutefois|pourtant|par contre|alors que|but|however|although|though|walakin|walaken|bassah|lakin)\b|(?<![\u0600-\u06FF])(?:ولكن|لكن|بصح|لاكن)(?![\u0600-\u06FF])",
    flags=re.IGNORECASE,
)
WEAK_SPLIT_RE = re.compile(r"\s+(?:et|and|w|و)\s+", flags=re.IGNORECASE)


@dataclass
class AspectSentiment:
    aspect: str
    label: str
    confidence: float
    evidence: str


def split_clauses(text: str) -> list[str]:
    parts = [p.strip() for p in SPLIT_RE.split(text) if p and p.strip()]
    out = []
    for p in parts:
        out.extend(x.strip() for x in WEAK_SPLIT_RE.split(p) if x.strip())
    return out


class AspectSentimentAnalyzer:
    name = "absa-lexicon-clause"
    version = "1.0"
    status = "baseline"

    def __init__(self, sentiment_predictor, extractor: AspectExtractor | None = None, trained_classifier=None):
        self.sp = sentiment_predictor
        self.ex = extractor or AspectExtractor()
        self.trained = trained_classifier  # optionnel : poids ABSA entraînés

    def analyze(self, text: str) -> list[AspectSentiment]:
        clauses = split_clauses(text) or [text]
        info = []
        for c in clauses:
            matches = self.ex.extract(c)
            if self.trained is not None:
                allowed = set(self.ex.aspects)
                known = {m.aspect for m in matches}
                matches += [m for m in self.trained.predict(c) if m.aspect in allowed and m.aspect not in known]
            info.append((c, matches, self.sp.predict(c)))
        results: dict[str, AspectSentiment] = {}
        for i, (c, matches, pred) in enumerate(info):
            if not matches:
                continue
            label, conf = pred.label, pred.confidence
            # "livraison et service excellents" : proposition à aspect sans polarité -> hérite de la suivante sans aspect
            if label == "neutral" and i + 1 < len(info) and not info[i + 1][1] and info[i + 1][2].label != "neutral":
                label, conf = info[i + 1][2].label, info[i + 1][2].confidence
            for m in matches:
                prev = results.get(m.aspect)
                # si l'aspect apparaît plusieurs fois, on garde la mention la plus polarisée
                if prev is None or (prev.label == "neutral" and label != "neutral"):
                    results[m.aspect] = AspectSentiment(m.aspect, label, conf, m.evidence)
        return list(results.values())
