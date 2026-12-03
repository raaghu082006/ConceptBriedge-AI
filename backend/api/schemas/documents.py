"""Document upload, inspection, and processing schemas."""

from __future__ import annotations

from typing import Any, Optional

from pydantic import BaseModel, Field


class DocumentSummary(BaseModel):
    id: int
    student_id: int
    filename: str
    file_size: int
    page_count: int
    processed_page_count: int = 0
    empty_page_count: int = 0
    extraction_status: str
    concept_extraction_status: str = "not_extracted"
    pdf_title: Optional[str] = None
    pdf_author: Optional[str] = None
    created_at: str


class DocumentUploadResponse(BaseModel):
    document_id: int
    filename: str
    file_size: int
    page_count: int
    processed_page_count: int
    chunk_count: int
    status: str
    warnings: list[str] = Field(default_factory=list)


class DocumentDetailResponse(DocumentSummary):
    warnings: list[str] = Field(default_factory=list)
    chunks_count: int = 0
    embedded_chunks_count: int = 0
    chunks: list[dict[str, Any]] = Field(default_factory=list)


class DocumentProcessRequest(BaseModel):
    extract_concepts: bool = True
    index_embeddings: bool = False


class DocumentProcessResponse(BaseModel):
    document_id: int
    concept_extraction_status: Optional[str] = None
    concepts_saved: int = 0
    concepts_rejected: int = 0
    embedding_total_chunks: int = 0
    embedding_newly_indexed: int = 0
    embedding_skipped_existing: int = 0
    embedding_failed_chunks: int = 0
    warnings: list[str] = Field(default_factory=list)
