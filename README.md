# BOM Extraction System

**Live application:** https://bom-extraction-system.vercel.app/  
**Express backend:** https://bom-backend-08ol.onrender.com  
**Python document service:** https://bom-document-service.onrender.com

A PDF-based Bill of Materials (BOM) extraction system for mechanical engineering drawings. It accepts drawing PDFs, detects candidate BOM tables, extracts rows and fields, and provides structured JSON for review.

> **Challenge context:** The Analyzer Tensor BOM Extraction Challenge (Rev B) asks for one general-purpose program to process five drawing sets (67 pages), find every BOM on every page, and write one JSON file per PDF. The solution should also generalize to an unseen sixth set. This project is intended to address the general problem rather than hard-code individual pages or drawing coordinates.

## 1. Challenge requirements

The challenge describes variation in column names/order, table position, ruled and unruled layouts, wrapped or stacked cells, BOMs continuing across columns/pages, scanned pages, pages without BOMs, and non-BOM look-alikes such as title blocks, revision tables, drawing lists and notes.

The expected output is one JSON file per input PDF. Every page must be represented, including pages without a BOM (`"boms": []`). Each BOM contains rows with `item`, `part_number`, `description`, `material`, `quantity` and optional `extra` fields.

## 2. Live demo

**https://bom-extraction-system.vercel.app/**

| Component | Live URL |
|---|---|
| React frontend | https://bom-extraction-system.vercel.app/ |
| Express backend | https://bom-backend-08ol.onrender.com |
| Python document service | https://bom-document-service.onrender.com |

The browser communicates with Express. Express forwards document-processing requests to the Python service.

## 3. Technology stack

| Layer | Technology | Responsibility |
|---|---|---|
| Frontend | React, TypeScript, Vite, Tailwind CSS | PDF upload, extraction status, result review and JSON display/download |
| API gateway | Node.js, Express, TypeScript, Multer, Axios | Upload handling, job coordination and forwarding requests |
| Document service | Python, FastAPI, Pydantic | PDF processing API and extraction pipeline |
| PDF processing | PyMuPDF, pdfplumber | PDF text, word coordinates and table/grid information |
| Image processing | OpenCV | Cleanup of scanned page images |
| OCR | Tesseract / pytesseract | Text recognition on scanned pages |
| Tests | Python `unittest` and project test suites | Regression checks |

No hosted LLM/API is required while extraction runs. The challenge permits open-source libraries and prohibits hosted AI services or LLM APIs during program execution.

## 4. Architecture

```text
PDF drawing
    |
React + TypeScript UI
    | HTTP upload
Node.js / Express API gateway
    | multipart PDF request
Python / FastAPI document service
    |
    +--> Text PDF: PyMuPDF / pdfplumber
    |
    +--> Scanned PDF: OpenCV image processing -> Tesseract OCR
    |
BOM region detection
    |
Table extraction (grid / text alignment)
    |
Dynamic heading mapping
    |
Validation and challenge JSON formatting
    |
Express API -> React review / JSON download
```

## 5. Extraction workflow

1. **Upload and validation** – Accept a PDF and validate the upload.
2. **Read pages** – Read each page and obtain text and word coordinates where available.
3. **OCR scanned pages** – Render pages without a usable text layer and process them with OpenCV and Tesseract.
4. **Find BOM candidates** – Look for table-like regions with BOM-related headings and data rows.
5. **Extract cells** – Use grid information for ruled tables and text alignment/column positions for unruled tables.
6. **Map headings dynamically** – Map common alternatives such as `FIND NO.`, `S.NO.`, `POS.`, `QTY`, `MATL` and drawing-number headings to standard fields. Preserve other fields as additional data where possible.
7. **Validate and format** – Handle empty values, quantities and challenge-specific cases where recognised.
8. **Return JSON** – Return results to the application for review and download.

## 6. Challenge JSON format

The challenge expects a JSON file per PDF with every page represented. Simplified example:

```json
{
  "file": "drawing-set-1.pdf",
  "pages": [
    { "page": 1, "boms": [] },
    {
      "page": 2,
      "boms": [
        {
          "assembly": "XYZ-100-000",
          "rows": [
            {
              "item": "1",
              "part_number": "XYZ-100-001",
              "description": "BASE PLATE 300x200x10",
              "material": "S275JR",
              "quantity": 1,
              "extra": { "remarks": "BURN TO SIZE" }
            },
            {
              "item": "3",
              "part_number": null,
              "description": "GREASE, LITHIUM, EP2",
              "material": null,
              "quantity": "AR",
              "extra": {}
            }
          ]
        }
      ]
    }
  ]
}
```

