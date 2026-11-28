"""Registre des modèles : détecte les poids, charge, gère l'indisponibilité, permet le remplacement à chaud.

Convention (voir docs/NLP.md) :
  weights/sentiment/model.joblib        pipeline sklearn (predict_proba)   |  weights/sentiment/config.json (modèle HF)
  weights/sentiment/metadata.json       {"name","version","metrics","trained_at","label_map"}
  weights/language_detection/model.joblib
  weights/absa/aspect_model.joblib      optionnel : classifieur d'aspects multi-label
Sans poids => baselines clairement étiquetées status="baseline".
"""
import json
import logging
import threading
from pathlib import Path

from app.core.config import settings
from app.nlp.aspect_based_sentiment.aspect_classifier import AspectSentimentAnalyzer
from app.nlp.aspect_based_sentiment.aspect_extractor import AspectExtractor, AspectMatch
from app.nlp.language_detection.model import HeuristicLanguageDetector, TrainedLanguageDetector
from app.nlp.sentiment.model import BaselineSentiment, HFSentiment, SklearnSentiment

log = logging.getLogger("voc.nlp")


class TrainedAspectClassifier:
    """Enveloppe d'un pipeline multi-label (predict_proba -> liste par aspect) avec classes_ = noms d'aspects."""
    def __init__(self, pipe, threshold=0.5):
        self.pipe, self.threshold = pipe, threshold

    def predict(self, text: str):
        proba = self.pipe.predict_proba([text])
        row = proba[0] if hasattr(proba, "__getitem__") else proba
        return [AspectMatch(str(c), "model") for c, p in zip(self.pipe.classes_, row) if p >= self.threshold]


def _meta(dirpath: Path) -> dict:
    f = dirpath / "metadata.json"
    if f.exists():
        try:
            return json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            log.warning("metadata.json illisible dans %s", dirpath)
    return {}


class ModelRegistry:
    def __init__(self):
        self._lock = threading.Lock()
        self._cache: dict = {}
        self.errors: dict[str, str] = {}

    @property
    def root(self) -> Path:
        p = Path(settings.WEIGHTS_DIR)
        return p if p.is_absolute() else Path(__file__).resolve().parents[3] / p

    def reload(self):
        with self._lock:
            self._cache.clear()
            self.errors.clear()

    def _joblib(self, path: Path):
        import joblib
        return joblib.load(path)

    def sentiment(self):
        with self._lock:
            if "sentiment" in self._cache:
                return self._cache["sentiment"]
            d = self.root / "sentiment"
            model = None
            try:
                if (d / "model.joblib").exists():
                    model = SklearnSentiment(self._joblib(d / "model.joblib"), _meta(d))
                elif (d / "config.json").exists():
                    model = HFSentiment(str(d), _meta(d))
            except Exception as e:  # poids présents mais inutilisables -> repli explicite
                self.errors["sentiment"] = f"{type(e).__name__}: {e}"
                log.error("Chargement sentiment échoué, repli baseline : %s", e)
            self._cache["sentiment"] = model or BaselineSentiment()
            return self._cache["sentiment"]

    def language_detector(self):
        with self._lock:
            if "lang" in self._cache:
                return self._cache["lang"]
            d = self.root / "language_detection"
            det = None
            try:
                if (d / "model.joblib").exists():
                    det = TrainedLanguageDetector(self._joblib(d / "model.joblib"), _meta(d))
            except Exception as e:
                self.errors["language_detection"] = f"{type(e).__name__}: {e}"
            self._cache["lang"] = det or HeuristicLanguageDetector()
            return self._cache["lang"]

    def absa(self, aspects: dict[str, list[str]] | None = None) -> AspectSentimentAnalyzer:
        trained = None
        d = self.root / "absa"
        try:
            if (d / "aspect_model.joblib").exists():
                trained = TrainedAspectClassifier(self._joblib(d / "aspect_model.joblib"))
        except Exception as e:
            self.errors["absa"] = f"{type(e).__name__}: {e}"
        analyzer = AspectSentimentAnalyzer(self.sentiment(), AspectExtractor(aspects), trained)
        if trained:
            analyzer.status, analyzer.version = "trained", _meta(d).get("version", "custom")
        return analyzer

    def describe(self) -> list[dict]:
        """État de chaque module NLP (pour le monitoring admin et model_versions)."""
        s, l = self.sentiment(), self.language_detector()
        a = self.absa()
        out = []
        for task, m, folder in (("sentiment", s, "sentiment"), ("language_detection", l, "language_detection"), ("absa", a, "absa")):
            d = self.root / folder
            meta = _meta(d)
            out.append({"task": task, "name": getattr(m, "name", task), "version": str(getattr(m, "version", "1.0")), "status": getattr(m, "status", "baseline"),
                        "weights_path": str(d), "weights_present": any(p.name != ".gitkeep" for p in d.glob("*")) if d.exists() else False,
                        "metrics": meta.get("metrics"), "trained_at": meta.get("trained_at"), "error": self.errors.get(task)})
        out.append({"task": "topic_modeling", "name": "tfidf-nmf", "version": "1.0", "status": "fit_on_demand", "weights_path": str(self.root / "topic_modeling"),
                    "weights_present": False, "metrics": None, "trained_at": None, "error": None})
        return out


registry = ModelRegistry()
