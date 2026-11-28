"""Normalisation de l'Arabizi marocain (Darija en caractères latins + chiffres)."""
import re

# chiffres usuels -> forme canonique latine. Même fonction appliquée aux lexiques => cohérence.
DIGIT_MAP = {"5": "kh", "7": "h", "9": "q", "8": "gh", "6": "t"}
_REPEAT = re.compile(r"([a-z])\1+")
_WORD_WITH_DIGIT = re.compile(r"[a-z]+[2-9][a-z0-9]*|[2-9][a-z]+[a-z0-9]*")
TOKEN_RE = re.compile(r"[a-z0-9']+")


def canon_token(tok: str) -> str:
    """Forme canonique d'un mot arabizi : minuscule, chiffres->lettres, lettres répétées réduites."""
    t = tok.lower().replace("'", "")
    for d, rep in DIGIT_MAP.items():
        t = t.replace(d, rep)
    t = _REPEAT.sub(r"\1", t)
    return t


def has_arabizi_digits(text: str) -> bool:
    return bool(_WORD_WITH_DIGIT.search(text.lower()))


def normalize_arabizi(text: str) -> str:
    return " ".join(canon_token(t) for t in TOKEN_RE.findall(text.lower()))
