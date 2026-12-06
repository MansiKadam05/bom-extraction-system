# Development Notes

## Approach

The system uses three main components:
- React frontend for PDF upload, progress, result review and JSON display.
- Node.js/Express as the API gateway between the browser and Python.
- Python/FastAPI for PDF reading, OCR, BOM detection, table extraction, dynamic heading mapping, validation and JSON formatting.

Digital PDFs are processed using text and word coordinates. Scanned pages use image processing and Tesseract OCR. Table extraction uses grid information where available and text alignment where explicit grid boundaries are unavailable.

The approach is intended to handle varying headings and layouts rather than rely on fixed page numbers or drawing-specific coordinates.

## What works

- Deployed frontend: https://bom-extraction-system.vercel.app/
- Deployed backend: https://bom-backend-08ol.onrender.com
- Deployed Python document service: https://bom-document-service.onrender.com
- The Python command-line pipeline opened and processed a supplied drawing PDF.
- Drawing metadata and some BOM tables/rows were extracted.
- Common heading alternatives are supported by dynamic field mapping.
- A challenge JSON formatting module is present.
- Invalid PDF input is rejected rather than silently accepted.

## What needs improvement

A local run against `drawing-set-4.pdf` showed that extraction is not yet fully reliable:

- A wide/side-by-side BOM area was partly merged into combined fields, such as quantity, description and part number in one field.
- Some title-block content (finish, weight, drawn, checked and date) was incorrectly detected as table content.
- Some unruled rows were fragmented or misaligned.
- Some quantities and descriptions were incomplete or assigned to the wrong field.
- OCR can return words in a different order from the printed phrase.

A local test run before the later updater changes reported 36 tests, 3 failures and 3 skipped. The failures were a missing `Quantity` heading, a missing `Length` column in a multi-table fixture, and OCR word order (`SLEEVE SPIRAL` instead of `SPIRAL SLEEVE`). Re-run tests on the current checkout and update this note with the latest result.

## Why these issues occur

- PDF tables are often positioned text and drawing primitives rather than spreadsheet-like tables.
- Missing/thin grid lines and adjacent columns make cell boundaries ambiguous.
- Title blocks and revision boxes are rectangular layouts too, so geometry alone is not enough to identify a BOM.
- OCR may miss small characters, split lines or read words in an unexpected order.
- If a heading or cell is missed in extraction, later mapping and validation cannot reliably reconstruct the original information.

## What I would do with another week

1. Create more regression fixtures for title blocks, side-by-side BOMs, merged cells, bottom-up tables and continuation tables.
2. Improve BOM candidate classification to reject title blocks, revision tables, drawing lists and notes.
3. Improve column-boundary inference using both heading positions and body-row alignment.
4. Add OCR line grouping and targeted re-reading for low-confidence cells.
5. Process all five challenge PDFs and compare each output with the source drawings, not only with the JSON schema.
6. Run `score.py` and prioritize fixes by missed rows and incorrect part number, description, material and quantity fields.
7. Implement balloon-to-row cross-checking if core extraction accuracy is stable.

## Engineering practices

- Do not modify the source PDF; process rendered/working representations.
- Avoid hard-coded page numbers, coordinates and expected answers.
- Preserve original cell text and flag uncertain rows for human review.
- Keep malformed-input handling and regression tests.
- Record test results honestly; do not describe a feature as complete unless implemented and verified.
