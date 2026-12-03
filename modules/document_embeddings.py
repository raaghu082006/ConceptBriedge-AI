"""Incremental, student-scoped chunk embedding generation and SQLite backfill."""

from __future__ import annotations

import hashlib
import logging
import math
from pathlib import Path
from typing import Any, Callable, Optional

from pydantic import BaseModel, Field

from config.settings import get_settings
from database.db import DatabaseError
from database.operations import (
    count_student_embedding_status,
    get_document,
    get_document_chunks,
    get_student_chunk_embeddings,
    get_student_documents,
    upsert_chunk_embeddings,
)
from modules.ai_engine import AIEngineError, GeminiAIEngine
from utils.logger import log_event, redact_sensitive_data


class EmbeddingError(Exception):
    """Raised when embedding validation, ownership, or generation fails."""


class EmbeddingBackfillReport(BaseModel):
    """Summary report for explicit student/document embedding indexing."""

    student_id: int
    document_id: Optional[int] = None
    embedding_model: str
    total_chunks: int = 0
    skipped_existing: int = 0
    newly_embedded: int = 0
    failed_chunks: int = 0
    errors: list[str] = Field(default_factory=list)


def compute_text_hash(text: str) -> str:
    """Return deterministic SHA-256 hash of chunk text to detect unchanged content."""
    normalized = " ".join((text or "").split())
    return hashlib.sha256(normalized.encode("utf-8")).hexdigest()


def is_valid_embedding_vector(vector: Any, *, expected_dim: Optional[int] = None) -> bool:
    """Validate that an embedding vector contains finite floats and optional expected length."""
    if not isinstance(vector, list) or not vector:
        return False
    if expected_dim is not None and len(vector) != expected_dim:
        return False
    for val in vector:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            return False
        if not math.isfinite(float(val)):
            return False
    return True


def cosine_similarity(vec_a: list[float], vec_b: list[float]) -> float:
    """Compute cosine similarity safely between two equal-length float vectors."""
    if not vec_a or not vec_b or len(vec_a) != len(vec_b):
        return 0.0
    dot = 0.0
    norm_a = 0.0
    norm_b = 0.0
    for a, b in zip(vec_a, vec_b):
        fa = float(a)
        fb = float(b)
        if not (math.isfinite(fa) and math.isfinite(fb)):
            return 0.0
        dot += fa * fb
        norm_a += fa * fa
        norm_b += fb * fb
    if norm_a <= 0.0 or norm_b <= 0.0:
        return 0.0
    sim = dot / (math.sqrt(norm_a) * math.sqrt(norm_b))
    return max(-1.0, min(1.0, sim))


