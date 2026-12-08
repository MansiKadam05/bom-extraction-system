"""SYNTHETIC drawings that imitate the traps listed in the BOM challenge brief (reportlab).

They are NOT the official drawing sets.  Each page exercises one situation:
  1 no BOM (revision table + hole table + notes)      5 name + size columns, S.NO heading
  2 ruled BOM: FIND NO./MATL/QTY + balloons           6 stacked description + part number
  3 header at the bottom, no lines, quantity first    7 merged-cell row (ruled)
  4 two BOMs side by side                             8 drawing list (look-alike, no BOM)
"""
from __future__ import annotations

from reportlab.lib.pagesizes import A3, landscape
from reportlab.pdfgen import canvas

W, H = landscape(A3)
SIZE = 7


def _wrap(c, text, width, font="Helvetica", size=SIZE):
    lines, cur = [], ""
    for w in text.split():
        t = (cur + " " + w).strip()
        if c.stringWidth(t, font, size) <= width - 6:
            cur = t
        else:
            lines.append(cur)
            cur = w
    lines.append(cur)
    return lines


def table(c, x, y_top, headers, widths, rows, ruled=True, bottom_up=False, title=None):
    """rows: list of cell lists, or ("MERGED", first_cell, text) for a row whose text spans columns 1..n."""
    xs = [x]
    for w in widths:
        xs.append(xs[-1] + w)
    if title:
        c.setFont("Helvetica-Bold", 9)
        c.drawString(x, y_top + 8, title)

    def cells_of(row):
        if row and row[0] == "MERGED":
            return [_wrap(c, row[1], widths[0])] + [_wrap(c, row[2], sum(widths[1:]))] + [[""]] * (len(widths) - 2), True
        return [_wrap(c, t, w) for t, w in zip(row, widths)], False

    def draw(cells, merged, top, h, bold=False):
        c.setFont("Helvetica-Bold" if bold else "Helvetica", SIZE)
        if ruled:
            c.rect(x, top - h, xs[-1] - x, h)
            for k, xv in enumerate(xs[1:-1], start=1):
                if merged and k >= 2:
                    continue          # the merged text crosses these column lines
                c.line(xv, top, xv, top - h)
        for cl, x0 in zip(cells, xs):
            start = top - 3 - SIZE - ((h - 6) - len(cl) * (SIZE + 2)) / 2
            for i, line in enumerate(cl):
                if line:
                    c.drawString(x0 + 3, start - i * (SIZE + 2), line)

    hdr, _ = cells_of(headers)
    hdr_h = max(len(h) for h in hdr) * (SIZE + 2) + 6
    body = []
    for r in rows:
        cells, merged = cells_of(r)
        body.append((cells, merged, max(len(cl) for cl in cells) * (SIZE + 2) + 6))
    y = y_top
    if bottom_up:
        for cells, merged, h in reversed(body):
            draw(cells, merged, y, h)
            y -= h
        draw(hdr, False, y, hdr_h, bold=True)
        y -= hdr_h
    else:
        draw(hdr, False, y, hdr_h, bold=True)
        y -= hdr_h
        for cells, merged, h in body:
            draw(cells, merged, y, h)
            y -= h
    return y


def title_block(c, dwg, sheet):
    x, y = W - 330, 20
    c.rect(x, y, 310, 90)
    c.line(x, y + 45, x + 310, y + 45)
    c.line(x + 155, y, x + 155, y + 90)
    c.setFont("Helvetica", 6)
    c.drawString(x + 4, y + 82, "DWG NO.")
    c.drawString(x + 159, y + 82, "SHEET")
    c.setFont("Helvetica-Bold", 10)
    c.drawString(x + 4, y + 62, dwg)
    c.drawString(x + 159, y + 62, sheet)


def balloon(c, x, y, n, r=9):
    c.circle(x, y, r)
    c.setFont("Helvetica", 7)
    c.drawCentredString(x, y - 2.5, n)
    c.line(x + r, y, x + r + 40, y - 25)


# ---------------------------------------------------------------------------------------------
PAGE2_ROWS = [  # FIND NO | PART NUMBER | DESCRIPTION | MATL | QTY | REMARKS
    ["1", "XYZ-100-001", "BASE PLATE 300x200x10 BURN TO SIZE FROM PLATE", "S275JR", "1", "BURN TO SIZE"],
    ["2", "ISO 4017-M8", "HEX HEAD BOLT M8x30", "8.8", "4", ""],
    ["3", "-", "GREASE, LITHIUM, EP2", "-", "AR", ""],
    ["4", "XYZ-100-004", "SPACER", "S275JR", "2,5", ""],
    ["5", '"', "WASHER", '"', "1 SET", ""],
    ["6", "XYZ-100-006", "OLD BRACKET DELETED", "S275JR", "1", ""],
    ["7", "XYZ-100-007", "CAP SCREW", "A2", "REF", ""],
]
PAGE2_HEAD = ["FIND NO.", "PART NUMBER", "DESCRIPTION", "MATL", "QTY", "REMARKS"]
PAGE2_W = [40, 80, 150, 50, 35, 80]


