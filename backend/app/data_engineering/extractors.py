"""Extraction : CSV, XLSX, PDF (texte + OCR optionnel), DOCX -> DataFrame."""
import io
import re
from pathlib import Path

import pandas as pd

MAX_PDF_PAGES = 200
ALLOWED = {".csv": "csv", ".xlsx": "xlsx", ".pdf": "pdf", ".docx": "docx"}
MAGIC = {"pdf": b"%PDF", "xlsx": b"PK", "docx": b"PK"}


class ExtractionError(Exception):
    pass


def detect_type(filename: str) -> str:
    ext = Path(filename).suffix.lower()
    if ext not in ALLOWED:
        raise ExtractionError(f"Format non supporté ({ext or 'sans extension'}). Formats acceptés : CSV, XLSX, PDF, DOCX.")
    return ALLOWED[ext]


def check_magic(kind: str, head: bytes):
    m = MAGIC.get(kind)
    if m and not head.startswith(m):
        raise ExtractionError("Le contenu du fichier ne correspond pas à son extension.")


def read_csv(data: bytes) -> pd.DataFrame:
    last = None
    for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
        try:
            text = data.decode(enc)
            break
        except UnicodeDecodeError as e:
            last = e
    else:
        raise ExtractionError(f"Encodage illisible : {last}")
    # Séparateur déduit de la ligne d'en-tête : un fichier à UNE seule colonne (en-tête sans séparateur)
    # ne doit pas être découpé sur les virgules présentes dans les commentaires (sinon des lignes seraient perdues).
    header = text.lstrip("\ufeff").split("\n", 1)[0]
    present = [c for c in (",", ";", "\t", "|") if c in header]
    sep = max(present, key=lambda c: header.count(c)) if present else "\x1f"
    try:
        return pd.read_csv(io.StringIO(text), sep=sep, dtype=str, keep_default_na=False, engine="python", on_bad_lines="skip")
    except Exception as e:
        raise ExtractionError(f"CSV invalide : {e}")


def read_xlsx(data: bytes) -> pd.DataFrame:
    try:
        return pd.read_excel(io.BytesIO(data), dtype=str, engine="openpyxl").fillna("")
    except Exception as e:
        raise ExtractionError(f"Fichier Excel invalide : {e}")


def _ocr_page(page) -> str:
    try:
        import pytesseract  # dépendance optionnelle
        img = page.to_image(resolution=200).original
        return pytesseract.image_to_string(img, lang="fra+ara+eng")
    except Exception:
        return ""


def read_pdf(data: bytes) -> tuple[pd.DataFrame, dict]:
    import pdfplumber
    paras, ocr_pages, empty_pages = [], 0, 0
    try:
        with pdfplumber.open(io.BytesIO(data)) as pdf:
            for i, page in enumerate(pdf.pages[:MAX_PDF_PAGES]):
                txt = page.extract_text() or ""
                if len(txt.strip()) < 20:
                    ocr = _ocr_page(page)
                    if ocr.strip():
                        txt, ocr_pages = ocr, ocr_pages + 1
                    else:
                        empty_pages += 1
                paras += _split_paragraphs(txt)
    except Exception as e:
        raise ExtractionError(f"PDF illisible : {e}")
    info = {"ocr_pages": ocr_pages, "pages_without_text": empty_pages}
    if not paras and empty_pages:
        info["warning"] = "Aucun texte extrait. PDF scanné ? Installez Tesseract + pytesseract pour activer l'OCR (voir README)."
    return pd.DataFrame({"text": paras}), info


def _split_paragraphs(txt: str) -> list[str]:
    """Découpe en feedbacks : blocs séparés par une ligne vide, puis une nouvelle entrée après chaque ligne
    se terminant par une ponctuation de fin de phrase (gère le « un avis par ligne » comme les paragraphes enroulés)."""
    out = []
    for block in re.split(r"\n\s*\n", txt):
        cur: list[str] = []
        for line in block.split("\n"):
            line = line.strip()
            if not line:
                continue
            cur.append(line)
            if re.search(r"[.!?…؟]$", line):
                out.append(" ".join(cur))
                cur = []
        if cur:
            out.append(" ".join(cur))
    return [p for p in (re.sub(r"\s+", " ", x).strip() for x in out) if len(p) >= 8]


def read_docx(data: bytes) -> pd.DataFrame:
    import docx
    try:
        d = docx.Document(io.BytesIO(data))
    except Exception as e:
        raise ExtractionError(f"DOCX illisible : {e}")
    rows = [p.text.strip() for p in d.paragraphs if len(p.text.strip()) >= 8]
    for t in d.tables:
        for r in t.rows:
            cells = [c.text.strip() for c in r.cells if c.text.strip()]
            if cells:
                rows.append(" | ".join(dict.fromkeys(cells)))
    return pd.DataFrame({"text": rows})


def extract(kind: str, data: bytes) -> tuple[pd.DataFrame, dict]:
    if kind == "csv":
        return read_csv(data), {}
    if kind == "xlsx":
        return read_xlsx(data), {}
    if kind == "pdf":
        return read_pdf(data)
    if kind == "docx":
        return read_docx(data), {}
    raise ExtractionError("Type inconnu")
