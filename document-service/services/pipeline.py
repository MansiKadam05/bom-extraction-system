"""End-to-end orchestration: PDF -> pages -> BOM regions -> tables -> validated dynamic JSON."""
from __future__ import annotations

import logging
import os
import time
from typing import Any, Dict, List, Optional

from .bom_detector import detect_bom_regions
from .data_validator import ValidatedTable, validate_table
from .json_generator import build_result
from .ocr_engine import ocr_available
from .pdf_analyzer import analyze_pages, extract_metadata
from .pdf_reader import PDFDocument, PDFReadError
from .table_extractor import extract_table

log = logging.getLogger("bom.pipeline")

__all__ = ["process_pdf", "PDFReadError"]


def _overlap(a, b) -> float:
    ax0, ay0, ax1, ay1 = a
    bx0, by0, bx1, by1 = b
    iw, ih = min(ax1, bx1) - max(ax0, bx0), min(ay1, by1) - max(ay0, by0)
    if iw <= 0 or ih <= 0:
        return 0.0
    return (iw * ih) / max(min((ax1 - ax0) * (ay1 - ay0), (bx1 - bx0) * (by1 - by0)), 1e-6)


def _find_tables(doc: PDFDocument, pages) -> List[ValidatedTable]:
    found: List[ValidatedTable] = []
    for page in pages:
        page_tables: List[ValidatedTable] = []
        for region in detect_bom_regions(page):
            try:
                raw = extract_table(page, region, doc)
            except Exception:  # noqa: BLE001
                log.exception("table extraction failed on page %s", page.number)
                continue
            if raw is None:
                continue
            vt = validate_table(raw, len(found) + len(page_tables) + 1)
            if vt is None:
                continue
            # same table found twice (e.g. two header candidates) -> keep the better one
            dup = next((t for t in page_tables if _overlap(t.bbox, vt.bbox) > 0.5), None)
            if dup is not None:
                if vt.confidence > dup.confidence:
                    page_tables[page_tables.index(dup)] = vt
                continue
            page_tables.append(vt)
        found.extend(page_tables)
    return found


def process_pdf(path: str, filename: str = "drawing.pdf", force_ocr: bool = False) -> Dict[str, Any]:
    started = time.time()
    warnings: List[str] = []
    with PDFDocument(path) as doc:
        pages = analyze_pages(doc, force_ocr=force_ocr, warnings=warnings)
        tables = _find_tables(doc, pages)

        # nothing found in embedded text -> the "text" may be outlines/images: retry with OCR
        if (not tables and not force_ocr and os.getenv("OCR_FALLBACK", "0") == "1"
        and any(p.mode == "text" for p in pages) and ocr_available()):
            retry = analyze_pages(doc, force_ocr=True, warnings=[])
            retry_tables = _find_tables(doc, retry)
            if retry_tables:
                warnings.append("No BOM was found in the embedded text, so OCR was used instead.")
                pages, tables = retry, retry_tables

        metadata = extract_metadata(pages)
        page_info = [
            {"page": p.number, "mode": p.mode, "word_count": len(p.words),
             "width_pt": round(p.width, 1), "height_pt": round(p.height, 1),"drawing_number": extract_metadata([p]).get("drawing_number")}
            for p in pages
        ]
        return build_result(filename, metadata, page_info, doc.backend, tables, warnings, time.time() - started)
