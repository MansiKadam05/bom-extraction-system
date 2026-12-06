import assert from "node:assert/strict";
import { test } from "node:test";
import type { BomTable } from "../types/bom";
import { addRow, coerceCell, confidenceLevel, deleteRow, recomputeSummary, toCleanExport, updateCell } from "./bom";

const table = (): BomTable => ({
  table_id: 1, page: 1, extraction_method: "grid", layout: "header_top", confidence: 0.9,
  columns: [{ key: "mark", original_heading: "Mark", standard_field: true }, { key: "part_name", original_heading: "Designation", standard_field: true }, { key: "quantity", original_heading: "Qty", standard_field: true }],
  rows: [{ mark: 1, part_name: "CAP", quantity: 2 }, { mark: 2, part_name: "O-RING", quantity: 4 }],
  row_meta: [1, 2].map((i) => ({ row_index: i, page: 1, confidence: 0.9, needs_review: false, warnings: [] })),
  summary: { row_count: 2, total_quantity: 6 }, warnings: [],
});

test("coerceCell keeps text unless it is a clean integer", () => {
  assert.equal(coerceCell("quantity", " 12 "), 12);
  assert.equal(coerceCell("quantity", "2x"), "2x");
  assert.equal(coerceCell("item_number", "01"), "01");
  assert.equal(coerceCell("part_number", "0042"), "0042");
});

test("editing a quantity recalculates the total and flags the row as edited", () => {
  const t = updateCell(table(), 0, "quantity", "5");
  assert.equal(t.summary.total_quantity, 9);
  assert.equal(t.row_meta[0].edited, true);
});

test("clearing a cell removes the field instead of storing an empty string", () => {
  const t = updateCell(table(), 1, "part_name", "  ");
  assert.equal("part_name" in t.rows[1], false);
});

test("delete / add row keep meta aligned and totals correct", () => {
  const d = deleteRow(table(), 0);
  assert.equal(d.rows.length, 1);
  assert.equal(d.row_meta[0].row_index, 1);
  assert.equal(d.summary.total_quantity, 4);
  const a = addRow(table());
  assert.equal(a.rows.length, 3);
  assert.equal(a.row_meta[2].manual, true);
  assert.equal(recomputeSummary(a).summary.total_quantity, 6);
});

test("clean export drops review metadata", () => {
  const out = toCleanExport({ schema_version: "1.0", source_file: "x.pdf", drawing_metadata: { revision: "A" }, document_info: {} as never, bom_tables: [table()], summary: { table_count: 1, component_rows: 2 }, warnings: [] });
  assert.deepEqual(Object.keys(out.bom_tables[0]), ["table_id", "page", "rows"]);
});

test("confidence levels", () => {
  assert.deepEqual([0.95, 0.7, 0.3].map(confidenceLevel), ["high", "medium", "low"]);
});
