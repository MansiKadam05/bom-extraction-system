"""End-to-end orchestration: PDF -> pages -> BOM regions -> tables -> validated tables / JSON."""
from __future__ import annotations

import logging
import os
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Tuple

from .bom_detector import detect_bom_regions
from .data_validator import ValidatedTable, validate_table
from .json_generator import build_result
from .ocr_engine import ocr_available
from .pdf_analyzer import analyze_pages, extract_metadata
from .pdf_reader import PageData, PDFDocument, PDFReadError
from .table_extractor import extract_table

log = logging.getLogger("bom.pipeline")

__all__ = ["Analysis", "analyze_pdf", "process_pdf", "PDFReadError"]

MAX_CANDIDATES_PER_PAGE = 4


@dataclass
class Analysis:
    """Everything the pipeline learned about one PDF (used by both the web app and extract.py)."""

    pages: List[PageData]
    tables: List[ValidatedTable]
    warnings: List[str]
    backend: str
    seconds: float
    circles: Dict[int, List[Tuple[float, float, float, float]]] = field(default_factory=dict)


def _overlap(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    iw, ih = min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)
    if iw <= 0 or ih <= 0:
        return 0.0
    return (iw * ih) / max(min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)), 1e-6)


def _tables_on_page(doc: PDFDocument, page: PageData) -> List[ValidatedTable]:
    found: List[ValidatedTable] = []
    try:
        regions = sorted(detect_bom_regions(page), key=lambda r: -len(r.categories))[:MAX_CANDIDATES_PER_PAGE]
    except Exception:  # noqa: BLE001 - one bad page must not stop the whole file
        log.exception("BOM detection failed on page %s", page.number)
        return found
    for region in regions:
        try:
            raw = extract_table(page, region, doc)
        except Exception:  # noqa: BLE001
            log.exception("table extraction failed on page %s", page.number)
            continue
        if raw is None:
            continue
        vt = validate_table(raw, len(found) + 1)
        if vt is None:
            continue
        # the same table found twice (two header candidates) -> keep the better one
        dup = next((t for t in found if _overlap(t.bbox, vt.bbox) > 0.5), None)
        if dup is not None:
            if vt.confidence > dup.confidence:
                found[found.index(dup)] = vt
            continue
        found.append(vt)
    found.sort(key=lambda t: (t.bbox[1], t.bbox[0]))      # reading order: top to bottom, left to right
    return found


def _find_tables(doc: PDFDocument, pages: List[PageData]) -> List[ValidatedTable]:
    tables: List[ValidatedTable] = []
    for page in pages:
        t0 = time.time()
        page_tables = _tables_on_page(doc, page)
        log.info("page %s: %d table(s), %.1fs", page.number, len(page_tables), time.time() - t0)
        tables.extend(page_tables)
    return tables


def analyze_pdf(path: str, force_ocr: bool = False, want_circles: bool = False) -> Analysis:
    started = time.time()
    warnings: List[str] = []
    with PDFDocument(path) as doc:
        pages = analyze_pages(doc, force_ocr=force_ocr, warnings=warnings)
        tables = _find_tables(doc, pages)

        # nothing found in embedded text -> the "text" may be outlines/images: retry with OCR (opt-in, slow)
        if (not tables and not force_ocr and os.getenv("OCR_FALLBACK", "0") == "1"
                and any(p.mode == "text" for p in pages) and ocr_available()):
            retry = analyze_pages(doc, force_ocr=True, warnings=[])
            retry_tables = _find_tables(doc, retry)
            if retry_tables:
                warnings.append("No BOM was found in the embedded text, so OCR was used instead.")
                pages, tables = retry, retry_tables

        circles: Dict[int, List[Tuple[float, float, float, float]]] = {}
        if want_circles:
            for pg in {t.page for t in tables}:
                page = pages[pg - 1] if pg - 1 < len(pages) and pages[pg - 1].number == pg else None
                if page is not None and page.mode == "text":
                    circles[pg] = doc.find_circles(pg - 1)
        return Analysis(pages, tables, warnings, doc.backend, time.time() - started, circles)


def process_pdf(path: str, filename: str = "drawing.pdf", force_ocr: bool = False) -> Dict[str, Any]:
    """Result used by the web app (dynamic JSON with confidence and review metadata)."""
    a = analyze_pdf(path, force_ocr=force_ocr)
    page_info = [
        {"page": p.number, "mode": p.mode, "word_count": len(p.words),
         "width_pt": round(p.width, 1), "height_pt": round(p.height, 1),
         "drawing_number": extract_metadata([p]).get("drawing_number")}
        for p in a.pages
    ]
    return build_result(filename, extract_metadata(a.pages), page_info, a.backend, a.tables, a.warnings, a.seconds)
