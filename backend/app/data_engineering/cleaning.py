"""Validation, nettoyage, déduplication, gestion des dates / valeurs manquantes."""
import hashlib
import re
from dataclasses import dataclass, field

import pandas as pd

from app.nlp.preprocessing.cleaner import clean_text

NAME_HINTS = {
    "text": ["text", "texte", "comment", "commentaire", "avis", "review", "feedback", "message", "contenu", "content", "body", "verbatim", "تعليق"],
    "date": ["date", "created", "time", "timestamp", "jour", "publie", "posted"],
    "source": ["source", "platform", "plateforme", "canal", "channel", "origine"],
    "rating": ["rating", "note", "score", "stars", "etoiles", "étoiles", "evaluation", "évaluation"],
    "language": ["lang", "langue", "language"],
}
SOURCE_ALIASES = {"google": "google_maps", "google maps": "google_maps", "gmaps": "google_maps", "maps": "google_maps", "facebook": "facebook", "fb": "facebook",
                  "instagram": "instagram", "insta": "instagram", "ig": "instagram", "tiktok": "tiktok", "tik tok": "tiktok"}
VALID_SOURCES = {"manual", "google_maps", "facebook", "instagram", "tiktok"}


def detect_columns(df: pd.DataFrame) -> dict:
    mapping = {k: None for k in NAME_HINTS}
    cols = list(df.columns)
    low = {c: str(c).strip().lower() for c in cols}
    for field_, hints in NAME_HINTS.items():
        for c in cols:
            if any(h == low[c] for h in hints) or any(h in low[c] for h in hints):
                if c not in mapping.values():
                    mapping[field_] = c
                    break
    if mapping["text"] is None and len(df):
        # colonne texte = celle à la longueur moyenne la plus grande
        avg = {c: df[c].astype(str).str.len().mean() for c in cols if c not in mapping.values()}
        if avg:
            best = max(avg, key=avg.get)
            if avg[best] >= 15:
                mapping["text"] = best
    return mapping


def text_hash(text: str) -> str:
    norm = re.sub(r"\s+", " ", text.strip().lower())
    return hashlib.sha256(norm.encode("utf-8")).hexdigest()


def parse_date(v):
    if v is None or str(v).strip() == "":
        return None
    for dayfirst in (False, True):
        d = pd.to_datetime(str(v), errors="coerce", dayfirst=dayfirst, utc=True)
        if not pd.isna(d):
            return d.to_pydatetime()
    return None


def parse_rating(v):
    try:
        x = float(str(v).replace(",", ".").strip())
        return x if 0 <= x <= 10 else None
    except (ValueError, TypeError):
        return None


@dataclass
class CleanResult:
    rows: list = field(default_factory=list)
    rejected: list = field(default_factory=list)  # {"row": n, "reason": str}
    duplicates_in_file: int = 0
    missing_dates: int = 0
    stats: dict = field(default_factory=dict)


def clean_dataframe(df: pd.DataFrame, mapping: dict, default_source: str = "manual", min_len: int = 3, max_len: int = 5000) -> CleanResult:
    res = CleanResult()
    tcol = mapping.get("text")
    if not tcol or tcol not in df.columns:
        raise ValueError("Colonne texte non définie.")
    seen = set()
    for idx, rec in enumerate(df.to_dict("records")):
        n = idx + 2  # numéro de ligne dans le fichier (en-tête = 1)
        raw = rec.get(tcol)
        if raw is None or str(raw).strip() == "" or str(raw).lower() == "nan":
            res.rejected.append({"row": n, "reason": "texte manquant"})
            continue
        text = str(raw).strip()
        if len(clean_text(text)) < min_len:
            res.rejected.append({"row": n, "reason": "texte trop court / sans contenu"})
            continue
        text = text[:max_len]
        h = text_hash(text)
        if h in seen:
            res.duplicates_in_file += 1
            continue
        seen.add(h)
        date = parse_date(rec.get(mapping["date"])) if mapping.get("date") else None
        if date is None:
            res.missing_dates += 1
        src = default_source
        if mapping.get("source"):
            s = str(rec.get(mapping["source"], "")).strip().lower()
            src = SOURCE_ALIASES.get(s, s if s in VALID_SOURCES else default_source)
        res.rows.append({"original_text": text, "text_hash": h, "feedback_date": date, "source": src,
                         "rating": parse_rating(rec.get(mapping["rating"])) if mapping.get("rating") else None,
                         "language": (str(rec.get(mapping["language"], "")).strip().lower() or None) if mapping.get("language") else None})
    res.stats = {"total": len(df), "valid": len(res.rows), "rejected": len(res.rejected), "duplicates_in_file": res.duplicates_in_file, "missing_dates": res.missing_dates}
    return res
