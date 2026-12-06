"""Tests for the challenge-format rules (run:  python -m unittest discover -s tests -v)."""
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from services.challenge_format import (
    convert_rows, parse_quantity, resolve_ditto_marks, split_stacked_description, to_challenge_document,
)


class QuantityTests(unittest.TestCase):
    def test_plain_and_decimal_comma(self):
        self.assertEqual(parse_quantity("4"), (4, None))
        self.assertEqual(parse_quantity("2,5"), (2.5, None))

    def test_text_quantities(self):
        self.assertEqual(parse_quantity("AR"), ("AR", None))
        self.assertEqual(parse_quantity("ref"), ("REF", None))

    def test_set_unit(self):
        self.assertEqual(parse_quantity("1 SET"), (1, "SET"))

    def test_dash_is_none(self):
        self.assertEqual(parse_quantity("-"), (None, None))


class RowRuleTests(unittest.TestCase):
    def test_deleted_rows_are_dropped(self):
        rows = [{"item_number": 1, "description": "BOLT", "quantity": 2},
                {"item_number": 2, "description": "DELETED", "quantity": 1}]
        self.assertEqual([r["item"] for r in convert_rows(rows)], ["1"])

    def test_ditto_copies_value_from_row_above(self):
        rows = [{"item_number": 1, "material": "S275JR"}, {"item_number": 2, "material": '"'},
                {"item_number": 3, "material": "-DO-"}]
        self.assertEqual([r["material"] for r in resolve_ditto_marks(rows)], ["S275JR"] * 3)

    def test_blank_and_dash_become_null(self):
        out = convert_rows([{"item_number": "7", "part_number": "-", "description": "GREASE", "quantity": "AR"}])[0]
        self.assertIsNone(out["part_number"])
        self.assertIsNone(out["material"])
        self.assertEqual(out["quantity"], "AR")

    def test_name_and_size_columns(self):
        out = convert_rows([{"item_number": 1, "part_name": "BASE PLATE", "dimensions": "300x200x10", "quantity": 1}])[0]
        self.assertEqual(out["description"], "BASE PLATE")
        self.assertEqual(out["extra"], {"dimensions": "300x200x10"})

    def test_stacked_cell_is_split(self):
        self.assertEqual(split_stacked_description("BASE PLATE XYZ-100-001", None), ("BASE PLATE", "XYZ-100-001"))
        self.assertEqual(split_stacked_description("BOLT M8-1.25", None), ("BOLT M8-1.25", None))

    def test_set_unit_goes_to_extra(self):
        out = convert_rows([{"item_number": 1, "description": "KIT", "quantity": "1 SET"}])[0]
        self.assertEqual((out["quantity"], out["extra"]), (1, {"unit": "SET"}))


class DocumentShapeTests(unittest.TestCase):
    def test_every_page_listed(self):
        result = {"drawing_metadata": {"drawing_number": "A-1"},
                  "document_info": {"pages": [{"page": 1}, {"page": 2}]},
                  "bom_tables": [{"page": 2, "rows": [{"item_number": 1, "description": "X", "quantity": 1}]}]}
        doc = to_challenge_document(result, "f.pdf")
        self.assertEqual(doc["pages"][0], {"page": 1, "boms": []})
        self.assertEqual(doc["pages"][1]["boms"][0]["assembly"], "A-1")


if __name__ == "__main__":
    unittest.main()
