"""Extraction d'aspects par lexique multilingue + mots-clés personnalisés de l'entreprise."""
import re
from dataclasses import dataclass

from app.nlp.preprocessing.arabizi_normalizer import canon_token
from app.nlp.preprocessing.cleaner import fold

DEFAULT_ASPECTS: dict[str, list[str]] = {
    "Prix": ["prix", "cher", "chere", "couteux", "tarif", "tarifs", "cout", "abordable", "promo", "promotion", "reduction", "price", "expensive", "cheap", "cost", "pricey",
             "ثمن", "الثمن", "سعر", "الاسعار", "اسعار", "غالي", "غالية", "رخيص", "taman", "tman", "ghali", "ghalya", "rkhis", "flous", "soum"],
    "Qualité": ["qualite", "produit", "produits", "materiaux", "solide", "fragile", "defectueux", "defaut", "casse", "durable", "finition", "quality", "product", "material",
                "جودة", "الجودة", "منتج", "المنتوج", "المنتوجات", "الكواليتي", "jawda", "jouda", "kalite", "kwaliti", "qualiti"],
    "Livraison": ["livraison", "livre", "livreur", "colis", "delai", "delais", "retard", "expedition", "expedie", "reception", "delivery", "shipping", "shipped", "courier",
                  "توصيل", "التوصيل", "الليفريزون", "ليفراسيون", "تاخير", "الكولي", "الطلبية", "tawsil", "twsil", "livraizon", "livrezon", "kolis", "t2khir", "ta2khir"],
    "Service client": ["service", "client", "clients", "support", "accueil", "personnel", "equipe", "vendeur", "vendeuse", "conseiller", "reponse", "sav", "reclamation", "remboursement",
                       "staff", "customer", "agent", "employe", "serveur", "خدمة", "الخدمة", "زبناء", "الزبناء", "الموظف", "الموظفين", "الاستقبال", "khedma", "khidma", "zbon", "zbnae", "mowadaf", "istiqbal"],
    "Expérience utilisateur": ["site", "application", "app", "interface", "navigation", "paiement", "commande", "panier", "bug", "bugs", "plante", "connexion", "ergonomie", "website", "checkout",
                               "تطبيق", "الموقع", "الطلب", "tatbiq", "payement"],
    "Disponibilité": ["disponible", "disponibilite", "stock", "rupture", "indisponible", "epuise", "available", "availability", "متوفر", "متوفرة", "موجود", "mojod", "mawjod", "mtwafer"],
    "Emballage": ["emballage", "emballe", "packaging", "paquet", "boite", "carton", "sachet", "pack", "package", "box", "تغليف", "الغلاف", "التغليف", "tghlif", "taghlif", "embalage"],
}

TOK = re.compile(r"[\u0600-\u06FF]+|[A-Za-z0-9']+")
AR_RE = re.compile(r"[\u0600-\u06FF]")


def _forms(tok: str) -> set[str]:
    t = tok.lower()
    if AR_RE.search(t):
        return {t}
    f = fold(t)
    return {f, canon_token(f)}


@dataclass
class AspectMatch:
    aspect: str
    evidence: str


class AspectExtractor:
    def __init__(self, aspects: dict[str, list[str]] | None = None):
        self.aspects = aspects or DEFAULT_ASPECTS
        self.exact: dict[str, set[str]] = {}
        self.prefix: dict[str, list[str]] = {}
        for name, kws in self.aspects.items():
            ex, pre = set(), []
            for kw in list(kws) + [name]:
                for tok in TOK.findall(kw.lower()):
                    forms = _forms(tok)
                    ex |= forms
                    if len(tok) >= 6 and not AR_RE.search(tok):
                        pre += list(forms)
            self.exact[name], self.prefix[name] = ex, pre

    def extract(self, text: str) -> list[AspectMatch]:
        found: dict[str, str] = {}
        for tok in TOK.findall(text.lower()):
            forms = _forms(tok)
            for name in self.aspects:
                if name in found:
                    continue
                if forms & self.exact[name] or any(f.startswith(p) for f in forms for p in self.prefix[name]):
                    found[name] = tok
        return [AspectMatch(a, ev) for a, ev in found.items()]
