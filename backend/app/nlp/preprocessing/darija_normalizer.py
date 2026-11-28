"""Normalisation de l'arabe / Darija en écriture arabe."""
import re

_ALEF = re.compile("[إأآٱ]")
_VARIANTS = {
    "ى": "ي", "ة": "ه", "ؤ": "و", "ئ": "ي",
    "گ": "ك", "ڭ": "ق", "پ": "ب", "ڤ": "ف", "چ": "ش",
}
_REPEAT = re.compile(r"([\u0600-\u06FF])\1{2,}")
AR_TOKEN = re.compile(r"[\u0600-\u06FF]+")


def normalize_arabic_token(tok: str) -> str:
    t = _ALEF.sub("ا", tok)
    for a, b in _VARIANTS.items():
        t = t.replace(a, b)
    return t


def normalize_darija(text: str) -> str:
    t = _REPEAT.sub(r"\1\1", text)
    return AR_TOKEN.sub(lambda m: normalize_arabic_token(m.group(0)), t)