def build(path):
    c = canvas.Canvas(path, pagesize=(W, H))

    # 1: no BOM - revision table, hole table, notes
    title_block(c, "KMW-1000", "1 OF 8")
    table(c, 60, H - 100, ["REV", "DESCRIPTION", "DATE", "BY"], [30, 140, 60, 30],
          [["A", "FIRST ISSUE", "01.02.2026", "AB"], ["B", "HOLE MOVED", "09.03.2026", "AB"]], title="REVISIONS")
    table(c, 400, H - 100, ["HOLE", "DIA", "QTY", "REMARKS"], [40, 40, 40, 90],
          [["A", "8.5", "4", "THRU"], ["B", "12", "2", "C'BORE"]], title="HOLE TABLE")
    c.setFont("Helvetica", 8)
    c.drawString(60, 200, "NOTES: 1. ALL DIMENSIONS IN MM. 2. MATERIAL: S275JR. 3. QUANTITY AS PER BOM.")
    c.showPage()

    # 2: ruled BOM, balloons 1..5 and 9 (6, 7 have none; 9 has no row)
    title_block(c, "KMW-2000", "2 OF 8")
    for n, (bx, by) in zip(["1", "2", "3", "4", "5", "9"], [(80, 600), (160, 560), (240, 520), (100, 440), (180, 400), (260, 340)]):
        balloon(c, bx, by, n)
    table(c, 520, H - 120, PAGE2_HEAD, PAGE2_W, PAGE2_ROWS, title="PARTS LIST")
    c.showPage()

    # 3: header at the bottom, no lines, quantity first
    title_block(c, "KMW-3000", "3 OF 8")
    table(c, 500, H - 400, ["QTY", "ITEM", "DESCRIPTION", "MATERIAL"], [40, 40, 160, 90],
          [["2", "1", "SIDE PLATE", "S355"], ["1", "2", "TOP COVER", "AL6061"], ["4", "3", "SPACER TUBE", "EN8"]],
          ruled=False, bottom_up=True)
    c.showPage()

    # 4: two BOMs side by side
    title_block(c, "KMW-4000", "4 OF 8")
    table(c, 60, H - 200, ["ITEM", "DESCRIPTION", "QTY"], [40, 160, 40],
          [["1", "MOTOR MOUNT", "1"], ["2", "BELT GUARD", "1"]], ruled=False, title="PARTS LIST A")
    table(c, 520, H - 200, ["ITEM", "DESCRIPTION", "QTY"], [40, 160, 40],
          [["1", "PUMP BODY", "1"], ["2", "IMPELLER", "1"], ["3", "SHAFT SEAL", "2"]], ruled=False, title="PARTS LIST B")
    c.showPage()

    # 5: S.NO + name + size columns
    title_block(c, "KMW-5000", "5 OF 8")
    table(c, 400, H - 150, ["S.NO", "PART NAME", "SIZE", "MATERIAL", "QTY"], [40, 140, 90, 70, 35],
          [["1", "ANGLE BRACKET", "50x50x5 L=200", "S275JR", "2"], ["2", "FLAT BAR", "40x6 L=350", "S275JR", "4"]])
    c.showPage()

    # 6: description and part number stacked in one cell (two lines)
    title_block(c, "KMW-6000", "6 OF 8")
    table(c, 400, H - 150, ["ITEM", "DESCRIPTION / PART NO.", "QTY"], [40, 200, 40],
          [["1", "COVER PLATE KMW-6000-001", "1"], ["2", "GUIDE ROD KMW-6000-002", "2"], ["3", "END CAP KMW-6000-003", "2"]],
          ruled=False)
    c.showPage()

    # 7: merged-cell row inside a ruled BOM
    title_block(c, "KMW-7000", "7 OF 8")
    table(c, 400, H - 150, ["ITEM", "PART NUMBER", "DESCRIPTION", "QTY"], [40, 90, 160, 40],
          [["1", "KMW-7000-001", "FRAME", "1"], ("MERGED", "2", "SEE SHEET 5 FOR THE WELDED SUB-ASSEMBLY"), ["3", "KMW-7000-003", "HANDLE", "2"]], ruled=True)
    c.showPage()

    # 8: drawing list (not a BOM)
    title_block(c, "KMW-8000", "8 OF 8")
    table(c, 200, H - 150, ["SHEET", "DWG NO.", "TITLE", "REV"], [40, 90, 200, 30],
          [["1", "KMW-1000", "GENERAL NOTES", "B"], ["2", "KMW-2000", "BASE ASSEMBLY", "A"]], title="DRAWING LIST")
    c.showPage()
    c.save()
