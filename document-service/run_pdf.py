"""Command line runner:  python run_pdf.py path\\to\\drawing.pdf [--out result.json]

Runs the real extraction pipeline on a PDF and prints a short verification summary.
Nothing is hard-coded: the component list is whatever the pipeline finds in the file.
"""
import argparse
import json
import sys

from services.pipeline import process_pdf


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("pdf")
    ap.add_argument("--out", help="write the full JSON here")
    ap.add_argument("--force-ocr", action="store_true")
    ap.add_argument("--expect-rows", type=int, help="expected number of components in the main table")
    ap.add_argument("--expect-total-qty", type=int, help="expected total quantity")
    a = ap.parse_args()

    result = process_pdf(a.pdf, filename=a.pdf.replace("\\", "/").split("/")[-1], force_ocr=a.force_ocr)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(result, fh, indent=2, ensure_ascii=False)

    print("Drawing metadata:", result["drawing_metadata"] or "(none found)")
    for t in result["bom_tables"]:
        print(f"\nTable {t['table_id']} (page {t['page']}, {t['extraction_method']}, confidence {t['confidence']})")
        print("  title  :", t.get("title"))
        print("  columns:", [c["key"] for c in t["columns"]])
        for row in t["rows"]:
            print("  ", row)
        print("  summary:", t["summary"])
        for w in t["warnings"]:
            print("  warning:", w)
    for w in result["warnings"]:
        print("warning:", w)

    ok = True
    if a.expect_rows is not None:
        got = max((len(t["rows"]) for t in result["bom_tables"]), default=0)
        print(f"\nexpected {a.expect_rows} components -> found {got}: {'OK' if got == a.expect_rows else 'MISMATCH'}")
        ok &= got == a.expect_rows
    if a.expect_total_qty is not None:
        got = max((t["summary"].get("total_quantity", 0) for t in result["bom_tables"]), default=0)
        print(f"expected total quantity {a.expect_total_qty} -> found {got}: {'OK' if got == a.expect_total_qty else 'MISMATCH'}")
        ok &= got == a.expect_total_qty
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
