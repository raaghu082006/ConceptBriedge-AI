"""Subject, chapter, concept graph, and auto-schedule routes for React workspace."""

from __future__ import annotations

import base64
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from api.dependencies import (
    AuthenticatedContext,
    get_current_auth_context,
    get_db_path,
    require_owned_subject,
)
from api.routes.materials import extract_and_analyze_local_material
from database.db import DatabaseValidationError, RecordNotFoundError
from database.subject_ops import (
    add_concept_to_subject_record,
    apply_auto_schedule_updates_record,
    create_subject_record,
    delete_material_record,
    delete_subject_record,
    get_material_detail_record,
    get_material_reprocess_source,
    get_subject_for_student,
    list_subjects_for_student,
    mark_material_reprocess_failed,
    replace_material_record,
    reprocess_material_record,
    reschedule_concept_revision_record,
    update_concept_progress_record,
    update_subject_record,
)

router = APIRouter(tags=["Subjects & Concepts"])


class SubjectCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=160)
    category: Optional[str] = "Independent Learning"
    level: Optional[str] = "Undergraduate"
    description: Optional[str] = ""
    pedagogyFocus: Optional[str] = None


class SubjectUpdateRequest(BaseModel):
    name: Optional[str] = None
    category: Optional[str] = None
    level: Optional[str] = None
    description: Optional[str] = None


