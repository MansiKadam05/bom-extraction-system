"""PDF access layer.

Primary backend : PyMuPDF (fitz)  - text, coordinates, rendering, table-grid detection.
Fallback backend: pdfplumber (+ pypdfium2 for rendering) - used automatically when PyMuPDF
                  is not importable, so the pipeline can still run (and be tested) without it.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass, field
from typing import List, Optional, Tuple

import numpy as np

from .common import Word, clean_text

log = logging.getLogger("bom.pdf_reader")

try:  # PyMuPDF is the preferred engine
    import fitz  # type: ignore

    HAS_FITZ = True
except Exception:  # pragma: no cover - depends on environment
    fitz = None  # type: ignore
    HAS_FITZ = False

try:
    import pdfplumber  # type: ignore

    HAS_PLUMBER = True
except Exception:  # pragma: no cover
    pdfplumber = None  # type: ignore
    HAS_PLUMBER = False

try:
    import pypdfium2 as pdfium  # type: ignore

    HAS_PDFIUM = True
except Exception:  # pragma: no cover
    pdfium = None  # type: ignore
    HAS_PDFIUM = False


class PDFReadError(Exception):
    """Raised when a file cannot be opened as a PDF (corrupted / encrypted / empty)."""


@dataclass
class Grid:
    """A ruled table detected from vector lines inside a clipped region."""

    bbox: Tuple[float, float, float, float]
    rows: List[List[Optional[str]]]
    col_edges: List[float] = field(default_factory=list)


@dataclass
class PageData:
    number: int  # 1-based
    width: float
    height: float
    words: List[Word]
    image_coverage: float = 0.0  # fraction of page covered by raster images
    mode: str = "text"  # "text" or "ocr"
    ocr_engine: Optional[str] = None
    ocr_image: Optional[np.ndarray] = None   # pre-processed image used for OCR (kept for cell re-reads)
    ocr_scale: float = 1.0                   # pixels per PDF point of ocr_image
    ocr_gray: Optional[np.ndarray] = None    # un-thresholded render, second opinion for digit reads

    @property
    def has_text(self) -> bool:
        letters = [w for w in self.words if any(c.isalpha() for c in w.text)]
        return len(letters) >= 3


class PDFDocument:
    def __init__(self, path: str):
        self.path = path
        self._fitz = None
        self._plumber = None
        self._pdfium = None
        self.backend = ""
        self._open()

    # ------------------------------------------------------------------ open/close
    def _open(self) -> None:
        errors = []
        if HAS_FITZ:
            try:
                doc = fitz.open(self.path)
                if doc.needs_pass:
                    raise PDFReadError("The PDF is password protected.")
                if doc.page_count == 0:
                    raise PDFReadError("The PDF contains no pages.")
                self._fitz = doc
                self.backend = "pymupdf"
                return
            except PDFReadError:
                raise
            except Exception as exc:  # noqa: BLE001
                errors.append(f"pymupdf: {exc}")
        if HAS_PLUMBER:
            try:
                self._plumber = pdfplumber.open(self.path)
                if len(self._plumber.pages) == 0:
                    raise PDFReadError("The PDF contains no pages.")
                self.backend = "pdfplumber"
                if HAS_PDFIUM:
                    try:
                        self._pdfium = pdfium.PdfDocument(self.path)
                    except Exception as exc:  # noqa: BLE001
                        log.warning("pdfium could not open file: %s", exc)
                return
            except PDFReadError:
                raise
            except Exception as exc:  # noqa: BLE001
                errors.append(f"pdfplumber: {exc}")
        log.warning("Could not open PDF: %s", errors)
        raise PDFReadError("The file could not be read as a valid PDF (it may be corrupted).")

    def close(self) -> None:
        try:
            if self._fitz is not None:
                self._fitz.close()
            if self._plumber is not None:
                self._plumber.close()
        except Exception:  # noqa: BLE001
            pass

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @property
    def page_count(self) -> int:
        if self._fitz is not None:
            return self._fitz.page_count
        return len(self._plumber.pages)

    # ------------------------------------------------------------------ text
    def read_page(self, index: int) -> PageData:
        """Read embedded text + coordinates for page *index* (0-based)."""
        if self._fitz is not None:
            page = self._fitz[index]
            rect = page.rect  # already rotation-aware
            words: List[Word] = []
            for x0, y0, x1, y1, text, *_ in page.get_text("words"):
                text = clean_text(text)
                if not text:
                    continue
                r = fitz.Rect(x0, y0, x1, y1) * page.rotation_matrix
                words.append(Word(text, r.x0, r.y0, r.x1, r.y1))
            cov = self._image_coverage_fitz(page)
            return PageData(index + 1, rect.width, rect.height, words, cov)

        page = self._plumber.pages[index]
        words = []
        for w in page.extract_words(x_tolerance=1.5, y_tolerance=2, keep_blank_chars=False):
            text = clean_text(w["text"])
            if text:
                words.append(Word(text, w["x0"], w["top"], w["x1"], w["bottom"]))
        area = float(page.width * page.height) or 1.0
        cov = 0.0
        for im in page.images:
            cov += max(im["x1"] - im["x0"], 0) * max(im["bottom"] - im["top"], 0)
        return PageData(index + 1, float(page.width), float(page.height), words, min(cov / area, 1.0))

    @staticmethod
    def _image_coverage_fitz(page) -> float:
        try:
            area = page.rect.width * page.rect.height or 1.0
            cov = 0.0
            for info in page.get_image_info():
                x0, y0, x1, y1 = info["bbox"]
                cov += max(x1 - x0, 0) * max(y1 - y0, 0)
            return min(cov / area, 1.0)
        except Exception:  # noqa: BLE001
            return 0.0

    # ------------------------------------------------------------------ rendering
    def render_page(self, index: int, dpi: int = 300, max_side: int = 6500) -> Tuple[np.ndarray, float]:
        """Render page to a grayscale uint8 array. Returns (image, scale_px_per_pt)."""
        if self._fitz is not None:
            page = self._fitz[index]
            zoom = dpi / 72.0
            longest = max(page.rect.width, page.rect.height) * zoom
            if longest > max_side:
                zoom *= max_side / longest
            pix = page.get_pixmap(matrix=fitz.Matrix(zoom, zoom), colorspace=fitz.csGRAY, alpha=False)
            img = np.frombuffer(pix.samples, dtype=np.uint8).reshape(pix.height, pix.width).copy()
            return img, zoom
        if self._pdfium is not None:
            import cv2  # local import: only needed for rendering

            page = self._pdfium[index]
            w, h = page.get_size()
            zoom = dpi / 72.0
            longest = max(w, h) * zoom
            if longest > max_side:
                zoom *= max_side / longest
            arr = page.render(scale=zoom).to_numpy()
            if arr.ndim == 3:
                code = cv2.COLOR_BGRA2GRAY if arr.shape[2] == 4 else cv2.COLOR_BGR2GRAY
                arr = cv2.cvtColor(arr, code)
            return np.ascontiguousarray(arr), zoom
        raise PDFReadError("No PDF rendering backend is available (install PyMuPDF).")

    # ------------------------------------------------------------------ ruled grids
    def find_grids(self, index: int, clip: Tuple[float, float, float, float]) -> List[Grid]:
        """Detect ruled tables (vector lines) inside *clip* = (x0, y0, x1, y1) in points."""
        try:
            if self._fitz is not None:
                return self._grids_fitz(index, clip)
            return self._grids_plumber(index, clip)
        except Exception as exc:  # noqa: BLE001
            log.warning("grid detection failed on page %s: %s", index + 1, exc)
            return []

    def _grids_fitz(self, index: int, clip) -> List[Grid]:
        page = self._fitz[index]
        rect = fitz.Rect(*clip) & page.rect
        # find_tables works in unrotated page space; rotated pages are rare for drawings.
        finder = page.find_tables(clip=rect, strategy="lines")
        grids: List[Grid] = []
        for t in finder.tables:
            rows = t.extract()
            if not rows or len(rows) < 2:
                continue
            edges: List[float] = []
            try:
                first = t.rows[0]
                edges = sorted({round(c[0], 1) for c in first.cells if c} | {round(c[2], 1) for c in first.cells if c})
            except Exception:  # noqa: BLE001
                pass
            grids.append(Grid(tuple(t.bbox), rows, edges))
        return grids

    def _grids_plumber(self, index: int, clip) -> List[Grid]:
        page = self._plumber.pages[index]
        x0, y0, x1, y1 = clip
        x0, y0 = max(x0, 0), max(y0, 0)
        x1, y1 = min(x1, float(page.width)), min(y1, float(page.height))
        sub = page.crop((x0, y0, x1, y1), strict=False)
        settings = {"vertical_strategy": "lines", "horizontal_strategy": "lines", "snap_tolerance": 3, "join_tolerance": 3, "intersection_tolerance": 3}
        grids: List[Grid] = []
        for t in sub.find_tables(table_settings=settings):
            rows = t.extract()
            if not rows or len(rows) < 2:
                continue
            edges: List[float] = []
            try:
                cells = t.rows[0].cells
                edges = sorted({round(c[0], 1) for c in cells if c} | {round(c[2], 1) for c in cells if c})
            except Exception:  # noqa: BLE001
                pass
            grids.append(Grid(tuple(t.bbox), rows, edges))
        return grids

    # ------------------------------------------------------------------ circles (balloons)
    def find_circles(self, index: int) -> List[Tuple[float, float, float, float]]:
        """Bounding boxes of small round vector shapes (candidate drawing balloons)."""
        try:
            if self._fitz is not None:
                return self._circles_fitz(index)
            return self._circles_plumber(index)
        except Exception as exc:  # noqa: BLE001
            log.warning("circle detection failed on page %s: %s", index + 1, exc)
            return []

    @staticmethod
    def _round_enough(w: float, h: float) -> bool:
        return 6 <= w <= 60 and 6 <= h <= 60 and 0.75 <= w / h <= 1.34

    def _circles_fitz(self, index: int):
        page = self._fitz[index]
        out = []
        for d in page.get_drawings():
            r = d["rect"] * page.rotation_matrix
            if not self._round_enough(r.width, r.height):
                continue
            kinds = [it[0] for it in d["items"]]
            if kinds.count("c") >= 4 or kinds.count("l") >= 12:   # bezier circle or many-sided polygon
                out.append((r.x0, r.y0, r.x1, r.y1))
        return out

    def _circles_plumber(self, index: int):
        page = self._plumber.pages[index]
        out = []
        for c in page.curves:
            w, h = c["x1"] - c["x0"], c["bottom"] - c["top"]
            if self._round_enough(w, h):
                out.append((c["x0"], c["top"], c["x1"], c["bottom"]))
        return out
