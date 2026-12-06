"""OpenCV pre-processing for scanned drawings (grayscale -> denoise -> deskew -> threshold)."""
from __future__ import annotations

import cv2
import numpy as np


def to_gray(img: np.ndarray) -> np.ndarray:
    if img.ndim == 3:
        return cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
    return img


def estimate_skew_angle(gray: np.ndarray, max_angle: float = 3.0, step: float = 0.25) -> float:
    """Projection-profile skew estimate in degrees (positive = rotate counter-clockwise to fix)."""
    h, w = gray.shape[:2]
    scale = 1000.0 / max(h, w)
    small = cv2.resize(gray, (max(int(w * scale), 1), max(int(h * scale), 1)), interpolation=cv2.INTER_AREA) if scale < 1 else gray
    _, bw = cv2.threshold(small, 0, 255, cv2.THRESH_BINARY_INV + cv2.THRESH_OTSU)
    sh, sw = bw.shape
    center = (sw / 2.0, sh / 2.0)
    best_angle, best_score = 0.0, -1.0
    angle = -max_angle
    while angle <= max_angle + 1e-9:
        m = cv2.getRotationMatrix2D(center, angle, 1.0)
        rot = cv2.warpAffine(bw, m, (sw, sh), flags=cv2.INTER_NEAREST)
        score = float(np.var(rot.sum(axis=1, dtype=np.float64)))
        if score > best_score:
            best_score, best_angle = score, angle
        angle += step
    return best_angle


def deskew(gray: np.ndarray, angle: float) -> np.ndarray:
    if abs(angle) < 0.25:
        return gray
    h, w = gray.shape[:2]
    m = cv2.getRotationMatrix2D((w / 2.0, h / 2.0), angle, 1.0)
    return cv2.warpAffine(gray, m, (w, h), flags=cv2.INTER_CUBIC, borderMode=cv2.BORDER_REPLICATE)


def remove_table_lines(bw: np.ndarray) -> np.ndarray:
    """Erase long horizontal/vertical rulings (table borders) which otherwise confuse OCR.

    ``bw`` is a binary image with black text on a white background.
    """
    h, w = bw.shape[:2]
    length = max(40, int(0.012 * max(h, w)))
    inv = cv2.bitwise_not(bw)
    horiz = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (length, 1)))
    vert = cv2.morphologyEx(inv, cv2.MORPH_OPEN, cv2.getStructuringElement(cv2.MORPH_RECT, (1, length)))
    lines = cv2.dilate(cv2.bitwise_or(horiz, vert), np.ones((3, 3), np.uint8))
    out = bw.copy()
    out[lines > 0] = 255
    return out


def preprocess_for_ocr(gray: np.ndarray, do_deskew: bool = True) -> np.ndarray:
    """Return a cleaned, high-contrast image that Tesseract reads more reliably.

    Steps: grayscale -> median denoise -> (optional) deskew -> CLAHE contrast -> adaptive threshold
    -> table-line removal.
    Geometry (size) is preserved so OCR boxes map back to PDF points with a single scale factor.
    """
    gray = to_gray(gray)
    den = cv2.medianBlur(gray, 3)
    if do_deskew:
        den = deskew(den, estimate_skew_angle(den))
    clahe = cv2.createCLAHE(clipLimit=2.0, tileGridSize=(8, 8))
    den = clahe.apply(den)
    bw = cv2.adaptiveThreshold(den, 255, cv2.ADAPTIVE_THRESH_GAUSSIAN_C, cv2.THRESH_BINARY, 41, 15)
    return remove_table_lines(bw)