class ConceptCreateRequest(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    topic: Optional[str] = "Core Topic"
    summary: Optional[str] = ""
    difficulty: str = "intermediate"
    prerequisites: list[str] = Field(default_factory=list)


class ConceptProgressPatchRequest(BaseModel):
    mastery: int = Field(ge=0, le=100)
    status: str = "in_progress"
    lastReviewedAt: Optional[str] = None
    nextRevisionAt: Optional[str] = None
    incrementPractice: bool = False
    action: Optional[str] = "studied"
    note: Optional[str] = ""


class RescheduleRevisionRequest(BaseModel):
    subjectId: str
    conceptId: str
    nextRevisionAt: str
    note: Optional[str] = ""


class AutoScheduleUpdateItem(BaseModel):
    subjectId: str
    conceptId: str
    nextRevisionAt: str


class AutoScheduleRequest(BaseModel):
    updates: list[AutoScheduleUpdateItem] = Field(default_factory=list)


@router.get("/api/subjects", summary="List all subjects for the authenticated student")
def list_subjects(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    return {"subjects": list_subjects_for_student(ctx.student_id, db_path=db_path)}


@router.post(
    "/api/subjects",
    status_code=status.HTTP_201_CREATED,
    summary="Create a new study subject",
)
def create_subject(
    payload: SubjectCreateRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    try:
        subject = create_subject_record(
            ctx.student_id,
            name=payload.name,
            category=payload.category,
            level=payload.level,
            description=payload.description,
            pedagogy_focus=payload.pedagogyFocus,
            db_path=db_path,
        )
    except DatabaseValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"subject": subject}


@router.patch("/api/subjects/{subject_id}", summary="Update an owned subject's metadata")
def update_subject(
    subject_id: str,
    payload: SubjectUpdateRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    subject = update_subject_record(
        ctx.student_id,
        sid,
        name=payload.name,
        category=payload.category,
        level=payload.level,
        description=payload.description,
        db_path=db_path,
    )
    return {"subject": subject}


@router.delete("/api/subjects/{subject_id}", summary="Delete an owned subject and its workspace items")
def delete_subject(
    subject_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    delete_subject_record(ctx.student_id, sid, db_path=db_path)
    return {"ok": True, "success": True, "message": f"Subject {sid} deleted successfully."}


class ReplaceMaterialRequest(BaseModel):
    fileName: str = Field(default="replacement.pdf", max_length=255)
    mimeType: Optional[str] = "application/pdf"
    base64Data: Optional[str] = None
    textContent: Optional[str] = None


@router.get("/api/subjects/{subject_id}/materials", summary="List materials belonging to an owned subject")
def list_subject_materials(
    subject_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    subject = get_subject_for_student(ctx.student_id, sid, db_path=db_path)
    if subject is None:
        raise HTTPException(status_code=404, detail="Subject not found.")
    return {"materials": subject["materials"]}


@router.get(
    "/api/subjects/{subject_id}/materials/{material_id}",
    summary="Inspect an uploaded material's extracted text, metadata, and document-scoped concepts",
)
def get_subject_material_detail(
    subject_id: str,
    material_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    try:
        mid = int(material_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Material not found.") from exc
    try:
        detail = get_material_detail_record(ctx.student_id, sid, mid, db_path=db_path)
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"material": detail}


@router.post(
    "/api/subjects/{subject_id}/materials/{material_id}/replace",
    summary="Replace an uploaded material while preserving the old document if extraction fails",
)
def replace_subject_material(
    subject_id: str,
    material_id: str,
    payload: ReplaceMaterialRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    try:
        mid = int(material_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Material not found.") from exc

    subject = get_subject_for_student(ctx.student_id, sid, db_path=db_path)
    if subject is None:
        raise HTTPException(status_code=404, detail="Subject not found.")
    if not any(str(m.get("id")) == str(mid) for m in (subject.get("materials") or [])):
        raise HTTPException(status_code=404, detail=f"Material {mid} not found in subject {sid}.")

    raw_bytes: Optional[bytes] = None
    if payload.base64Data:
        try:
            raw_bytes = base64.b64decode(payload.base64Data, validate=True)
        except Exception as exc:
            raise HTTPException(status_code=400, detail="Invalid base64 replacement file payload.") from exc
    if raw_bytes is None and not (payload.textContent or "").strip():
        raise HTTPException(status_code=400, detail="Replacement file data or text content is required.")

    ext_res, file_hash, chunks_payload, analysis = extract_and_analyze_local_material(
        file_name=payload.fileName,
        mime_type=payload.mimeType,
        raw_bytes=raw_bytes,
        text_content=payload.textContent,
        existing_subject_names=[str(subject.get("name") or "")],
        max_size_bytes=ctx.settings.max_upload_size_bytes,
        max_pdf_pages=ctx.settings.max_pdf_pages,
        chunk_size=ctx.settings.default_chunk_size,
        chunk_overlap=ctx.settings.default_chunk_overlap,
    )
    if ext_res.status == "requires_ocr":
        msg = ext_res.error_detail or (
            f'Replacement file "{ext_res.filename}" requires local OCR or contains no selectable text.'
        )
        raise HTTPException(status_code=400, detail=msg)

    try:
        updated_subject = replace_material_record(
            ctx.student_id,
            sid,
            mid,
            file_name=payload.fileName,
            file_hash=file_hash,
            mime_type=ext_res.mime_type,
            extracted_text=ext_res.cleaned_text,
            page_count=ext_res.page_count,
            chunks=chunks_payload,
            analysis=analysis,
            raw_bytes=raw_bytes,
            upload_dir=ctx.settings.upload_dir,
            db_path=db_path,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "subject": updated_subject}


@router.post(
    "/api/subjects/{subject_id}/materials/{material_id}/reprocess",
    summary="Reprocess an uploaded material locally from its stored file or extracted text",
)
def reprocess_subject_material(
    subject_id: str,
    material_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    try:
        mid = int(material_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Material not found.") from exc

    try:
        source = get_material_reprocess_source(ctx.student_id, sid, mid, db_path=db_path)
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    raw_bytes: Optional[bytes] = None
    text_fallback: Optional[str] = None
    file_name = source["fileName"]
    mime_type = source["mimeType"]

    file_path = Path(source["filePath"]) if source["filePath"] else None
    if file_path is not None and file_path.is_file():
        raw_bytes = file_path.read_bytes()
    elif source["storedText"]:
        text_fallback = source["storedText"]
        file_name = f"{file_name}.txt" if not file_name.lower().endswith(".txt") else file_name
        mime_type = "text/plain"
    else:
        err_msg = (
            f'Stored source file for "{file_name}" is missing on disk and no extracted text is available. '
            "Use Replace PDF to re-upload the document."
        )
        mark_material_reprocess_failed(ctx.student_id, sid, mid, error_message=err_msg, db_path=db_path)
        raise HTTPException(status_code=422, detail=err_msg)

    try:
        ext_res, _file_hash, chunks_payload, analysis = extract_and_analyze_local_material(
            file_name=file_name,
            mime_type=mime_type,
            raw_bytes=raw_bytes,
            text_content=text_fallback,
            existing_subject_names=[source["subjectName"]],
            max_size_bytes=ctx.settings.max_upload_size_bytes,
            max_pdf_pages=ctx.settings.max_pdf_pages,
            chunk_size=ctx.settings.default_chunk_size,
            chunk_overlap=ctx.settings.default_chunk_overlap,
        )
        if ext_res.status == "requires_ocr":
            msg = ext_res.error_detail or (
                f'Document "{file_name}" requires local OCR or contains no selectable text.'
            )
            raise HTTPException(status_code=422, detail=msg)
    except HTTPException as exc:
        mark_material_reprocess_failed(
            ctx.student_id, sid, mid, error_message=str(exc.detail), db_path=db_path
        )
        raise

    updated_subject = reprocess_material_record(
        ctx.student_id,
        sid,
        mid,
        extracted_text=ext_res.cleaned_text,
        page_count=ext_res.page_count,
        chunks=chunks_payload,
        analysis=analysis,
        db_path=db_path,
    )
    return {"ok": True, "subject": updated_subject}


@router.delete(
    "/api/subjects/{subject_id}/materials/{material_id}",
    summary="Delete an uploaded material inside an owned subject",
)
def delete_subject_material(
    subject_id: str,
    material_id: str,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    try:
        mid = int(material_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Material not found.") from exc
    try:
        updated_subject = delete_material_record(
            ctx.student_id, sid, mid, db_path=db_path
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"ok": True, "subject": updated_subject}


@router.post(
    "/api/subjects/{subject_id}/concepts",
    status_code=status.HTTP_201_CREATED,
    summary="Add a concept node to an owned subject",
)
def add_concept(
    subject_id: str,
    payload: ConceptCreateRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    try:
        concept, subject = add_concept_to_subject_record(
            ctx.student_id,
            sid,
            name=payload.name,
            topic=payload.topic,
            summary=payload.summary,
            difficulty=payload.difficulty,
            prerequisites=payload.prerequisites,
            db_path=db_path,
        )
    except DatabaseValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"concept": concept, "subject": subject}


@router.patch(
    "/api/subjects/{subject_id}/concepts/{concept_id}",
    summary="Update concept mastery, status, practice count, or revision schedule",
)
def update_concept_progress(
    subject_id: str,
    concept_id: str,
    payload: ConceptProgressPatchRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(subject_id, ctx.student_id, db_path=db_path)
    try:
        cid = int(concept_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Concept not found.") from exc
    try:
        concept, subject = update_concept_progress_record(
            ctx.student_id,
            sid,
            cid,
            mastery=payload.mastery,
            status=payload.status,
            last_reviewed_at=payload.lastReviewedAt,
            next_revision_at=payload.nextRevisionAt,
            increment_practice=payload.incrementPractice,
            action=payload.action or "studied",
            note=payload.note or "",
            db_path=db_path,
        )
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {"concept": concept, "subject": subject}


@router.post("/api/revision/reschedule", summary="Reschedule a single concept's next revision date")
def reschedule_revision(
    payload: RescheduleRevisionRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    sid = require_owned_subject(payload.subjectId, ctx.student_id, db_path=db_path)
    try:
        cid = int(payload.conceptId)
    except (TypeError, ValueError) as exc:
        raise HTTPException(status_code=404, detail="Concept not found.") from exc
    try:
        concept, subject = reschedule_concept_revision_record(
            ctx.student_id,
            sid,
            cid,
            payload.nextRevisionAt,
            note=payload.note or "",
            db_path=db_path,
        )
    except (RecordNotFoundError, DatabaseValidationError) as exc:
        raise HTTPException(status_code=400 if isinstance(exc, DatabaseValidationError) else 404, detail=str(exc)) from exc
    return {"concept": concept, "subject": subject}


@router.post("/api/revision/auto-schedule", summary="Persist smart revision schedule dates")
def apply_auto_schedule(
    payload: AutoScheduleRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict[str, Any]:
    applied = apply_auto_schedule_updates_record(
        ctx.student_id,
        [item.model_dump() for item in payload.updates],
        db_path=db_path,
    )
    return {"ok": True, "count": applied}
