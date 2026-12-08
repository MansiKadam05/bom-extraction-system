"""Row / column extraction for a detected BOM region.

Two strategies, tried in this order:
  1. GRID       - the BOM is a ruled table: cell text comes from the vector lines (PyMuPDF /
                  pdfplumber table finder).  Exact for most CAD-generated drawings.
  2. ALIGNMENT  - no usable ruling (or scanned/OCR page): columns come from the heading
                  positions, row boundaries from the item/quantity column, and wrapped
                  multi-line cells are merged back into their row.
Reading direction is detected too: data rows below the header (normal) or above it (some
standards put the header at the bottom).
"""
from __future__ import annotations

import os
import re
import statistics
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from .bom_detector import BomRegion
from .common import Line, Word, clean_text, group_lines, join_words, median_or
from .dynamic_field_mapper import TITLE_RE, categories_in, header_likeness, map_headings
from .ocr_engine import ocr_digit_strip, ocr_digits_cell
from .pdf_reader import Grid, PageData, PDFDocument

_MARK_SHAPE = re.compile(r"^[A-Za-z]?\d{1,4}[A-Za-z]?$")
_QTY_SHAPE = re.compile(r"^(\d+([.,]\d+)?|AR|REF)$", re.IGNORECASE)


@dataclass
class RawTable:
    page: int
    headings: List[str]
    rows: List[List[str]]
    row_conf: List[Optional[float]]          # mean OCR confidence per row (None = embedded text)
    method: str                              # "grid" | "alignment"
    layout: str = "header_top"               # or "header_bottom"
    title: Optional[str] = None
    bbox: Tuple[float, float, float, float] = (0, 0, 0, 0)
    notes: List[str] = field(default_factory=list)
    ocr: bool = False                        # text came from OCR (headings may contain misreads)


# ======================================================================================
# public entry point
# ======================================================================================
def _is_clean(raw: RawTable) -> bool:
    from .data_validator import validate_table  # local import avoids a circular import

    vt = validate_table(raw, 0)
    return vt is not None and len(vt.rows) >= 2 and not any(m["needs_review"] for m in vt.row_meta)


def extract_table(page: PageData, region: BomRegion, doc: Optional[PDFDocument]) -> Optional[RawTable]:
    """GRID_MODE=auto (default): word-position method first (fast); ruled lines only when that
    result has a doubtful row.  GRID_MODE=always: ruled lines first (slower)."""
    if os.getenv("GRID_MODE", "auto") == "auto":
        fast = _parse_alignment(page, region, [])
        if fast is not None and _is_clean(fast):
            return fast
    grid_edges: List[float] = []
    if doc is not None and page.mode == "text":
        grid = _pick_grid(page, region, doc)
        if grid is not None:
            table = _parse_grid(page, region, grid)
            if table is not None:
                return table
            grid_edges = grid.col_edges
    return _parse_alignment(page, region, grid_edges)


# ======================================================================================
# 1. GRID strategy
# ======================================================================================
def _pick_grid(page: PageData, region: BomRegion, doc: PDFDocument) -> Optional[Grid]:
    h = region.height
    xr0, xr1 = region.x0 - 3, region.x1 + 3
    nearby = _collect_lines(page, region, xr0, xr1, 1, h) + _collect_lines(page, region, xr0, xr1, -1, h)
    if not nearby:
        return None  # no text rows next to this header, so it cannot be a table
    ys = [region.y0, region.y1] + [ln.y0 for ln in nearby] + [ln.y1 for ln in nearby]
    clip = (
        max(region.x0 - 15, 0),
        max(min(ys) - 10, 0),
        min(region.x1 + 15, page.width),
        min(max(ys) + 10, page.height),
    )
    cx, cy = (region.x0 + region.x1) / 2, (region.y0 + region.y1) / 2
    best: Optional[Grid] = None
    best_area = 0.0
    for g in doc.find_grids(page.number - 1, clip):
        x0, y0, x1, y1 = g.bbox
        if x0 - 2 <= cx <= x1 + 2 and y0 - 2 <= cy <= y1 + 2:
            area = (x1 - x0) * (y1 - y0)
            if best is None or area < best_area:
                best, best_area = g, area
    return best


def _cells(row: List[Optional[str]]) -> List[str]:
    return [clean_text((c or "").replace("\n", " ")) for c in row]


