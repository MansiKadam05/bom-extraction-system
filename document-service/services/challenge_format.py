"""Convert the pipeline's tables into the BOM-challenge JSON format.

    {"file": "drawing-set-1.pdf",
     "pages": [{"page": 1, "boms": []},
               {"page": 2, "boms": [{"assembly": "...", "rows": [{"item", "part_number", "description",
                                                                  "material", "quantity", "extra"}]}],
                "balloon_check": {...}}]}

Everything here works on *what the tables contain*, never on file names or page numbers.
The special rules of the challenge (deleted rows, ditto marks, "AR"/"REF"/"1 SET", stacked cells,
dashes meaning blank) are implemented as small, separately testable functions.
"""
from __future__ import annotations

import logging
import os
import re
from typing import Any, Dict, List, Optional, Tuple, Union

from .balloon_check import compare, find_balloons
from .common import normalize_text, snake_case
from .data_validator import ValidatedTable
from .dynamic_field_mapper import split_unit
from .pdf_analyzer import extract_metadata
from .pdf_reader import PDFReadError
from .pipeline import Analysis, analyze_pdf

log = logging.getLogger("bom.challenge")

Quantity = Union[int, float, str, None]

# ----------------------------------------------------------------------------------------------
# small value rules
# ----------------------------------------------------------------------------------------------
_DASH = re.compile(r"^[\-\u2010-\u2015\u2212]+$")
_DITTO = re.compile(
    r"^[\-\u2013\u2014\s]*(?:[\"\u201c\u201d\u201e\u2033\u3003'`\u2018\u2019]{1,3}|do\.?|ditto|idem)[\-\u2013\u2014\s]*$"
    r"|^[.,:;]{1,3}$",          # OCR usually reads a ditto mark as a stray dot or comma
    re.IGNORECASE,
)
_DELETED = re.compile(r"\b(delet\w*|cancel+ed|omitted|not\s+used)\b", re.IGNORECASE)
_AS_REQUIRED = re.compile(r"^(a\.?\s?/?\s?r\.?|as\s+req(uired|'?d)?\.?)$", re.IGNORECASE)
_NUMBER = re.compile(r"^\d+(?:[.,]\d+)?$")
_NUMBER_UNIT = re.compile(r"^(\d+(?:[.,]\d+)?)\s*([A-Za-z]{1,6})\.?$")
_PART_NO = re.compile(
    r"^(?=.*\d)(?=.*[A-Za-z])[A-Za-z0-9]+(?:[-./][A-Za-z0-9]+)+$|^\d{2,}(?:[-./]\d+)+$"
)


def is_blank(value: Any) -> bool:
    return value is None or str(value).strip() == "" or bool(_DASH.match(str(value).strip()))


def clean(value: Any) -> Optional[str]:
    """Printed text, or None when the cell is empty or just a dash."""
    return None if is_blank(value) else re.sub(r"\s+", " ", str(value)).strip()


def is_ditto(value: Any) -> bool:
    return value is not None and bool(_DITTO.match(str(value).strip()))


def is_deleted(row: Dict[str, Any]) -> bool:
    return any(_DELETED.search(str(v)) for v in row.values())


def parse_quantity(value: Any) -> Tuple[Quantity, Optional[str]]:
    """-> (quantity, unit).  Numbers stay numbers, 'AR' and 'REF' stay strings, '1 SET' -> (1, 'SET')."""
    if is_blank(value):
        return None, None
    if isinstance(value, bool):
        return None, None
    if isinstance(value, (int, float)):
        return value, None
    text = str(value).strip()
    if _AS_REQUIRED.match(text):
        return "AR", None
    if text.upper() == "REF":
        return "REF", None
    if _NUMBER.match(text):
        return _to_number(text), None
    m = _NUMBER_UNIT.match(text)
    if m:
        unit = m.group(2)
        return _to_number(m.group(1)), (None if unit.lower() == "x" else unit)
    return None, None


def _to_number(text: str) -> Union[int, float]:
    num = float(text.replace(",", "."))
    return int(num) if num.is_integer() and "." not in text and "," not in text else num


