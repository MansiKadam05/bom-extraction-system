"""Cleaning, typing and validation of raw tables -> structured rows with confidence + warnings."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional

from .common import clean_text
from .dynamic_field_mapper import HeadingMapping, coerce_value, header_likeness, map_headings
from .table_extractor import RawTable

LOW_OCR_CONF = 70.0


@dataclass
class ValidatedTable:
    page: int
    title: Optional[str]
    method: str
    layout: str
    columns: List[Dict[str, Any]]
    rows: List[Dict[str, Any]]
    row_meta: List[Dict[str, Any]]
    warnings: List[str]
    confidence: float
    bbox: tuple = (0, 0, 0, 0)
    summary: Dict[str, Any] = field(default_factory=dict)


def _is_repeated_header(cells: List[str]) -> bool:
    filled = [c for c in cells if c]
    return len(filled) >= 2 and sum(header_likeness(c) for c in filled) / len(filled) >= 0.8 and not any(
        re.search(r"\d", c) for c in filled
    )


def validate_table(raw: RawTable, table_no: int) -> Optional[ValidatedTable]:
    mappings: List[HeadingMapping] = map_headings(raw.headings, fuzzy=raw.ocr)
    warnings: List[str] = list(raw.notes)
    keys = [m.key for m in mappings]

    rows: List[Dict[str, Any]] = []
    meta: List[Dict[str, Any]] = []
    used_keys: List[str] = []
    for idx, (cells, conf) in enumerate(zip(raw.rows, raw.row_conf)):
        if _is_repeated_header(cells):
            continue
        row: Dict[str, Any] = {}
        for key, text in zip(keys, cells):
            text = clean_text(text)
            if text:                                   # unavailable fields are omitted, never invented
                row[key] = coerce_value(key, text)
                if key not in used_keys:
                    used_keys.append(key)
        if not row:
            continue
        rows.append(row)
        meta.append({"row_index": len(rows), "page": raw.page, "needs_review": False, "flags": [], "_conf": conf})

    if not rows:
        return None

    # ---------------------------------------------------------------- per-row checks
    has_qty = "quantity" in keys
    id_key = next((k for k in ("mark", "item_number") if k in keys), None)
    seen_ids: Dict[Any, int] = {}
    total = 0
    qty_ok = 0
    for i, (row, m) in enumerate(zip(rows, meta)):
        flags: List[str] = m["flags"]
        filled = sum(1 for k in keys if k in row) / max(len(keys), 1)
        score = 0.55 + 0.35 * filled
        if has_qty:
            q = row.get("quantity")
            if q is None:
                flags.append("missing quantity")
                score -= 0.2
            elif isinstance(q, int):
                total += q
                qty_ok += 1
            else:
                flags.append(f"quantity '{q}' is not a whole number")
                score -= 0.2
        if id_key:
            v = row.get(id_key)
            if v is None:
                flags.append(f"missing {id_key}")
                score -= 0.2
            else:
                if v in seen_ids:
                    flags.append(f"duplicate {id_key} {v} (also row {seen_ids[v]})")
                    score -= 0.15
                seen_ids[v] = i + 1
        if not any(k in row for k in ("part_name", "description")) and any(k in keys for k in ("part_name", "description")):
            flags.append("missing part name / description")
            score -= 0.15
        c = m.pop("_conf")
        if c is not None:
            score = score * 0.5 + 0.5 * min(c / 100.0, 1.0)
            if c < LOW_OCR_CONF:
                flags.append(f"low OCR confidence ({c:.0f}%)")
        m["confidence"] = round(max(0.05, min(score, 1.0)), 2)
        m["needs_review"] = bool(flags) or m["confidence"] < 0.6
        m["warnings"] = flags
        del m["flags"]

    # integer mark sequences: report gaps (may mean a missed row)
    if id_key:
        ints = [r[id_key] for r in rows if isinstance(r.get(id_key), int)]
        if len(ints) >= 3 and len(ints) == len(rows):
            missing = sorted(set(range(min(ints), max(ints) + 1)) - set(ints))
            if missing:
                warnings.append(f"{id_key} sequence has gaps: missing {missing[:10]} - a row may have been missed.")

    # ---------------------------------------------------------------- columns
    columns = []
    for m, key in zip(mappings, keys):
        if key not in used_keys:
            warnings.append(f"Column '{m.original_heading}' had no values and was omitted.")
            continue
        col = {"key": key, "original_heading": m.original_heading, "standard_field": m.standard}
        if m.unit:
            col["unit"] = m.unit
        columns.append(col)
    for m in mappings:
        if not m.standard and m.key in used_keys:
            pass  # kept under its own heading - nothing to warn about

    if has_qty and qty_ok < len(rows):
        warnings.append(f"Quantity could not be read as a whole number for {len(rows) - qty_ok} of {len(rows)} rows.")
    if not has_qty:
        warnings.append("No quantity column was found in this table.")

    summary: Dict[str, Any] = {"row_count": len(rows)}
    if has_qty and qty_ok:
        summary["total_quantity"] = total
        summary["total_quantity_note"] = "sum of whole-number quantities" if qty_ok == len(rows) else "partial: some quantities unreadable"

    header_conf = sum(m.confidence for m in mappings) / len(mappings)
    row_conf = sum(m["confidence"] for m in meta) / len(meta)
    confidence = round(0.25 * header_conf + 0.75 * row_conf, 2)
    review = sum(1 for m in meta if m["needs_review"])
    if review:
        warnings.append(f"{review} row(s) flagged for manual review.")
    if raw.layout == "header_bottom":
        warnings.append("Header is at the bottom of the table; rows are listed starting next to the header.")

    return ValidatedTable(
        page=raw.page, title=raw.title, method=raw.method, layout=raw.layout, columns=columns,
        rows=rows, row_meta=meta, warnings=warnings, confidence=confidence, bbox=raw.bbox, summary=summary,
    )