def _row_is_header(cells: List[str]) -> bool:
    filled = [c for c in cells if c]
    if not filled:
        return False
    avg = sum(header_likeness(c) for c in filled) / len(filled)
    return avg >= 0.5 and not any(re.fullmatch(r"\d+", c) for c in filled)


def _compose_headings(header_rows: List[List[str]]) -> List[str]:
    ncol = len(header_rows[0])
    if len(header_rows) == 2:
        upper, lower = header_rows
        out = []
        for j in range(ncol):
            if upper[j]:
                # group header: this cell is followed by empty upper cells that have lower text
                out.append(" ".join(p for p in (upper[j], lower[j]) if p))
            elif lower[j]:
                k = j - 1
                while k >= 0 and not upper[k]:
                    k -= 1
                group_ok = k >= 0 and all(lower[m] for m in range(k, j + 1))
                out.append((upper[k] + " " if group_ok else "") + lower[j])
            else:
                out.append("")
        return out
    return [" ".join(r[j] for r in header_rows if r[j]) for j in range(ncol)]


def _parse_grid(page: PageData, region: BomRegion, grid: Grid) -> Optional[RawTable]:
    rows = [_cells(r) for r in grid.rows if r]
    ncol = max(len(r) for r in rows)
    rows = [r + [""] * (ncol - len(r)) for r in rows]

    # locate the header row(s)
    start = None
    for i, r in enumerate(rows):
        if len(categories_in([c for c in r if c])) >= 2 and _row_is_header(r):
            start = i
            break
    if start is None:
        return None
    end = start + 1
    while end < len(rows) and _row_is_header(rows[end]) and end - start < 3:
        end += 1
    header_rows = rows[start:end]
    if len(categories_in([c for r in header_rows for c in r if c])) < 2:
        return None
    headings = _compose_headings(header_rows)

    title = None
    for r in rows[:start]:
        for c in r:
            if c and TITLE_RE.search(c):
                title = c
    title = title or region.title

    below = rows[end:]
    above = rows[:start]
    layout = "header_top"
    data = _trim_grid_rows(below)
    if not data:
        cand = [r for r in above if not any(TITLE_RE.search(c) for c in r if c)]
        cand = _trim_grid_rows(list(reversed(cand)))
        if cand:
            data, layout = cand, "header_bottom"
    if not data:
        return None
    # one giant row with stacked, newline separated text means the BOM has no row rules
    raw_below = [r for r in grid.rows[end:] if r]
    if len(data) == 1 and raw_below:
        newlines = [(c or "").count("\n") for c in raw_below[0]]
        if max(newlines, default=0) >= 2:
            return None

    # drop columns that carry neither a heading nor any data
    keep = [j for j in range(ncol) if headings[j] or any(r[j] for r in data)]
    if not keep:
        return None
    headings = [headings[j] for j in keep]
    data = [[r[j] for j in keep] for r in data]
    return RawTable(
        page=page.number, headings=headings, rows=data, row_conf=[None] * len(data),
        method="grid", layout=layout, title=title, bbox=tuple(grid.bbox),
    )


def _trim_grid_rows(rows: List[List[str]]) -> List[List[str]]:
    """Rows up to the point where the BOM ends (two consecutive near-empty rows)."""
    out: List[List[str]] = []
    weak = 0
    for r in rows:
        filled = sum(1 for c in r if c)
        if filled == 0:
            weak += 1
        elif filled == 1 and len(r) > 2:
            weak += 1
            if weak >= 2:
                break
            out.append(r)
            continue
        else:
            weak = 0
            out.append(r)
        if weak >= 2:
            break
    while out and sum(1 for c in out[-1] if c) <= 1 and len(out[-1]) > 2:
        out.pop()
    return out


# ======================================================================================
# 2. ALIGNMENT strategy
# ======================================================================================
@dataclass
class _Col:
    x0: float
    x1: float
    words: List[Word]

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2


def _cluster_columns(words: List[Word], gap: float) -> List[_Col]:
    cols: List[_Col] = []
    for w in sorted(words, key=lambda w: w.x0):
        if cols and w.x0 - cols[-1].x1 <= gap:
            c = cols[-1]
            c.x1 = max(c.x1, w.x1)
            c.words.append(w)
        else:
            cols.append(_Col(w.x0, w.x1, [w]))
    return cols


