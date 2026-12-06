"""Builds SYNTHETIC test drawings with reportlab.

These are NOT the competition's sample drawing - they only imitate its structure (title block,
ruled BOM table with multi-line cells, different header sets) so the pipeline can be tested
automatically.  Run the pipeline on the real sample PDF separately (see README).
"""
from __future__ import annotations

import os
import random

from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfgen import canvas

PAGE_W, PAGE_H = landscape(A3)

SAMPLE_HEADERS = [
    "Mark", "Designation", "Qty", "Supplier reference", "Material",
    "Material grade and state of delivery", "Material supplier name",
    "Standard or MRS number", "Protection on metal parts",
]
SAMPLE_COL_W = [34, 115, 30, 85, 80, 135, 105, 95, 95]
SAMPLE_ROWS = [
    ["1", "CAP", "2", "REF-1001", "APET", "Grade A, extruded", "PlastCo", "MRS 4421", ""],
    ["2", "O-RING", "4", "OR-2210-5", "HNBR", "70 Shore A", "SealWorks", "ISO 3601", ""],
    ["3", "FLANGE", "2", "FL-3300", "Stainless steel", "316L, annealed", "SteelMart", "EN 10088", "Passivated"],
    ["4", "FITTING-1 TUBE", "1", "FT-4101", "Stainless steel", "304L, as delivered", "SteelMart", "EN 10216", "Passivated"],
    ["5", "SOCKET", "1", "SK-5005", "Aluminium", "6061-T6", "AluSupply", "EN 573-3", "Anodised"],
    ["6", "HOSE SILENTE", "1", "HS-6120", "EPDM", "Black, 60 Shore A", "FlexHose", "MRS 9002", ""],
    ["7", "FITTING-2 TUBE", "1", "FT-7102", "Stainless steel", "304L, as delivered", "SteelMart", "EN 10216", "Passivated"],
    ["8", "PROTECTION SLEEVE", "1", "PS-8801", "Polyester", "Braided", "TextilePro", "MRS 1180", ""],
    ["9", "SPIRAL SLEEVE", "2", "SS-9003", "Polyamide", "PA12 natural", "PlastCo", "MRS 2250", ""],
    ["10", "IDENTIFICATION LABEL", "1", "LB-1000", "Polyester", "White adhesive", "LabelCo", "MRS 7700", ""],
]


def _wrap(c, text, width, font="Helvetica", size=7):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if c.stringWidth(t, font, size) <= width - 6:
            cur = t
        else:
            lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines or [""]


def _scribble(c, seed=1):
    """Fake drawing geometry so the table finder has to work in a noisy page."""
    rnd = random.Random(seed)
    c.setLineWidth(0.4)
    for _ in range(60):
        x, y = rnd.uniform(40, 330), rnd.uniform(200, PAGE_H - 60)
        c.line(x, y, x + rnd.uniform(-30, 30), y + rnd.uniform(-60, 60))
    c.circle(200, 500, 80)
    c.setFont("Helvetica", 8)
    for i in range(12):
        c.drawString(rnd.uniform(60, 330), rnd.uniform(250, 700), f"{rnd.choice([12, 25.4, 40, 150])}")


def draw_bom(c, x, y_top, headers, widths, rows, title=None, ruled=True, row_h=18, size=7,
             header_lines=None, bottom_up=False):
    """Draw a BOM table with its top-left corner at (x, y_top) (PDF y-up coordinates)."""
    font = "Helvetica"
    if title:
        c.setFont("Helvetica-Bold", 9)
        c.drawString(x, y_top + 8, title)
    hdr_cells = [_wrap(c, h, w, "Helvetica-Bold", size) for h, w in zip(headers, widths)]
    hdr_h = max(len(h) for h in hdr_cells) * (size + 2) + 6
    body = []
    for r in rows:
        cells = [_wrap(c, t, w, font, size) for t, w in zip(r, widths)]
        body.append((cells, max(len(x_) for x_ in cells) * (size + 2) + 6))
    total_h = hdr_h + sum(h for _, h in body)
    xs = [x]
    for w in widths:
        xs.append(xs[-1] + w)

    def draw_row(cells, top, h, bold=False):
        c.setFont("Helvetica-Bold" if bold else font, size)
        n = max(len(cl) for cl in cells)
        for cl, x0 in zip(cells, xs):
            start = top - 3 - size - ((h - 6) - len(cl) * (size + 2)) / 2   # vertically centred
            for i, line in enumerate(cl):
                c.drawString(x0 + 3, start - i * (size + 2), line)

    order = list(body)
    y = y_top
    if bottom_up:
        # data rows first (item 1 nearest the header at the bottom), header last
        order = list(reversed(body))
        for cells, h in order:
            if ruled:
                c.rect(x, y - h, xs[-1] - x, h)
            draw_row(cells, y, h)
            y -= h
        if ruled:
            c.rect(x, y - hdr_h, xs[-1] - x, hdr_h)
        draw_row(hdr_cells, y, hdr_h, bold=True)
        y -= hdr_h
    else:
        if ruled:
            c.rect(x, y - hdr_h, xs[-1] - x, hdr_h)
        draw_row(hdr_cells, y, hdr_h, bold=True)
        y -= hdr_h
        for cells, h in body:
            if ruled:
                c.rect(x, y - h, xs[-1] - x, h)
            draw_row(cells, y, h)
            y -= h
    if ruled:
        for xv in xs[1:-1]:
            c.line(xv, y_top, xv, y_top - total_h)
    return y_top - total_h