def split_stacked(text: str) -> Tuple[str, Optional[str]]:
    """'BASE PLATE XYZ-100-001' -> ('BASE PLATE', 'XYZ-100-001'); also when the number comes first."""
    parts = text.split()
    if len(parts) >= 2 and _PART_NO.match(parts[-1]):
        return " ".join(parts[:-1]), parts[-1]
    if len(parts) >= 2 and _PART_NO.match(parts[0]):
        return " ".join(parts[1:]), parts[0]
    return text, None


def natural_key(text: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", str(text))]


# ----------------------------------------------------------------------------------------------
# one table -> list of challenge rows
# ----------------------------------------------------------------------------------------------
_CORE_KEYS = ("item_number", "mark", "part_number", "description", "part_name", "quantity",
              "material", "material_grade")


def _roles(columns: List[Dict[str, Any]]) -> Dict[str, Optional[str]]:
    keys = [c["key"] for c in columns]
    first = lambda *names: next((n for n in names if n in keys), None)  # noqa: E731
    desc = first("description", "part_name")
    return {
        "item": first("item_number", "mark"),
        "part_number": "part_number" if "part_number" in keys else None,
        "description": desc,
        "material": first("material", "material_grade"),
        "quantity": "quantity" if "quantity" in keys else None,
    }


def _extra_name(column: Dict[str, Any]) -> str:
    base, _unit = split_unit(column["original_heading"])
    return snake_case(base) or column["key"]


def _stacked_cells(rows: List[Dict[str, Any]], columns: List[Dict[str, Any]], roles) -> bool:
    """True when the description column also carries the part number (two lines in one cell)."""
    desc = roles["description"]
    if not desc or roles["part_number"]:
        return False
    heading = next((c["original_heading"] for c in columns if c["key"] == desc), "")
    norm = normalize_text(heading)
    if "part" in norm and any(w in norm for w in ("desc", "name", "designation")):
        return True
    texts = [str(r[desc]) for r in rows if desc in r]
    if len(texts) < 3:
        return False
    hits = sum(1 for t in texts if split_stacked(t)[1] is not None)
    return hits / len(texts) >= 0.7



def _move_merged_text_to_description(row, roles):
    desc_key = roles["description"]
    if not desc_key or not is_blank(row.get(desc_key)):
        return

    excluded = {
        roles["item"],
        roles["quantity"],
        roles["material"],
    }

    candidates = []
    for key, value in row.items():
        if key == desc_key or key in excluded or is_blank(value):
            continue

        text = clean(value) or ""
        if _PART_NO.match(text):
            continue

        if len(text.split()) >= 3:
            candidates.append((key, text))

    if candidates:
        key, text = max(candidates, key=lambda x: len(x[1]))
        row[desc_key] = text
        del row[key]

    """A row whose text runs across several columns lands in the first column it covers.

    When the row has nothing but an item number and one sentence-like text in a non-description
    column, that text is the description (the covered columns stay empty).
    """
    desc_key = roles["description"]
    if not desc_key or not is_blank(row.get(desc_key)):
        return
    others = {k: v for k, v in row.items() if k != roles["item"] and not is_blank(v)}
    if len(others) != 1:
        return
    key, value = next(iter(others.items()))
    text = clean(value) or ""
    words = text.split()
    if key == roles["quantity"] or not (len(words) >= 3 or (len(words) == 2 and text != text.upper())):
        return
    del row[key]
    row[desc_key] = text


def table_rows(table: ValidatedTable) -> List[Dict[str, Any]]:
    """Apply the challenge rules to one table and return its rows in printed order."""
    columns = table.columns
    names = {c["key"]: _extra_name(c) for c in columns}
    roles = _roles(columns)
    stacked = _stacked_cells(table.rows, columns, roles)

    out: List[Dict[str, Any]] = []
    previous: Dict[str, Any] = {}
    for raw in table.rows:
        row = dict(raw)
        if is_deleted(row):
            continue
        for key, value in list(row.items()):                 # ditto marks -> value of the row above
            if is_ditto(value):
                if key in previous:
                    row[key] = previous[key]
                else:
                    del row[key]
        previous = row
        _move_merged_text_to_description(row, roles)

        item = clean(row.get(roles["item"])) if roles["item"] else None
        description = clean(row.get(roles["description"])) if roles["description"] else None
        part_number = clean(row.get(roles["part_number"])) if roles["part_number"] else None
        if stacked and description:
            description, found = split_stacked(description)
            part_number = part_number or found
        quantity, unit = parse_quantity(row.get(roles["quantity"])) if roles["quantity"] else (None, None)

        extra: Dict[str, Any] = {}
        for key, value in row.items():
            if key in (roles["item"], roles["description"], roles["part_number"], roles["material"], roles["quantity"]):
                continue
            text = clean(value)
            if text is not None:
                extra[names.get(key, key)] = text
        if roles["quantity"] and quantity is None and not is_blank(row.get(roles["quantity"])):
            extra["quantity_raw"] = str(row[roles["quantity"]])
        if unit and "unit" not in extra:
            extra["unit"] = unit

        out.append({
            "item": item,
            "part_number": part_number,
            "description": description,
            "material": clean(row.get(roles["material"])) if roles["material"] else None,
            "quantity": quantity,
            "extra": extra,
        })

    if roles["item"]:
        out = [r for r in out if r["item"] is not None]      # lines without an item number are notes/noise
    else:
        for n, r in enumerate(out, 1):
            r["item"] = str(n)
    return out


# ----------------------------------------------------------------------------------------------
# page / file level
# ----------------------------------------------------------------------------------------------
def _same_layout(a: ValidatedTable, b: ValidatedTable) -> bool:
    return [c["key"] for c in a.columns] == [c["key"] for c in b.columns]


def _int_or_none(value: Any) -> Optional[int]:
    return int(value) if str(value).strip().isdigit() else None


def _merge_continuations(tables: List[ValidatedTable]) -> List[List[ValidatedTable]]:
    """A BOM that continues in a second column of the same page: same columns, item numbers go on."""
    groups: List[List[ValidatedTable]] = []
    for t in tables:
        if groups:
            prev = groups[-1][-1]
            last = _int_or_none(next(iter(prev_item_values(prev, reverse=True)), None))
            first = _int_or_none(next(iter(prev_item_values(t)), None))
            if _same_layout(prev, t) and last is not None and first == last + 1:
                groups[-1].append(t)
                continue
        groups.append([t])
    return groups


def prev_item_values(table: ValidatedTable, reverse: bool = False):
    key = next((k for k in ("item_number", "mark") if any(c["key"] == k for c in table.columns)), None)
    rows = reversed(table.rows) if reverse else table.rows
    return (r[key] for r in rows if key and key in r)


def page_to_json(page_no: int, tables: List[ValidatedTable], assembly: Optional[str]) -> Dict[str, Any]:
    boms = []
    for group in _merge_continuations(tables):
        rows = [r for t in group for r in table_rows(t)]
        if rows:
            boms.append({"assembly": assembly, "rows": rows})
    return {"page": page_no, "boms": boms}


def build_output(file_name: str, analysis: Analysis, balloons: bool = True) -> Dict[str, Any]:
    by_page: Dict[int, List[ValidatedTable]] = {}
    for t in analysis.tables:
        by_page.setdefault(t.page, []).append(t)

    pages_out = []
    for page in analysis.pages:
        assembly = extract_metadata([page]).get("drawing_number")
        entry = page_to_json(page.number, by_page.get(page.number, []), assembly)
        if balloons and entry["boms"] and page.mode == "text":
            circles = analysis.circles.get(page.number, [])
            found = find_balloons(page.words, circles, [t.bbox for t in by_page.get(page.number, [])])
            items = [r["item"] for b in entry["boms"] for r in b["rows"]]
            entry["balloon_check"] = compare(items, found)
        pages_out.append(entry)
    return {"file": file_name, "pages": pages_out}


def extract_file(path: str, force_ocr: bool = False, balloons: bool = True) -> Dict[str, Any]:
    analysis = analyze_pdf(path, force_ocr=force_ocr, want_circles=balloons)
    return build_output(os.path.basename(path), analysis, balloons)


def empty_output(path: str) -> Dict[str, Any]:
    """Fallback when a file cannot be processed: every page is listed with no BOM."""
    name = os.path.basename(path)
    try:
        from .pdf_reader import PDFDocument

        with PDFDocument(path) as doc:
            return {"file": name, "pages": [{"page": n + 1, "boms": []} for n in range(doc.page_count)]}
    except PDFReadError:
        return {"file": name, "pages": []}