def _heading_text(col: _Col) -> str:
    lines = group_lines(col.words)
    return clean_text(" ".join(ln.text for ln in lines))


def _boundaries(cols: List[_Col], lines: List[Line], edges: List[float]) -> List[float]:
    """x position of every column gutter.

    Uses the ruling-line positions when they match the heading count.  Otherwise it looks, between
    two neighbouring headings, for the widest stretch of x that (almost) no text line crosses.
    "Almost" (<= 20 % of lines) lets a merged-cell row or a stray word cross a gutter without
    destroying it.
    """
    inner = [e for e in edges if cols[0].x1 < e < cols[-1].x0]
    merged: List[float] = []
    for e in sorted(inner):
        if merged and e - merged[-1] < 1.5:
            merged[-1] = (merged[-1] + e) / 2
        else:
            merged.append(e)
    if len(cols) > 1 and len(merged) == len(cols) - 1:
        return merged

    allowed = int(0.2 * len(lines))
    out: List[float] = []
    for i in range(len(cols) - 1):
        lo, hi = cols[i].cx, cols[i + 1].cx
        fallback = (cols[i].x1 + cols[i + 1].x0) / 2
        if hi - lo < 2:
            out.append(fallback)
            continue
        xs = np.arange(lo, hi, 0.5)
        cover = np.zeros(len(xs), dtype=int)
        for ln in lines:
            hit = np.zeros(len(xs), dtype=bool)
            for w in ln.words:
                if w.x1 > lo and w.x0 < hi:
                    hit |= (xs >= w.x0) & (xs <= w.x1)
            cover += hit
        free = cover <= allowed
        best_len, best_mid, run = 0, None, 0
        for k, ok in enumerate(free):
            run = run + 1 if ok else 0
            if run > best_len:
                best_len, best_mid = run, xs[k] - (run - 1) * 0.25
        out.append(float(best_mid) if best_mid is not None and best_len >= 2 else fallback)
    return out


def _col_index(x: float, bounds: List[float]) -> int:
    for i, b in enumerate(bounds):
        if x < b:
            return i
    return len(bounds)


def _vgap(a: Line, b: Line) -> float:
    return max(b.y0 - a.y1, a.y0 - b.y1, 0.0)


def _collect_lines(page: PageData, region: BomRegion, xr0: float, xr1: float, direction: int, h: float) -> List[Line]:
    """Lines (restricted to the table's x-range) walking away from the header."""
    if direction > 0:
        words = [w for w in page.words if xr0 <= w.cx <= xr1 and w.y0 >= region.y1 - 0.5 * h]
    else:
        words = [w for w in page.words if xr0 <= w.cx <= xr1 and w.y1 <= region.y0 + 0.5 * h]
    lines = group_lines(words)
    if direction < 0:
        lines.reverse()
    out: List[Line] = []
    prev_edge = region.y1 if direction > 0 else region.y0
    limit = max(4.0 * h, 20.0)
    for ln in lines:
        gap = (ln.y0 - prev_edge) if direction > 0 else (prev_edge - ln.y1)
        if gap > limit:
            break
        out.append(ln)
        prev_edge = ln.y1 if direction > 0 else ln.y0
    return out


_REF_SHAPE = re.compile(r"^(?=.*\d)\S{3,}$")
_ANCHOR_SHAPES = {
    "mark": _MARK_SHAPE,
    "item_number": _MARK_SHAPE,
    "quantity": _QTY_SHAPE,
    "part_number": _REF_SHAPE,
    "supplier_reference": _REF_SHAPE,
}


def _anchor_candidates(headings: List[str], fuzzy: bool = False) -> List[Tuple[int, str]]:
    keys = [m.key for m in map_headings(headings, fuzzy)]
    return [(keys.index(k), k) for k in _ANCHOR_SHAPES if k in keys]


def _anchor_flags(lines: List[Line], bounds: List[float], idx: int, key: str) -> List[bool]:
    shape = _ANCHOR_SHAPES[key]
    return [any(_col_index(w.cx, bounds) == idx and shape.match(w.text) for w in ln.words) for ln in lines]


