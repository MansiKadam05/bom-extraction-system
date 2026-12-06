import type { BomTable, CellValue, ExtractionResult, Row } from "../types/bom";

/** Same typing rule as the Python service: only clean integers become numbers. */
export function coerceCell(key: string, text: string): CellValue {
  const t = text.trim();
  if (key === "quantity" && /^\d+$/.test(t)) return parseInt(t, 10);
  if ((key === "mark" || key === "item_number") && /^[1-9]\d*$/.test(t)) return parseInt(t, 10);
  return t;
}

export function recomputeSummary(table: BomTable): BomTable {
  const summary = { ...table.summary, row_count: table.rows.length } as BomTable["summary"];
  delete summary.total_quantity;
  delete summary.total_quantity_note;
  if (table.columns.some((c) => c.key === "quantity")) {
    const qs = table.rows.map((r) => r.quantity).filter((q): q is CellValue => q !== undefined);
    const ints = qs.filter((q): q is number => typeof q === "number");
    if (ints.length) {
      summary.total_quantity = ints.reduce((a, b) => a + b, 0);
      summary.total_quantity_note = ints.length === table.rows.length ? "sum of whole-number quantities" : "partial: some quantities missing or not whole numbers";
    }
  }
  return { ...table, summary };
}

export function updateCell(table: BomTable, rowIdx: number, key: string, text: string): BomTable {
  const rows = table.rows.map((r, i) => {
    if (i !== rowIdx) return r;
    const next: Row = { ...r };
    if (text.trim() === "") delete next[key]; // unavailable fields are omitted, never blank strings
    else next[key] = coerceCell(key, text);
    return next;
  });
  const row_meta = table.row_meta.map((m, i) => (i === rowIdx ? { ...m, edited: true } : m));
  return recomputeSummary({ ...table, rows, row_meta });
}

export function deleteRow(table: BomTable, rowIdx: number): BomTable {
  const rows = table.rows.filter((_, i) => i !== rowIdx);
  const row_meta = table.row_meta.filter((_, i) => i !== rowIdx).map((m, i) => ({ ...m, row_index: i + 1 }));
  return recomputeSummary({ ...table, rows, row_meta });
}

export function addRow(table: BomTable): BomTable {
  const rows = [...table.rows, {}];
  const row_meta = [
    ...table.row_meta,
    { row_index: rows.length, page: table.page, confidence: 1, needs_review: false, warnings: [], manual: true, edited: true },
  ];
  return recomputeSummary({ ...table, rows, row_meta });
}

export function recomputeResult(result: ExtractionResult, tables: BomTable[]): ExtractionResult {
  const withQty = tables.filter((t) => typeof t.summary.total_quantity === "number");
  const summary: ExtractionResult["summary"] = {
    table_count: tables.length,
    component_rows: tables.reduce((n, t) => n + t.rows.length, 0),
  };
  if (withQty.length) summary.total_quantity = withQty.reduce((n, t) => n + (t.summary.total_quantity as number), 0);
  return { ...result, bom_tables: tables, summary };
}

/** Compact export: drawing metadata + the rows only (no confidence / review metadata). */
export function toCleanExport(result: ExtractionResult) {
  return {
    source_file: result.source_file,
    drawing_metadata: result.drawing_metadata,
    bom_tables: result.bom_tables.map((t) => ({
      table_id: t.table_id,
      page: t.page,
      ...(t.title ? { title: t.title } : {}),
      rows: t.rows,
    })),
  };
}

export type ConfidenceLevel = "high" | "medium" | "low";
export function confidenceLevel(c: number): ConfidenceLevel {
  return c >= 0.8 ? "high" : c >= 0.6 ? "medium" : "low";
}

export function formatBytes(n: number): string {
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(1)} KB`;
  return `${(n / 1024 / 1024).toFixed(2)} MB`;
}

export function prettyLabel(key: string): string {
  return key.replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}
