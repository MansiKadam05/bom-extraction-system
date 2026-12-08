"""OCR layer (Tesseract via pytesseract). Returns words in PDF-point coordinates."""
from __future__ import annotations

import logging
import os
import re
import shutil
from typing import List, Tuple

import numpy as np

from .common import Word, clean_text

log = logging.getLogger("bom.ocr")

try:
    import pytesseract  # type: ignore

    HAS_PYTESSERACT = True
except Exception:  # pragma: no cover
    pytesseract = None  # type: ignore
    HAS_PYTESSERACT = False


class OCRUnavailableError(Exception):
    """Tesseract (or pytesseract) is missing or failed to run."""


def _configure() -> None:
    cmd = os.getenv("TESSERACT_CMD")
    if cmd and HAS_PYTESSERACT:
        pytesseract.pytesseract.tesseract_cmd = cmd


def fix_ocr_token(text: str) -> str:
    """Repair a systematic OCR slip seen in material codes: '$275JR' -> 'S275JR'."""
    return re.sub(r"(?<![\d$])\$(?=\d)", "S", text)


def ocr_available() -> bool:
    if not HAS_PYTESSERACT:
        return False
    _configure()
    cmd = pytesseract.pytesseract.tesseract_cmd
    return bool(shutil.which(cmd) or os.path.exists(cmd))


def run_ocr(image: np.ndarray, px_per_pt: float, psm: int | None = None, min_conf: float = 0.0) -> List[Word]:
    """OCR a page image. Boxes are converted from pixels to PDF points (px / px_per_pt)."""
    if not ocr_available():
        raise OCRUnavailableError(
            "Tesseract OCR is not installed or not found. Install it and/or set TESSERACT_CMD."
        )
    psm = psm or int(os.getenv("OCR_PSM", "11"))
    lang = os.getenv("OCR_LANG", "eng")
    config = f"--oem 3 --psm {psm}"
    try:
        data = pytesseract.image_to_data(image, lang=lang, config=config, output_type=pytesseract.Output.DICT)
    except Exception as exc:  # noqa: BLE001
        raise OCRUnavailableError(f"Tesseract failed: {exc}") from exc

    words: List[Word] = []
    for i, raw in enumerate(data["text"]):
        text = fix_ocr_token(clean_text(raw))
        if not text or re.fullmatch(r"[|_\\/]+", text):      # table-line remnants are not text
            continue
        try:
            conf = float(data["conf"][i])
        except (TypeError, ValueError):
            conf = -1.0
        if conf < 0 or conf < min_conf:
            continue
        x, y, w, h = data["left"][i], data["top"][i], data["width"][i], data["height"][i]
        words.append(
            Word(text, x / px_per_pt, y / px_per_pt, (x + w) / px_per_pt, (y + h) / px_per_pt, conf)
        )
    return words


def ocr_digits_cell(image: np.ndarray, x0: float, y0: float, x1: float, y1: float, px_per_pt: float) -> str:
    """Re-read one small numeric cell (item number / quantity) with a digit whitelist.

    Page-level OCR often drops isolated one- or two-digit values; reading the cell on its own,
    enlarged, recovers most of them.  Returns '' when nothing digit-like is found.
    """
    import cv2

    if not ocr_available():
        return ""
    h, w = image.shape[:2]
    ax0, ay0 = max(int(x0 * px_per_pt), 0), max(int(y0 * px_per_pt), 0)
    ax1, ay1 = min(int(x1 * px_per_pt), w), min(int(y1 * px_per_pt), h)
    if ax1 - ax0 < 4 or ay1 - ay0 < 4:
        return ""
    crop = image[ay0:ay1, ax0:ax1]
    crop = cv2.resize(crop, None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 12, 12, 12, 12, cv2.BORDER_CONSTANT, value=255)
    for psm in (7, 10):               # single line first, then single character
        try:
            txt = pytesseract.image_to_string(
                crop, lang=os.getenv("OCR_LANG", "eng"),
                config=f"--oem 3 --psm {psm} -c tessedit_char_whitelist=0123456789",
            )
        except Exception:  # noqa: BLE001
            return ""
        txt = clean_text(txt).replace(" ", "")
        if txt:
            return txt
    return ""


def ocr_digit_strip(image: np.ndarray, x0: float, y0: float, x1: float, y1: float,
                    px_per_pt: float, extra_chars: str = ".,-") -> List[Tuple[str, float]]:
    """Read one narrow column (item numbers, quantities) as a block of digits.

    Returns [(text, y_centre_in_points), ...].  Reading the whole strip at once is far more reliable
    for lone one-digit cells than reading the page, because Tesseract then sees them as a column.
    """
    import cv2

    if not ocr_available():
        return []
    h, w = image.shape[:2]
    ax0, ay0 = max(int(x0 * px_per_pt), 0), max(int(y0 * px_per_pt), 0)
    ax1, ay1 = min(int(x1 * px_per_pt), w), min(int(y1 * px_per_pt), h)
    if ax1 - ax0 < 4 or ay1 - ay0 < 4:
        return []
    crop = cv2.resize(image[ay0:ay1, ax0:ax1], None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    crop = cv2.copyMakeBorder(crop, 20, 20, 20, 20, cv2.BORDER_CONSTANT, value=255)
    try:
        d = pytesseract.image_to_data(
            crop, lang=os.getenv("OCR_LANG", "eng"),
            config=f"--oem 3 --psm 6 -c tessedit_char_whitelist=0123456789{extra_chars}",
            output_type=pytesseract.Output.DICT,
        )
    except Exception:  # noqa: BLE001
        return []
    out: List[Tuple[str, float]] = []
    for i, t in enumerate(d["text"]):
        t = clean_text(t).strip(".-")
        if t:
            out.append((t, y0 + ((d["top"][i] - 20) + d["height"][i] / 2) / 3 / px_per_pt))
    return out