def _choose_anchor(headings: List[str], lines: List[Line], bounds: List[float], fuzzy: bool = False):
    """Pick the column whose values mark the start of each row.

    Priority is mark > item > quantity > part number > supplier reference, but a column is only
    used when it is found on most of the rows (>= 80% of the best candidate) - this keeps the
    extraction stable when OCR drops some small item numbers.
    """
    cands = _anchor_candidates(headings, fuzzy)
    scored = [(idx, key, _anchor_flags(lines, bounds, idx, key)) for idx, key in cands]
    if not scored:
        return None, None, [False] * len(lines)
    best = max(sum(f) for _, _, f in scored)
    if best == 0:
        return None, None, [False] * len(lines)
    for idx, key, flags in scored:          # list is already in priority order
        if sum(flags) >= 0.8 * best:
            return idx, key, flags
    return None, None, [False] * len(lines)


def _assign_rows(lines: List[Line], anchor_flags: List[bool], h: float) -> List[List[Line]]:
    """Group lines into rows around anchor lines (handles wrapped text above/below the anchor)."""
    anchors = [i for i, f in enumerate(anchor_flags) if f]
    if not anchors:
        return [[ln] for ln in lines]
    groups: List[List[Line]] = [[] for _ in anchors]
    for i, ln in enumerate(lines):
        if anchor_flags[i]:
            groups[anchors.index(i)].append(ln)
    for i, ln in enumerate(lines):
        if anchor_flags[i]:
            continue
        prev_a = max((a for a in anchors if a < i), default=None)
        next_a = min((a for a in anchors if a > i), default=None)
        d_prev = d_next = float("inf")
        if prev_a is not None:
            row_prev = groups[anchors.index(prev_a)]
            d_prev = min(_vgap(r, ln) for r in row_prev)
        if next_a is not None:
            d_next = _vgap(ln, lines[next_a])
        if prev_a is None and d_next > 1.6 * h:
            continue
        if next_a is None and d_prev > 1.6 * h:
            continue
        if d_next < d_prev:
            groups[anchors.index(next_a)].append(ln)
        else:
            groups[anchors.index(prev_a)].append(ln)
    return groups


def _word_columns(words: List[Word], bounds: List[float], h: float) -> List[int]:
    """Column index of each word of one text line.

    A word that crosses a column gutter belongs to a merged cell (or to text overflowing into an
    empty neighbour): its whole text run is put in the leftmost column it touches.
    """
    cols = [_col_index(w.cx, bounds) for w in words]
    order = sorted(range(len(words)), key=lambda k: words[k].x0)
    k = 0
    while k < len(order):
        w = words[order[k]]
        if any(w.x0 + 0.15 * h < b < w.x1 - 0.15 * h for b in bounds):
            lo = k
            while lo > 0 and words[order[lo]].x0 - words[order[lo - 1]].x1 <= 0.6 * h:
                lo -= 1
            hi = k
            while hi < len(order) - 1 and words[order[hi + 1]].x0 - words[order[hi]].x1 <= 0.6 * h:
                hi += 1
            target = cols[order[lo]]
            for m in range(lo, hi + 1):
                cols[order[m]] = target
            k = hi + 1
        else:
            k += 1
    return cols


def _read_direction(page: PageData, region: BomRegion, cols: List[_Col], headings: List[str],
                    edges: List[float], direction: int, h: float):
    """Read the rows that lie below (direction=1) or above (-1) the header."""
    xr0, xr1 = cols[0].x0 - 3, cols[-1].x1 + 3
    lines = _collect_lines(page, region, xr0, xr1, direction, h)
    if not lines:
        return None
    bounds = _boundaries(cols, lines, edges)
    ocr_page = page.mode == "ocr" and page.ocr_image is not None
    if ocr_page:
        lines = _inject_item_numbers(page, cols, headings, bounds, lines, direction, h)
    anchor_idx, anchor_key, flags = _choose_anchor(headings, lines, bounds, fuzzy=page.mode == "ocr")
    groups = _assign_rows(lines, flags, h)
    rows: List[List[str]] = []
    confs: List[Optional[float]] = []
    bands: List[Tuple[float, float]] = []
    for grp in groups:
        cell_words: List[List[Word]] = [[] for _ in cols]
        for ln in grp:
            for w, ci in zip(ln.words, _word_columns(ln.words, bounds, h)):
                cell_words[ci].append(w)
        cells = []
        for ws in cell_words:
            ws.sort(key=lambda w: (round(w.cy / max(h * 0.6, 1)), w.x0))
            cells.append(clean_text(" ".join(w.text for w in ws)))
        if not any(cells):
            continue
        if sum(1 for c in cells if c) < 2 and anchor_idx is not None and len(cols) > 2 and not ocr_page:
            continue
        rows.append(cells)
        bands.append((min(ln.y0 for ln in grp), max(ln.y1 for ln in grp)))
        cs = [w.conf for ln in grp for w in ln.words if w.conf is not None]
        confs.append(statistics.mean(cs) if cs else None)
    if ocr_page and rows:
        _recover_numeric_columns(page, cols, headings, bounds, rows, bands, lines)
        keep = [k for k, r in enumerate(rows) if sum(1 for c in r if c) >= 2 or anchor_idx is None or len(cols) <= 2]
        rows, confs = [rows[k] for k in keep], [confs[k] for k in keep]
    return {"anchors": sum(flags), "has_anchor_col": anchor_idx is not None, "rows": rows,
            "confs": confs, "lines": lines, "bbox_x": (xr0, xr1)}