This is an illustration of the required schema, not the actual output for a supplied drawing.

Challenge rules to observe:
- `page` is a 1-based page number.
- Preserve item identifiers as printed, including alphanumeric values.
- Use `null` for blank or `-` part-number/material cells.
- Convert decimal commas in numeric quantities to decimal points.
- Preserve `AR` and `REF` as strings.
- For `1 SET`, use quantity `1` and put the unit in `extra`.
- Expand ditto marks using the preceding row's value.
- Omit rows marked deleted, cancelled, omitted or not used.
- Include pages without BOMs with `"boms": []`.

## 7. Repository structure

```text
bom-extraction-system/
├── frontend/                 # React application
├── backend/                  # Node.js / Express API
├── document-service/
│   ├── main.py               # FastAPI application
│   ├── extract.py            # Challenge batch extraction command
│   ├── services/             # PDF, OCR, BOM, table and JSON processing
│   └── tests/                # Python tests and synthetic fixtures
├── pdfs/                     # Input PDFs for batch extraction
├── out/                      # Generated challenge JSON files
├── README.md
└── NOTES.md                  # Approach, current gaps and next steps
```

## 8. Prerequisites

- Windows 10/11 (commands below use PowerShell)
- Python 3.10+ (Python 3.12 has been used during development)
- Node.js 18+ and npm
- Tesseract OCR installed and available on `PATH` for scanned PDFs
- Git

Windows Tesseract installer: https://github.com/UB-Mannheim/tesseract/wiki

If Tesseract is not on `PATH`, configure `TESSERACT_CMD` to point to the installed executable.

## 9. Local installation and run

### Python document service

From the project root, open PowerShell:

```powershell
cd document-service
python -m venv venv
.\venv\Scripts\Activate.ps1
pip install -r requirements.txt
uvicorn main:app --reload --port 8000
```

If PowerShell blocks activation, run this once for the current Windows user:

```powershell
Set-ExecutionPolicy -Scope CurrentUser RemoteSigned
```

### Express backend

Open a second terminal from the project root:

```powershell
cd backend
npm install
npm run dev
```

### React frontend

Open a third terminal from the project root:

```powershell
cd frontend
npm install
npm run dev
```

Open the local URL printed by Vite (commonly `http://localhost:5173`).

### Environment variables

Use the repository's `.env.example` as the source of truth and create the required local `.env` files. Common settings include:

| Variable | Purpose |
|---|---|
| `DOCUMENT_SERVICE_URL` | Express-to-FastAPI URL |
| `CORS_ORIGIN` | Allowed frontend origin |
| `MAX_FILE_MB` | Maximum accepted PDF size |
| `DOCUMENT_SERVICE_TIMEOUT_MS` | Processing timeout |
| `TESSERACT_CMD` | Optional full path to Tesseract |
| `OCR_LANG` | Tesseract language |
| `OCR_PSM` | Optional OCR page segmentation mode |
| `VITE_API_URL` | Frontend API base URL |

Do not commit credentials, secrets or private environment files.

## 10. Run the challenge extractor

The challenge requests one command to process an input directory and write JSON files to an output directory.

From `document-service/`, with the virtual environment activated:

```powershell
python extract.py ..\pdfs ..\out
```

Place the input PDFs in `pdfs/`. The expected output is one `.json` file per PDF in `out/`.

```text
pdfs/
├── drawing-set-1.pdf
└── drawing-set-2.pdf

out/
├── drawing-set-1.json
└── drawing-set-2.json
```

Absolute paths can also be used:

```powershell
python extract.py "C:\path\to\pdfs" "C:\path\to\out"
```

### Optional faster OCR mode

The two-pass OCR path is intended to recover lines missed by the sparse OCR pass on scanned pages. To use a faster single-pass OCR mode:

```powershell
$env:OCR_PSM="11"
python extract.py ..\pdfs ..\out
```

This may reduce processing time on scanned pages but can reduce OCR recall. Actual runtime depends on scan quality, page size, CPU and Tesseract settings. Text-based pages do not need OCR.

## 11. Validate challenge output

