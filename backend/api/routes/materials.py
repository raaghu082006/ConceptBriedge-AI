"""Multi-format study material analysis (.pdf, .ppt, .pptx, .png, .jpg, .jpeg, notes) and SQLite persistence."""

from __future__ import annotations

import base64
import hashlib
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from api.dependencies import (
    AuthenticatedContext,
    get_current_auth_context,
    get_db_path,
    require_owned_subject,
)
from database.subject_ops import (
    confirm_material_to_subject,
    find_duplicate_material_record,
    infer_pedagogy_for_subject,
)
from modules.multi_format_extractor import (
    MissingDependencyExtractionError,
    UnsupportedFormatError,
    extract_material_locally,
    is_libreoffice_available,
)
from modules.pdf_processor import (
    PDFProcessingError,
    PDFValidationError,
    chunk_text,
    is_tesseract_available,
)
from modules.rule_concept_extractor import analyze_material_locally
from utils.logger import log_event

router = APIRouter(tags=["Study Materials"])


class AnalyzeMaterialRequest(BaseModel):
    fileName: str = Field(default="study_notes.txt", max_length=255)
    mimeType: Optional[str] = "text/plain"
    base64Data: Optional[str] = None
    textContent: Optional[str] = None
    existingSubjectNames: list[str] = Field(default_factory=list)


class ConfirmMaterialRequest(BaseModel):
    targetMode: str = "new"
    existingSubjectId: Optional[str] = None
    customSubjectName: str = ""
    customCategory: str = "Independent Learning"
    customLevel: str = "Undergraduate"
    fileName: str = "study_notes.txt"
    fileHash: str = ""
    mimeType: str = "text/plain"
    extractedText: str = ""
    rawExcerpt: str = ""
    pageCount: int = 1
    totalChars: int = 0
    isScanned: bool = False
    base64Data: Optional[str] = None
    analysis: dict[str, Any] = Field(default_factory=dict)


