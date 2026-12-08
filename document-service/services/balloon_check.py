"""Balloon cross-check: compare the numbered circles on a drawing with the BOM item numbers.

Works on pages that have a text layer (balloons are found as small round vector shapes with a
short item number inside).  Scanned pages are not supported - the check is left out for them
rather than guessed.
"""
from __future__ import annotations

import re
from typing import Dict, Iterable, List, Sequence, Tuple

from .common import Word

Box = Tuple[float, float, float, float]
_ITEM_TEXT = re.compile(r"^[A-Za-z]{0,2}\d{1,4}[A-Za-z]?(?:[.\-]\d{1,3})*$")


def natural_key(text: str):
    return [int(t) if t.isdigit() else t.lower() for t in re.split(r"(\d+)", text)]


def find_balloons(words: Sequence[Word], circles: Iterable[Box], exclude: Iterable[Box] = ()) -> List[str]:
    """Item numbers found inside circles, ignoring circles that lie inside a BOM table."""
    excluded = list(exclude)
    found: List[str] = []
    for x0, y0, x1, y1 in circles:
        cx, cy = (x0 + x1) / 2, (y0 + y1) / 2
        if any(ex0 <= cx <= ex1 and ey0 <= cy <= ey1 for ex0, ey0, ex1, ey1 in excluded):
            continue
        inside = [w for w in words if x0 - 1 <= w.cx <= x1 + 1 and y0 - 1 <= w.cy <= y1 + 1]
        text = "".join(w.text for w in sorted(inside, key=lambda w: w.x0)).strip()
        if text and _ITEM_TEXT.match(text):
            found.append(text)
    return found


def compare(row_items: Iterable[str], balloons: Iterable[str]) -> Dict[str, List[str]]:
    rows = {str(i).strip().lower(): str(i).strip() for i in row_items}
    balls = {str(b).strip().lower(): str(b).strip() for b in balloons}
    return {
        "rows_without_balloon": sorted((rows[k] for k in rows if k not in balls), key=natural_key),
        "balloons_without_row": sorted((balls[k] for k in balls if k not in rows), key=natural_key),
    }
