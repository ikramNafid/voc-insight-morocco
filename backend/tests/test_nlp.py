import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.nlp.aspect_based_sentiment.aspect_classifier import AspectSentimentAnalyzer
from app.nlp.aspect_based_sentiment.evaluator import evaluate_pairs
from app.nlp.language_detection.model import HeuristicLanguageDetector
from app.nlp.preprocessing.arabizi_normalizer import canon_token
from app.nlp.preprocessing.cleaner import clean_text
from app.nlp.preprocessing.text_normalizer import normalize_for_language
from app.nlp.recommendations.recommendation_engine import build_recommendations
from app.nlp.sentiment.evaluator import evaluate
from app.nlp.sentiment.model import BaselineSentiment


def test_cleaner_keeps_signal():
    t = clean_text("Super produit!!! https://x.co @marque 😍 <b>top</b>")
    assert "http" not in t and "@" not in t and "emojipos" in t and "<b>" not in t


def test_arabizi_canonical():
    assert canon_token("5ayb") == "khayb" and canon_token("mzyaaan") == "mzyan"


def test_language_detection():
    d = HeuristicLanguageDetector()
    assert d.detect("Livraison très lente et service nul")[0] == "french"
    assert d.detect("The delivery was very slow and the product is bad")[0] == "english"
    assert d.detect("mzyan bzaf wach kayn stock")[0] == "arabizi"
    assert d.detect("المنتوج زوين بزاف ديال بصح")[0] == "darija"
    assert d.detect("الخدمة ممتازة والجودة عالية")[0] == "arabic"


def test_sentiment_baseline_multilingual():
    s = BaselineSentiment()
    assert s.predict("service nul, très décevant").label == "negative"
    assert s.predict("excellent produit, je recommande").label == "positive"
    assert s.predict("ma3jbnich had l produit").label == "negative"
    assert s.predict("التوصيل بطيء").label == "negative"
    assert s.predict("Colis reçu ce matin").label == "neutral"


def test_absa_mixed_review():
    a = AspectSentimentAnalyzer(BaselineSentiment())
    res = {x.aspect: x.label for x in a.analyze(normalize_for_language(clean_text("Livraison lente, mais produit de très bonne qualité"), "french"))}
    assert res["Livraison"] == "negative" and res["Qualité"] == "positive"


def test_evaluator_metrics():
    m = evaluate(["positive", "negative", "neutral", "positive"], ["positive", "negative", "positive", "positive"])
    assert m["accuracy"] == 0.75 and 0 < m["macro_f1"] < 1
    p = evaluate_pairs([{("Prix", "negative")}], [{("Prix", "negative"), ("Qualité", "positive")}])
    assert p["pair_recall"] == 1.0 and p["pair_precision"] == 0.5


def test_recommendations_only_with_evidence():
    assert build_recommendations({"Prix": {"pos": 1, "neg": 2, "neu": 0}}) == []  # trop peu de mentions
    recs = build_recommendations({"Livraison": {"pos": 2, "neg": 8, "neu": 0}}, {"Livraison": {"pos": 8, "neg": 2, "neu": 0}})
    assert recs and recs[0]["priority"] == "high" and recs[0]["evidence"]["mentions"] == 10
