"""Assemble the final dynamic JSON document."""
from __future__ import annotations

from typing import Any, Dict, List

from .data_validator import ValidatedTable

SCHEMA_VERSION = "1.0"


def build_result(
    source_file: str,
    metadata: Dict[str, str],
    pages: List[Dict[str, Any]],
    backend: str,
    tables: List[ValidatedTable],
    warnings: List[str],
    seconds: float,
) -> Dict[str, Any]:
    out_tables = []
    total_qty = 0
    have_qty = False
    components = 0
    for n, t in enumerate(tables, start=1):
        entry: Dict[str, Any] = {
            "table_id": n,
            "page": t.page,
        }
        if t.title:
            entry["title"] = t.title
        entry.update(
            {
                "extraction_method": t.method,
                "layout": t.layout,
                "confidence": t.confidence,
                "columns": t.columns,
                "rows": t.rows,
                "row_meta": t.row_meta,
                "summary": t.summary,
                "warnings": t.warnings,
            }
        )
        out_tables.append(entry)
        components += len(t.rows)
        if "total_quantity" in t.summary:
            have_qty = True
            total_qty += t.summary["total_quantity"]

    summary: Dict[str, Any] = {"table_count": len(out_tables), "component_rows": components}
    if have_qty:
        summary["total_quantity"] = total_qty

    all_warnings = list(warnings)
    if not out_tables:
        all_warnings.append("No BOM table was found in this PDF.")

    return {
        "schema_version": SCHEMA_VERSION,
        "source_file": source_file,
        "drawing_metadata": metadata,
        "document_info": {
            "page_count": len(pages),
            "pages": pages,
            "pdf_backend": backend,
            "ocr_used": any(p["mode"] == "ocr" for p in pages),
            "processing_seconds": round(seconds, 2),
        },
        "bom_tables": out_tables,
        "summary": summary,
        "warnings": all_warnings,
    }
