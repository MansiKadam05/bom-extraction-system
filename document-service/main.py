"""FastAPI document-processing microservice.

Run:  uvicorn main:app --reload --port 8000
The Express backend is the only intended client; the React app never calls this directly.
"""
from __future__ import annotations

import logging
import os
import tempfile
from pathlib import Path

try:  # optional: load the shared project .env (TESSERACT_CMD, MAX_FILE_MB, ...)
    from dotenv import load_dotenv

    load_dotenv(Path(__file__).resolve().parent.parent / ".env")
except ImportError:  # pragma: no cover
    pass

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import JSONResponse

from models.schemas import ExtractionResult, HealthResponse
from services.ocr_engine import ocr_available
from services.pdf_reader import HAS_FITZ, PDFReadError
from services.pipeline import process_pdf

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"), format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("bom.api")

MAX_FILE_MB = int(os.getenv("MAX_FILE_MB", "50"))
app = FastAPI(title="BOM Document Processing Service", version="1.0.0")


@app.get("/health", response_model=HealthResponse)
def health() -> HealthResponse:
    return HealthResponse(
        status="ok",
        pdf_backend="pymupdf" if HAS_FITZ else "pdfplumber",
        ocr_available=ocr_available(),
        max_file_mb=MAX_FILE_MB,
    )


@app.post("/process-pdf", response_model=ExtractionResult)
def process_pdf_endpoint(file: UploadFile = File(...), force_ocr: bool = Form(False)):
    name = os.path.basename(file.filename or "drawing.pdf")
    if not name.lower().endswith(".pdf"):
        raise HTTPException(status_code=415, detail="Only .pdf files are accepted.")

    limit = MAX_FILE_MB * 1024 * 1024
    fd, tmp_path = tempfile.mkstemp(suffix=".pdf", prefix="bom_")
    try:
        size = 0
        with os.fdopen(fd, "wb") as out:
            head = file.file.read(5)
            if not head.startswith(b"%PDF-"):
                raise HTTPException(status_code=400, detail="The file is not a valid PDF.")
            out.write(head)
            size += len(head)
            while True:
                chunk = file.file.read(1024 * 1024)
                if not chunk:
                    break
                size += len(chunk)
                if size > limit:
                    raise HTTPException(status_code=413, detail=f"File exceeds {MAX_FILE_MB} MB.")
                out.write(chunk)
        try:
            result = process_pdf(tmp_path, filename=name, force_ocr=force_ocr)
        except PDFReadError as exc:
            raise HTTPException(status_code=422, detail=str(exc)) from exc
        return result
    except HTTPException:
        raise
    except Exception:  # noqa: BLE001 - never leak internals / server paths
        log.exception("Unexpected failure while processing %s", name)
        return JSONResponse(status_code=500, content={"detail": "The document could not be processed."})
    finally:
        try:
            os.remove(tmp_path)
        except OSError:
            pass