def _parse_alignment(page: PageData, region: BomRegion, edges: List[float]) -> Optional[RawTable]:
    h = region.height
    cols = _cluster_columns(region.header_words, gap=max(1.0 * h, 3.0))
    if len(cols) < 2:
        return None
    headings = [_heading_text(c) for c in cols]

    # try both reading directions and keep the one that finds more item/quantity anchors
    down = _read_direction(page, region, cols, headings, edges, 1, h)
    up = _read_direction(page, region, cols, headings, edges, -1, h)
    candidates = [(d, layout) for d, layout in ((down, "header_top"), (up, "header_bottom")) if d and d["rows"]]
    if not candidates:
        return None
    best, layout = max(candidates, key=lambda c: (c[0]["anchors"], len(c[0]["rows"]), c[1] == "header_top"))

    notes: List[str] = []
    if not best["has_anchor_col"]:
        notes.append("No item/mark/quantity column found; each text line was treated as one row.")
    elif best["anchors"] == 0:
        return None
    xr0, xr1 = best["bbox_x"]
    lines = best["lines"]
    y0 = min(min(w.y0 for w in region.header_words), lines[0].y0, lines[-1].y0)
    y1 = max(region.y1, lines[0].y1, lines[-1].y1)
    return RawTable(
        page=page.number, headings=headings, rows=best["rows"], row_conf=best["confs"],
        method="alignment", layout=layout, title=region.title, bbox=(xr0, y0, xr1, y1), notes=notes,
        ocr=page.mode == "ocr",
    )


def _inject_item_numbers(page: PageData, cols: List[_Col], headings: List[str], bounds: List[float],
                         lines: List[Line], direction: int, h: float) -> List[Line]:
    """OCR pages: add item numbers the page-level OCR missed, *before* rows are grouped.

    Item numbers are the best row anchors, and lone one-digit cells are exactly what page-level OCR
    drops.  The item column is read as a strip (thresholded + grey reading; the reading that
    continues the 1,2,3... sequence wins) and the digits are added as words at their own height.
    """
    keys = [m.key for m in map_headings(headings, fuzzy=True)]
    idx = next((i for i, k in enumerate(keys) if k in ("item_number", "mark")), None)
    if idx is None or not lines:
        return lines
    left = bounds[idx - 1] if idx > 0 else cols[0].x0 - 3
    right = bounds[idx] if idx < len(bounds) else cols[-1].x1 + 3
    top, bottom = min(ln.y0 for ln in lines), max(ln.y1 for ln in lines)
    # The strip reading changes a little with the crop height, so read it several ways and vote.
    tokens: List[Tuple[str, float]] = []
    for pad in (1.5, 2.5, 3.5):
        for img in (page.ocr_image, page.ocr_gray):
            if img is not None:
                tokens += ocr_digit_strip(img, left + 1, top - pad * h, right - 1, bottom + pad * h, page.ocr_scale)
    if not tokens:
        return lines
    existing = [w for ln in lines for w in ln.words if left <= w.cx <= right]
    chosen = _vote_item_numbers(tokens, h)
    new_words = [
        Word(t, left + 1, y - h / 2, left + 1 + max(len(t), 1) * 0.55 * h, y + h / 2, 80.0)
        for t, y in chosen
        if re.fullmatch(r"\d{1,4}([.\-]\d{1,3})*", t) and not any(abs(w.cy - y) <= 0.7 * h for w in existing)
    ]
    if not new_words:
        return lines
    regrouped = group_lines([w for ln in lines for w in ln.words] + new_words)
    return regrouped[::-1] if direction < 0 else regrouped