def generate_and_store_chunk_embeddings(
    student_id: int,
    *,
    document_id: Optional[int] = None,
    batch_size: Optional[int] = None,
    ai_engine: Optional[GeminiAIEngine] = None,
    raise_on_error: bool = False,
    progress_callback: Optional[Callable[[int, int], None]] = None,
    db_path: Optional[Path | str] = None,
) -> EmbeddingBackfillReport:
    """Incrementally embed missing or changed chunks strictly owned by ``student_id``."""
    if isinstance(student_id, bool) or not isinstance(student_id, int) or student_id <= 0:
        raise EmbeddingError("student_id must be a positive integer.")

    student_docs = get_student_documents(student_id, db_path=db_path)
    docs_by_id = {int(d["id"]): d for d in student_docs}

    if document_id is not None:
        if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id <= 0:
            raise EmbeddingError("document_id must be a positive integer.")
        if document_id not in docs_by_id:
            existing = get_document(document_id, db_path=db_path)
            if existing is None:
                raise EmbeddingError(f"Document {document_id} was not found.")
            raise EmbeddingError(
                f"Access denied: Document {document_id} does not belong to student {student_id}."
            )
        target_docs = [docs_by_id[document_id]]
    else:
        target_docs = student_docs

    settings = get_settings()
    engine = ai_engine or GeminiAIEngine(settings=settings)
    model_name = engine.embedding_model_name
    resolved_batch = batch_size or getattr(settings, "embedding_batch_size", 16)
    if resolved_batch <= 0:
        raise EmbeddingError("batch_size must be positive.")

    all_chunks: list[dict[str, Any]] = []
    for doc in target_docs:
        doc_chunks = get_document_chunks(int(doc["id"]), db_path=db_path)
        all_chunks.extend(doc_chunks)

    if not all_chunks:
        return EmbeddingBackfillReport(
            student_id=student_id,
            document_id=document_id,
            embedding_model=model_name,
        )

    existing_rows = get_student_chunk_embeddings(
        student_id,
        document_id=document_id,
        db_path=db_path,
    )
    existing_by_cid = {int(r["chunk_db_id"]): r for r in existing_rows}

    pending_chunks: list[tuple[dict[str, Any], str]] = []
    skipped = 0
    for chunk in all_chunks:
        cid = int(chunk["id"])
        text = str(chunk.get("text_content") or "")
        c_hash = compute_text_hash(text)
        prev = existing_by_cid.get(cid)
        if (
            prev is not None
            and prev.get("content_hash") == c_hash
            and prev.get("embedding_model") == model_name
            and is_valid_embedding_vector(prev.get("embedding"))
        ):
            skipped += 1
        else:
            pending_chunks.append((chunk, c_hash))

    newly_embedded = 0
    failed = 0
    errors: list[str] = []
    total_pending = len(pending_chunks)

    for start_idx in range(0, total_pending, resolved_batch):
        batch = pending_chunks[start_idx : start_idx + resolved_batch]
        texts = [str(item[0]["text_content"]) for item in batch]
        try:
            vectors = engine.embed_texts(texts, model=model_name, task_type="RETRIEVAL_DOCUMENT")
            records_to_save: list[dict[str, Any]] = []
            for (chunk_row, c_hash), vec in zip(batch, vectors):
                if not is_valid_embedding_vector(vec):
                    raise EmbeddingError(
                        f"Invalid embedding vector returned for chunk_id={chunk_row['id']}."
                    )
                records_to_save.append(
                    {
                        "chunk_id": int(chunk_row["id"]),
                        "document_id": int(chunk_row["document_id"]),
                        "embedding_model": model_name,
                        "content_hash": c_hash,
                        "embedding": vec,
                    }
                )
            saved_count = upsert_chunk_embeddings(student_id, records_to_save, db_path=db_path)
            newly_embedded += saved_count
        except (AIEngineError, EmbeddingError, DatabaseError, ValueError) as exc:
            safe_msg = redact_sensitive_data(str(exc))
            log_event(
                f"Chunk embedding batch failed for student_id={student_id} (document_id={document_id}): {safe_msg}",
                level=logging.WARNING,
                logger_name="document_embeddings",
            )
            if raise_on_error:
                raise EmbeddingError(safe_msg) from exc
            failed += len(batch)
            errors.append(safe_msg)

        if progress_callback is not None:
            progress_callback(min(start_idx + len(batch), total_pending), total_pending)

    log_event(
        f"Embedding backfill completed for student_id={student_id}: total={len(all_chunks)}, "
        f"skipped={skipped}, embedded={newly_embedded}, failed={failed}.",
        logger_name="document_embeddings",
    )
    return EmbeddingBackfillReport(
        student_id=student_id,
        document_id=document_id,
        embedding_model=model_name,
        total_chunks=len(all_chunks),
        skipped_existing=skipped,
        newly_embedded=newly_embedded,
        failed_chunks=failed,
        errors=errors,
    )


def get_embedding_coverage(
    student_id: int,
    *,
    document_id: Optional[int] = None,
    embedding_model: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, int]:
    """Return total vs indexed chunks for a student cleanly."""
    resolved_model = embedding_model or get_settings().embedding_model
    return count_student_embedding_status(
        student_id,
        document_id=document_id,
        embedding_model=resolved_model,
        db_path=db_path,
    )
