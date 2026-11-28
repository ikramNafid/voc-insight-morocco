"""Nettoyage de base : HTML, URL, mentions, emojis, bruit. Le texte original n'est jamais modifié ailleurs."""
import re
import unicodedata

POS_EMOJI = set("😀😃😄😁😆😊🙂😍🥰😘👍👏🙏💯🔥❤💚💙💜💖😎🤩👌✨⭐🌟😋")
NEG_EMOJI = set("😡😠🤬😤😞😔😢😭👎💔😒🙄😩😫🤮🤢😖😣⚠")

URL_RE = re.compile(r"https?://\S+|www\.\S+")
HTML_RE = re.compile(r"<[^>]+>")
MENTION_RE = re.compile(r"[@#]\w+")
SPACES_RE = re.compile(r"\s+")
# caractères répétés 3+ fois -> 2 (ex. "supeeeer" -> "supeer")
REPEAT_RE = re.compile(r"(.)\1{2,}")
DIACRITICS_RE = re.compile(r"[\u064B-\u065F\u0670\u0640]")  # harakat + tatweel


def fold(text: str) -> str:
    """minuscule + suppression des accents latins (é -> e)."""
    t = unicodedata.normalize("NFKD", text.lower())
    return "".join(c for c in t if not unicodedata.combining(c))


def replace_emojis(text: str) -> str:
    out = []
    for ch in text:
        if ch in POS_EMOJI:
            out.append(" emojipos ")
        elif ch in NEG_EMOJI:
            out.append(" emojineg ")
        elif ord(ch) > 0x2000 and unicodedata.category(ch) in ("So", "Sk", "Cs") or ch in "\ufe0f\u200d":
            out.append(" ")
        else:
            out.append(ch)
    return "".join(out)


def clean_text(text: str | None) -> str:
    if not text:
        return ""
    t = unicodedata.normalize("NFKC", str(text))
    t = HTML_RE.sub(" ", t)
    t = URL_RE.sub(" ", t)
    t = MENTION_RE.sub(" ", t)
    t = replace_emojis(t)
    t = DIACRITICS_RE.sub("", t)
    t = REPEAT_RE.sub(r"\1\1", t)
    t = SPACES_RE.sub(" ", t).strip()
    return t
