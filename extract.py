#!/usr/bin/env python3
"""BOM extractor - reads drawing PDFs and writes one challenge-format JSON per PDF.

    python extract.py pdfs/ out/              # every *.pdf in pdfs/  ->  out/<name>.json
    python extract.py drawing.pdf out/        # a single file also works

Options:  --workers N   process N PDFs in parallel (default 1)
          --force-ocr   ignore text layers and OCR every page (slow)
          --no-balloon  skip the balloon cross-check (stretch feature)
          -v            show progress details
"""
from __future__ import annotations

import argparse
import json
import logging
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
from typing import List, Tuple

# the extraction code lives in document-service/ (shared with the web app)
sys.path.insert(0, str(Path(__file__).resolve().parent / "document-service"))

from services.challenge_format import empty_output, extract_file  # noqa: E402


def find_pdfs(source: Path) -> List[Path]:
    if source.is_file():
        return [source]
    return sorted(p for p in source.iterdir() if p.suffix.lower() == ".pdf")


def process_one(args: Tuple[str, str, bool, bool]) -> Tuple[str, int, int, float, str]:
    """Extract one PDF and write its JSON. Returns (name, pages, rows, seconds, error)."""
    pdf, out_dir, force_ocr, balloons = args
    started = time.time()
    error = ""
    try:
        result = extract_file(pdf, force_ocr=force_ocr, balloons=balloons)
    except Exception as exc:  # noqa: BLE001 - a bad file must not stop the batch
        logging.getLogger("extract").exception("failed on %s", pdf)
        error = f"{type(exc).__name__}: {exc}"
        result = empty_output(pdf)
    target = Path(out_dir) / (Path(pdf).stem + ".json")
    target.write_text(json.dumps(result, indent=2, ensure_ascii=False), encoding="utf-8")
    rows = sum(len(b["rows"]) for p in result["pages"] for b in p["boms"])
    return Path(pdf).name, len(result["pages"]), rows, time.time() - started, error


def main() -> int:
    ap = argparse.ArgumentParser(description="Extract bills of materials from drawing PDFs into JSON.")
    ap.add_argument("source", help="folder with PDFs (or one PDF file)")
    ap.add_argument("out", help="folder for the JSON files (created if missing)")
    ap.add_argument("--workers", type=int, default=1)
    ap.add_argument("--force-ocr", action="store_true")
    ap.add_argument("--no-balloon", action="store_true")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()

    logging.basicConfig(level=logging.INFO if a.verbose else logging.ERROR, format="%(levelname)s %(name)s: %(message)s")
    source, out = Path(a.source), Path(a.out)
    if not source.exists():
        print(f"Input not found: {source}", file=sys.stderr)
        return 2
    pdfs = find_pdfs(source)
    if not pdfs:
        print(f"No PDF files in {source}", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)

    jobs = [(str(p), str(out), a.force_ocr, not a.no_balloon) for p in pdfs]
    if a.workers > 1:
        os.environ.setdefault("OMP_THREAD_LIMIT", "1")      # one Tesseract thread per worker
        with ProcessPoolExecutor(max_workers=a.workers) as pool:
            results = list(pool.map(process_one, jobs))
    else:
        results = [process_one(j) for j in jobs]

    failed = 0
    for name, pages, rows, secs, error in results:
        print(f"{name}: {pages} page(s), {rows} BOM row(s), {secs:.1f}s" + (f"  ERROR {error}" if error else ""))
        failed += bool(error)
    print(f"Wrote {len(results)} file(s) to {out}")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
