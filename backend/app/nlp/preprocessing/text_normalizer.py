"""Pipeline de prétraitement : nettoyage -> langue -> normalisation spécifique."""
from dataclasses import dataclass

from app.nlp.preprocessing.arabizi_normalizer import normalize_arabizi
from app.nlp.preprocessing.cleaner import clean_text, fold
from app.nlp.preprocessing.darija_normalizer import normalize_darija


@dataclass
class NormalizedText:
    original: str
    cleaned: str
    normalized: str
    language: str
    language_confidence: float


def normalize_for_language(cleaned: str, language: str) -> str:
    if language == "arabizi":
        return normalize_arabizi(cleaned)
    if language in ("darija", "arabic"):
        return normalize_darija(cleaned)
    if language == "mixed":
        return normalize_darija(cleaned)
    return fold(cleaned)


def preprocess(original: str, detector=None) -> NormalizedText:
    from app.nlp.model_loader.loader import registry  # import tardif (évite cycle)

    detector = detector or registry.language_detector()
    cleaned = clean_text(original)
    lang, conf = detector.detect(cleaned)
    return NormalizedText(original, cleaned, normalize_for_language(cleaned, lang), lang, conf)
