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
    "mark": ["mark", "marks", "repere", "rep", "mk"],
    "item_number": [
        "item", "items", "item no", "item number", "item nr", "item num", "itm", "pos", "pos no",
        "pos nr", "position", "position no", "position number", "no", "nr", "n", "num", "number",
        "ref no", "bom item", "line", "line item", "line no",
        # challenge-style headings: FIND NO., S.NO, SL NO, balloon number ...
        "find no", "find number", "find", "find nr", "s no", "sno", "sl no", "slno", "sr no", "srno",
        "serial no", "serial number", "s n", "sr", "bom no", "item ref", "balloon", "balloon no", "bubble",
        "callout",
    ],
    "part_name": [
        "designation", "part name", "name", "component", "component name", "part", "nomenclature",
        "benennung", "part designation", "name of part", "designation of part",
        "component designation", "item name", "part title",
    ],
    "description": ["description", "desc", "descr", "item description", "part description"],
    "part_number": [
        "part number", "part no", "part nr", "part num", "p n", "pn", "article number",
        "article no", "art no", "catalog number", "catalogue number", "cat no",
        "drawing number", "drawing no", "dwg no", "dwg number", "dwg", "part code", "item code",
        "ident no", "identification number", "stock no", "article",
    ],
    "quantity": [
        "quantity", "qty", "qte", "quantite", "q ty", "qty req", "qty reqd", "qty required",
        "no off", "number off", "nb", "nbr", "pcs", "pieces", "menge", "stk", "stuck", "count",
        "quantity required", "total qty", "reqd", "req d", "req", "required", "qty per", "qty per assy",
        "qty per assembly", "qty assy", "no req", "no required", "number required", "nos", "no s",
    ],
    "material": ["material", "materials", "matiere", "materiau", "werkstoff", "mat", "material type",
                 "matl", "mat l", "mtl", "material spec", "material specification", "mat spec", "matl spec"],
    "material_grade": ["material grade", "grade", "mat grade", "grade of material"],
    "supplier_name": [
        "supplier", "supplier name", "vendor", "vendor name", "manufacturer", "manufacturer name",
        "maker", "fournisseur", "supplier manufacturer", "supplier or manufacturer",
    ],
    "supplier_reference": [
        "supplier reference", "supplier ref", "supplier reference no", "supplier reference number",
        "supplier ref no", "vendor reference", "vendor ref", "manufacturer reference",
        "manufacturer ref", "reference supplier", "ref supplier",
    ],
    "dimensions": ["dimensions", "dimension", "dim", "dims", "size", "overall dimensions"],
    "length": ["length", "longueur", "len", "lg"],
    "width": ["width", "largeur"],
    "height": ["height", "hauteur"],
    "thickness": ["thickness", "thick", "thk", "epaisseur", "ep"],
    "diameter": ["diameter", "dia", "diametre"],
    "weight": ["weight", "mass", "poids", "wt", "gewicht", "masse"],
    "remarks": ["remarks", "remark", "notes", "note", "comments", "comment", "observations"],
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
     "find", "sno", "serial", "balloon", "bubble")
_tok("name", "designation", "description", "desc", "descr", "name", "component", "nomenclature", "benennung")
_tok("partno", "part", "article", "catalog", "catalogue", "pn", "drawing", "dwg", "code", "ident")
_tok("qty", "qty", "quantity", "qte", "quantite", "nb", "nbr", "pcs", "pieces", "menge", "stk", "stuck", "count", "off", "reqd", "required", "req", "nos")
_tok("material", "material", "materials", "matiere", "materiau", "werkstoff", "mat", "grade", "matl", "mtl")
_tok("supplier", "supplier", "vendor", "manufacturer", "maker", "fournisseur")
_tok("dims", "weight", "mass", "poids", "wt", "gewicht", "length", "longueur", "thickness", "epaisseur",
     "width", "largeur", "height", "hauteur", "diameter", "dia", "dimension", "dimensions", "size")
_tok("standard", "standard", "norm", "mrs", "spec", "specification")
_tok("other", "remarks", "remark", "comment", "comments", "notes", "finish", "treatment", "protection",
     "unit", "state", "delivery", "reference", "ref", "type", "coating", "color", "colour",
     "level", "lvl", "std")