def extract_and_analyze_local_material(
    *,
    file_name: str,
    mime_type: Optional[str],
    raw_bytes: Optional[bytes],
    text_content: Optional[str],
    existing_subject_names: list[str],
    max_size_bytes: int,
    max_pdf_pages: int,
    chunk_size: int,
    chunk_overlap: int,
) -> tuple[Any, str, list[dict[str, Any]], dict[str, Any]]:
    """Run local multi-format extraction, validation, chunking, and NLP analysis with zero LLM calls."""
    clean_name = (file_name or "study_notes.txt").strip() or "study_notes.txt"
    clean_mime = (mime_type or "").strip().lower()
    try:
        ext_res = extract_material_locally(
            file_name=clean_name,
            mime_type=clean_mime,
            raw_bytes=raw_bytes,
            text_content=text_content,
            max_size_bytes=max_size_bytes,
            max_pdf_pages=max_pdf_pages,
        )
    except UnsupportedFormatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingDependencyExtractionError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc
    except (PDFValidationError, PDFProcessingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    extracted_text = ext_res.cleaned_text
    if ext_res.status != "requires_ocr" and not extracted_text.strip():
        raise HTTPException(status_code=400, detail=f'No readable text could be extracted from "{clean_name}".')

    if raw_bytes is not None:
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
    else:
        file_hash = hashlib.sha256(extracted_text.encode("utf-8")).hexdigest()

    if ext_res.status == "requires_ocr":
        return ext_res, file_hash, [], {}

    analysis = analyze_material_locally(
        file_name=clean_name,
        extracted_text=extracted_text,
        pages=ext_res.pages,
        existing_subject_names=existing_subject_names,
        pedagogy_resolver=infer_pedagogy_for_subject,
    )
    analysis["sourceFormat"] = ext_res.source_format
    analysis["unitLabel"] = ext_res.unit_label

    chunk_objs = chunk_text(
        extracted_text,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
    )
    chunks_payload = [
        {
            "text_content": ch.text_content,
            "start_page": ch.start_page,
            "end_page": ch.end_page,
        }
        for ch in chunk_objs
    ]
    if not chunks_payload and extracted_text.strip():
        chunks_payload = [{"text_content": extracted_text.strip(), "start_page": 1, "end_page": 1}]

    return ext_res, file_hash, chunks_payload, analysis


@router.post("/api/materials/analyze", summary="Validate, extract, and locally analyze PDF/PPT/PPTX/Image/Notes")
@router.post("/api/analyze-material", include_in_schema=False)
def analyze_material(
    payload: AnalyzeMaterialRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
):
    """Run local multi-format text extraction (PyMuPDF, python-pptx, Tesseract OCR) and rule-based NLP."""
    file_name = (payload.fileName or "study_notes.txt").strip() or "study_notes.txt"
    mime_type = (payload.mimeType or "").strip().lower()
    raw_bytes: Optional[bytes] = None

    if payload.base64Data:
        try:
            raw_bytes = base64.b64decode(payload.base64Data, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 uploaded file payload.") from exc

    try:
        ext_res = extract_material_locally(
            file_name=file_name,
            mime_type=mime_type,
            raw_bytes=raw_bytes,
            text_content=payload.textContent,
            max_size_bytes=ctx.settings.max_upload_size_bytes,
            max_pdf_pages=ctx.settings.max_pdf_pages,
        )
    except UnsupportedFormatError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except MissingDependencyExtractionError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except (PDFValidationError, PDFProcessingError) as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if ext_res.status == "requires_ocr":
        msg = ext_res.error_detail or (
            f'Uploaded file "{ext_res.filename}" requires local OCR or contains no selectable text.'
        )
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST,
            content={
                "detail": msg,
                "error": msg,
                "extractionMeta": {
                    "pageCount": ext_res.page_count,
                    "totalChars": len(ext_res.cleaned_text),
                    "isScanned": True,
                    "requiresOcr": True,
                    "sourceFormat": ext_res.source_format,
                    "unitLabel": ext_res.unit_label,
                    "ocrAvailable": ext_res.ocr_available,
                    "libreOfficeAvailable": ext_res.libreoffice_available,
                    "extractionEngineStatus": "Local PDF Extraction Active",
                },
            },
        )

    extracted_text = ext_res.cleaned_text
    if raw_bytes is not None:
        file_hash = hashlib.sha256(raw_bytes).hexdigest()
    else:
        file_hash = hashlib.sha256(extracted_text.encode("utf-8")).hexdigest()

    duplicate_warning = find_duplicate_material_record(
        ctx.student_id, file_hash, db_path=db_path
    )
    analysis = analyze_material_locally(
        file_name=file_name,
        extracted_text=extracted_text,
        pages=ext_res.pages,
        existing_subject_names=payload.existingSubjectNames,
        pedagogy_resolver=infer_pedagogy_for_subject,
    )
    analysis["sourceFormat"] = ext_res.source_format
    analysis["unitLabel"] = ext_res.unit_label

    engine_status = (
        "Local PDF Extraction Active"
        if ext_res.source_format in {"pdf", "text"}
        else f"Local {ext_res.source_format.upper()} Extraction Active"
    )

    log_event(
        f"Local material analysis completed for file={file_name} (format={ext_res.source_format}, "
        f"units={ext_res.page_count}, concepts={len(analysis.get('concepts', []))})",
        logger_name="materials",
    )

    return {
        "analysis": analysis,
        "extractionMeta": {
            "fileName": file_name,
            "mimeType": ext_res.mime_type,
            "sourceFormat": ext_res.source_format,
            "unitLabel": ext_res.unit_label,
            "fileHash": file_hash,
            "pageCount": ext_res.page_count,
            "totalChars": len(extracted_text),
            "isScanned": False,
            "requiresOcr": False,
            "ocrAvailable": is_tesseract_available(),
            "libreOfficeAvailable": is_libreoffice_available(),
            "warnings": ext_res.warnings,
            "extractionEngineStatus": engine_status,
            "excerpt": extracted_text[:600],
            "extractedText": extracted_text,
            "duplicateWarning": duplicate_warning,
        },
    }


@router.post(
    "/api/materials/confirm",
    status_code=status.HTTP_201_CREATED,
    summary="Save locally analyzed study material, chunks, chapters, and concepts",
)
def confirm_material(
    payload: ConfirmMaterialRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    if not isinstance(payload.analysis, dict) or not payload.analysis:
        raise HTTPException(status_code=400, detail="Analyzed material payload is required.")

    existing_sid: Optional[int] = None
    if payload.targetMode == "existing":
        if not payload.existingSubjectId:
            raise HTTPException(status_code=400, detail="existingSubjectId is required.")
        existing_sid = require_owned_subject(
            payload.existingSubjectId, ctx.student_id, db_path=db_path
        )

    raw_bytes: Optional[bytes] = None
    if payload.base64Data:
        try:
            raw_bytes = base64.b64decode(payload.base64Data, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 uploaded file payload.") from exc

    full_text = (payload.extractedText or payload.rawExcerpt or "").strip()
    if not full_text:
        full_text = str(payload.analysis.get("documentSummary") or "Study notes").strip()

    chunk_objs = chunk_text(
        full_text,
        chunk_size=ctx.settings.default_chunk_size,
        chunk_overlap=ctx.settings.default_chunk_overlap,
    )
    chunks_payload = [
        {
            "text_content": ch.text_content,
            "start_page": ch.start_page,
            "end_page": ch.end_page,
        }
        for ch in chunk_objs
    ]
    if not chunks_payload and full_text:
        chunks_payload = [{"text_content": full_text, "start_page": 1, "end_page": 1}]

    saved_subject, _, _ = confirm_material_to_subject(
        ctx.student_id,
        target_mode=payload.targetMode,
        existing_subject_id=existing_sid,
        custom_subject_name=payload.customSubjectName,
        custom_category=payload.customCategory,
        custom_level=payload.customLevel,
        file_name=payload.fileName,
        file_hash=payload.fileHash,
        mime_type=payload.mimeType,
        extracted_text=full_text,
        raw_excerpt=payload.rawExcerpt or full_text[:600],
        page_count=payload.pageCount,
        chunks=chunks_payload,
        analysis=payload.analysis,
        raw_bytes=raw_bytes,
        upload_dir=ctx.settings.upload_dir,
        db_path=db_path,
    )

    return {"subject": saved_subject}
