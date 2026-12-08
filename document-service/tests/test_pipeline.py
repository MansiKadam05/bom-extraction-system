"""Pipeline tests (run:  python -m unittest discover -s tests -v   or   pytest tests).

The PDFs used here are SYNTHETIC drawings built by make_fixtures.py (they imitate the structure of the
competition sample).  They are not the real sample file - run run_pdf.py on that file separately.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.data_validator import validate_table
from services.dynamic_field_mapper import coerce_value, map_heading, map_headings
from services.ocr_engine import ocr_available
from services.pdf_reader import PDFReadError
from services.pipeline import process_pdf
from services.table_extractor import RawTable
from tests import make_fixtures as fx

EXPECTED_NAMES = [r[1] for r in fx.SAMPLE_ROWS]


class Base(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="bom_fx_")
        cls.paths = fx.build_all(cls.dir)
        cls.cache = {}

    def run_pdf(self, key):
        if key not in self.cache:
            self.cache[key] = process_pdf(self.paths[key], key + ".pdf")
        return self.cache[key]


class TextPdfTests(Base):
    def test_text_pdf_extracts_all_components_and_quantity(self):
        r = self.run_pdf("ruled")
        t = r["bom_tables"][0]
        self.assertIn(t["extraction_method"], ("grid", "alignment"))     # auto mode may use either
        self.assertEqual([row["part_name"] for row in t["rows"]], EXPECTED_NAMES)   # 10 types, original order
        self.assertEqual(t["summary"]["total_quantity"], 16)
        self.assertEqual(t["rows"][0], {
            "mark": 1, "part_name": "CAP", "quantity": 2, "supplier_reference": "REF-1001", "material": "APET",
            "material_grade_and_state_of_delivery": "Grade A, extruded", "material_supplier_name": "PlastCo",
            "standard_or_mrs_number": "MRS 4421"})

    def test_values_match_source_exactly(self):
        t = self.run_pdf("ruled")["bom_tables"][0]
        for src, got in zip(fx.SAMPLE_ROWS, t["rows"]):
            self.assertEqual(got["supplier_reference"], src[3])
            self.assertEqual(got["material"], src[4])
            self.assertEqual(got["material_grade_and_state_of_delivery"], src[5])
            self.assertEqual(got.get("protection_on_metal_parts", ""), src[8])

    def test_unruled_table_uses_alignment_strategy(self):
        t = self.run_pdf("unruled")["bom_tables"][0]
        self.assertEqual(t["extraction_method"], "alignment")
        self.assertEqual([row["part_name"] for row in t["rows"]], EXPECTED_NAMES)
        self.assertEqual(t["summary"]["total_quantity"], 16)

    def test_header_at_bottom_of_table(self):
        t = self.run_pdf("bottom_up")["bom_tables"][0]
        self.assertEqual(t["layout"], "header_bottom")
        self.assertEqual([row["part_name"] for row in t["rows"]], EXPECTED_NAMES)

    def test_metadata_only_contains_printed_values(self):
        m = self.run_pdf("ruled")["drawing_metadata"]
        self.assertEqual(m["drawing_number"], "051731")
        self.assertEqual(m["revision"], "1.0")
        self.assertNotIn("date", m)             # not printed -> not invented


class MultiPageAndMultiTableTests(Base):
    def test_multiple_tables_on_multiple_pages(self):
        r = self.run_pdf("ruled")
        self.assertEqual(r["document_info"]["page_count"], 2)
        self.assertEqual([t["page"] for t in r["bom_tables"]], [1, 2])
        self.assertEqual(r["summary"]["table_count"], 2)

    def test_each_table_has_its_own_dynamic_columns(self):
        t1, t2 = self.run_pdf("ruled")["bom_tables"]
        keys1 = {c["key"] for c in t1["columns"]}
        keys2 = {c["key"] for c in t2["columns"]}
        self.assertIn("mark", keys1)
        self.assertNotIn("mark", keys2)
        self.assertTrue({"item_number", "part_number", "weight", "length"} <= keys2)
        self.assertEqual([c for c in t2["columns"] if c["key"] == "weight"][0]["unit"], "kg")


class DynamicFieldTests(Base):
    def test_missing_fields_are_not_invented(self):
        t = self.run_pdf("missing")["bom_tables"][0]
        self.assertEqual({c["key"] for c in t["columns"]}, {"item_number", "description", "quantity"})
        self.assertEqual(t["rows"][0], {"item_number": "01", "description": "MOUNTING BRACKET", "quantity": 2})

    def test_empty_cells_are_omitted_from_rows(self):
        t = self.run_pdf("ruled")["bom_tables"][0]
        self.assertNotIn("protection_on_metal_parts", t["rows"][0])
        self.assertIn("protection_on_metal_parts", t["rows"][2])

    def test_heading_synonyms(self):
        for h, k in [("Pos.", "item_number"), ("Item No.", "item_number"), ("Position", "item_number"),
                     ("Mark", "mark"), ("Designation", "part_name"), ("Description", "description"),
                     ("QTY", "quantity"), ("Qté", "quantity"), ("Weight (kg)", "weight"),
                     ("Supplier Reference", "supplier_reference")]:
            self.assertEqual(map_heading(h).key, k, h)

    def test_unknown_headings_are_preserved(self):
        m = map_heading("Heat Treatment Class")
        self.assertEqual((m.key, m.standard, m.original_heading), ("heat_treatment_class", False, "Heat Treatment Class"))

    def test_duplicate_headings_get_unique_keys(self):
        self.assertEqual([m.key for m in map_headings(["Qty", "Qty"])], ["quantity", "quantity_2"])

    def test_value_typing_preserves_text(self):
        self.assertEqual(coerce_value("item_number", "01"), "01")
        self.assertEqual(coerce_value("mark", "7"), 7)
        self.assertEqual(coerce_value("quantity", "2x"), "2x")
        self.assertEqual(coerce_value("part_number", "000123"), "000123")


class ValidationTests(unittest.TestCase):
    def _table(self, rows, headings=("Mark", "Designation", "Qty")):
        return RawTable(page=1, headings=list(headings), rows=rows, row_conf=[None] * len(rows), method="grid")

    def test_total_quantity(self):
        v = validate_table(self._table([["1", "A", "2"], ["2", "B", "3"]]), 1)
        self.assertEqual(v.summary["total_quantity"], 5)

    def test_non_integer_quantity_is_flagged_not_fixed(self):
        v = validate_table(self._table([["1", "A", "2x"], ["2", "B", "3"]]), 1)
        self.assertEqual(v.rows[0]["quantity"], "2x")
        self.assertTrue(v.row_meta[0]["needs_review"])
        self.assertIn("partial", v.summary["total_quantity_note"])

    def test_duplicate_and_gap_detection(self):
        v = validate_table(self._table([["1", "A", "1"], ["1", "B", "1"], ["4", "C", "1"]]), 1)
        self.assertTrue(any("duplicate" in w for w in v.row_meta[1]["warnings"]))
        self.assertTrue(any("gaps" in w for w in v.warnings))

    def test_missing_quantity_flag(self):
        v = validate_table(self._table([["1", "A", ""], ["2", "B", "1"]]), 1)
        self.assertIn("missing quantity", v.row_meta[0]["warnings"])


class RobustnessTests(Base):
    def test_json_is_valid_and_round_trips(self):
        for key in ("ruled", "unruled", "missing", "no_bom"):
            text = json.dumps(self.run_pdf(key), allow_nan=False)
            self.assertEqual(json.loads(text)["schema_version"], "1.0")

    def test_pdf_without_bom_gives_warning_not_error(self):
        r = self.run_pdf("no_bom")
        self.assertEqual(r["bom_tables"], [])
        self.assertTrue(any("No BOM" in w for w in r["warnings"]))
        self.assertEqual(r["drawing_metadata"]["drawing_number"], "051731")

    def test_corrupted_pdf_raises_clean_error(self):
        p = os.path.join(tempfile.mkdtemp(), "bad.pdf")
        with open(p, "wb") as fh:
            fh.write(b"%PDF-1.4\nthis is not really a pdf")
        with self.assertRaises(PDFReadError):
            process_pdf(p, "bad.pdf")


@unittest.skipUnless(ocr_available(), "Tesseract not installed")
class ScannedPdfTests(Base):
    def test_scanned_pdf_is_read_with_ocr(self):
        r = self.run_pdf("scanned")
        self.assertTrue(r["document_info"]["ocr_used"])
        self.assertEqual(r["document_info"]["pages"][0]["mode"], "ocr")
        t = r["bom_tables"][0]
        self.assertEqual(len(t["rows"]), 10)
        for expected, row in zip(EXPECTED_NAMES, t["rows"]):
            self.assertIn(expected, row["part_name"])           # OCR may add stray punctuation
        marks = [row.get("mark") for row in t["rows"]]
        self.assertGreaterEqual(sum(1 for m, e in zip(marks, range(1, 11)) if m == e), 8)   # tiny digits may be missed

    def test_scanned_uncertainty_is_flagged_not_hidden(self):
        t = self.run_pdf("scanned")["bom_tables"][0]
        missing = [r for r in t["rows"] if "quantity" not in r]
        flagged = [m for r, m in zip(t["rows"], t["row_meta"]) if "quantity" not in r and m["needs_review"]]
        self.assertEqual(len(missing), len(flagged))


@unittest.skipUnless(__import__("importlib").util.find_spec("fastapi") and __import__("importlib").util.find_spec("httpx"),
                     "fastapi/httpx not installed")
class ApiTests(Base):
    def setUp(self):
        from fastapi.testclient import TestClient
        from main import app
        self.client = TestClient(app)

    def test_health(self):
        self.assertEqual(self.client.get("/health").json()["status"], "ok")

    def test_process_pdf(self):
        with open(self.paths["ruled"], "rb") as fh:
            r = self.client.post("/process-pdf", files={"file": ("d.pdf", fh, "application/pdf")})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["bom_tables"][0]["summary"]["total_quantity"], 16)

    def test_rejects_non_pdf(self):
        r = self.client.post("/process-pdf", files={"file": ("a.txt", b"hello", "text/plain")})
        self.assertEqual(r.status_code, 415)
        r = self.client.post("/process-pdf", files={"file": ("a.pdf", b"hello world", "application/pdf")})
        self.assertEqual(r.status_code, 400)


if __name__ == "__main__":
    unittest.main()