def title_block(c, drawing_no="051731", rev="1.0", sheet="1/2"):
    x, y = PAGE_W - 330, 20
    c.rect(x, y, 310, 90)
    c.line(x, y + 45, x + 310, y + 45)
    c.line(x + 155, y, x + 155, y + 90)
    c.setFont("Helvetica", 6)
    c.drawString(x + 4, y + 82, "DRAWING NO")
    c.drawString(x + 159, y + 82, "REV")
    c.drawString(x + 4, y + 37, "SCALE")
    c.drawString(x + 159, y + 37, "SHEET")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x + 4, y + 62, drawing_no)
    c.drawString(x + 159, y + 62, rev)
    c.drawString(x + 4, y + 17, "1:2")
    c.drawString(x + 159, y + 17, sheet)


def make_sample_like(path, ruled=True, bottom_up=False):
    c = canvas.Canvas(path, pagesize=(PAGE_W, PAGE_H))
    _scribble(c)
    title_block(c)
    draw_bom(c, 390, PAGE_H - 80, SAMPLE_HEADERS, SAMPLE_COL_W, SAMPLE_ROWS,
             title="NOTE 13: TABLE OF REFERENCES OF THE CONSTITUTIVE PARTS", ruled=ruled, bottom_up=bottom_up)
    c.showPage()
    # page 2: a second BOM with a completely different set of headings
    _scribble(c, seed=7)
    title_block(c, "051731", "1.0", "2/2")
    draw_bom(
        c, 400, PAGE_H - 120,
        ["Pos.", "Component Name", "Part Number", "Qty", "Weight (kg)", "Length"],
        [40, 160, 110, 40, 70, 70],
        [["1", "MOUNTING BRACKET", "MB-100-A", "2", "0.45", "120 mm"],
         ["2", "SPACER", "SP-220", "6", "0.02", "15 mm"],
         ["3", "HEX BOLT M8", "ISO 4017", "6", "0.03", "30 mm"]],
        title="BILL OF MATERIALS", ruled=ruled,
    )
    c.showPage()
    c.save()


def make_missing_fields(path):
    c = canvas.Canvas(path, pagesize=(PAGE_W, PAGE_H))
    _scribble(c, seed=3)
    draw_bom(c, 500, PAGE_H - 100, ["Item", "Description", "Quantity"], [50, 200, 70],
             [["01", "MOUNTING BRACKET", "2"], ["02", "SIDE PLATE", "4"]], title="PARTS LIST")
    c.showPage()
    c.save()


def make_no_bom(path):
    c = canvas.Canvas(path, pagesize=(PAGE_W, PAGE_H))
    _scribble(c, seed=5)
    title_block(c)
    c.setFont("Helvetica", 9)
    c.drawString(60, 120, "NOTES: 1. ALL DIMENSIONS IN MM. 2. BREAK SHARP EDGES. MATERIAL: STEEL")
    c.showPage()
    c.save()


def make_scanned(src_pdf, dst_pdf, angle=0.8, noise=6, dpi=200):
    """Rasterise page 1 of src_pdf into an image-only PDF with slight skew + noise."""
    import numpy as np
    import pypdfium2 as pdfium
    from PIL import Image

    pdf = pdfium.PdfDocument(src_pdf)
    img = pdf[0].render(scale=dpi / 72.0).to_pil().convert("L")
    img = img.rotate(angle, resample=Image.BICUBIC, fillcolor=255)
    arr = np.asarray(img).astype("int16")
    rng = np.random.default_rng(0)
    arr = np.clip(arr + rng.normal(0, noise, arr.shape), 0, 255).astype("uint8")
    Image.fromarray(arr).save(dst_pdf, "PDF", resolution=dpi)


def build_all(out_dir):
    os.makedirs(out_dir, exist_ok=True)
    paths = {
        "ruled": os.path.join(out_dir, "synthetic_ruled.pdf"),
        "unruled": os.path.join(out_dir, "synthetic_unruled.pdf"),
        "bottom_up": os.path.join(out_dir, "synthetic_bottom_up.pdf"),
        "missing": os.path.join(out_dir, "synthetic_missing_fields.pdf"),
        "no_bom": os.path.join(out_dir, "synthetic_no_bom.pdf"),
        "scanned": os.path.join(out_dir, "synthetic_scanned.pdf"),
    }
    make_sample_like(paths["ruled"], ruled=True)
    make_sample_like(paths["unruled"], ruled=False)
    make_sample_like(paths["bottom_up"], ruled=True, bottom_up=True)
    make_missing_fields(paths["missing"])
    make_no_bom(paths["no_bom"])
    make_scanned(paths["ruled"], paths["scanned"])
    return paths


if __name__ == "__main__":
    print(build_all(os.path.join(os.path.dirname(__file__), "_fixtures")))
