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

import re
import statistics
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

from .bom_detector import BomRegion
from .common import Line, Word, clean_text, group_lines, join_words, median_or
from .dynamic_field_mapper import TITLE_RE, categories_in, header_likeness, map_headings
from .ocr_engine import ocr_digits_cell
from .pdf_reader import Grid, PageData, PDFDocument

_MARK_SHAPE = re.compile(r"^[A-Za-z]?\d{1,4}[A-Za-z]?$")
_QTY_SHAPE = re.compile(r"^\d+([.,]\d+)?$")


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


# ======================================================================================
# public entry point
# ======================================================================================
def extract_table(page: PageData, region: BomRegion, doc: Optional[PDFDocument]) -> Optional[RawTable]:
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


def _boundaries(cols: List[_Col], data_words: List[Word], edges: List[float]) -> List[float]:
    inner = [e for e in edges if cols[0].x1 < e < cols[-1].x0]
    merged: List[float] = []
    for e in sorted(inner):
        if merged and e - merged[-1] < 1.5:
            merged[-1] = (merged[-1] + e) / 2
        else:
            merged.append(e)
    if len(cols) > 1 and len(merged) == len(cols) - 1:
        return merged
    out: List[float] = []
    for i in range(len(cols) - 1):
        lo, hi = cols[i].cx, cols[i + 1].cx
        spans = sorted(
            (max(w.x0, lo), min(w.x1, hi)) for w in data_words if w.x1 > lo and w.x0 < hi
        )
        best_gap, best_mid = 0.0, None
        cur = lo
        for a, b in spans:
            if a - cur > best_gap:
                best_gap, best_mid = a - cur, (cur + a) / 2
            cur = max(cur, b)
        if hi - cur > best_gap:
            best_gap, best_mid = hi - cur, (cur + hi) / 2
        if best_mid is None or best_gap < 1.0:
            best_mid = (cols[i].x1 + cols[i + 1].x0) / 2
        out.append(best_mid)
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


def _anchor_candidates(headings: List[str]) -> List[Tuple[int, str]]:
    keys = [m.key for m in map_headings(headings)]
    return [(keys.index(k), k) for k in _ANCHOR_SHAPES if k in keys]


def _anchor_flags(lines: List[Line], bounds: List[float], idx: int, key: str) -> List[bool]:
    shape = _ANCHOR_SHAPES[key]
    return [any(_col_index(w.cx, bounds) == idx and shape.match(w.text) for w in ln.words) for ln in lines]


def _choose_anchor(headings: List[str], lines: List[Line], bounds: List[float]):
    """Pick the column whose values mark the start of each row.

    Priority is mark > item > quantity > part number > supplier reference, but a column is only
    used when it is found on most of the rows (>= 80% of the best candidate) - this keeps the
    extraction stable when OCR drops some small item numbers.
    """
    cands = _anchor_candidates(headings)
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


def _parse_alignment(page: PageData, region: BomRegion, edges: List[float]) -> Optional[RawTable]:
    h = region.height
    cols = _cluster_columns(region.header_words, gap=max(1.0 * h, 3.0))
    if len(cols) < 2:
        return None
    headings = [_heading_text(c) for c in cols]
    xr0, xr1 = cols[0].x0 - 3, cols[-1].x1 + 3

    best = None
    for direction in (1, -1):
        lines = _collect_lines(page, region, xr0, xr1, direction, h)
        if not lines:
            continue
        data_words = [w for ln in lines for w in ln.words]
        bounds = _boundaries(cols, data_words, edges)

        anchor_idx, anchor_key, flags = _choose_anchor(headings, lines, bounds)
        groups = _assign_rows(lines, flags, h)
        rows: List[List[str]] = []
        confs: List[Optional[float]] = []
        for grp in groups:
            cell_words: List[List[Word]] = [[] for _ in cols]
            for ln in grp:
                for w in ln.words:
                    cell_words[_col_index(w.cx, bounds)].append(w)
            cells = []
            for ws in cell_words:
                ws.sort(key=lambda w: (round(w.cy / max(h * 0.6, 1)), w.x0))
                cells.append(clean_text(" ".join(w.text for w in ws)))
            if not any(cells):
                continue
            if page.mode == "ocr" and page.ocr_image is not None:
                _recover_numeric_cells(page, cells, headings, bounds, cols, grp)
            if sum(1 for c in cells if c) < 2 and anchor_idx is not None and len(cols) > 2:
                continue
            rows.append(cells)
            cs = [w.conf for grp_l in grp for w in grp_l.words if w.conf is not None]
            confs.append(statistics.mean(cs) if cs else None)
        n_anchor = sum(flags)
        if rows and (best is None or (n_anchor, len(rows)) > (best[0], len(best[1]))):
            # rows are collected walking away from the header, which is the item order
            best = (n_anchor, rows, confs, "header_top" if direction > 0 else "header_bottom", lines)
        if direction > 0 and best and best[0] >= 1:
            break

    if best is None:
        return None
    _, rows, confs, layout, lines = best
    notes: List[str] = []
    if anchor_idx is None:
        notes.append("No item/mark/quantity column found; each text line was treated as one row.")
    elif best[0] == 0:
        return None
    ys0 = min(w.y0 for w in region.header_words)
    bbox = (xr0, min(ys0, lines[0].y0), xr1, max(region.y1, lines[-1].y1))
    return RawTable(
        page=page.number, headings=headings, rows=rows, row_conf=confs, method="alignment",
        layout=layout, title=region.title, bbox=bbox, notes=notes,
    )


def _recover_numeric_cells(page: PageData, cells: List[str], headings: List[str],
                           bounds: List[float], cols: List[_Col], grp: List[Line]) -> None:
    """OCR pages: re-read empty item-number / quantity cells on their own (see ocr_digits_cell)."""
    keys = [m.key for m in map_headings(headings)]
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
