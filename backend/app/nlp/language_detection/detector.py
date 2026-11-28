from app.nlp.language_detection.model import HeuristicLanguageDetector, TrainedLanguageDetector  # noqa: F401


def detect_language(text: str) -> tuple[str, float]:
    from app.nlp.model_loader.loader import registry
    return registry.language_detector().detect(text)
