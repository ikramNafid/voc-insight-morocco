"""Lexiques de polarité (baseline). Couverture volontairement modeste : à remplacer par un modèle entraîné."""
from app.nlp.preprocessing.arabizi_normalizer import canon_token
from app.nlp.preprocessing.cleaner import fold

FR_EN_POS = """bon bonne bons excellent excellente excellents super parfait parfaite genial geniale top rapide rapides satisfait satisfaite
satisfaits recommande recommandé merci magnifique formidable adore adoré content contente ravi ravie impeccable efficace agreable
professionnel professionnelle sympa meilleur meilleure bravo propre qualite superbe incroyable fiable serviable aimable souriant
good great amazing perfect fast love loved best happy recommend awesome nice wonderful helpful friendly excellent fantastic
emojipos soigne soignee ponctuel ponctuelle simple facile pratique fluide""".split()
FR_EN_NEG = """mauvais mauvaise mauvaises nul nulle lent lente lents lentes lenteur decu decue decevant decevante horrible catastrophe catastrophique
arnaque cher chere chers coûteux couteux retard retards casse cassé defectueux probleme problemes pire deplorable inacceptable
sale froid mediocre desagreable impoli impolie attente erreur abime abimee perdu fuyez deteste nulle lamentable decevants
bad terrible slow late poor worst expensive broken disappointed awful scam rude horrible useless dirty hate
emojineg bug bugs plante plantage compliquee complique inutile fragile arrogant absent injoignable rupture indisponible""".split()
# Mots dont le sens dépend du contexte (aspect, pas polarité) volontairement absents : prix, qualité, produit, service.
FR_EN_NEG_FOLD = None

AZ_POS = """mzyan mzyana mezyan zwin zwina zwine top nadi nqi 3jbni 3jebni 3jbtni 9wi 9wiya tamam chokran choukran merci bravo ra3i3 momtaz
jayid jayyid sri3 sari3 rkhis hamdullah lhamdolillah mrid kamel kaml m9ad mrta7 m3a9ol professionnel serieux khdma mnadma""".split()
AZ_NEG = """khayb khayba khaybin ghali ghalya m3ttel mt3tel t2khir ta2khir tkhir mochkil mouchkil machakil mshakil bti2 bat2 batii nssab nasab
3yan l3yan kharban khsara khasara karitha katha mkasser mkassr mkssr zine9 la3b9 mkaynch makaynch ma3jbnich zero""".split()

AR_POS = """ممتاز ممتازة رائع رائعة جيد جيدة جميل جميلة مزيان مزيانة زوين زوينة حسن سريع سريعة شكرا نوصي مرضي عجبني عجبتني
نظيف نظيفة ممتازين احسن أحسن افضل أفضل بنين مريح موصي كيفاش_زوين رائعين رااائع نقي نقية موثوق متميز""".split()
AR_NEG = """سيء سيئة سيئين خايب خايبة مشكل مشاكل بطيء بطيئة غالي غالية تأخر تاخر تاخير تأخير كارثة نصب نصاب محتال خسارة ضعيف
مخيب رديء وسخ معطل مكسر مكسور مقرف فاشل سخيف حرام""".split()

POS_W = {"top": 1.0}
INTENSIFIERS_FOLD = {"tres", "trop", "vraiment", "super", "very", "really", "extremely", "bzaf", "bzzaf", "بزاف", "جدا", "ظافية"}
NEGATORS = {"pas", "jamais", "aucun", "aucune", "sans", "non", "not", "no", "never", "machi", "mashi", "ماشي", "ما", "لا", "مكاينش", "makaynch", "mkaynch", "makayn", "nothing", "rien", "ne"}
NEG_SUFFIX_PREFIX = ("ma",)  # ma3jbnich, ma...ch
AR_NEG_STEM_PREFIX = "ما"


def _build():
    fr_en = {}
    for w in FR_EN_POS:
        fr_en[fold(w)] = 1.0
    for w in FR_EN_NEG:
        fr_en[fold(w)] = -1.0
    # polysémiques / faible poids
    fr_en["qualite"] = 0.0
    fr_en.pop("qualite")
    for w in ("cher", "chere", "chers", "couteux", "coûteux", "expensive"):
        fr_en[fold(w)] = -0.8
    az = {}
    for w in AZ_POS:
        az[canon_token(fold(w))] = 1.0
    for w in AZ_NEG:
        az[canon_token(fold(w))] = -1.0
    ar = {}
    for w in AR_POS:
        ar[w] = 1.0
    for w in AR_NEG:
        ar[w] = -1.0
    return fr_en, az, ar


FR_EN, AZ, AR = _build()