def _vote_item_numbers(tokens: List[Tuple[str, float]], h: float) -> List[Tuple[str, float]]:
    """Cluster strip readings by height, take the most frequent text, then repair broken sequences."""
    clusters: List[List[Tuple[str, float]]] = []
    for tok in sorted(tokens, key=lambda t: t[1]):
        if clusters and tok[1] - sum(y for _t, y in clusters[-1]) / len(clusters[-1]) <= 0.7 * h:
            clusters[-1].append(tok)
        else:
            clusters.append([tok])
    picks: List[str] = []
    ys: List[float] = []
    for cl in clusters:
        counts: dict = {}
        for t, _y in cl:
            counts[t] = counts.get(t, 0) + 1
        picks.append(max(counts, key=lambda t: (counts[t], t.isdigit())))
        ys.append(sum(y for _t, y in cl) / len(cl))
    # item numbers ascend by one: a value that breaks an otherwise steady sequence is a misread
    for k in range(len(picks) - 2, -1, -1):
        nxt, after = picks[k + 1], picks[k + 2] if k + 2 < len(picks) else None
        steady = nxt.isdigit() and (after is None or (after.isdigit() and int(after) == int(nxt) + 1))
        if steady and picks[k].isdigit() and int(picks[k]) >= int(nxt) and int(nxt) > 1:
            picks[k] = str(int(nxt) - 1)
    return list(zip(picks, ys))


def _recover_numeric_columns(page: PageData, cols: List[_Col], headings: List[str], bounds: List[float],
                             rows: List[List[str]], bands: List[Tuple[float, float]], lines: List[Line]) -> None:
    """OCR pages: fill empty item-number / quantity cells by reading each whole column as a block.

    Page-level OCR often drops lone one-digit cells.  The column strip is read twice (thresholded
    and plain grey); for item numbers the reading that continues the 1,2,3... sequence wins.
    """
    keys = [m.key for m in map_headings(headings, fuzzy=True)]
    y_top, y_bottom = min(b[0] for b in bands) - 4, max(b[1] for b in bands) + 4
    for i, key in enumerate(keys):
        if key not in ("mark", "item_number", "quantity"):
            continue

        if key != "quantity" and all(r[i] for r in rows):
            continue
        left = bounds[i - 1] if i > 0 else cols[0].x0 - 3
        right = bounds[i] if i < len(bounds) else cols[-1].x1 + 3
        readings = []
        for img in (page.ocr_image, page.ocr_gray):
            readings.append(ocr_digit_strip(img, left + 1, y_top, right - 1, y_bottom, page.ocr_scale)
                            if img is not None else [])
        previous: Optional[int] = None
        for r, (b0, b1) in zip(rows, bands):
            options = [next((t for t, y in rd if b0 - 2 <= y <= b1 + 2), None) for rd in readings]
            value = r[i] or None
            if not value:
                options = [o for o in options if o]
                if key != "quantity" and previous is not None:
                    value = next((o for o in options if o.isdigit() and int(o) == previous + 1), None)
                value = value or (options[0] if options else None)
                if value and re.fullmatch(r"\d{1,4}", value):
                    r[i] = value
            if key != "quantity" and r[i].isdigit():
                previous = int(r[i])


def _recover_numeric_cells(page: PageData, cells: List[str], headings: List[str],
                           bounds: List[float], cols: List[_Col], grp: List[Line]) -> None:
    """OCR pages: re-read empty item-number / quantity cells on their own (see ocr_digits_cell)."""
    keys = [m.key for m in map_headings(headings, fuzzy=True)]
    y0 = min(ln.y0 for ln in grp) - 2
    y1 = max(ln.y1 for ln in grp) + 2
    for i, key in enumerate(keys):
        if key not in ("mark", "item_number", "quantity") or cells[i]:
            continue
        left = bounds[i - 1] if i > 0 else cols[0].x0 - 3
        right = bounds[i] if i < len(bounds) else cols[-1].x1 + 3
        # OCR the whole row band of that column; multi-line rows contribute only their first number
        txt = ocr_digits_cell(page.ocr_image, left + 1, y0, right - 1, y1, page.ocr_scale)
        if txt and re.fullmatch(r"\d{1,4}", txt):
            cells[i] = txt
