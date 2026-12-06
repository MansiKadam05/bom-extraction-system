# Dynamic AI-Based BOM Extraction System for Mechanical Engineering Drawings

React + TypeScript frontend, Node/Express API gateway, and a Python/FastAPI document-processing
service that reads drawing PDFs, finds every Bill of Materials, and emits **dynamic JSON** whose
fields are whatever the drawing actually prints.

> **Honest status (read first)** - see [Test status](#test-status). The Python extraction pipeline
> is tested on synthetic drawings; the Express/React layers were written and syntax-checked but
> **not executed** in the environment this was generated in (no internet / npm install). The real
> competition PDF was **not** available during development - run it yourself with `run_pdf.py`
> (section 12). Expect to tune things on a real drawing.

## 1. Introduction
Engineers retype BOM tables from drawings by hand. This tool automates that: upload a PDF, get
structured JSON, review/edit in the browser, download.

## 2. Problem statement
"Develop a program that reads mechanical drawing PDF files, identifies and extracts every Bill of
Materials (BOM) from the drawings, and converts the extracted information into JSON format."

## 3. Objectives
- Detect BOM tables anywhere on any page (not a fixed position; title blocks/notes are not BOMs).
- **Dynamic** columns: nothing mandatory, nothing invented, unknown headings preserved.
- Text PDFs *and* scanned PDFs (OCR); multi-page; multiple BOMs.
- Confidence + warnings; human review/editing; JSON download.
- No paid APIs. Optional LLM hook for ambiguous headings is provided but unused by default.

## 4. Technology stack
| Layer | Tech |
|---|---|
| Frontend | React 18, TypeScript, Vite, Tailwind CSS, Axios, Lucide React |
| API gateway | Node.js, Express, TypeScript, Multer, Axios |
| Document service | Python, FastAPI, Pydantic |
| PDF / vision | PyMuPDF (primary), pdfplumber (fallback + grids), OpenCV, Tesseract OCR (pytesseract) |

PaddleOCR is **not** implemented - Tesseract only.

## 5. Architecture
```
React (5173) --HTTP--> Express (5000) --HTTP multipart--> FastAPI (8000)
                                                            |
   PDF -> pages (PyMuPDF) -> text? --yes--> words+coords
                              \--no/scan--> OpenCV clean -> Tesseract -> words+coords
   -> BOM header detection -> table extraction (ruled grid | alignment)
   -> dynamic field mapping -> validation -> dynamic JSON
```
React never talks to Python. Express stores uploads under random names, runs the Python call in the
background and the browser polls `GET /api/results/:jobId`.

## 6. Workflow
1. Upload (type, size, `%PDF-` signature checked; random job id; random file name).
2. `POST /api/extract` -> 202; Express forwards the file to `POST /process-pdf`.
3. Python reads every page. Pages without a text layer (or full-page scans) are rendered, de-noised,
   deskewed, thresholded, table lines removed, then OCR'd.
4. **BOM detection**: looks for header rows whose words cover >= 3 kinds of BOM headings (item/mark,
   name/description, quantity, material, supplier, dimensions, standard, ...). A candidate is
   discarded unless real data rows follow.
5. **Table extraction**: ruled tables via vector lines (PyMuPDF/pdfplumber table finder); otherwise
   column positions from the headings, rows anchored on the mark/item/quantity/reference column,
   wrapped multi-line cells merged. Header-at-bottom tables are handled.
6. **Dynamic field mapping**: whole-heading synonyms -> standard keys (`Designation`->`part_name`,
   `Pos.`->`item_number`, `Qty`->`quantity`, ...). Everything else keeps its own heading as a
   snake_case key (`Protection on metal parts` -> `protection_on_metal_parts`); the original text is
   always saved in `columns[].original_heading`.
7. **Validation**: omit empty fields, preserve text/units, ints only for clean integers (`"01"` stays
   `"01"`), duplicate/missing marks, non-integer quantities, OCR confidence, row/table confidence.
8. JSON returned; UI shows editable tables, warnings, JSON preview, download.

## 7. Folder structure
```
bom-extraction-system/
  frontend/          React app (src/components, pages, services, hooks, utils, types)
  backend/           Express API (src/routes, controllers, services, middleware, config) + tests
  document-service/  FastAPI + services/{pdf_reader,pdf_analyzer,image_processor,ocr_engine,
                     bom_detector,table_extractor,dynamic_field_mapper,data_validator,
                     json_generator,pipeline}.py, models/schemas.py, tests/, run_pdf.py
  uploads/ outputs/  temporary PDFs / result JSON (auto-deleted after FILE_TTL_MINUTES)
  sample_drawings/   synthetic demo PDFs (+ put the real sample here)
  .env.example  .gitignore  README.md  INTERVIEW_GUIDE.md
```

## 8. Requirements (Windows)
- Python 3.10+ (3.12 tested), Node.js 18+ (20/22 recommended), VS Code
- **Tesseract OCR** (only needed for scanned PDFs): install the Windows build from
  https://github.com/UB-Mannheim/tesseract/wiki and either tick "add to PATH" or set `TESSERACT_CMD`.

## 9-11. Setup - three PowerShell terminals
First, once, from the project root:
```powershell
Copy-Item .env.example .env
```
**Terminal 1 - Python service** (http://localhost:8000)
```powershell
cd document-service
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```
**Terminal 2 - Express backend** (http://localhost:5000)
```powershell
cd backend
npm install
npm run dev
```
**Terminal 3 - React frontend** (http://localhost:5173)
```powershell
cd frontend
npm install
npm run dev
```
Open http://localhost:5173. The two dots in the header show whether Express and the Python service
are reachable. Health URLs: http://localhost:5000/api/health, http://localhost:8000/health.

## 12. Environment variables (`.env` in the project root)
| Variable | Default | Used by |
|---|---|---|
| BACKEND_PORT | 5000 | Express |
| DOCUMENT_SERVICE_URL | http://localhost:8000 | Express -> Python |
| CORS_ORIGIN | http://localhost:5173 | Express |
| MAX_FILE_MB | 50 | Express and Python (the React drop-zone also has a 50 MB default) |
| FILE_TTL_MINUTES | 60 | Express cleanup |
| UPLOAD_DIR / OUTPUT_DIR | uploads / outputs | Express |
| DOCUMENT_SERVICE_TIMEOUT_MS | 600000 | Express |
| TESSERACT_CMD, OCR_LANG, OCR_PSM, LOG_LEVEL | see file | Python |
| VITE_API_URL (frontend/.env) | http://localhost:5000/api | React |

## 13-15. Using the app
1. **Upload** - drag a PDF onto the drop zone or press *Choose PDF file*.
2. **Extract BOM** - progress shows upload %, then processing time. *Force OCR* ignores the text layer.
3. **Review** - amber rows need review (hover the warning icon); click any cell to edit; clear a cell
   to drop the field; add/delete rows. Totals update live.
4. **Download JSON** - with or without confidence/review metadata. Edits are saved to the server
   (`PUT /api/results/:jobId`) before the full download.

## 16. Sample input / output
Row keys depend on the drawing. A table with headings *Mark, Designation, Qty, Supplier reference,
Material* gives:
```json
{ "mark": 1, "part_name": "CAP", "quantity": 2, "supplier_reference": "REF-1001", "material": "APET" }
```
A drawing with only *Item, Description, Quantity* gives `{ "item_number": "01", "description": "MOUNTING BRACKET", "quantity": 2 }`.
Full result shape: `drawing_metadata`, `document_info`, `bom_tables[] {table_id, page, title, extraction_method,
columns[], rows[], row_meta[], summary, warnings}`, `summary`, `warnings`.
(`row_meta` is parallel to `rows`: confidence, needs_review, warnings.)

## 17. API
**Express**
| Method | Path | Notes |
|---|---|---|
| GET | /api/health | backend + Python service status |
| POST | /api/upload | multipart field `file` -> 201 `{jobId,...}`; 400/413/415 |
| POST | /api/extract | `{jobId, forceOcr?}` -> 202; 404/409 |
| GET | /api/results/:jobId | 202 processing, 200 `{result}`, 422/502/503/504 on failure |
| PUT | /api/results/:jobId | save edited result (extra endpoint) |
| GET | /api/download/:jobId | JSON attachment |

**FastAPI**: `POST /process-pdf` (file, `force_ocr`) -> result JSON (415/400/413/422/500), `GET /health`.

## 18. Troubleshooting (Windows)
- *`.ps1 cannot be loaded`* -> `Set-ExecutionPolicy -Scope CurrentUser RemoteSigned`.
- *Header dot red* -> that service is not running / wrong port; check `.env`.
- *"Tesseract OCR is not installed"* -> install it and set `TESSERACT_CMD`; text PDFs work without it.
- *Port in use* -> `netstat -ano | findstr :5000`, then `taskkill /PID <pid> /F`.
- *`pip install PyMuPDF` fails* -> upgrade pip and use 64-bit Python 3.10-3.12.
- *CORS error* -> `CORS_ORIGIN` must equal the exact frontend URL.
- If PyMuPDF is missing the service falls back to pdfplumber automatically (see `/health` -> `pdf_backend`).

## 19. Known limitations
- Heading recognition is vocabulary-based (English + some French/German). Headings in other
  languages are not detected; an LLM resolver hook (`set_llm_resolver`) is the planned extension.
- A BOM must have a recognisable header row. BOMs with no header are not found.
- OCR: tiny single digits (e.g. "1") are the weakest spot; they are flagged for review, not guessed.
  Very large sheets are rendered at <= 6500 px, which limits OCR quality on A0/A1 scans.
- Un-ruled tables with columns that touch each other, rotated pages/tables, merged cells that span
  several data rows, and BOMs directly fused to the title block can mis-split.
- Row/table confidence are heuristics, not calibrated probabilities.
- Job state is in memory (restarting Express forgets jobs). No auth / multi-user isolation.
- Balloon/callout linking is **not** implemented.

## 20. Future improvements
Balloon recognition and BOM-row <-> callout linking; BOM-less drawings; LLM-assisted heading
interpretation and cell repair; layout-model table detector (e.g. table transformers); better OCR
(PaddleOCR, cell-level re-reads for all columns); Excel/CSV export; CAD/PLM integration; database,
auth, queue (Redis/BullMQ) for jobs.

## Test status
Run what exists:
```powershell
cd document-service ; pip install -r requirements-dev.txt ; python -m unittest discover -s tests -t . -v
cd ..\backend       ; npm test
cd ..\frontend      ; npm test
python run_pdf.py ..\sample_drawings\sample.pdf --expect-rows 10 --expect-total-qty 16   # from document-service
```
| Area | Result when this was built |
|---|---|
| Python pipeline (text ruled, unruled, header-at-bottom, 2 pages / 2 tables, missing fields, no-BOM, corrupted PDF, JSON validity, quantity validation, scanned OCR) | **22 passed**, 3 skipped (FastAPI endpoint tests need `fastapi`+`httpx`) - run with the pdfplumber fallback engine, not PyMuPDF |
| Frontend pure logic (`utils/bom.ts`) | 6 passed |
| Express tests (`backend/tests/api.test.ts`, backend->Python communication via a mock service) | written, **not run** |
| FastAPI app, PyMuPDF engine, React UI, `npm install`/`pip install`, the real sample PDF | **not run** |

The PDFs behind the Python tests are synthetic (`tests/make_fixtures.py`).
