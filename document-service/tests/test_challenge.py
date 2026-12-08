"""Tests for the challenge output (python -m unittest discover -s tests -t . -v).

The PDFs are synthetic (tests/make_challenge_fixtures.py), not the official drawing sets.
"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.challenge_format import (clean, is_ditto, parse_quantity, split_stacked, empty_output, extract_file)
from services.ocr_engine import ocr_available
from tests import make_challenge_fixtures as cf
from tests import make_fixtures as fx


def rows_of(result, page):
    return [r for b in result["pages"][page - 1]["boms"] for r in b["rows"]]


class ValueRules(unittest.TestCase):
    def test_quantity_rules(self):
        self.assertEqual(parse_quantity("2,5"), (2.5, None))
        self.assertEqual(parse_quantity("4"), (4, None))
        self.assertEqual(parse_quantity("AR"), ("AR", None))
        self.assertEqual(parse_quantity("A/R"), ("AR", None))
        self.assertEqual(parse_quantity("REF"), ("REF", None))
        self.assertEqual(parse_quantity("1 SET"), (1, "SET"))
        self.assertEqual(parse_quantity("-"), (None, None))
        self.assertEqual(parse_quantity(3), (3, None))

    def test_blank_and_ditto(self):
        self.assertIsNone(clean("-"))
        self.assertIsNone(clean("  "))
        self.assertEqual(clean("S275JR"), "S275JR")
        for mark in ('"', '\u201d', "-DO-", "do.", "DITTO", "''"):
            self.assertTrue(is_ditto(mark), mark)
        self.assertFalse(is_ditto("DOWEL"))

    def test_stacked_split(self):
        self.assertEqual(split_stacked("BASE PLATE XYZ-100-001"), ("BASE PLATE", "XYZ-100-001"))
        self.assertEqual(split_stacked("XYZ-100-001 BASE PLATE"), ("BASE PLATE", "XYZ-100-001"))
        self.assertEqual(split_stacked("HEX BOLT M8x30"), ("HEX BOLT M8x30", None))


class ChallengeFixtures(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.dir = tempfile.mkdtemp(prefix="bom_cf_")
        cls.pdf = os.path.join(cls.dir, "challenge.pdf")
        cf.build(cls.pdf)
        cls.result = extract_file(cls.pdf)

    def test_every_page_is_listed_and_json_is_valid(self):
        self.assertEqual([p["page"] for p in self.result["pages"]], list(range(1, 9)))
        self.assertEqual(self.result["file"], "challenge.pdf")
        json.loads(json.dumps(self.result, allow_nan=False))

    def test_look_alikes_are_not_boms(self):
        self.assertEqual(self.result["pages"][0]["boms"], [])      # revision table, hole table, notes
        self.assertEqual(self.result["pages"][7]["boms"], [])      # drawing list

    def test_special_cases_on_ruled_bom(self):
        rows = {r["item"]: r for r in rows_of(self.result, 2)}
        self.assertNotIn("6", rows)                                # deleted row is left out
        self.assertEqual(rows["1"]["part_number"], "XYZ-100-001")
        self.assertEqual(rows["1"]["extra"], {"remarks": "BURN TO SIZE"})
        self.assertIsNone(rows["3"]["part_number"])                # "-" -> null
        self.assertIsNone(rows["3"]["material"])
        self.assertEqual(rows["3"]["quantity"], "AR")
        self.assertEqual(rows["4"]["quantity"], 2.5)               # decimal comma
        self.assertEqual(rows["5"]["part_number"], "XYZ-100-004")  # ditto marks resolved
        self.assertEqual(rows["5"]["material"], "S275JR")
        self.assertEqual((rows["5"]["quantity"], rows["5"]["extra"]), (1, {"unit": "SET"}))
        self.assertEqual(rows["7"]["quantity"], "REF")

    def test_assembly_comes_from_title_block(self):
        self.assertEqual(self.result["pages"][1]["boms"][0]["assembly"], "KMW-2000")

    def test_header_at_bottom_no_lines_quantity_first(self):
        rows = rows_of(self.result, 3)
        self.assertEqual([(r["item"], r["description"], r["quantity"]) for r in rows],
                         [("1", "SIDE PLATE", 2), ("2", "TOP COVER", 1), ("3", "SPACER TUBE", 4)])

    def test_two_boms_on_one_page(self):
        boms = self.result["pages"][3]["boms"]
        self.assertEqual([len(b["rows"]) for b in boms], [2, 3])

    def test_name_and_size_columns(self):
        row = rows_of(self.result, 5)[0]
        self.assertEqual((row["item"], row["description"], row["extra"]), ("1", "ANGLE BRACKET", {"size": "50x50x5 L=200"}))

    def test_stacked_description_and_part_number(self):
        row = rows_of(self.result, 6)[1]
        self.assertEqual((row["description"], row["part_number"]), ("GUIDE ROD", "KMW-6000-002"))

    def test_merged_cell_row(self):
        row = rows_of(self.result, 7)[1]
        self.assertEqual(row["description"], "SEE SHEET 5 FOR THE WELDED SUB-ASSEMBLY")
        self.assertTrue(row["part_number"] is None and row["quantity"] is None)

    def test_balloon_check(self):
        check = self.result["pages"][1]["balloon_check"]
        self.assertEqual(check, {"rows_without_balloon": ["7"], "balloons_without_row": ["9"]})
        self.assertNotIn("balloon_check", self.result["pages"][0])      # only pages with a BOM

    def test_every_row_has_the_required_keys(self):
        for p in self.result["pages"]:
            for b in p["boms"]:
                for r in b["rows"]:
                    self.assertEqual(set(r), {"item", "part_number", "description", "material", "quantity", "extra"})
                    self.assertIsInstance(r["item"], str)


class Fallbacks(unittest.TestCase):
    def test_unreadable_file_still_gives_a_valid_shape(self):
        p = os.path.join(tempfile.mkdtemp(), "broken.pdf")
        open(p, "wb").write(b"%PDF-1.4 broken")
        self.assertEqual(empty_output(p), {"file": "broken.pdf", "pages": []})


@unittest.skipUnless(ocr_available(), "Tesseract not installed")
class ScannedChallengePage(unittest.TestCase):
    def test_scanned_bom_page(self):
        d = tempfile.mkdtemp()
        src = os.path.join(d, "c.pdf")
        cf.build(src)
        import pypdfium2 as pdfium
        from PIL import Image
        img = pdfium.PdfDocument(src)[1].render(scale=250 / 72).to_pil().convert("L").rotate(0.6, fillcolor=255)
        scan = os.path.join(d, "scan.pdf")
        img.save(scan, "PDF", resolution=250)
        result = extract_file(scan)
        rows = rows_of(result, 1)
        self.assertEqual([r["item"] for r in rows], ["1", "2", "3", "4", "5", "7"])   # 6 is deleted
        self.assertEqual([r["quantity"] for r in rows], [1, 4, "AR", 2.5, 1, "REF"])
        self.assertTrue(any("HEX HEAD BOLT" in (r["description"] or "") for r in rows))
        self.assertNotIn("balloon_check", result["pages"][0])        # not computed for scans


if __name__ == "__main__":
    unittest.main()
