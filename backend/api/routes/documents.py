"""Document upload, inspection, deletion, and concept/embedding processing routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile, status

from api.dependencies import (
    AuthenticatedContext,
    get_ai_engine,
    get_current_auth_context,
    get_db_path,
    require_owned_document,
)
from api.schemas.common import APIMessageResponse
from api.schemas.documents import (
    DocumentDetailResponse,
    DocumentProcessRequest,
    DocumentProcessResponse,
    DocumentSummary,
    DocumentUploadResponse,
)
from database.operations import delete_document, get_student_documents
from modules.ai_engine import GeminiAIEngine
from modules.concept_extractor import extract_concepts_from_document
from modules.document_embeddings import (
    generate_and_store_chunk_embeddings,
    get_embedding_coverage,
)
from modules.pdf_processor import (
    PDFValidationError,
    get_document_content,
    save_processed_document,
)

router = APIRouter(prefix="/api/documents", tags=["Documents"])

_ALLOWED_PDF_MIMES = frozenset({"application/pdf", "application/x-pdf", "application/octet-stream", ""})


@router.post(
    "/upload",
    response_model=DocumentUploadResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Upload and chunk a PDF study material",
)
async def upload_document(
    file: UploadFile = File(...),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> DocumentUploadResponse:
    """Validate, extract pages/chunks, and save a PDF owned by the authenticated student."""
    filename = (file.filename or "").strip()
    if not filename.lower().endswith(".pdf"):
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Only PDF files (.pdf) are supported.",
        )
    content_type = (file.content_type or "").lower().split(";")[0].strip()
    if content_type not in _ALLOWED_PDF_MIMES:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"Unsupported MIME type '{content_type}'. Expected application/pdf.",
        )

    max_bytes = ctx.settings.max_upload_size_bytes
    file_bytes = await file.read(max_bytes + 1)
    if len(file_bytes) > max_bytes:
        raise HTTPException(
            status_code=status.HTTP_413_CONTENT_TOO_LARGE,
            detail=f"Uploaded file exceeds maximum allowed size ({ctx.settings.max_upload_size_mb} MB).",
        )
    if not file_bytes:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Uploaded file is empty.",
        )

    try:
        report = save_processed_document(
            ctx.student_id,
            file_bytes,
            filename=filename,
            upload_dir=ctx.settings.upload_dir,
            max_size_bytes=max_bytes,
            max_pages=ctx.settings.max_pdf_pages,
            db_path=db_path,
        )
    except PDFValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    return DocumentUploadResponse(
        document_id=int(report.document_id or 0),
        filename=report.original_filename,
        file_size=report.file_size,
        page_count=report.page_count,
        processed_page_count=report.processed_page_count,
        chunk_count=report.chunk_count,
        status=report.status,
        warnings=report.warnings,
    )


@router.get(
    "",
    response_model=list[DocumentSummary],
    summary="List uploaded documents for the authenticated student",
)
def list_documents(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> list[DocumentSummary]:
    """List only documents owned by the authenticated student."""
    docs = get_student_documents(ctx.student_id, db_path=db_path)
    return [DocumentSummary(**d) for d in docs]


@router.get(
    "/{document_id}",
    response_model=DocumentDetailResponse,
    summary="Get document details and chunks",
)
def get_document_detail(
    document_id: int,
    include_chunks: bool = True,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> DocumentDetailResponse:
    """Return metadata, chunks, and embedding index status for an owned document."""
    require_owned_document(document_id, ctx.student_id, db_path=db_path)
    content = get_document_content(document_id, include_chunks=include_chunks, db_path=db_path)
    if content is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Document not found.")

    cov = get_embedding_coverage(
        ctx.student_id,
        document_id=document_id,
        embedding_model=ctx.settings.embedding_model,
        db_path=db_path,
    )
    chunks = content.get("chunks") or []
    return DocumentDetailResponse(
        id=int(content["id"]),
        student_id=int(content["student_id"]),
        filename=str(content["filename"]),
        file_size=int(content["file_size"]),
        page_count=int(content["page_count"]),
        processed_page_count=int(content.get("processed_page_count") or 0),
        empty_page_count=int(content.get("empty_page_count") or 0),
        extraction_status=str(content["extraction_status"]),
        concept_extraction_status=str(content.get("concept_extraction_status") or "not_extracted"),
        pdf_title=content.get("pdf_title"),
        pdf_author=content.get("pdf_author"),
        created_at=str(content["created_at"]),
        warnings=list(content.get("warnings") or []),
        chunks_count=cov["total_chunks"],
        embedded_chunks_count=cov["embedded_chunks"],
        chunks=chunks,
    )


@router.delete(
    "/{document_id}",
    response_model=APIMessageResponse,
    summary="Delete an owned uploaded document",
)
def delete_owned_document(
    document_id: int,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> APIMessageResponse:
    """Safely delete an owned document and clean up disk file + cascading embeddings."""
    require_owned_document(document_id, ctx.student_id, db_path=db_path)
    delete_document(document_id, remove_file=True, db_path=db_path)
    return APIMessageResponse(message=f"Document {document_id} deleted successfully.")


@router.post(
    "/{document_id}/process",
    response_model=DocumentProcessResponse,
    summary="Extract concepts and/or index semantic embeddings for an owned document",
)
def process_owned_document(
    document_id: int,
    payload: DocumentProcessRequest = DocumentProcessRequest(),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> DocumentProcessResponse:
    """Run Gemini concept extraction and/or incremental chunk embedding indexing on a document."""
    require_owned_document(document_id, ctx.student_id, db_path=db_path)

    warnings: list[str] = []
    concept_status: str | None = None
    concepts_saved = 0
    concepts_rejected = 0

    if payload.extract_concepts:
        ext_report = extract_concepts_from_document(
            document_id,
            ai_engine=ai_engine,
            settings=ctx.settings,
            db_path=db_path,
        )
        concept_status = ext_report.status
        concepts_saved = ext_report.accepted_count
        concepts_rejected = ext_report.rejected_count
        warnings.extend(ext_report.warnings)

    emb_total = 0
    emb_new = 0
    emb_skip = 0
    emb_fail = 0
    if payload.index_embeddings:
        emb_report = generate_and_store_chunk_embeddings(
            ctx.student_id,
            document_id=document_id,
            ai_engine=ai_engine,
            raise_on_error=False,
            db_path=db_path,
        )
        emb_total = emb_report.total_chunks
        emb_new = emb_report.newly_embedded
        emb_skip = emb_report.skipped_existing
        emb_fail = emb_report.failed_chunks
        warnings.extend(emb_report.errors)

    return DocumentProcessResponse(
        document_id=document_id,
        concept_extraction_status=concept_status,
        concepts_saved=concepts_saved,
        concepts_rejected=concepts_rejected,
        embedding_total_chunks=emb_total,
        embedding_newly_indexed=emb_new,
        embedding_skipped_existing=emb_skip,
        embedding_failed_chunks=emb_fail,
        warnings=warnings,
    )
