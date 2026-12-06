"""Dynamic field identification.

Equivalent column headings are mapped to a *standard key* only when the whole heading is a
confident match for a known synonym.  Everything else keeps its own heading (converted to a
snake_case key, with the exact original text preserved in ``columns[].original_heading``).
No column list is ever assumed in advance: the keys come from what is printed on the drawing.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from typing import Callable, Dict, List, Optional, Tuple

from .common import normalize_text, snake_case

# --------------------------------------------------------------------------------------
# Whole-heading synonyms  (normalised: lower-case, no accents/punctuation)  ->  standard key
# English + a few French/German terms that are common on European drawings.
# --------------------------------------------------------------------------------------

SYNONYMS: Dict[str, List[str]] = {
    "mark": [
        "mark", "marks", "repere", "rep", "mk"
    ],

    "item_number": [
        "item", "items", "item no", "item number", "item nr", "item num",
        "itm", "pos", "pos no", "pos nr", "position", "position no",
        "position number", "no", "nr", "n", "num", "number",
        "ref no", "bom item", "line", "line item", "line no",
        "find no", "find number", "s no", "sno", "sl no", "sr no",
        "serial no", "balloon"
    ],

    "part_number": [
        "part number", "part no", "part nr", "part num", "p n", "pn",
        "article number", "article no", "art no", "catalog number",
        "catalogue number", "cat no", "drawing no", "dwg no",
        "drawing number", "article"
    ],

    "part_name": [
        "designation", "component name", "part name"
    ],

    "description": [
        "description", "desc", "descr", "item description",
        "part description"
    ],

    "quantity": [
        "quantity", "qty", "qte", "quantite", "q ty", "qty req",
        "qty reqd", "qty required", "no off", "number off", "nb",
        "nbr", "pcs", "pieces", "menge", "stk", "stuck", "count",
        "quantity required", "total qty", "reqd", "req d",
        "qty per", "qty assy"
    ],

    "material": [
        "material", "materials", "matiere", "materiau", "werkstoff",
        "mat", "material type", "matl", "material spec", "mtl"
    ],

    "material_grade": [
        "material grade", "grade", "mat grade", "grade of material"
    ],

    "supplier_name": [
        "supplier", "supplier name", "vendor", "vendor name",
        "manufacturer", "manufacturer name", "maker", "fournisseur",
        "supplier manufacturer", "supplier or manufacturer"
    ],

    "supplier_reference": [
        "supplier reference", "supplier ref", "supplier reference no",
        "supplier reference number", "supplier ref no",
        "vendor reference", "vendor ref", "manufacturer reference",
        "manufacturer ref", "reference supplier", "ref supplier"
    ],

    "dimensions": [
        "dimensions", "dimension", "dim", "dims", "size",
        "overall dimensions"
    ],

    "length": [
        "length", "longueur", "len", "lg"
    ],

    "width": [
        "width", "largeur"
    ],

    "height": [
        "height", "hauteur"
    ],

    "thickness": [
        "thickness", "thick", "thk", "epaisseur", "ep"
    ],

    "diameter": [
        "diameter", "dia", "diametre"
    ],

    "weight": [
        "weight", "mass", "poids", "wt", "gewicht", "masse"
    ],

    "remarks": [
        "remarks", "remark", "notes", "note", "comments",
        "comment", "observations"
    ],
}


_EXACT: Dict[str, str] = {}
for _key, _names in SYNONYMS.items():
    for _n in _names:
        _EXACT[_n] = _key

# --------------------------------------------------------------------------------------
# Token level vocabulary - used ONLY to recognise "this looks like a BOM header row".
# --------------------------------------------------------------------------------------
TOKEN_CATEGORY: Dict[str, str] = {}


def _tok(category: str, *tokens: str) -> None:
    for t in tokens:
        TOKEN_CATEGORY[t] = category


_tok("item", "mark", "marks", "item", "items", "pos", "position", "repere", "rep", "itm", "mk",
     "find", "sno", "s", "sl", "sr", "serial", "balloon")
_tok("name", "designation", "description", "desc", "descr", "name", "component", "nomenclature", "benennung")
_tok("partno", "part", "article", "catalog", "catalogue", "pn", "drawing", "dwg")
_tok("qty", "qty", "quantity", "qte", "quantite", "nb", "nbr", "pcs", "pieces", "menge",
     "stk", "stuck", "count", "off", "reqd", "req", "required")
_tok("material", "material", "materials", "matiere", "materiau", "werkstoff", "mat", "grade",
     "matl", "mtl")
_tok("supplier", "supplier", "vendor", "manufacturer", "maker", "fournisseur")
_tok("dims", "weight", "mass", "poids", "wt", "gewicht", "length", "longueur", "thickness", "epaisseur",
     "width", "largeur", "height", "hauteur", "diameter", "dia", "dimension", "dimensions", "size")
_tok("standard", "standard", "norm", "mrs", "spec", "specification")
_tok("other", "remarks", "remark", "comment", "comments", "notes", "finish", "treatment", "protection",
     "unit", "state", "delivery", "reference", "ref", "type", "coating", "color", "colour")

CONNECTORS = {"and", "or", "of", "on", "per", "de", "des", "du", "et", "ou", "no", "n", "nr", "num",
              "number", "mm", "kg", "g", "total", "the"}

TITLE_RE = re.compile(
    r"(bill\s+of\s+material|parts?\s+list|list\s+of\s+parts|table\s+of\s+references|constitutive\s+parts|"
    r"\bbom\b|material\s+list|nomenclature|stuckliste|liste\s+des\s+pi[eè]ces|components?\s+list)",
    re.IGNORECASE,
)


def tokens(text: str) -> List[str]:
    return normalize_text(text).split()


def token_category(tok: str) -> Optional[str]:
    return TOKEN_CATEGORY.get(tok)


def is_header_token(tok: str) -> bool:
    return tok in TOKEN_CATEGORY or tok in CONNECTORS


def header_likeness(text: str) -> float:
    """Fraction of tokens that look like column-heading vocabulary (0..1)."""
    toks = tokens(text)
    if not toks:
        return 0.0
    hits = sum(1 for t in toks if is_header_token(t))
    has_real = any(t in TOKEN_CATEGORY for t in toks)
    return hits / len(toks) if has_real else 0.0


def categories_in(texts: List[str]) -> set:
    cats = set()
    for text in texts:
        for t in tokens(text):
            c = TOKEN_CATEGORY.get(t)
            if c:
                cats.add(c)
    return cats


# --------------------------------------------------------------------------------------
# Heading -> key mapping
# --------------------------------------------------------------------------------------
_UNIT_RE = re.compile(r"[\(\[]\s*([^\)\]]{1,12}?)\s*[\)\]]\s*$")

# Optional hook: plug an LLM (or any resolver) in later to interpret ambiguous headings.
# It must return one of SYNONYMS' keys (or None).  The default pipeline never needs it.
LLMResolver = Callable[[str], Optional[str]]
_llm_resolver: Optional[LLMResolver] = None


def set_llm_resolver(fn: Optional[LLMResolver]) -> None:
    global _llm_resolver
    _llm_resolver = fn


@dataclass
class HeadingMapping:
    original_heading: str
    key: str
    standard: bool          # True when mapped to a standard field name
    unit: Optional[str]
    confidence: float       # mapping confidence 0..1


def split_unit(heading: str) -> Tuple[str, Optional[str]]:
    m = _UNIT_RE.search(heading)
    if m and normalize_text(heading[: m.start()]):
        return heading[: m.start()].strip(), m.group(1).strip()
    return heading.strip(), None


def map_heading(heading: str, position: int = 0) -> HeadingMapping:
    raw = heading.strip()
    base, unit = split_unit(raw)
    norm = normalize_text(base)

    if raw in {"#", "N°", "Nº", "No.", "N."} or norm in {"n", "no"} and not base.isalpha():
        return HeadingMapping(raw, "item_number", True, unit, 0.9)
    if norm in _EXACT:
        # a bare "no"/"n"/"number" is a weaker signal than a full phrase
        conf = 0.8 if norm in {"no", "n", "num", "number", "nr", "line", "name", "part"} else 1.0
        return HeadingMapping(raw, _EXACT[norm], True, unit, conf)

    if _llm_resolver is not None and norm:
        try:
            guess = _llm_resolver(raw)
        except Exception:  # noqa: BLE001
            guess = None
        if guess in SYNONYMS:
            return HeadingMapping(raw, guess, True, unit, 0.6)

    key = snake_case(base) or f"column_{position + 1}"
    return HeadingMapping(raw, key, False, unit, 0.6)


def map_headings(headings: List[str]) -> List[HeadingMapping]:
    """Map every column heading; guarantees unique keys (suffix ``_2`` etc.)."""
    mappings: List[HeadingMapping] = []
    used: Dict[str, int] = {}
    for i, h in enumerate(headings):
        m = map_heading(h, i)
        n = used.get(m.key, 0) + 1
        used[m.key] = n
        if n > 1:
            m = HeadingMapping(m.original_heading, f"{m.key}_{n}", m.standard, m.unit, min(m.confidence, 0.5))
        mappings.append(m)
    return mappings


# --------------------------------------------------------------------------------------
# Value typing - preserve text, only convert clean integers where that is unambiguous.
# --------------------------------------------------------------------------------------
_INT_RE = re.compile(r"^\d+$")
_POS_INT_NO_ZERO = re.compile(r"^[1-9]\d*$")


def coerce_value(key: str, text: str):
    text = text.strip()
    if key == "quantity":
        return int(text) if _INT_RE.match(text) else text
    if key in ("mark", "item_number"):
        return int(text) if _POS_INT_NO_ZERO.match(text) else text
    return text