The challenge provides a JSON shape validator. From the directory containing `score.py`, run:

```powershell
python score.py --validate out/
```

This checks output structure, not whether every row and field is semantically correct. Inspect the JSON against the source drawings as well.

## 12. Tests and current test status

From `document-service/`:

```powershell
.\venv\Scripts\Activate.ps1
python -m unittest discover -s tests
```

**Transparency:** A local test run before the later updater changes reported **36 tests, 3 failures and 3 skipped**. The failures were:
1. The `Quantity` heading was not detected in a missing-fields fixture.
2. The `Length` column was not detected in a multi-table fixture.
3. OCR returned `SLEEVE SPIRAL` rather than the expected `SPIRAL SLEEVE`.

These findings motivated changes to heading synonyms, row grouping and OCR. Re-run the tests on the current checkout and replace this status with the latest actual result before submission. Do not claim the suite passes unless your current run confirms it.

## 13. Practical development challenges and how they were handled

The following issues came up during the actual development, local testing and deployment of this project. They are included to explain the debugging process and engineering decisions, not to claim that every extraction limitation has been completely eliminated.

| Challenge faced | What happened / why it happened | How it was handled or what was changed |
|---|---|---|
| **Python virtual environment and PowerShell setup** | PowerShell can block activation of a virtual environment because of its execution policy. This initially prevents the project commands from running even when Python is installed. | Created and activated a project-specific `venv`, installed Python dependencies inside it, and used the current-user `RemoteSigned` execution policy when activation was blocked. |
| **Running the PDF script with a folder instead of a PDF** | `run_pdf.py` expects a path to one PDF. Passing the challenge-pack folder caused `PDFReadError`, because the PDF readers tried to open the folder as if it were a file. | Used the full path to an individual `.pdf` when running `run_pdf.py`. For batch processing, used the separate `extract.py` command with input and output directories. |
| **Invalid PDF handling** | The test suite intentionally includes a damaged/non-PDF file. PyMuPDF and pdfplumber both report that it cannot be opened (for example, a missing PDF `/Root` object). | Kept invalid-file handling so the pipeline raises a clear PDF read error instead of treating invalid input as a successful extraction. This message is expected for the corrupted-file test. |
| **PDF library deprecation warning** | The installed `fitz` import emits a `FutureWarning` recommending the newer `pymupdf` API. This warning does not itself stop extraction. | Treated it as a maintenance warning rather than an extraction failure. A future cleanup can standardize imports on the supported PyMuPDF API and rerun the regression suite. |
| **Column headings mapped to the wrong fields** | During testing, `Designation` was initially mapped to `description` instead of `part_name`. A duplicate `part_number` entry in the synonym dictionary also meant an earlier entry could be overwritten by the later one. | Reviewed the heading synonym dictionary, removed the duplicate mapping, and separated `part_name` synonyms such as `Designation` and `Component Name` from `description` synonyms. Verified mappings for headings including `Qty`, `Part Number`, `Weight (kg)` and `Length`. |
| **Quantity and Length columns missing in test fixtures** | The extraction stage did not always detect the `Quantity` heading in a missing-fields fixture or the `Length` column in a multi-table fixture. If a heading is absent at extraction time, downstream validation cannot reliably recreate that column. | Used fixture-level diagnostics to inspect detected headings and rows. This identified the need to improve heading detection and table alignment rather than changing JSON serialization alone. |
| **Side-by-side BOM columns merged together** | In the supplied drawing-set-4 PDF, the first detected table combined values from adjacent BOM sections into fields such as `qty_description_part_no`. This indicates that the detected grid boundaries did not match the visual table columns. | Inspected the extracted row dictionaries and column list to identify where the merge began. The relevant improvement area is grid boundary detection and text-coordinate alignment; merged/ambiguous cells should be flagged rather than silently guessed. |
| **Title block mistaken for a BOM table** | Some pages produced tables containing title-block labels and values such as `finish`, `weight`, `drawn`, `checked`, `approved` and dates. Title blocks are also made of aligned text and boxes, so geometry alone can look table-like. | Compared false-positive tables with real BOM tables. This highlighted the need for stronger BOM-specific header and row evidence, and for filtering title blocks, revision tables and notes. |
| **Scanned OCR missed or reordered text** | A scanned-PDF test expected `SPIRAL SLEEVE`, but OCR returned `SLEEVE SPIRAL`. The earlier test run also exposed missed rows/fields on scanned or difficult table layouts. | Added/considered a second OCR pass to recover lines missed by the sparse pass, while keeping OCR limited to scanned pages so normal text-based pages do not incur that extra cost. OCR output still needs review where word order or recognition is uncertain. |
| **Extraction time on scanned pages** | OCR is more expensive than reading an existing PDF text layer. Running extra OCR passes improves the chance of finding missed rows but adds processing time, especially for scanned sheets. | Kept the normal text-PDF path separate from OCR. Added an optional `OCR_PSM=11` single-pass mode for faster scanned-page processing, with the trade-off that some rows may be missed. Runtime depends on scan quality and machine performance. |
| **Frontend, backend and document-service integration** | The project has three independently running/deployed services. A PDF can be processed by Python locally while the browser still fails if the frontend API URL, backend document-service URL, or CORS origin is incorrect. | Kept the browser-to-Express-to-FastAPI request flow, checked the backend health endpoint, and used Chrome Developer Tools → Network → Fetch/XHR → Response to inspect the actual JSON returned to the frontend. |
| **Deployment configuration across services** | The deployed services need to point to each other using their deployed URLs, not localhost URLs. A mismatch in `VITE_API_URL`, `DOCUMENT_SERVICE_URL` or `CORS_ORIGIN` can break an otherwise working local setup. | Configured the frontend to call the deployed Express API, configured Express to call the deployed Python service, and set the backend CORS origin to the deployed frontend domain. Redeployed the services after pushing code changes. |

