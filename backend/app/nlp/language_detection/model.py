"""Détecteur de langue : heuristique (baseline) ou modèle entraîné (weights/language_detection/model.joblib)."""
import re

from app.nlp.preprocessing.arabizi_normalizer import canon_token, has_arabizi_digits
from app.nlp.preprocessing.cleaner import fold

AR_CHARS = re.compile(r"[\u0600-\u06FF]")
LAT_CHARS = re.compile(r"[A-Za-z]")
TOK = re.compile(r"[a-z0-9']+")

DARIJA_AR = {"ديال", "ديالي", "ديالو", "ديالها", "بزاف", "واش", "كاين", "كاينة", "مزيان", "مزيانة", "زوين", "زوينة", "فين",
             "كيفاش", "غادي", "دابا", "بغيت", "شكون", "ماشي", "حيت", "علاش", "خايب", "خايبة", "ماكاينش", "مكاينش",
             "كنت", "لي", "هاد", "هادي", "ديك", "داك", "غالي", "غالية", "فيه", "عجبني", "عجبتني", "مرحبا", "سير", "ولكن", "بصح",
             "بغا", "بلا", "ياك", "والو", "نتا", "نتي", "ديما"}
ARABIZI_WORDS = {w for w in (
    "wach", "bzaf", "bzzaf", "mzyan", "mzyana", "zwin", "zwina", "khayb", "khayba", "safi", "daba", "ghadi", "dyal", "diyal",
    "hna", "wllah", "wallah", "kifach", "kif", "chokran", "choukran", "mrhba", "afak", "bghit", "walakin", "walaken", "bassah",
    "mashi", "machi", "makayn", "makaynch", "ghali", "ghalya", "mochkil", "mouchkil", "nadi", "nqi", "tamam", "hamdullah",
    "alhamdulillah", "sahbi", "khouya", "lhamdolillah", "bnin", "wakha", "hit", "ila", "fin", "3jbni", "3jebni", "9wi",
    "mnin", "9bel", "t2khir", "ta2khir", "livraizon", "khedma", "khidma", "zbon", "taman", "tman", "rkhis", "flous", "3la",
    "lyom", "lbare7", "mazyan", "mezyan", "m3ttel", "metel", "kolchi", "kolshi", "l3yan", "khsara", "karitha",
)}
ARABIZI_CANON = {canon_token(w) for w in ARABIZI_WORDS}
FR_WORDS = set("le la les de des du un une est et très tres pas pour avec qui que je nous vous mais c'est ce cette produit livraison qualité qualite service prix commande très bon bonne mauvais je suis il elle sont été etait était ont sur dans ou où à au aux merci beaucoup toujours jamais rapide lent client".split())
FR_WORDS = {fold(w) for w in FR_WORDS}
EN_WORDS = set("the and is was very not but with for this that product delivery service quality price good bad great terrible slow fast are were have has had you your my it its i we they from".split())


class HeuristicLanguageDetector:
    name = "heuristic-lang"
    version = "1.0"
    status = "baseline"

    def detect(self, text: str) -> tuple[str, float]:
        if not text or not text.strip():
            return "unknown", 0.0
        ar = len(AR_CHARS.findall(text))
        lat = len(LAT_CHARS.findall(text))
        total = ar + lat
        if total == 0:
            return "unknown", 0.0
        ar_ratio = ar / total
        if 0.3 <= ar_ratio <= 0.7:
            return "mixed", 0.6
        if ar_ratio > 0.7:
            toks = set(re.findall(r"[\u0600-\u06FF]+", text))
            hits = len(toks & DARIJA_AR)
            if hits >= 1:
                return "darija", min(0.95, 0.65 + 0.1 * hits)
            return "arabic", 0.75
        low = fold(text)
        toks = TOK.findall(low)
        if not toks:
            return "unknown", 0.0
        arz = sum(1 for t in toks if canon_token(t) in ARABIZI_CANON)
        digits = 1 if has_arabizi_digits(low) else 0
        fr = sum(1 for t in toks if t in FR_WORDS)
        en = sum(1 for t in toks if t in EN_WORDS)
        a_score = arz * 1.2 + digits * 1.5
        scores = {"arabizi": a_score, "french": float(fr), "english": float(en)}
        best = max(scores, key=scores.get)
        if scores[best] == 0:
            return "unknown", 0.3
        tot = sum(scores.values())
        return best, round(min(0.97, 0.5 + 0.5 * scores[best] / tot * min(1, scores[best] / 2)), 3)


class TrainedLanguageDetector:
    """Enveloppe un pipeline scikit-learn (predict_proba) entraîné sur : darija/arabizi/arabic/french/english."""

    status = "trained"

    def __init__(self, pipeline, meta: dict):
        self.pipe = pipeline
        self.name = meta.get("name", "lang-sklearn")
        self.version = meta.get("version", "custom")

    def detect(self, text: str) -> tuple[str, float]:
        if not text.strip():
            return "unknown", 0.0
        proba = self.pipe.predict_proba([text])[0]
        i = int(proba.argmax())
        return str(self.pipe.classes_[i]), float(proba[i])
