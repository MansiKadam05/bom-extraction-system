"""Pydantic response models.  Row dictionaries are intentionally free-form: their keys are the
column headings found on each drawing (dynamic), so they can never be a fixed schema."""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from pydantic import BaseModel, ConfigDict, Field


class PageInfo(BaseModel):
    page: int
    mode: str = Field(description="'text' (embedded text) or 'ocr' (scanned page)")
    word_count: int
    width_pt: float
    height_pt: float
    drawing_number: Optional[str] = None


class DocumentInfo(BaseModel):
    page_count: int
    pages: List[PageInfo]
    pdf_backend: str
    ocr_used: bool
    processing_seconds: float


class ColumnInfo(BaseModel):
    model_config = ConfigDict(extra="allow")
    key: str
    original_heading: str
    standard_field: bool
    unit: Optional[str] = None


class RowMeta(BaseModel):
    row_index: int
    page: int
    confidence: float
    needs_review: bool
    warnings: List[str] = []


class BomTable(BaseModel):
    table_id: int
    page: int
    title: Optional[str] = None
    extraction_method: str
    layout: str
    confidence: float
    columns: List[ColumnInfo]
    rows: List[Dict[str, Any]]
    row_meta: List[RowMeta]
    summary: Dict[str, Any]
    warnings: List[str]


class ExtractionResult(BaseModel):
    schema_version: str
    source_file: str
    drawing_metadata: Dict[str, str]
    document_info: DocumentInfo
    bom_tables: List[BomTable]
    summary: Dict[str, Any]
    warnings: List[str]


class HealthResponse(BaseModel):
    status: str
    service: str = "document-service"
    pdf_backend: str
    ocr_available: bool
    max_file_mb: int