CONNECTORS = {"l", "and", "or", "of", "on", "per", "de", "des", "du", "et", "ou", "no", "n", "nr", "num",
              "number", "mm", "kg", "g", "total", "the"}

TITLE_RE = re.compile(
    r"(bill\s+of\s+material|parts?\s+list|list\s+of\s+parts|table\s+of\s+references|constitutive\s+parts|"
    r"\bbom\b|material\s+list|nomenclature|stuckliste|liste\s+des\s+pi[eè]ces|components?\s+list)",
    re.IGNORECASE,
)


_SERIAL_NO = re.compile(r"\b(s|sl|sr) no\b")


def tokens(text: str) -> List[str]:
    """Matching tokens of a heading.  'S.NO' / 'SL NO' become the single token 'sno', so the
    one-letter words of letter-spaced noise never count as heading vocabulary."""
    return _SERIAL_NO.sub("sno", normalize_text(text)).split()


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


# Headings that may be corrected when OCR misreads a letter ("aty" -> "qty").  Short or ambiguous
# synonyms (ref, req, pos ...) are deliberately NOT in this list.
_FUZZY_TARGETS = ["qty", "quantity", "mark", "item", "description", "designation", "material",
                  "weight", "remarks", "supplier", "part number", "part name", "find no"]


def _edit_distance(a: str, b: str) -> int:
    prev = list(range(len(b) + 1))
    for i, ca in enumerate(a, 1):
        cur = [i]
        for j, cb in enumerate(b, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb)))
        prev = cur
    return prev[-1]


def _fuzzy_key(norm: str) -> Optional[str]:
    if len(norm) < 3:
        return None
    best, best_d, tie = None, 99, False
    for target in _FUZZY_TARGETS:
        d = _edit_distance(norm, target)
        limit = 1 if len(target) <= 5 else 2
        if d <= limit:
            if d < best_d:
                best, best_d, tie = target, d, False
            elif d == best_d and _EXACT[target] != _EXACT[best]:
                tie = True
    return None if tie or best is None else _EXACT[best]


def map_heading(heading: str, position: int = 0, fuzzy: bool = False) -> HeadingMapping:
    raw = heading.strip()
    base, unit = split_unit(raw)
    norm = normalize_text(base)

    if raw in {"#", "N°", "Nº", "No.", "N."} or norm in {"n", "no"} and not base.isalpha():
        return HeadingMapping(raw, "item_number", True, unit, 0.9)
    if norm in _EXACT:
        # a bare "no"/"n"/"number" is a weaker signal than a full phrase
        conf = 0.8 if norm in {"no", "n", "num", "number", "nr", "line", "name", "part"} else 1.0
        return HeadingMapping(raw, _EXACT[norm], True, unit, conf)

    # one column carrying both the name and the part number: "DESCRIPTION / PART NO."
    if re.search(r"descr|designation|\bname\b", norm) and re.search(r"\b(part|pn|p n|article)\b", norm):
        return HeadingMapping(raw, "description", True, unit, 0.8)

    if fuzzy and norm:
        key = _fuzzy_key(norm)
        if key:
            return HeadingMapping(raw, key, True, unit, 0.7)

    if _llm_resolver is not None and norm:
        try:
            guess = _llm_resolver(raw)
        except Exception:  # noqa: BLE001
            guess = None
        if guess in SYNONYMS:
            return HeadingMapping(raw, guess, True, unit, 0.6)

    key = snake_case(base) or f"column_{position + 1}"
    return HeadingMapping(raw, key, False, unit, 0.6)


def map_headings(headings: List[str], fuzzy: bool = False) -> List[HeadingMapping]:
    """Map every column heading; guarantees unique keys (suffix ``_2`` etc.).

    ``fuzzy=True`` (used for OCR text) also repairs one-letter OCR mistakes in common headings.
    """
    mappings: List[HeadingMapping] = []
    used: Dict[str, int] = {}
    for i, h in enumerate(headings):
        m = map_heading(h, i, fuzzy)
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
