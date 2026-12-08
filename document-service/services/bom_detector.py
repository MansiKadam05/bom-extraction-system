"""BOM table detection: finds *header blocks* that look like BOM column headings.

A header block is accepted only when its words cover several different kinds of BOM headings
(item/mark, name/description, quantity, material, supplier, ...).  Title-block labels, notes,
revision tables, drawing lists, hole tables and weld tables are rejected by the rules in
``_plausible_bom`` and ``_is_lookalike``.  The data rows are validated later by the extractor
(a region with no data rows is discarded).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Set

from .common import Line, Word, group_lines, median_or
from .dynamic_field_mapper import (
    TITLE_RE, categories_in, header_likeness, token_category, tokens,
)
from .pdf_reader import PageData

_NUMERIC = re.compile(r"^\d+([.,]\d+)?$")

# Text just above a table that says "this is not a parts list".
NOT_BOM_RE = re.compile(
    r"(revisions?\b|drawing\s+list|list\s+of\s+drawings|sheet\s+index|hole\s+(table|schedule|list)|"
    r"weld(ing)?\s+(table|schedule|list)|change\s+record)",
    re.IGNORECASE,
)
# Strong categories that never appear twice in ONE table (used to split side-by-side tables).
_SPLIT_CATS = {"item", "qty"}


@dataclass
class BomRegion:
    page: int
    header_words: List[Word]
    x0: float
    y0: float
    x1: float
    y1: float
    categories: Set[str] = field(default_factory=set)
    title: Optional[str] = None
    line_ids: Set[int] = field(default_factory=set)

    @property
    def height(self) -> float:
        return median_or([w.h for w in self.header_words], 8.0)


def _word_category(w: Word) -> Optional[str]:
    for t in tokens(w.text):
        c = token_category(t)
        if c:
            return c
    return None


def _hit_words(line: Line) -> List[Word]:
    return [w for w in line.words if _word_category(w)]


def _drop_isolated(group: List[Word], far: float) -> List[Word]:
    """Remove a single heading-like word that sits far away from the rest of the line
    (e.g. 'MATERIAL' in a note at the left, on the same line as a BOM header further right)."""
    group = sorted(group, key=lambda w: w.x0)
    while len(group) > 3:
        gaps = [(group[k + 1].x0 - group[k].x1, k) for k in range(len(group) - 1)]
        gap, k = max(gaps)
        if gap <= far:
            break
        if k == 0:
            group = group[1:]
        elif k == len(group) - 2:
            group = group[:-1]
        else:
            break
    return group


def _cluster_x(words: List[Word], max_gap: float) -> List[List[Word]]:
    groups: List[List[Word]] = []
    for w in sorted(words, key=lambda w: w.x0):
        if groups and w.x0 - max(x.x1 for x in groups[-1]) <= max_gap:
            groups[-1].append(w)
        else:
            groups.append([w])
    out: List[List[Word]] = []
    for g in groups:
        out.extend(_split_repeated(_drop_isolated(g, 0.4 * max_gap)))
    return out


def _split_repeated(group: List[Word]) -> List[List[Word]]:
    """Two tables side by side on one line repeat the ITEM / QTY heading: split them there."""
    last_seen = {}
    for idx, w in enumerate(group):
        cat = _word_category(w)
        if cat not in _SPLIT_CATS:
            continue
        if cat in last_seen:
            prev = last_seen[cat]
            # cut at the widest gap between the two occurrences
            gaps = [(group[k + 1].x0 - group[k].x1, k) for k in range(prev, idx)]
            gap, k = max(gaps)
            if gap > 2.0 * max(w.h, 1.0):
                return _split_repeated(group[: k + 1]) + _split_repeated(group[k + 1:])
        last_seen[cat] = idx
    return [group]


def _restrict(line: Line, x0: float, x1: float) -> List[Word]:
    return [w for w in line.words if w.cx >= x0 and w.cx <= x1]


def _looks_like_data(words: List[Word]) -> bool:
    return bool(words) and bool(_NUMERIC.match(words[0].text)) and len(words) > 1


def _plausible_bom(cats: Set[str]) -> bool:
    """A parts list names its parts (name/part number) or at least pairs an item with a quantity."""
    return "name" in cats or "partno" in cats or ("item" in cats and "qty" in cats)


def _is_lookalike(header_text: str, text_above: str) -> bool:
    toks = set(tokens(header_text))
    if NOT_BOM_RE.search(text_above or "") or NOT_BOM_RE.search(header_text):
        return True
    if {"rev", "date"} <= toks or {"rev", "by"} <= toks:       # revision table
        return True
    if "sheet" in toks and "qty" not in toks and "quantity" not in toks:   # drawing list
        return True
    if toks & {"hole", "holes", "weld", "welds", "tol", "tolerance"}:
        return True
    return False


def detect_bom_regions(page: PageData) -> List[BomRegion]:
    lines = group_lines(page.words)
    regions: List[BomRegion] = []

    for i, line in enumerate(lines):
        hits = _hit_words(line)
        if len(hits) < 2:
            continue
        h = line.h
        for cluster in _cluster_x(hits, max_gap=0.3 * page.width):
            rx0, rx1 = min(w.x0 for w in cluster), max(w.x1 for w in cluster)
            # absorb neighbouring words of the same line that continue the header row
            changed = True
            while changed:
                changed = False
                for w in line.words:
                    if w.x1 < rx0 and rx0 - w.x1 <= 4 * h:
                        rx0, changed = w.x0, True
                    elif w.x0 > rx1 and w.x0 - rx1 <= 4 * h:
                        rx1, changed = w.x1, True

            def usable(ln: Line) -> bool:
                ws = _restrict(ln, rx0 - 3, rx1 + 3)
                if not ws or TITLE_RE.search(ln.text):
                    return False
                txt = " ".join(w.text for w in ws)
                return header_likeness(txt) >= 0.5 and not _looks_like_data(ws)

            block = [i]
            j = i - 1
            while j >= 0 and usable(lines[j]) and lines[j + 1].y0 - lines[j].y1 <= 1.8 * h:
                block.insert(0, j)
                j -= 1
            j = i + 1
            while j < len(lines) and usable(lines[j]) and lines[j].y0 - lines[j - 1].y1 <= 1.8 * h:
                block.append(j)
                j += 1

            words: List[Word] = []
            for b in block:
                words.extend(_restrict(lines[b], rx0 - 3, rx1 + 3))
            if sum(1 for w in words if len(w.text) == 1) > 0.4 * len(words):
                continue                      # letter-spaced / overprinted text is not a heading row
            cats = categories_in([w.text for w in words])
            title = _find_title(lines, block[0], rx0, rx1, h)
            if len(cats) < 3:
                # two categories are tolerated only when a BOM title sits right above
                if not (len(cats) == 2 and title and cats & {"qty", "name", "item"}):
                    continue
            if not _plausible_bom(cats):
                continue
            header_text = " ".join(w.text for w in words)
            if _is_lookalike(header_text, _text_above(lines, block[0], rx0, rx1, h)):
                continue
            regions.append(
                BomRegion(
                    page=page.number,
                    header_words=words,
                    x0=min(w.x0 for w in words),
                    y0=min(w.y0 for w in words),
                    x1=max(w.x1 for w in words),
                    y1=max(w.y1 for w in words),
                    categories=cats,
                    title=title,
                    line_ids=set(block),
                )
            )

    # drop duplicates that describe the same header block (keep the richest one)
    regions.sort(key=lambda r: (-len(r.categories), -len(r.header_words)))
    kept: List[BomRegion] = []
    for r in regions:
        if any(r.line_ids & k.line_ids and abs(r.y0 - k.y0) < 2 * r.height and _x_overlap(r, k) > 0.5 for k in kept):
            continue
        kept.append(r)
    kept.sort(key=lambda r: (r.y0, r.x0))
    return kept


def _x_overlap(a: BomRegion, b: BomRegion) -> float:
    inter = min(a.x1, b.x1) - max(a.x0, b.x0)
    return max(inter, 0.0) / max(min(a.x1 - a.x0, b.x1 - b.x0), 1e-6)


def _text_above(lines: List[Line], first_idx: int, rx0: float, rx1: float, h: float) -> str:
    """Text of the lines directly above the header (used to spot 'REVISIONS', 'HOLE TABLE' ...)."""
    top = lines[first_idx].y0
    found = []
    for k in range(first_idx - 1, max(first_idx - 3, -1), -1):
        ln = lines[k]
        if top - ln.y1 > 4 * h:
            break
        found.append(" ".join(w.text for w in ln.words if w.x1 >= rx0 - 20 and w.x0 <= rx1 + 20))
    return " ".join(found)


def _find_title(lines: List[Line], first_idx: int, rx0: float, rx1: float, h: float) -> Optional[str]:
    """A BOM title line (e.g. 'BILL OF MATERIALS') within a few lines above the header."""
    top = lines[first_idx].y0
    for k in range(first_idx - 1, max(first_idx - 4, -1), -1):
        ln = lines[k]
        if top - ln.y1 > 6 * h:
            break
        if TITLE_RE.search(ln.text) and ln.x1 >= rx0 - 20 and ln.x0 <= rx1 + 20:
            return " ".join(w.text for w in ln.words if w.x1 >= rx0 - 20 and w.x0 <= rx1 + 20)
    return None
