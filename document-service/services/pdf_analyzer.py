"""Page analysis: text-vs-scanned decision, OCR fallback, and drawing metadata (title block)."""
from __future__ import annotations

import logging
import os
import re
from typing import Callable, Dict, List, Optional, Tuple

from .common import Line, Word, group_lines, normalize_text
from .image_processor import preprocess_for_ocr
from .ocr_engine import OCRUnavailableError, ocr_available, run_ocr
from .pdf_reader import PageData, PDFDocument

log = logging.getLogger("bom.analyzer")


def _drop_rotated(words: List[Word]) -> List[Word]:
    """Vertical text (dimension values etc.) has tall boxes; it cannot be part of a table row."""
    return [w for w in words if not (len(w.text) >= 3 and w.h > 2.0 * w.w)]


def needs_ocr(page: PageData) -> bool:
    if not page.has_text:
        return True
    # a full-page raster with only a thin text layer is a scan
    return page.image_coverage > 0.7 and len(page.words) < 40


def analyze_pages(
    doc: PDFDocument,
    force_ocr: bool = False,
    pages: Optional[List[int]] = None,
    warnings: Optional[List[str]] = None,
) -> List[PageData]:
    warnings = warnings if warnings is not None else []
    result: List[PageData] = []
    indices = pages if pages is not None else list(range(doc.page_count))
    for i in indices:
        page = doc.read_page(i)
        if force_ocr or needs_ocr(page):
            _ocr_page(doc, i, page, warnings)
        page.words = _drop_rotated(page.words)
        result.append(page)
    return result


def _ocr_page(doc: PDFDocument, index: int, page: PageData, warnings: List[str]) -> None:
    if not ocr_available():
        warnings.append(
            f"Page {page.number} has no selectable text and OCR is unavailable "
            "(install Tesseract and set TESSERACT_CMD); the page was skipped."
        )
        return
    try:
        longest_pt = max(page.width, page.height)
        # small pages (e.g. a screenshot) are enlarged so tiny letters stay readable;
        # big sheets (A3 and up) keep the cheaper setting
        dpi = max(int(os.getenv("OCR_DPI", "250")), int(72 * 3500 / longest_pt))
        img, zoom = doc.render_page(index, dpi=dpi, max_side=int(os.getenv("OCR_MAX_SIDE", "4500")))
        clean = preprocess_for_ocr(img)
        words = run_ocr(clean, zoom)
        page.words = words
        page.ocr_image = clean
        page.ocr_gray = img
        page.ocr_scale = zoom
        page.mode = "ocr"
        page.ocr_engine = "tesseract"
        if not words:
            warnings.append(f"OCR found no text on page {page.number}.")
    except OCRUnavailableError as exc:
        warnings.append(f"Page {page.number}: {exc}")
    except Exception as exc:  # noqa: BLE001
        log.exception("OCR failed")
        warnings.append(f"Page {page.number}: OCR failed ({type(exc).__name__}).")


# ======================================================================================
# drawing metadata (title block) - only values that are actually printed are returned
# ======================================================================================
_LABELS: Dict[str, Tuple[Tuple[str, ...], ...]] = {
    "drawing_number": (("drawing", "dwg", "document", "doc"), ("no", "number", "nr", "num", "n")),
    "revision": (("revision", "rev", "indice", "issue"),),
    "title": (("title",),),
    "scale": (("scale", "echelle"),),
    "sheet": (("sheet",),),
    "date": (("date",),),
}
_ALL_LABEL_WORDS = {t for seq in _LABELS.values() for alts in seq for t in alts} | {"approved", "checked", "drawn", "by", "size", "mass", "weight", "material", "unit"}

_VALID = {
    "drawing_number": re.compile(r"^(?=.*\d)[A-Za-z0-9][A-Za-z0-9._/\-]{2,}$"),
    "revision": re.compile(r"^[A-Za-z0-9][A-Za-z0-9.\-]{0,5}$"),
    "scale": re.compile(r"^(\d+(\.\d+)?\s*[:/]\s*\d+(\.\d+)?|NTS)$", re.I),
    "sheet": re.compile(r"^\d+(\s*(/|of|OF)\s*\d+)?$"),
    "date": re.compile(r"^(\d{1,4}[./-]\d{1,2}[./-]\d{1,4}|\d{1,2}[ -][A-Za-z]{3,9}[ -]\d{2,4})$"),
    "title": re.compile(r"^.{2,80}$"),
}
_MULTI = {"scale": 3, "sheet": 3, "date": 3, "title": 8, "drawing_number": 1, "revision": 1}


def _tok(w: Word) -> Optional[str]:
    t = normalize_text(w.text).split()
    return t[0] if len(t) == 1 else None


def _find_label_runs(line: Line, seq) -> List[Tuple[int, int]]:
    out = []
    n = len(seq)
    for s in range(len(line.words) - n + 1):
        if all((_tok(line.words[s + k]) in seq[k]) for k in range(n)):
            out.append((s, s + n))
    return out


def extract_metadata(pages: List[PageData]) -> Dict[str, str]:
    best: Dict[str, Tuple[float, str]] = {}
    for page in pages:
        lines = group_lines(page.words)
        for li, line in enumerate(lines):
            for field_name, seq in _LABELS.items():
                for s, e in _find_label_runs(line, seq):
                    value = _value_after(line, e) or _value_below(lines, li, line.words[s], line.words[e - 1])
                    value = _validate(field_name, value)
                    if not value:
                        continue
                    anchor = line.words[s]
                    score = anchor.cx / page.width + anchor.cy / page.height  # title blocks sit lower-right
                    if field_name not in best or score > best[field_name][0]:
                        best[field_name] = (score, value)
    return {k: v for k, (_, v) in best.items()}


def _value_after(line: Line, end: int) -> Optional[List[str]]:
    vals: List[str] = []
    h = line.h
    prev = line.words[end - 1]
    for w in line.words[end:]:
        if w.x0 - prev.x1 > 6 * h and vals:
            break
        if not vals and not normalize_text(w.text):
            prev = w
            continue                      # skip ':' separators
        if _tok(w) in _ALL_LABEL_WORDS:
            break                         # next label reached: value is not on this line
        vals.append(w.text.strip(":"))
        prev = w
    return vals or None


def _value_below(lines: List[Line], li: int, first: Word, last: Word) -> Optional[List[str]]:
    for nxt in lines[li + 1: li + 3]:
        if nxt.y0 - lines[li].y1 > 3 * lines[li].h:
            break
        ws = [w for w in nxt.words if w.x1 >= first.x0 - 3 and w.x0 <= last.x1 + 60]
        if ws:
            return [w.text for w in ws]
    return None


def _validate(field_name: str, parts: Optional[List[str]]) -> Optional[str]:
    if not parts:
        return None
    limit = _MULTI[field_name]
    pat = _VALID[field_name]
    for n in range(1, limit + 1):
        cand = " ".join(parts[:n]).strip()
        if field_name == "title":
            if _tok_label(parts[0]):
                return None
            cand = " ".join(parts[:limit]).strip()
            return cand if pat.match(cand) else None
        if cand and pat.match(cand) and not _tok_label(cand):
            return cand
    return None


def _tok_label(text: str) -> bool:
    t = normalize_text(text).split()
    return bool(t) and t[0] in _ALL_LABEL_WORDS