### Engineering practices demonstrated

- **Debug at the correct layer:** checked raw extracted headings/rows before changing validation or JSON formatting.
- **Use small, testable changes:** corrected heading synonyms separately from table extraction and OCR logic.
- **Keep regression fixtures:** used tests for ruled/unruled tables, missing fields, scanned PDFs and corrupted PDFs.
- **Distinguish warnings from failures:** the `fitz` deprecation warning is not the same as a failed extraction test; the corrupted-PDF message is expected in the invalid-input test.
- **Do not invent missing data:** preserve blanks, warnings and manual-review cases instead of fabricating quantities or part numbers.
- **Measure the speed/accuracy trade-off:** the optional single-pass OCR setting can be faster, but may reduce recall on scanned pages.
- **Verify the full request path:** check frontend → Express → FastAPI integration and inspect the actual network response, not just terminal output.
- **Keep deployment configuration explicit:** use environment variables for service URLs and CORS instead of hard-coding local addresses.

## 14. Known limitations

- Small text and low-quality scans can reduce OCR accuracy.
- Closely spaced or merged columns can be segmented incorrectly.
- Some title blocks, revision tables or notes may still be mistaken for BOM candidates.
- Heading recognition depends on the synonym/keyword vocabulary.
- Continued BOMs across columns or pages need careful verification.
- Confidence values are heuristic, not calibrated probabilities.
- Balloon-to-row cross-checking is a stretch requirement; do not assume it is implemented unless verified in the code.
- The hidden sixth challenge set is unavailable for local testing.

## 15. Next improvements

1. Improve BOM-versus-title-block classification using table context and row evidence.
2. Improve cell boundary detection for merged and multi-column layouts.
3. Add OCR regression fixtures and line-order correction for scanned drawings.
4. Improve BOM continuation across columns and pages.
5. Verify deleted rows, ditto marks, `AR`, `REF`, decimal commas and `1 SET`.
6. Run all five PDFs, validate all five JSON files, and inspect accuracy against the drawings.
7. Add balloon cross-checking if core extraction accuracy is stable.

## 16. Challenge submission checklist

- [ ] Repository contains source code and this README.
- [ ] `NOTES.md` explains approach, what works, what fails, why, and what would be improved with another week.
- [ ] Run the one-command extractor against each of the five supplied PDFs.
- [ ] Produce one JSON file per PDF, including pages with no BOM.
- [ ] Run `python score.py --validate out/`.
- [ ] Inspect JSON content against the source drawings.
- [ ] Zip the five output JSON files.
- [ ] Submit the repository link and output ZIP through the challenge website.
- [ ] If the repository is private, add `analyzer-tensor-careers` as a collaborator, as specified in the challenge brief.

---

**Live application:** https://bom-extraction-system.vercel.app/
