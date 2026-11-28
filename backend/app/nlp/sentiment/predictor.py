from app.nlp.sentiment.model import SentimentPrediction


def predict_sentiment(text: str) -> SentimentPrediction:
    from app.nlp.model_loader.loader import registry
    return registry.sentiment().predict(text)
