"""Challenge entry point.

    python extract.py pdfs/ out/

Reads every PDF in the input folder and writes one JSON per PDF into the output folder
(drawing-set-1.pdf -> drawing-set-1.json), in the challenge format.
"""
from __future__ import annotations

import argparse
import json
import logging
import sys
import time
from pathlib import Path

from services.challenge_format import empty_document, to_challenge_document
from services.pdf_reader import PDFDocument
from services.pipeline import process_pdf

log = logging.getLogger("extract")


def page_count_of(pdf_path: Path) -> int:
    """Page count only, used when a file fails so that its JSON still lists every page."""
    try:
        with PDFDocument(str(pdf_path)) as doc:
            return doc.page_count
    except Exception:  # noqa: BLE001 - unreadable PDF: nothing better to report than 0 pages
        return 0


def extract_one(pdf_path: Path) -> dict:
    """Run the pipeline on one PDF. Never raises: a failure gives a valid, empty result."""
    try:
        result = process_pdf(str(pdf_path), filename=pdf_path.name)
        return to_challenge_document(result, pdf_path.name)
    except Exception:  # noqa: BLE001 - one bad file must not stop the other files
        log.exception("could not process %s; writing an empty result for it", pdf_path.name)
        return empty_document(pdf_path.name, page_count_of(pdf_path))


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Extract BOM tables from drawing PDFs.")
    parser.add_argument("input_dir", help="folder with the PDF files")
    parser.add_argument("output_dir", help="folder for the JSON files (created if missing)")
    args = parser.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    in_dir, out_dir = Path(args.input_dir), Path(args.output_dir)
    pdfs = sorted(p for p in in_dir.iterdir() if p.suffix.lower() == ".pdf")
    if not pdfs:
        print(f"No PDF files found in {in_dir}", file=sys.stderr)
        return 1
    out_dir.mkdir(parents=True, exist_ok=True)

    for pdf in pdfs:
        started = time.time()
        document = extract_one(pdf)
        target = out_dir / (pdf.stem + ".json")
        target.write_text(json.dumps(document, indent=2, ensure_ascii=False), encoding="utf-8")
        bom_count = sum(len(p["boms"]) for p in document["pages"])
        print(f"{pdf.name}: {len(document['pages'])} pages, {bom_count} BOM(s) -> {target} ({time.time() - started:.1f}s)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
