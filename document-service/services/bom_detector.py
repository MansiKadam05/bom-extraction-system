"""BOM table detection: finds *header blocks* that look like BOM column headings.

A header block is accepted only when its words cover several different kinds of BOM headings
(item/mark, name/description, quantity, material, supplier, ...).  Title-block labels, notes and
dimension text rarely do, which is what keeps them from being mistaken for BOM tables.
The data rows are validated later by the extractor (a region with no data rows is discarded).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import List, Optional, Set

from .common import Line, Word, group_lines, median_or
from .dynamic_field_mapper import (
    TITLE_RE, categories_in, header_likeness, is_header_token, token_category, tokens,
)
from .pdf_reader import PageData

_NUMERIC = re.compile(r"^\d+([.,]\d+)?$")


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


def _hit_words(line: Line) -> List[Word]:
    return [w for w in line.words if any(token_category(t) for t in tokens(w.text))]


def _cluster_x(words: List[Word], max_gap: float) -> List[List[Word]]:
    groups: List[List[Word]] = []
    for w in sorted(words, key=lambda w: w.x0):
        if groups and w.x0 - max(x.x1 for x in groups[-1]) <= max_gap:
            groups[-1].append(w)
        else:
            groups.append([w])
    return groups


def _restrict(line: Line, x0: float, x1: float) -> List[Word]:
    return [w for w in line.words if w.cx >= x0 and w.cx <= x1]


def _looks_like_data(words: List[Word]) -> bool:
    return bool(words) and bool(_NUMERIC.match(words[0].text)) and len(words) > 1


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
            cats = categories_in([w.text for w in words])
            if not cats & {"item", "name", "qty", "partno"}:
                continue  # a BOM must have an item/mark, name, quantity or part-number column
            if len(cats) < 3:
                # two categories are tolerated only when a BOM title sits right above
                title_near = _find_title(lines, block[0], rx0, rx1, h)
                if not (len(cats) == 2 and title_near and cats & {"qty", "name", "item"}):
                    continue
            region = BomRegion(
                page=page.number,
                header_words=words,
                x0=min(w.x0 for w in words),
                y0=min(w.y0 for w in words),
                x1=max(w.x1 for w in words),
                y1=max(w.y1 for w in words),
                categories=cats,
                title=_find_title(lines, block[0], rx0, rx1, h),
                line_ids=set(block),
            )
            regions.append(region)

    # drop duplicates that describe the same header block (keep the richest one)
    regions.sort(key=lambda r: (-len(r.categories), -len(r.header_words)))
    kept: List[BomRegion] = []
    for r in regions:
        if any(r.line_ids & k.line_ids and abs(r.y0 - k.y0) < 2 * r.height for k in kept):
            continue
        kept.append(r)
    kept.sort(key=lambda r: (r.y0, r.x0))
    return kept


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
