"""Convert the pipeline's dynamic result into the challenge's output format.

The pipeline (pipeline.process_pdf) returns tables whose row keys come from the drawing's own
headings.  The challenge wants one fixed shape:

    {"file": ..., "pages": [{"page": 1, "boms": [{"assembly": ..., "rows": [...]}]}]}

Everything that is *about the challenge rules* lives here (deleted rows, ditto marks, odd
quantities, stacked cells, name + size columns), so the extraction engine stays general.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List, Optional, Tuple

# Standard keys produced by dynamic_field_mapper that fill the four scored fields.
ITEM_KEYS = ("item_number", "mark")
NAME_KEYS = ("part_name", "description")
CORE_KEYS = set(ITEM_KEYS) | set(NAME_KEYS) | {"part_number", "material", "quantity"}

# A cell that says the row is not a real part.
DELETED_RE = re.compile(r"\b(deleted|cancell?ed|omitted|not\s+used|void)\b", re.IGNORECASE)

# "Same as the row above": ", ”, '', ,, -DO-, do.
DITTO_RE = re.compile(r"^(?:[\"“”〃]+|''|,,|-\s*do\s*-|do\.)$", re.IGNORECASE)

# Blank placeholders. A lone dash means "nothing here".
BLANK_VALUES = {"", "-", "–", "—", "--"}

_NUMBER_RE = re.compile(r"^\d+(?:[.,]\d+)?$")
_QTY_WITH_UNIT_RE = re.compile(r"^(\d+(?:[.,]\d+)?)\s*([A-Za-z]{1,6})\.?$")
_TEXT_QUANTITIES = {"AR": "AR", "REF": "REF"}

# A part number printed at the end of a description cell, e.g. "BASE PLATE XYZ-100-001".
_STACKED_PART_NO_RE = re.compile(r"^(?P<desc>.+?)\s+(?P<pn>[A-Z]{2,}[A-Z0-9]*-\d[\w.\-]*)$")


# ---------------------------------------------------------------------------------------
# Single values
# ---------------------------------------------------------------------------------------
def blank_to_none(value: Any) -> Optional[str]:
    """'' and '-' mean 'no value' -> None; anything else is returned as printed text."""
    if value is None:
        return None
    text = str(value).strip()
    return None if text in BLANK_VALUES else text


def parse_quantity(value: Any) -> Tuple[Any, Optional[str]]:
    """Return (quantity, unit).  '2,5' -> 2.5, 'AR' -> 'AR', '1 SET' -> (1, 'SET')."""
    text = blank_to_none(value)
    if text is None:
        return None, None
    upper = text.upper()
    if upper in _TEXT_QUANTITIES:
        return _TEXT_QUANTITIES[upper], None
    if _NUMBER_RE.match(text):
        return _to_number(text), None
    with_unit = _QTY_WITH_UNIT_RE.match(text)
    if with_unit:
        return _to_number(with_unit.group(1)), with_unit.group(2).upper()
    return text, None  # unreadable: keep the printed text rather than guess a number


def _to_number(text: str):
    number = float(text.replace(",", "."))
    return int(number) if number.is_integer() else number


# ---------------------------------------------------------------------------------------
# Row-level rules (each rule is one small function so it can be tested alone)
# ---------------------------------------------------------------------------------------
def resolve_ditto_marks(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Replace ditto marks by the value in the row above (same column)."""
    previous: Dict[str, Any] = {}
    resolved = []
    for row in rows:
        new_row = {}
        for key, value in row.items():
            if isinstance(value, str) and DITTO_RE.match(value.strip()):
                value = previous.get(key, value)
            new_row[key] = value
            previous[key] = value
        resolved.append(new_row)
    return resolved


def is_deleted_row(row: Dict[str, Any]) -> bool:
    return any(isinstance(v, str) and DELETED_RE.search(v) for v in row.values())


def split_stacked_description(description: Optional[str], part_number: Optional[str]):
    """'BASE PLATE XYZ-100-001' in one cell -> ('BASE PLATE', 'XYZ-100-001').

    Only done when the part number column is empty and the cell ends with something that
    looks like a part number (letters, hyphen, digits).  Plain sizes like 'M8-1.25' are not split.
    """
    if part_number or not description:
        return description, part_number
    match = _STACKED_PART_NO_RE.match(description)
    if match:
        return match.group("desc").strip(), match.group("pn")
    return description, part_number


def _first_present(row: Dict[str, Any], keys) -> Optional[str]:
    for key in keys:
        value = blank_to_none(row.get(key))
        if value is not None:
            return value
    return None


def build_description(row: Dict[str, Any]) -> Optional[str]:
    """Name + description columns are joined ('name = description' when only one exists)."""
    parts = [blank_to_none(row.get(k)) for k in NAME_KEYS]
    parts = [p for p in parts if p]
    return " ".join(parts) if parts else None


def to_challenge_row(row: Dict[str, Any]) -> Optional[Dict[str, Any]]:
    """One pipeline row -> one challenge row (None when the row has no item number)."""
    item = _first_present(row, ITEM_KEYS)
    if item is None:
        return None
    description, part_number = split_stacked_description(build_description(row), blank_to_none(row.get("part_number")))
    quantity, unit = parse_quantity(row.get("quantity"))

    extra = {k: str(v) for k, v in row.items() if k not in CORE_KEYS and blank_to_none(v) is not None}
    if unit:
        extra["unit"] = unit
    return {
        "item": item,
        "part_number": part_number,
        "description": description,
        "material": blank_to_none(row.get("material")),
        "quantity": quantity,
        "extra": extra,
    }


def convert_rows(rows: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Apply the challenge rules to a table's rows, in printed order."""
    converted = []
    for row in resolve_ditto_marks(rows):   # ditto first: a deleted row may still be 'the row above'
        if is_deleted_row(row):
            continue
        out = to_challenge_row(row)
        if out is not None:
            converted.append(out)
    return converted


# ---------------------------------------------------------------------------------------
# Whole document
# ---------------------------------------------------------------------------------------
def to_challenge_document(result: Dict[str, Any], filename: str) -> Dict[str, Any]:
    """Build the final JSON. Every page is listed, with "boms": [] when nothing was found."""
    doc_assembly = result.get("drawing_metadata", {}).get("drawing_number")
    pages = result.get("document_info", {}).get("pages", [])
    boms_by_page: Dict[int, List[Dict[str, Any]]] = {p["page"]: [] for p in pages}

    page_assembly = {p["page"]: p.get("drawing_number") for p in pages}
    for table in result.get("bom_tables", []):
        rows = convert_rows(table["rows"])
        if not rows:
            continue
        assembly = page_assembly.get(table["page"]) or doc_assembly
        boms_by_page.setdefault(table["page"], []).append({"assembly": assembly, "rows": rows})

    return {
        "file": filename,
        "pages": [{"page": n, "boms": boms_by_page[n]} for n in sorted(boms_by_page)],
    }


def empty_document(filename: str, page_count: int) -> Dict[str, Any]:
    """Fallback when a file cannot be processed: still valid, every page 'no BOM'."""
    return {"file": filename, "pages": [{"page": n, "boms": []} for n in range(1, page_count + 1)]}
