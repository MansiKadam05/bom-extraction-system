export type CellValue = string | number;
export type Row = Record<string, CellValue>;

export interface ColumnInfo {
  key: string;
  original_heading: string;
  standard_field: boolean;
  unit?: string;
}

export interface RowMeta {
  row_index: number;
  page: number;
  confidence: number;
  needs_review: boolean;
  warnings: string[];
  edited?: boolean;
  manual?: boolean;
}

export interface BomTable {
  table_id: number;
  page: number;
  title?: string;
  extraction_method: string;
  layout: string;
  confidence: number;
  columns: ColumnInfo[];
  rows: Row[];
  row_meta: RowMeta[];
  summary: Record<string, unknown> & { row_count?: number; total_quantity?: number; total_quantity_note?: string };
  warnings: string[];
}

export interface PageInfo {
  page: number;
  mode: "text" | "ocr";
  word_count: number;
  width_pt: number;
  height_pt: number;
}

export interface ExtractionResult {
  schema_version: string;
  source_file: string;
  drawing_metadata: Record<string, string>;
  document_info: {
    page_count: number;
    pages: PageInfo[];
    pdf_backend: string;
    ocr_used: boolean;
    processing_seconds: number;
  };
  bom_tables: BomTable[];
  summary: { table_count: number; component_rows: number; total_quantity?: number };
  warnings: string[];
}

export interface UploadResponse {
  jobId: string;
  fileName: string;
  size: number;
  status: string;
}
