"""Shared geometry / text helpers used by every stage of the pipeline."""
from __future__ import annotations

import re
import statistics
import unicodedata
from dataclasses import dataclass, field
from typing import Iterable, List, Optional


@dataclass
class Word:
    """A single text token with its bounding box in PDF points (origin top-left)."""

    text: str
    x0: float
    y0: float
    x1: float
    y1: float
    conf: Optional[float] = None  # OCR confidence 0-100 (None for embedded text)

    @property
    def cx(self) -> float:
        return (self.x0 + self.x1) / 2.0

    @property
    def cy(self) -> float:
        return (self.y0 + self.y1) / 2.0

    @property
    def w(self) -> float:
        return self.x1 - self.x0

    @property
    def h(self) -> float:
        return max(self.y1 - self.y0, 0.1)


@dataclass
class Line:
    """Words that share (approximately) the same baseline, sorted left to right."""

    words: List[Word] = field(default_factory=list)

    @property
    def x0(self) -> float:
        return min(w.x0 for w in self.words)

    @property
    def x1(self) -> float:
        return max(w.x1 for w in self.words)

    @property
    def y0(self) -> float:
        return min(w.y0 for w in self.words)

    @property
    def y1(self) -> float:
        return max(w.y1 for w in self.words)

    @property
    def cy(self) -> float:
        return sum(w.cy for w in self.words) / len(self.words)

    @property
    def h(self) -> float:
        return statistics.median(w.h for w in self.words)

    @property
    def text(self) -> str:
        return " ".join(w.text for w in self.words)


def clean_text(value: str) -> str:
    """Collapse whitespace but otherwise keep the original characters untouched."""
    if value is None:
        return ""
    value = value.replace("\u00a0", " ").replace("\u200b", "")
    return re.sub(r"\s+", " ", value).strip()


def strip_accents(value: str) -> str:
    return "".join(
        c for c in unicodedata.normalize("NFKD", value) if not unicodedata.combining(c)
    )


def normalize_text(value: str) -> str:
    """Lower-case, accent-free, punctuation-free form used only for *matching*."""
    value = strip_accents(value or "").lower()
    value = re.sub(r"[^a-z0-9]+", " ", value)
    return re.sub(r"\s+", " ", value).strip()


def snake_case(value: str) -> str:
    value = normalize_text(value)
    return re.sub(r"\s+", "_", value).strip("_")


def group_lines(words: Iterable[Word], tol: float = 0.55) -> List[Line]:
    """Group words into text lines using vertical proximity."""
    ordered = sorted(words, key=lambda w: (w.cy, w.x0))
    lines: List[Line] = []
    cur: Optional[Line] = None
    cur_cy = 0.0
    cur_h = 0.0
    for w in ordered:
        if cur is not None and abs(w.cy - cur_cy) <= tol * max(min(w.h, cur_h), 1.0):
            cur.words.append(w)
            n = len(cur.words)
            cur_cy = (cur_cy * (n - 1) + w.cy) / n
            cur_h = min(cur_h, w.h)
        else:
            cur = Line([w])
            lines.append(cur)
            cur_cy = w.cy
            cur_h = w.h
    for ln in lines:
        ln.words.sort(key=lambda w: w.x0)
    lines.sort(key=lambda ln: ln.cy)
    return lines


def join_words(words: Iterable[Word]) -> str:
    return clean_text(" ".join(w.text for w in sorted(words, key=lambda w: w.x0)))


def median_or(values: List[float], default: float) -> float:
    return statistics.median(values) if values else default
