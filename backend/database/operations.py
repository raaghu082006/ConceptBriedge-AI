"""Reusable, Streamlit-independent SQLite operations for ConceptBridge AI."""

from __future__ import annotations

import json
import math
import sqlite3
from pathlib import Path
from typing import Any, Optional

from database.db import (
    DatabaseError,
    DatabaseIntegrityError,
    DatabaseValidationError,
    DuplicateRecordError,
    RecordNotFoundError,
    ensure_database_initialized,
    get_db_connection,
    transaction,
)
from utils.logger import log_database_error

VALID_EXTRACTION_STATUSES = frozenset(
    {"pending", "uploaded", "processing", "completed", "failed", "requires_ocr"}
)
VALID_CONCEPT_EXTRACTION_STATUSES = frozenset(
    {"not_extracted", "processing", "completed", "failed", "requires_ocr"}
)
VALID_DIFFICULTIES = frozenset(
    {"beginner", "easy", "intermediate", "medium", "hard", "advanced"}
)
VALID_QUIZ_DIFFICULTIES = VALID_DIFFICULTIES | {"mixed"}
VALID_QUIZ_STATUSES = frozenset({"draft", "ready", "partial", "archived"})
VALID_QUESTION_TYPES = frozenset({"mcq", "true_false", "short_answer", "fill_blank"})
VALID_ATTEMPT_STATUSES = frozenset({"in_progress", "submitted", "abandoned"})
VALID_MASTERY_STATUSES = frozenset(
    {"not_started", "weak", "needs_review", "developing", "proficient", "mastered"}
)
VALID_PRIORITIES = frozenset({"low", "medium", "high", "critical"})
VALID_COMPLETION_STATUSES = frozenset({"pending", "in_progress", "completed", "skipped"})
VALID_ACTIVITY_TYPES = frozenset(
    {"quiz", "practice", "study_activity", "explanation", "assessment"}
)
VALID_STUDY_PLAN_STATUSES = frozenset({"active", "completed", "archived"})
VALID_STUDY_INTENSITIES = frozenset({"Light", "Balanced", "Intensive"})
VALID_STUDY_ACTIVITY_TYPES = frozenset(
    {
        "concept_review",
        "adaptive_explanation",
        "practice_drill",
        "quiz_check",
        "revision",
        "progress_review",
        "starter_study",
        "study",
    }
)
VALID_CHAT_CONVERSATION_STATUSES = frozenset({"active", "archived"})
VALID_CHAT_ROLES = frozenset({"user", "assistant", "system"})


# ---------------------------------------------------------------------------
# Internal validation & serialization helpers
# ---------------------------------------------------------------------------


def _require_positive_int(value: Any, field_name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise DatabaseValidationError(f"{field_name} must be a positive integer.")
    return value


def _require_non_empty_str(value: Any, field_name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DatabaseValidationError(f"{field_name} must be a non-empty string.")
    return value.strip()


def _normalize_optional_email(email: Optional[str]) -> Optional[str]:
    if email is None:
        return None
    if not isinstance(email, str):
        raise DatabaseValidationError("email must be a string or None.")
    cleaned = email.strip().lower()
    if not cleaned:
        return None
    if "@" not in cleaned or "." not in cleaned.split("@")[-1]:
        raise DatabaseValidationError(f"Invalid email format: {email!r}")
    return cleaned


def _validate_choice(value: str, allowed: frozenset[str], field_name: str) -> str:
    if not isinstance(value, str) or value not in allowed:
        raise DatabaseValidationError(
            f"Invalid {field_name}: {value!r}. Allowed: {sorted(allowed)}"
        )
    return value


def _validate_accuracy(value: Optional[float], *, allow_none: bool = False) -> Optional[float]:
    if value is None:
        if allow_none:
            return None
        raise DatabaseValidationError("accuracy cannot be None.")
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DatabaseValidationError("accuracy must be a numeric value.")
    numeric = float(value)
    if math.isnan(numeric) or math.isinf(numeric) or numeric < 0.0 or numeric > 100.0:
        raise DatabaseValidationError(
            f"accuracy must be between 0.0 and 100.0 (got {value!r})."
        )
    return round(numeric, 2)


def _serialize_json_list(value: Any, field_name: str) -> str:
    if value is None:
        return "[]"
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise DatabaseValidationError(
                f"{field_name} must be a valid JSON array: {exc}"
            ) from exc
        if not isinstance(parsed, list):
            raise DatabaseValidationError(f"{field_name} JSON value must be a list.")
        return json.dumps(parsed)
    if isinstance(value, (list, tuple)):
        return json.dumps(list(value))
    raise DatabaseValidationError(f"{field_name} must be a list or JSON array string.")


def _deserialize_json_list(raw: Optional[str], field_name: str) -> list[Any]:
    if not raw:
        return []
    try:
        parsed = json.loads(raw)
    except json.JSONDecodeError as exc:
        raise DatabaseError(f"Corrupted JSON stored in {field_name}: {exc}") from exc
    if not isinstance(parsed, list):
        raise DatabaseError(f"Expected JSON array in {field_name}, got {type(parsed).__name__}.")
    return parsed


def _ensure_exists(
    conn: sqlite3.Connection,
    table: str,
    record_id: int,
    label: str,
) -> sqlite3.Row:
    _require_positive_int(record_id, f"{label}_id")
    row = conn.execute(f"SELECT * FROM {table} WHERE id = ?;", (record_id,)).fetchone()
    if row is None:
        raise RecordNotFoundError(f"{label} with id={record_id} does not exist.")
    return row


def _row_to_dict(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    return dict(row) if row is not None else None


def _derive_mastery_status(accuracy: float, total_attempts: int) -> str:
    if total_attempts <= 0:
        return "not_started"
    if accuracy >= 85.0:
        return "mastered"
    if accuracy >= 70.0:
        return "proficient"
    if accuracy >= 50.0:
        return "developing"
    if accuracy >= 30.0:
        return "needs_review"
    return "weak"


def _handle_sqlite_error(operation: str, exc: sqlite3.Error) -> DatabaseError:
    log_database_error(operation, exc)
    msg = str(exc)
    if isinstance(exc, sqlite3.IntegrityError):
        lowered = msg.lower()
        if "unique constraint failed" in lowered:
            return DuplicateRecordError(f"Duplicate record in {operation}: {msg}")
        return DatabaseIntegrityError(f"Integrity violation in {operation}: {msg}")
    return DatabaseError(f"Database error in {operation}: {msg}")


# ---------------------------------------------------------------------------
# Student Operations
# ---------------------------------------------------------------------------


def _format_student_row(
    row: Optional[sqlite3.Row], *, include_password_hash: bool = False
) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    data = dict(row)
    if "is_active" in data:
        data["is_active"] = bool(data["is_active"])
    if "is_demo" in data:
        data["is_demo"] = bool(data["is_demo"])
    if not include_password_hash:
        data.pop("password_hash", None)
    return data


def create_student(
    name: str,
    email: Optional[str] = None,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create a new student profile and return the stored record without password hashes."""
    clean_name = _require_non_empty_str(name, "name")
    clean_email = _normalize_optional_email(email)
    ensure_database_initialized(db_path)

    try:
        with transaction(db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO students (name, email)
                VALUES (?, ?);
                """,
                (clean_name, clean_email),
            )
            row = conn.execute(
                "SELECT * FROM students WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            formatted = _format_student_row(row)
            assert formatted is not None
            return formatted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("create_student", exc) from exc


def register_student_credentials(
    name: str,
    email: str,
    password_hash: str,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create a password-authenticated student account enforcing unique email."""
    clean_name = _require_non_empty_str(name, "name")
    clean_email = _normalize_optional_email(email)
    if not clean_email:
        raise DatabaseValidationError("A valid email address is required for registration.")
    clean_hash = _require_non_empty_str(password_hash, "password_hash")
    ensure_database_initialized(db_path)

    try:
        with transaction(db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO students (name, email, password_hash, is_active)
                VALUES (?, ?, ?, 1);
                """,
                (clean_name, clean_email, clean_hash),
            )
            row = conn.execute(
                "SELECT * FROM students WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            formatted = _format_student_row(row)
            assert formatted is not None
            return formatted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("register_student_credentials", exc) from exc


def get_student_auth_record(
    email: str,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Internal helper retrieving a student record with password_hash solely for login verification."""
    clean_email = _normalize_optional_email(email)
    if not clean_email:
        return None
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM students WHERE email = ?;", (clean_email,)
            ).fetchone()
            return _format_student_row(row, include_password_hash=True)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_auth_record", exc) from exc


def get_student(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a single student by ID, or None if not found."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)

    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM students WHERE id = ?;", (student_id,)
            ).fetchone()
            return _format_student_row(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student", exc) from exc


def get_all_students(*, db_path: Optional[Path | str] = None) -> list[dict[str, Any]]:
    """Return all registered students ordered by ID (password hashes stripped)."""
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute("SELECT * FROM students ORDER BY id ASC;").fetchall()
            return [
                formatted
                for r in rows
                if (formatted := _format_student_row(r)) is not None
            ]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_all_students", exc) from exc


def update_student(
    student_id: int,
    *,
    name: Optional[str] = None,
    email: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Update student name and/or email and refresh updated_at."""
    _require_positive_int(student_id, "student_id")
    if name is None and email is None:
        raise DatabaseValidationError("At least one field (name or email) must be provided.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            existing = _ensure_exists(conn, "students", student_id, "student")
            new_name = _require_non_empty_str(name, "name") if name is not None else existing["name"]
            new_email = (
                _normalize_optional_email(email) if email is not None else existing["email"]
            )
            conn.execute(
                """
                UPDATE students
                SET name = ?, email = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?;
                """,
                (new_name, new_email, student_id),
            )
            row = conn.execute(
                "SELECT * FROM students WHERE id = ?;", (student_id,)
            ).fetchone()
            formatted = _format_student_row(row)
            assert formatted is not None
            return formatted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("update_student", exc) from exc


# ---------------------------------------------------------------------------
# Document Operations
# ---------------------------------------------------------------------------


def _format_document_row(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    data = dict(row)
    data["pages"] = _deserialize_json_list(data.get("pages_json"), "pages_json")
    data["warnings"] = _deserialize_json_list(data.get("warnings_json"), "warnings_json")
    return data


def save_document(
    student_id: int,
    filename: str,
    *,
    file_path: Optional[str] = None,
    file_size: int = 0,
    page_count: int = 0,
    extracted_text: Optional[str] = None,
    raw_text: Optional[str] = None,
    pages: Optional[list[dict[str, Any]]] = None,
    pdf_title: Optional[str] = None,
    pdf_author: Optional[str] = None,
    pdf_creation_date: Optional[str] = None,
    processed_page_count: int = 0,
    empty_page_count: int = 0,
    warnings: Optional[list[str]] = None,
    extraction_status: str = "pending",
    extracted_at: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Persist uploaded document metadata and extracted text (never binary blobs)."""
    _require_positive_int(student_id, "student_id")
    clean_filename = _require_non_empty_str(filename, "filename")
    if isinstance(file_size, bool) or not isinstance(file_size, int) or file_size < 0:
        raise DatabaseValidationError("file_size must be a non-negative integer.")
    if isinstance(page_count, bool) or not isinstance(page_count, int) or page_count < 0:
        raise DatabaseValidationError("page_count must be a non-negative integer.")
    if (
        isinstance(processed_page_count, bool)
        or not isinstance(processed_page_count, int)
        or processed_page_count < 0
    ):
        raise DatabaseValidationError("processed_page_count must be a non-negative integer.")
    if (
        isinstance(empty_page_count, bool)
        or not isinstance(empty_page_count, int)
        or empty_page_count < 0
    ):
        raise DatabaseValidationError("empty_page_count must be a non-negative integer.")
    _validate_choice(extraction_status, VALID_EXTRACTION_STATUSES, "extraction_status")
    if extracted_text is not None and not isinstance(extracted_text, str):
        raise DatabaseValidationError("extracted_text must be a string or None.")
    if raw_text is not None and not isinstance(raw_text, str):
        raise DatabaseValidationError("raw_text must be a string or None.")

    pages_json = _serialize_json_list(pages, "pages")
    warnings_json = _serialize_json_list(warnings, "warnings")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            cursor = conn.execute(
                """
                INSERT INTO uploaded_documents (
                    student_id, filename, file_path, file_size, page_count,
                    extracted_text, raw_text, pages_json, pdf_title, pdf_author,
                    pdf_creation_date, processed_page_count, empty_page_count,
                    warnings_json, extraction_status, extracted_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    clean_filename,
                    str(file_path) if file_path is not None else None,
                    file_size,
                    page_count,
                    extracted_text,
                    raw_text,
                    pages_json,
                    pdf_title,
                    pdf_author,
                    pdf_creation_date,
                    processed_page_count,
                    empty_page_count,
                    warnings_json,
                    extraction_status,
                    extracted_at,
                ),
            )
            row = conn.execute(
                "SELECT * FROM uploaded_documents WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            formatted = _format_document_row(row)
            assert formatted is not None
            return formatted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_document", exc) from exc


def get_document(
    document_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve document metadata and extracted text by ID."""
    _require_positive_int(document_id, "document_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM uploaded_documents WHERE id = ?;", (document_id,)
            ).fetchone()
            return _format_document_row(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_document", exc) from exc


def get_student_documents(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return all uploaded documents belonging to a student."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM uploaded_documents
                WHERE student_id = ?
                ORDER BY created_at DESC, id DESC;
                """,
                (student_id,),
            ).fetchall()
            return [
                formatted
                for r in rows
                if (formatted := _format_document_row(r)) is not None
            ]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_documents", exc) from exc


def save_document_chunks(
    document_id: int,
    chunks: list[dict[str, Any]],
    *,
    replace_existing: bool = True,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Atomically store page-grounded text chunks for an uploaded document."""
    _require_positive_int(document_id, "document_id")
    if not isinstance(chunks, list):
        raise DatabaseValidationError("chunks must be a list of dicts.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "uploaded_documents", document_id, "document")
            if replace_existing:
                conn.execute(
                    "DELETE FROM document_chunks WHERE document_id = ?;",
                    (document_id,),
                )

            if not chunks:
                return []

            inserted_ids: list[int] = []
            for item in chunks:
                if not isinstance(item, dict):
                    raise DatabaseValidationError("Each chunk entry must be a dictionary.")
                chunk_uid = _require_non_empty_str(
                    item.get("chunk_id") or item.get("chunk_uid"), "chunk_id"
                )
                chunk_index = item.get("chunk_index")
                if (
                    isinstance(chunk_index, bool)
                    or not isinstance(chunk_index, int)
                    or chunk_index < 0
                ):
                    raise DatabaseValidationError("chunk_index must be a non-negative integer.")
                text_content = _require_non_empty_str(
                    item.get("text_content"), "text_content"
                )
                start_page = _require_positive_int(item.get("start_page"), "start_page")
                end_page = _require_positive_int(item.get("end_page"), "end_page")
                if end_page < start_page:
                    raise DatabaseValidationError("end_page cannot be less than start_page.")
                char_count = item.get("char_count", len(text_content))
                if isinstance(char_count, bool) or not isinstance(char_count, int) or char_count <= 0:
                    raise DatabaseValidationError("char_count must be a positive integer.")

                cursor = conn.execute(
                    """
                    INSERT INTO document_chunks (
                        document_id, chunk_uid, chunk_index, text_content,
                        start_page, end_page, char_count
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        document_id,
                        chunk_uid,
                        chunk_index,
                        text_content,
                        start_page,
                        end_page,
                        char_count,
                    ),
                )
                inserted_ids.append(int(cursor.lastrowid))

            placeholders = ",".join("?" for _ in inserted_ids)
            rows = conn.execute(
                f"SELECT * FROM document_chunks WHERE id IN ({placeholders}) ORDER BY chunk_index ASC;",
                inserted_ids,
            ).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["chunk_id"] = d["chunk_uid"]
                results.append(d)
            return results
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_document_chunks", exc) from exc


def get_document_chunks(
    document_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve ordered text chunks belonging to a document."""
    _require_positive_int(document_id, "document_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM document_chunks
                WHERE document_id = ?
                ORDER BY chunk_index ASC;
                """,
                (document_id,),
            ).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["chunk_id"] = d["chunk_uid"]
                results.append(d)
            return results
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_document_chunks", exc) from exc


def delete_document(
    document_id: int,
    *,
    remove_file: bool = True,
    db_path: Optional[Path | str] = None,
) -> bool:
    """Safely delete a document if not referenced by concepts or quizzes.

    Also removes cascaded chunks and, after commit, optionally deletes the stored file.
    """
    _require_positive_int(document_id, "document_id")
    ensure_database_initialized(db_path)

    file_to_remove: Optional[Path] = None
    try:
        with transaction(db_path) as conn:
            doc_row = _ensure_exists(conn, "uploaded_documents", document_id, "document")

            concept_count = conn.execute(
                "SELECT COUNT(*) FROM extracted_concepts WHERE document_id = ?;",
                (document_id,),
            ).fetchone()[0]
            quiz_count = conn.execute(
                "SELECT COUNT(*) FROM quizzes WHERE document_id = ?;",
                (document_id,),
            ).fetchone()[0]

            if concept_count > 0 or quiz_count > 0:
                raise DatabaseIntegrityError(
                    f"Cannot delete document id={document_id}: referenced by "
                    f"{concept_count} concept(s) and {quiz_count} quiz(zes)."
                )

            if doc_row["file_path"]:
                file_to_remove = Path(doc_row["file_path"])

            conn.execute("DELETE FROM uploaded_documents WHERE id = ?;", (document_id,))
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("delete_document", exc) from exc

    if remove_file and file_to_remove is not None and file_to_remove.is_file():
        try:
            file_to_remove.unlink()
        except OSError as exc:
            log_database_error("delete_document.unlink_file", exc)

    return True


# ---------------------------------------------------------------------------
# Concept Operations
# ---------------------------------------------------------------------------


_DIFFICULTY_DISPLAY_MAP: dict[str, str] = {
    "beginner": "Beginner",
    "easy": "Beginner",
    "intermediate": "Intermediate",
    "medium": "Intermediate",
    "advanced": "Advanced",
    "hard": "Advanced",
}


def _normalize_concept_difficulty(value: Any) -> str:
    raw = "medium" if value is None else str(value).strip().lower()
    return _validate_choice(raw, VALID_DIFFICULTIES, "difficulty")


def _validate_confidence(value: Any) -> float:
    if value is None:
        return 1.0
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise DatabaseValidationError("confidence must be a numeric value.")
    numeric = float(value)
    if math.isnan(numeric) or math.isinf(numeric) or numeric < 0.0 or numeric > 1.0:
        raise DatabaseValidationError("confidence must be between 0.0 and 1.0.")
    return round(numeric, 4)


def _format_concept_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["keywords"] = _deserialize_json_list(data.get("keywords"), "keywords")
    data["source_pages"] = _deserialize_json_list(data.get("source_pages"), "source_pages")
    data["key_points"] = _deserialize_json_list(data.get("key_points"), "key_points")
    data["examples"] = _deserialize_json_list(data.get("examples"), "examples")
    data["related_concepts"] = _deserialize_json_list(
        data.get("related_concepts"), "related_concepts"
    )
    data["source_evidence"] = _deserialize_json_list(
        data.get("source_evidence"), "source_evidence"
    )
    data["confidence"] = (
        float(data["confidence"]) if data.get("confidence") is not None else 1.0
    )
    data["name"] = data["concept_name"]
    data["definition"] = data.get("description") or ""
    data["explanation"] = data.get("detailed_explanation") or ""
    data["difficulty_label"] = _DIFFICULTY_DISPLAY_MAP.get(
        str(data.get("difficulty", "medium")).lower(), "Intermediate"
    )
    return data


def _extract_concept_payload(item: dict[str, Any], default_source: str = "gemini") -> dict[str, Any]:
    concept_name = _require_non_empty_str(
        item.get("concept_name") if item.get("concept_name") is not None else item.get("name"),
        "concept_name",
    )
    description = (
        item.get("description")
        if item.get("description") is not None
        else item.get("definition")
    )
    detailed_explanation = (
        item.get("detailed_explanation")
        if item.get("detailed_explanation") is not None
        else item.get("explanation")
    )
    difficulty = _normalize_concept_difficulty(item.get("difficulty", "medium"))
    confidence = _validate_confidence(item.get("confidence", 1.0))
    return {
        "concept_name": concept_name,
        "description": description,
        "detailed_explanation": detailed_explanation,
        "importance": item.get("importance"),
        "key_points": _serialize_json_list(item.get("key_points"), "key_points"),
        "examples": _serialize_json_list(item.get("examples"), "examples"),
        "keywords": _serialize_json_list(item.get("keywords"), "keywords"),
        "difficulty": difficulty,
        "source_pages": _serialize_json_list(item.get("source_pages"), "source_pages"),
        "related_concepts": _serialize_json_list(
            item.get("related_concepts"), "related_concepts"
        ),
        "confidence": confidence,
        "source_evidence": _serialize_json_list(
            item.get("source_evidence"), "source_evidence"
        ),
        "extraction_source": str(item.get("extraction_source") or default_source),
    }


def _find_referenced_concept_ids(
    conn: sqlite3.Connection, concept_ids: list[int]
) -> set[int]:
    if not concept_ids:
        return set()
    placeholders = ",".join("?" for _ in concept_ids)
    referenced: set[int] = set()
    for table in (
        "quiz_questions",
        "concept_performance",
        "practice_sessions",
        "study_plan_activities",
        "learning_progress",
    ):
        rows = conn.execute(
            f"SELECT DISTINCT concept_id FROM {table} WHERE concept_id IN ({placeholders});",
            concept_ids,
        ).fetchall()
        referenced.update(int(r[0]) for r in rows if r[0] is not None)
    return referenced


def update_document_concept_status(
    document_id: int,
    status: str,
    *,
    error_message: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Update concept_extraction_status metadata on uploaded_documents."""
    _require_positive_int(document_id, "document_id")
    valid_status = _validate_choice(
        status, VALID_CONCEPT_EXTRACTION_STATUSES, "concept_extraction_status"
    )
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "uploaded_documents", document_id, "document")
            conn.execute(
                """
                UPDATE uploaded_documents
                SET concept_extraction_status = ?,
                    concept_extracted_at = CASE WHEN ? = 'completed' THEN CURRENT_TIMESTAMP ELSE concept_extracted_at END,
                    concept_extraction_error = ?
                WHERE id = ?;
                """,
                (valid_status, valid_status, error_message, document_id),
            )
            row = conn.execute(
                "SELECT * FROM uploaded_documents WHERE id = ?;", (document_id,)
            ).fetchone()
            formatted = _format_document_row(row)
            assert formatted is not None
            return formatted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("update_document_concept_status", exc) from exc


def save_concepts(
    document_id: int,
    student_id: int,
    concepts: list[dict[str, Any]],
    *,
    extraction_source: str = "gemini",
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Atomically store a batch of extracted concepts for a document and student."""
    _require_positive_int(document_id, "document_id")
    _require_positive_int(student_id, "student_id")
    if not isinstance(concepts, list) or not concepts:
        raise DatabaseValidationError("concepts must be a non-empty list of dicts.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            doc_row = _ensure_exists(conn, "uploaded_documents", document_id, "document")
            if doc_row["student_id"] != student_id:
                raise DatabaseIntegrityError(
                    f"Document id={document_id} belongs to student_id={doc_row['student_id']}, not {student_id}."
                )

            inserted_ids: list[int] = []
            for item in concepts:
                if not isinstance(item, dict):
                    raise DatabaseValidationError("Each concept entry must be a dictionary.")
                payload = _extract_concept_payload(item, default_source=extraction_source)

                cursor = conn.execute(
                    """
                    INSERT INTO extracted_concepts (
                        document_id, student_id, concept_name, description,
                        detailed_explanation, importance, key_points, examples,
                        keywords, difficulty, source_pages, related_concepts,
                        confidence, source_evidence, extraction_source
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                    """,
                    (
                        document_id,
                        student_id,
                        payload["concept_name"],
                        payload["description"],
                        payload["detailed_explanation"],
                        payload["importance"],
                        payload["key_points"],
                        payload["examples"],
                        payload["keywords"],
                        payload["difficulty"],
                        payload["source_pages"],
                        payload["related_concepts"],
                        payload["confidence"],
                        payload["source_evidence"],
                        payload["extraction_source"],
                    ),
                )
                inserted_ids.append(int(cursor.lastrowid))

            placeholders = ",".join("?" for _ in inserted_ids)
            rows = conn.execute(
                f"SELECT * FROM extracted_concepts WHERE id IN ({placeholders}) ORDER BY id ASC;",
                inserted_ids,
            ).fetchall()
            return [_format_concept_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_concepts", exc) from exc


def replace_document_concepts(
    document_id: int,
    student_id: int,
    concepts: list[dict[str, Any]],
    *,
    extraction_source: str = "gemini",
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Atomically replace a document's extracted concepts while preserving FK integrity."""
    _require_positive_int(document_id, "document_id")
    _require_positive_int(student_id, "student_id")
    if not isinstance(concepts, list):
        raise DatabaseValidationError("concepts must be a list of dicts.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            doc_row = _ensure_exists(conn, "uploaded_documents", document_id, "document")
            if doc_row["student_id"] != student_id:
                raise DatabaseIntegrityError(
                    f"Document id={document_id} belongs to student_id={doc_row['student_id']}, not {student_id}."
                )

            existing_rows = conn.execute(
                "SELECT * FROM extracted_concepts WHERE document_id = ?;",
                (document_id,),
            ).fetchall()
            existing_ids = [int(r["id"]) for r in existing_rows]
            referenced_ids = _find_referenced_concept_ids(conn, existing_ids)
            existing_by_name = {
                r["concept_name"].strip().lower(): r for r in existing_rows
            }

            kept_or_inserted_ids: list[int] = []
            incoming_names: set[str] = set()

            for item in concepts:
                if not isinstance(item, dict):
                    raise DatabaseValidationError("Each concept entry must be a dictionary.")
                payload = _extract_concept_payload(item, default_source=extraction_source)
                key = payload["concept_name"].strip().lower()
                if key in incoming_names:
                    continue
                incoming_names.add(key)

                existing_match = existing_by_name.get(key)
                if existing_match is not None:
                    cid = int(existing_match["id"])
                    conn.execute(
                        """
                        UPDATE extracted_concepts
                        SET concept_name = ?,
                            description = ?,
                            detailed_explanation = ?,
                            importance = ?,
                            key_points = ?,
                            examples = ?,
                            keywords = ?,
                            difficulty = ?,
                            source_pages = ?,
                            related_concepts = ?,
                            confidence = ?,
                            source_evidence = ?,
                            extraction_source = ?
                        WHERE id = ?;
                        """,
                        (
                            payload["concept_name"],
                            payload["description"],
                            payload["detailed_explanation"],
                            payload["importance"],
                            payload["key_points"],
                            payload["examples"],
                            payload["keywords"],
                            payload["difficulty"],
                            payload["source_pages"],
                            payload["related_concepts"],
                            payload["confidence"],
                            payload["source_evidence"],
                            payload["extraction_source"],
                            cid,
                        ),
                    )
                    kept_or_inserted_ids.append(cid)
                else:
                    cursor = conn.execute(
                        """
                        INSERT INTO extracted_concepts (
                            document_id, student_id, concept_name, description,
                            detailed_explanation, importance, key_points, examples,
                            keywords, difficulty, source_pages, related_concepts,
                            confidence, source_evidence, extraction_source
                        )
                        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                        """,
                        (
                            document_id,
                            student_id,
                            payload["concept_name"],
                            payload["description"],
                            payload["detailed_explanation"],
                            payload["importance"],
                            payload["key_points"],
                            payload["examples"],
                            payload["keywords"],
                            payload["difficulty"],
                            payload["source_pages"],
                            payload["related_concepts"],
                            payload["confidence"],
                            payload["source_evidence"],
                            payload["extraction_source"],
                        ),
                    )
                    kept_or_inserted_ids.append(int(cursor.lastrowid))

            # Remove obsolete unreferenced concepts while never breaking FK-referenced learning history
            for row in existing_rows:
                cid = int(row["id"])
                key = row["concept_name"].strip().lower()
                if key not in incoming_names and cid not in referenced_ids:
                    conn.execute("DELETE FROM extracted_concepts WHERE id = ?;", (cid,))

            rows = conn.execute(
                "SELECT * FROM extracted_concepts WHERE document_id = ? ORDER BY id ASC;",
                (document_id,),
            ).fetchall()
            return [_format_concept_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("replace_document_concepts", exc) from exc


def delete_document_concepts(
    document_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> int:
    """Safely delete all concepts for a document if none are referenced by learning history."""
    _require_positive_int(document_id, "document_id")
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "uploaded_documents", document_id, "document")
            rows = conn.execute(
                "SELECT id FROM extracted_concepts WHERE document_id = ?;",
                (document_id,),
            ).fetchall()
            concept_ids = [int(r["id"]) for r in rows]
            if not concept_ids:
                return 0

            referenced = _find_referenced_concept_ids(conn, concept_ids)
            if referenced:
                raise DatabaseIntegrityError(
                    f"Cannot delete concepts for document id={document_id}: "
                    f"{len(referenced)} concept(s) are referenced by quizzes or learning records."
                )

            cursor = conn.execute(
                "DELETE FROM extracted_concepts WHERE document_id = ?;",
                (document_id,),
            )
            return int(cursor.rowcount)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("delete_document_concepts", exc) from exc


def get_concept(
    concept_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a single extracted concept by ID."""
    _require_positive_int(concept_id, "concept_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM extracted_concepts WHERE id = ?;", (concept_id,)
            ).fetchone()
            return _format_concept_row(row) if row is not None else None
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_concept", exc) from exc


def get_document_concepts(
    document_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return all extracted concepts for a given document."""
    _require_positive_int(document_id, "document_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM extracted_concepts WHERE document_id = ? ORDER BY id ASC;",
                (document_id,),
            ).fetchall()
            return [_format_concept_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_document_concepts", exc) from exc


def get_student_concepts(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return all extracted concepts associated with a student."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM extracted_concepts WHERE student_id = ? ORDER BY id ASC;",
                (student_id,),
            ).fetchall()
            return [_format_concept_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_concepts", exc) from exc


# ---------------------------------------------------------------------------
# Quiz & Question Operations
# ---------------------------------------------------------------------------


def _format_quiz_row(row: Optional[sqlite3.Row]) -> Optional[dict[str, Any]]:
    if row is None:
        return None
    data = dict(row)
    data["warnings"] = _deserialize_json_list(data.get("warnings_json"), "warnings_json")
    diff = str(data.get("difficulty", "medium")).lower()
    data["difficulty_label"] = (
        "Mixed" if diff == "mixed" else _DIFFICULTY_DISPLAY_MAP.get(diff, "Intermediate")
    )
    return data


def _format_question_row(row: sqlite3.Row) -> dict[str, Any]:
    data = dict(row)
    data["options"] = _deserialize_json_list(data.get("options"), "options")
    data["source_evidence"] = _deserialize_json_list(
        data.get("source_evidence"), "source_evidence"
    )
    data["source_pages"] = _deserialize_json_list(data.get("source_pages"), "source_pages")
    data["confidence"] = (
        float(data["confidence"]) if data.get("confidence") is not None else 1.0
    )
    data["difficulty_label"] = _DIFFICULTY_DISPLAY_MAP.get(
        str(data.get("difficulty", "medium")).lower(), "Intermediate"
    )
    return data


def create_quiz(
    student_id: int,
    title: str,
    *,
    document_id: Optional[int] = None,
    difficulty: str = "medium",
    total_questions: int = 0,
    status: str = "ready",
    generation_source: str = "gemini",
    model_used: Optional[str] = None,
    warnings: Optional[list[str]] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create a new quiz header record."""
    _require_positive_int(student_id, "student_id")
    clean_title = _require_non_empty_str(title, "title")
    norm_diff = str(difficulty).strip().lower()
    _validate_choice(norm_diff, VALID_QUIZ_DIFFICULTIES, "difficulty")
    _validate_choice(status, VALID_QUIZ_STATUSES, "status")
    if isinstance(total_questions, bool) or not isinstance(total_questions, int) or total_questions < 0:
        raise DatabaseValidationError("total_questions must be a non-negative integer.")
    warnings_json = _serialize_json_list(warnings, "warnings")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            if document_id is not None:
                _ensure_exists(conn, "uploaded_documents", document_id, "document")

            cursor = conn.execute(
                """
                INSERT INTO quizzes (
                    student_id, document_id, title, difficulty, total_questions,
                    status, generation_source, model_used, warnings_json
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    document_id,
                    clean_title,
                    norm_diff,
                    total_questions,
                    status,
                    generation_source,
                    model_used,
                    warnings_json,
                ),
            )
            row = conn.execute(
                "SELECT * FROM quizzes WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            formatted = _format_quiz_row(row)
            assert formatted is not None
            return formatted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("create_quiz", exc) from exc


def _insert_quiz_questions_tx(
    conn: sqlite3.Connection,
    quiz_id: int,
    questions: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    inserted_ids: list[int] = []
    for item in questions:
        if not isinstance(item, dict):
            raise DatabaseValidationError("Each question entry must be a dictionary.")
        concept_id = item.get("concept_id")
        concept_name = item.get("concept_name")
        if concept_id is not None:
            concept_row = _ensure_exists(conn, "extracted_concepts", concept_id, "concept")
            if not concept_name:
                concept_name = concept_row["concept_name"]

        question_text = _require_non_empty_str(
            item.get("question_text"), "question_text"
        )
        question_type = _validate_choice(
            item.get("question_type", "mcq"),
            VALID_QUESTION_TYPES,
            "question_type",
        )
        options_json = _serialize_json_list(item.get("options"), "options")
        correct_answer = _require_non_empty_str(
            item.get("correct_answer"), "correct_answer"
        )
        difficulty = _normalize_concept_difficulty(item.get("difficulty", "medium"))
        evidence_json = _serialize_json_list(item.get("source_evidence"), "source_evidence")
        pages_json = _serialize_json_list(item.get("source_pages"), "source_pages")
        confidence = _validate_confidence(item.get("confidence", 1.0))

        source_ref = item.get("source_reference")
        if source_ref is None and item.get("source_pages"):
            pages_list = _deserialize_json_list(pages_json, "source_pages")
            if pages_list:
                source_ref = ", ".join(f"Page {p}" for p in pages_list)

        cursor = conn.execute(
            """
            INSERT INTO quiz_questions (
                quiz_id, concept_id, concept_name, question_text, question_type,
                options, correct_answer, explanation, difficulty, source_reference,
                source_evidence, source_pages, confidence
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                quiz_id,
                concept_id,
                concept_name,
                question_text,
                question_type,
                options_json,
                correct_answer,
                item.get("explanation"),
                difficulty,
                source_ref,
                evidence_json,
                pages_json,
                confidence,
            ),
        )
        inserted_ids.append(int(cursor.lastrowid))

    total_count = conn.execute(
        "SELECT COUNT(*) FROM quiz_questions WHERE quiz_id = ?;", (quiz_id,)
    ).fetchone()[0]
    conn.execute(
        "UPDATE quizzes SET total_questions = ? WHERE id = ?;",
        (total_count, quiz_id),
    )

    placeholders = ",".join("?" for _ in inserted_ids)
    rows = conn.execute(
        f"SELECT * FROM quiz_questions WHERE id IN ({placeholders}) ORDER BY id ASC;",
        inserted_ids,
    ).fetchall()
    return [_format_question_row(r) for r in rows]


def save_quiz_questions(
    quiz_id: int,
    questions: list[dict[str, Any]],
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Atomically store questions for a quiz and update quiz.total_questions."""
    _require_positive_int(quiz_id, "quiz_id")
    if not isinstance(questions, list) or not questions:
        raise DatabaseValidationError("questions must be a non-empty list of dicts.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "quizzes", quiz_id, "quiz")
            return _insert_quiz_questions_tx(conn, quiz_id, questions)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_quiz_questions", exc) from exc


def save_generated_quiz_atomic(
    student_id: int,
    title: str,
    questions: list[dict[str, Any]],
    *,
    document_id: Optional[int] = None,
    difficulty: str = "intermediate",
    status: str = "ready",
    generation_source: str = "gemini",
    model_used: Optional[str] = None,
    warnings: Optional[list[str]] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Atomically create a quiz and persist all validated questions together."""
    _require_positive_int(student_id, "student_id")
    clean_title = _require_non_empty_str(title, "title")
    norm_diff = str(difficulty).strip().lower()
    _validate_choice(norm_diff, VALID_QUIZ_DIFFICULTIES, "difficulty")
    _validate_choice(status, VALID_QUIZ_STATUSES, "status")
    if not isinstance(questions, list) or not questions:
        raise DatabaseValidationError("questions must be a non-empty list of dicts.")
    warnings_json = _serialize_json_list(warnings, "warnings")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            if document_id is not None:
                _ensure_exists(conn, "uploaded_documents", document_id, "document")

            cursor = conn.execute(
                """
                INSERT INTO quizzes (
                    student_id, document_id, title, difficulty, total_questions,
                    status, generation_source, model_used, warnings_json
                )
                VALUES (?, ?, ?, ?, 0, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    document_id,
                    clean_title,
                    norm_diff,
                    status,
                    generation_source,
                    model_used,
                    warnings_json,
                ),
            )
            quiz_id = int(cursor.lastrowid)
            saved_questions = _insert_quiz_questions_tx(conn, quiz_id, questions)
            quiz_row = conn.execute(
                "SELECT * FROM quizzes WHERE id = ?;", (quiz_id,)
            ).fetchone()
            quiz_dict = _format_quiz_row(quiz_row)
            assert quiz_dict is not None
            quiz_dict["questions"] = saved_questions
            return quiz_dict
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_generated_quiz_atomic", exc) from exc


def get_quiz(
    quiz_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a quiz record by ID."""
    _require_positive_int(quiz_id, "quiz_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute("SELECT * FROM quizzes WHERE id = ?;", (quiz_id,)).fetchone()
            return _format_quiz_row(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_quiz", exc) from exc


def get_quiz_questions(
    quiz_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return all questions belonging to a quiz."""
    _require_positive_int(quiz_id, "quiz_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM quiz_questions WHERE quiz_id = ? ORDER BY id ASC;",
                (quiz_id,),
            ).fetchall()
            return [_format_question_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_quiz_questions", exc) from exc


def get_quiz_with_questions(
    quiz_id: int,
    *,
    include_answers: bool = True,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a quiz along with its ordered questions (optionally hiding answer keys)."""
    quiz = get_quiz(quiz_id, db_path=db_path)
    if quiz is None:
        return None
    questions = get_quiz_questions(quiz_id, db_path=db_path)
    if not include_answers:
        sanitized_questions: list[dict[str, Any]] = []
        for q in questions:
            item = dict(q)
            item.pop("correct_answer", None)
            item.pop("explanation", None)
            sanitized_questions.append(item)
        questions = sanitized_questions
    quiz["questions"] = questions
    return quiz


def get_quizzes_by_document(
    document_id: int,
    *,
    student_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """List quizzes generated from a specific document."""
    _require_positive_int(document_id, "document_id")
    if student_id is not None:
        _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            if student_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM quizzes
                    WHERE document_id = ? AND student_id = ?
                    ORDER BY created_at DESC, id DESC;
                    """,
                    (document_id, student_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM quizzes
                    WHERE document_id = ?
                    ORDER BY created_at DESC, id DESC;
                    """,
                    (document_id,),
                ).fetchall()
            return [q for r in rows if (q := _format_quiz_row(r)) is not None]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_quizzes_by_document", exc) from exc


def get_student_quizzes(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """List all quizzes belonging to a student ordered newest first."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT * FROM quizzes
                WHERE student_id = ?
                ORDER BY created_at DESC, id DESC;
                """,
                (student_id,),
            ).fetchall()
            return [q for r in rows if (q := _format_quiz_row(r)) is not None]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_quizzes", exc) from exc


def delete_quiz(
    quiz_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> bool:
    """Safely delete a quiz if no quiz attempts reference it."""
    _require_positive_int(quiz_id, "quiz_id")
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "quizzes", quiz_id, "quiz")
            attempt_count = conn.execute(
                "SELECT COUNT(*) FROM quiz_attempts WHERE quiz_id = ?;",
                (quiz_id,),
            ).fetchone()[0]
            if attempt_count > 0:
                raise DatabaseIntegrityError(
                    f"Cannot delete quiz id={quiz_id}: referenced by {attempt_count} quiz attempt(s)."
                )
            conn.execute("DELETE FROM quizzes WHERE id = ?;", (quiz_id,))
            return True
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("delete_quiz", exc) from exc


# ---------------------------------------------------------------------------
# Quiz Attempt & Answer Operations
# ---------------------------------------------------------------------------


def create_quiz_attempt(
    student_id: int,
    quiz_id: int,
    *,
    total_questions: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Start a new quiz attempt for a student."""
    _require_positive_int(student_id, "student_id")
    _require_positive_int(quiz_id, "quiz_id")
    if total_questions is not None and (
        isinstance(total_questions, bool)
        or not isinstance(total_questions, int)
        or total_questions < 0
    ):
        raise DatabaseValidationError("total_questions must be a non-negative integer.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            quiz_row = _ensure_exists(conn, "quizzes", quiz_id, "quiz")
            resolved_total = (
                total_questions if total_questions is not None else int(quiz_row["total_questions"])
            )

            cursor = conn.execute(
                """
                INSERT INTO quiz_attempts (student_id, quiz_id, total_questions, status)
                VALUES (?, ?, ?, 'in_progress');
                """,
                (student_id, quiz_id, resolved_total),
            )
            row = conn.execute(
                "SELECT * FROM quiz_attempts WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("create_quiz_attempt", exc) from exc


def save_student_answer(
    attempt_id: int,
    question_id: int,
    selected_answer: str,
    is_correct: bool,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Save a student's answer for an active (in_progress) quiz attempt."""
    _require_positive_int(attempt_id, "attempt_id")
    _require_positive_int(question_id, "question_id")
    if not isinstance(selected_answer, str):
        raise DatabaseValidationError("selected_answer must be a string.")
    if not isinstance(is_correct, bool):
        raise DatabaseValidationError("is_correct must be a boolean.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            attempt_row = _ensure_exists(conn, "quiz_attempts", attempt_id, "attempt")
            if attempt_row["status"] != "in_progress":
                raise DatabaseIntegrityError(
                    f"Cannot save answer to attempt id={attempt_id} with status={attempt_row['status']!r}."
                )

            question_row = _ensure_exists(conn, "quiz_questions", question_id, "question")
            if question_row["quiz_id"] != attempt_row["quiz_id"]:
                raise DatabaseIntegrityError(
                    f"Question id={question_id} does not belong to quiz_id={attempt_row['quiz_id']}."
                )

            cursor = conn.execute(
                """
                INSERT INTO student_answers (attempt_id, question_id, selected_answer, is_correct)
                VALUES (?, ?, ?, ?);
                """,
                (attempt_id, question_id, selected_answer, 1 if is_correct else 0),
            )
            row = conn.execute(
                "SELECT * FROM student_answers WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            result = dict(row)
            result["is_correct"] = bool(result["is_correct"])
            return result
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_student_answer", exc) from exc


def submit_quiz_attempt(
    attempt_id: int,
    *,
    score: Optional[int] = None,
    accuracy: Optional[float] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Finalize and score a quiz attempt atomically, rejecting duplicate submissions."""
    _require_positive_int(attempt_id, "attempt_id")
    if score is not None and (
        isinstance(score, bool) or not isinstance(score, int) or score < 0
    ):
        raise DatabaseValidationError("score must be a non-negative integer.")
    validated_accuracy = _validate_accuracy(accuracy, allow_none=True)

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            attempt_row = _ensure_exists(conn, "quiz_attempts", attempt_id, "attempt")
            if attempt_row["status"] == "submitted":
                raise DuplicateRecordError(
                    f"Quiz attempt id={attempt_id} has already been submitted."
                )
            if attempt_row["status"] != "in_progress":
                raise DatabaseIntegrityError(
                    f"Quiz attempt id={attempt_id} cannot be submitted from status={attempt_row['status']!r}."
                )

            answer_stats = conn.execute(
                """
                SELECT
                    COUNT(*) AS answered_count,
                    COALESCE(SUM(is_correct), 0) AS correct_count
                FROM student_answers
                WHERE attempt_id = ?;
                """,
                (attempt_id,),
            ).fetchone()

            total_q = int(attempt_row["total_questions"]) or int(answer_stats["answered_count"])
            final_score = score if score is not None else int(answer_stats["correct_count"])
            if total_q > 0 and final_score > total_q:
                raise DatabaseValidationError(
                    f"score ({final_score}) cannot exceed total_questions ({total_q})."
                )

            if validated_accuracy is not None:
                final_accuracy = validated_accuracy
            elif total_q > 0:
                final_accuracy = round((final_score / total_q) * 100.0, 2)
            else:
                final_accuracy = 0.0

            conn.execute(
                """
                UPDATE quiz_attempts
                SET score = ?,
                    total_questions = ?,
                    accuracy = ?,
                    status = 'submitted',
                    submitted_at = CURRENT_TIMESTAMP
                WHERE id = ?;
                """,
                (final_score, total_q, final_accuracy, attempt_id),
            )
            row = conn.execute(
                "SELECT * FROM quiz_attempts WHERE id = ?;", (attempt_id,)
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("submit_quiz_attempt", exc) from exc


def get_student_attempts(
    student_id: int,
    *,
    quiz_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return quiz attempts for a student, optionally filtered by quiz_id."""
    _require_positive_int(student_id, "student_id")
    if quiz_id is not None:
        _require_positive_int(quiz_id, "quiz_id")

    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            if quiz_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM quiz_attempts
                    WHERE student_id = ? AND quiz_id = ?
                    ORDER BY started_at DESC, id DESC;
                    """,
                    (student_id, quiz_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM quiz_attempts
                    WHERE student_id = ?
                    ORDER BY started_at DESC, id DESC;
                    """,
                    (student_id,),
                ).fetchall()
            return [dict(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_attempts", exc) from exc


def get_quiz_attempt(
    attempt_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a single quiz attempt record by ID."""
    _require_positive_int(attempt_id, "attempt_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM quiz_attempts WHERE id = ?;", (attempt_id,)
            ).fetchone()
            return _row_to_dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_quiz_attempt", exc) from exc


def get_attempt_answers(
    attempt_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve all stored student answers for a quiz attempt."""
    _require_positive_int(attempt_id, "attempt_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                "SELECT * FROM student_answers WHERE attempt_id = ? ORDER BY id ASC;",
                (attempt_id,),
            ).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["is_correct"] = bool(d["is_correct"])
                results.append(d)
            return results
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_attempt_answers", exc) from exc


def submit_quiz_evaluation_atomic(
    attempt_id: int,
    evaluated_answers: list[dict[str, Any]],
    *,
    score: int,
    total_questions: int,
    accuracy: float,
    concept_updates: list[dict[str, Any]],
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Atomically persist student answers, finalize attempt, update concept performance, and record progress."""
    _require_positive_int(attempt_id, "attempt_id")
    if isinstance(score, bool) or not isinstance(score, int) or score < 0:
        raise DatabaseValidationError("score must be a non-negative integer.")
    if isinstance(total_questions, bool) or not isinstance(total_questions, int) or total_questions < 0:
        raise DatabaseValidationError("total_questions must be a non-negative integer.")
    validated_accuracy = _validate_accuracy(accuracy)
    assert validated_accuracy is not None

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            attempt_row = _ensure_exists(conn, "quiz_attempts", attempt_id, "attempt")
            if attempt_row["status"] == "submitted":
                raise DuplicateRecordError(
                    f"Quiz attempt id={attempt_id} has already been submitted."
                )
            if attempt_row["status"] != "in_progress":
                raise DatabaseIntegrityError(
                    f"Quiz attempt id={attempt_id} cannot be submitted from status={attempt_row['status']!r}."
                )

            student_id = int(attempt_row["student_id"])
            quiz_id = int(attempt_row["quiz_id"])

            for ans in evaluated_answers:
                qid = _require_positive_int(ans.get("question_id"), "question_id")
                q_row = _ensure_exists(conn, "quiz_questions", qid, "question")
                if int(q_row["quiz_id"]) != quiz_id:
                    raise DatabaseIntegrityError(
                        f"Question id={qid} does not belong to quiz_id={quiz_id}."
                    )
                selected_answer = str(ans.get("selected_answer") or "")
                is_correct = bool(ans.get("is_correct"))
                conn.execute(
                    """
                    INSERT INTO student_answers (attempt_id, question_id, selected_answer, is_correct)
                    VALUES (?, ?, ?, ?);
                    """,
                    (attempt_id, qid, selected_answer, 1 if is_correct else 0),
                )

            conn.execute(
                """
                UPDATE quiz_attempts
                SET score = ?,
                    total_questions = ?,
                    accuracy = ?,
                    status = 'submitted',
                    submitted_at = CURRENT_TIMESTAMP
                WHERE id = ?;
                """,
                (score, total_questions, validated_accuracy, attempt_id),
            )

            # Update concept_performance and learning_progress per evaluated concept
            for cu in concept_updates:
                cid = _require_positive_int(cu.get("concept_id"), "concept_id")
                _ensure_exists(conn, "extracted_concepts", cid, "concept")
                inc_total = int(cu.get("total_questions", 0))
                inc_correct = int(cu.get("correct_answers", 0))
                inc_incorrect = int(cu.get("incorrect_answers", 0))
                concept_acc = _validate_accuracy(cu.get("accuracy", 0.0))
                assert concept_acc is not None

                existing_perf = conn.execute(
                    "SELECT * FROM concept_performance WHERE student_id = ? AND concept_id = ?;",
                    (student_id, cid),
                ).fetchone()
                prev_total = int(existing_perf["total_attempts"]) if existing_perf else 0
                prev_correct = int(existing_perf["correct_answers"]) if existing_perf else 0
                prev_incorrect = int(existing_perf["incorrect_answers"]) if existing_perf else 0

                new_total = prev_total + inc_total
                new_correct = prev_correct + inc_correct
                new_incorrect = prev_incorrect + inc_incorrect
                new_accuracy = (
                    round((new_correct / new_total) * 100.0, 2) if new_total > 0 else 0.0
                )
                new_mastery = _derive_mastery_status(new_accuracy, new_total)

                conn.execute(
                    """
                    INSERT INTO concept_performance (
                        student_id, concept_id, total_attempts, correct_answers,
                        incorrect_answers, accuracy, mastery_status, updated_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                    ON CONFLICT(student_id, concept_id) DO UPDATE SET
                        total_attempts = excluded.total_attempts,
                        correct_answers = excluded.correct_answers,
                        incorrect_answers = excluded.incorrect_answers,
                        accuracy = excluded.accuracy,
                        mastery_status = excluded.mastery_status,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (
                        student_id,
                        cid,
                        new_total,
                        new_correct,
                        new_incorrect,
                        new_accuracy,
                        new_mastery,
                    ),
                )

                conn.execute(
                    """
                    INSERT INTO learning_progress (
                        student_id, concept_id, activity_type, activity_reference_id, accuracy
                    )
                    VALUES (?, ?, 'quiz', ?, ?);
                    """,
                    (student_id, cid, attempt_id, concept_acc),
                )

            updated_attempt = conn.execute(
                "SELECT * FROM quiz_attempts WHERE id = ?;", (attempt_id,)
            ).fetchone()
            return dict(updated_attempt)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("submit_quiz_evaluation_atomic", exc) from exc


# ---------------------------------------------------------------------------
# Concept Performance Operations
# ---------------------------------------------------------------------------


def update_concept_performance(
    student_id: int,
    concept_id: int,
    *,
    is_correct: Optional[bool] = None,
    total_attempts: Optional[int] = None,
    correct_answers: Optional[int] = None,
    incorrect_answers: Optional[int] = None,
    accuracy: Optional[float] = None,
    mastery_status: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create or update performance metrics for a student-concept pair."""
    _require_positive_int(student_id, "student_id")
    _require_positive_int(concept_id, "concept_id")

    if mastery_status is not None:
        _validate_choice(mastery_status, VALID_MASTERY_STATUSES, "mastery_status")
    validated_accuracy = _validate_accuracy(accuracy, allow_none=True)

    for label, val in (
        ("total_attempts", total_attempts),
        ("correct_answers", correct_answers),
        ("incorrect_answers", incorrect_answers),
    ):
        if val is not None and (isinstance(val, bool) or not isinstance(val, int) or val < 0):
            raise DatabaseValidationError(f"{label} must be a non-negative integer.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            _ensure_exists(conn, "extracted_concepts", concept_id, "concept")

            existing = conn.execute(
                """
                SELECT * FROM concept_performance
                WHERE student_id = ? AND concept_id = ?;
                """,
                (student_id, concept_id),
            ).fetchone()

            if is_correct is not None:
                if not isinstance(is_correct, bool):
                    raise DatabaseValidationError("is_correct must be a boolean.")
                prev_total = int(existing["total_attempts"]) if existing else 0
                prev_correct = int(existing["correct_answers"]) if existing else 0
                prev_incorrect = int(existing["incorrect_answers"]) if existing else 0

                new_total = prev_total + 1
                new_correct = prev_correct + (1 if is_correct else 0)
                new_incorrect = prev_incorrect + (0 if is_correct else 1)
            else:
                prev_total = int(existing["total_attempts"]) if existing else 0
                prev_correct = int(existing["correct_answers"]) if existing else 0
                prev_incorrect = int(existing["incorrect_answers"]) if existing else 0

                new_correct = correct_answers if correct_answers is not None else prev_correct
                new_incorrect = (
                    incorrect_answers if incorrect_answers is not None else prev_incorrect
                )
                new_total = (
                    total_attempts
                    if total_attempts is not None
                    else max(prev_total, new_correct + new_incorrect)
                )

            if new_correct + new_incorrect > new_total:
                raise DatabaseValidationError(
                    "Sum of correct_answers and incorrect_answers cannot exceed total_attempts."
                )

            if validated_accuracy is not None:
                new_accuracy = validated_accuracy
            elif new_total > 0:
                new_accuracy = round((new_correct / new_total) * 100.0, 2)
            else:
                new_accuracy = 0.0

            new_mastery = (
                mastery_status
                if mastery_status is not None
                else _derive_mastery_status(new_accuracy, new_total)
            )

            conn.execute(
                """
                INSERT INTO concept_performance (
                    student_id, concept_id, total_attempts, correct_answers,
                    incorrect_answers, accuracy, mastery_status, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
                ON CONFLICT(student_id, concept_id) DO UPDATE SET
                    total_attempts = excluded.total_attempts,
                    correct_answers = excluded.correct_answers,
                    incorrect_answers = excluded.incorrect_answers,
                    accuracy = excluded.accuracy,
                    mastery_status = excluded.mastery_status,
                    updated_at = CURRENT_TIMESTAMP;
                """,
                (
                    student_id,
                    concept_id,
                    new_total,
                    new_correct,
                    new_incorrect,
                    new_accuracy,
                    new_mastery,
                ),
            )
            row = conn.execute(
                """
                SELECT * FROM concept_performance
                WHERE student_id = ? AND concept_id = ?;
                """,
                (student_id, concept_id),
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("update_concept_performance", exc) from exc


def get_concept_performance(
    student_id: int,
    *,
    concept_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve concept performance records for a student (optionally one concept)."""
    _require_positive_int(student_id, "student_id")
    if concept_id is not None:
        _require_positive_int(concept_id, "concept_id")

    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            if concept_id is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM concept_performance
                    WHERE student_id = ? AND concept_id = ?;
                    """,
                    (student_id, concept_id),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM concept_performance
                    WHERE student_id = ?
                    ORDER BY accuracy ASC, id ASC;
                    """,
                    (student_id,),
                ).fetchall()
            return [dict(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_concept_performance", exc) from exc


def get_student_detailed_concept_performance(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return concept performance joined with extracted concept metadata."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                """
                SELECT
                    cp.*,
                    ec.concept_name,
                    ec.difficulty AS concept_difficulty,
                    ec.document_id,
                    ec.source_pages
                FROM concept_performance cp
                JOIN extracted_concepts ec ON ec.id = cp.concept_id
                WHERE cp.student_id = ?
                ORDER BY cp.accuracy ASC, cp.id ASC;
                """,
                (student_id,),
            ).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["source_pages"] = _deserialize_json_list(
                    d.get("source_pages"), "source_pages"
                )
                d["difficulty_label"] = _DIFFICULTY_DISPLAY_MAP.get(
                    str(d.get("concept_difficulty", "medium")).lower(), "Intermediate"
                )
                results.append(d)
            return results
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_detailed_concept_performance", exc) from exc


def get_student_question_history(
    student_id: int,
    *,
    concept_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return chronological per-question answer history across submitted quiz attempts."""
    _require_positive_int(student_id, "student_id")
    if concept_id is not None:
        _require_positive_int(concept_id, "concept_id")

    ensure_database_initialized(db_path)
    clauses = ["qa.student_id = ?", "qa.status = 'submitted'"]
    params: list[Any] = [student_id]
    if concept_id is not None:
        clauses.append("qq.concept_id = ?")
        params.append(concept_id)

    where_sql = " AND ".join(clauses)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT
                    sa.id AS answer_id,
                    sa.attempt_id,
                    qa.quiz_id,
                    q.title AS quiz_title,
                    sa.question_id,
                    qq.question_text,
                    qq.difficulty AS question_difficulty,
                    qq.concept_id,
                    COALESCE(qq.concept_name, ec.concept_name) AS concept_name,
                    ec.difficulty AS concept_difficulty,
                    sa.selected_answer,
                    sa.is_correct,
                    sa.answered_at,
                    qa.submitted_at
                FROM student_answers sa
                JOIN quiz_attempts qa ON qa.id = sa.attempt_id
                JOIN quizzes q ON q.id = qa.quiz_id
                JOIN quiz_questions qq ON qq.id = sa.question_id
                LEFT JOIN extracted_concepts ec ON ec.id = qq.concept_id
                WHERE {where_sql}
                ORDER BY COALESCE(qa.submitted_at, qa.started_at) ASC, qa.id ASC, sa.id ASC;
                """,
                params,
            ).fetchall()
            results: list[dict[str, Any]] = []
            for r in rows:
                d = dict(r)
                d["is_correct"] = bool(d["is_correct"])
                d["question_difficulty_label"] = _DIFFICULTY_DISPLAY_MAP.get(
                    str(d.get("question_difficulty", "medium")).lower(), "Intermediate"
                )
                results.append(d)
            return results
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_question_history", exc) from exc


# ---------------------------------------------------------------------------
# Practice Session Operations
# ---------------------------------------------------------------------------


def _upsert_concept_performance_in_tx(
    conn: sqlite3.Connection,
    student_id: int,
    concept_id: int,
    *,
    total_inc: int,
    correct_inc: int,
) -> None:
    incorrect_inc = total_inc - correct_inc
    existing_perf = conn.execute(
        "SELECT * FROM concept_performance WHERE student_id = ? AND concept_id = ?;",
        (student_id, concept_id),
    ).fetchone()
    prev_total = int(existing_perf["total_attempts"]) if existing_perf else 0
    prev_correct = int(existing_perf["correct_answers"]) if existing_perf else 0
    prev_incorrect = int(existing_perf["incorrect_answers"]) if existing_perf else 0

    new_total = prev_total + total_inc
    new_correct = prev_correct + correct_inc
    new_incorrect = prev_incorrect + incorrect_inc
    new_accuracy = round((new_correct / new_total) * 100.0, 2) if new_total > 0 else 0.0
    new_mastery = _derive_mastery_status(new_accuracy, new_total)

    conn.execute(
        """
        INSERT INTO concept_performance (
            student_id, concept_id, total_attempts, correct_answers,
            incorrect_answers, accuracy, mastery_status, updated_at
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, CURRENT_TIMESTAMP)
        ON CONFLICT(student_id, concept_id) DO UPDATE SET
            total_attempts = excluded.total_attempts,
            correct_answers = excluded.correct_answers,
            incorrect_answers = excluded.incorrect_answers,
            accuracy = excluded.accuracy,
            mastery_status = excluded.mastery_status,
            updated_at = CURRENT_TIMESTAMP;
        """,
        (
            student_id,
            concept_id,
            new_total,
            new_correct,
            new_incorrect,
            new_accuracy,
            new_mastery,
        ),
    )


def _deserialize_practice_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    for json_col, target_col in (("questions_json", "questions"), ("feedback_json", "feedback")):
        raw = item.get(json_col) or "[]"
        try:
            parsed = json.loads(raw) if isinstance(raw, str) else list(raw)
        except (ValueError, TypeError):
            parsed = []
        item[target_col] = parsed if isinstance(parsed, list) else []
    return item


def create_pending_practice_session(
    student_id: int,
    concept_id: int,
    *,
    difficulty: str,
    questions: list[dict[str, Any]],
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Store an in-progress practice session with server-side answer keys cleanly."""
    _require_positive_int(student_id, "student_id")
    _require_positive_int(concept_id, "concept_id")
    if not isinstance(questions, list) or not questions:
        raise DatabaseValidationError("questions must be a non-empty list.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            concept = _ensure_exists(conn, "extracted_concepts", concept_id, "concept")
            if int(concept["student_id"]) != student_id:
                raise DatabaseValidationError(
                    f"Access denied: concept id={concept_id} does not belong to student_id={student_id}."
                )
            cursor = conn.execute(
                """
                INSERT INTO practice_sessions (
                    student_id, concept_id, total_questions, correct_answers, accuracy,
                    status, difficulty, questions_json, feedback_json
                )
                VALUES (?, ?, ?, 0, 0.0, 'in_progress', ?, ?, '[]');
                """,
                (
                    student_id,
                    concept_id,
                    len(questions),
                    difficulty.lower(),
                    json.dumps(questions),
                ),
            )
            row = conn.execute(
                """
                SELECT ps.*, ec.concept_name
                FROM practice_sessions ps
                JOIN extracted_concepts ec ON ec.id = ps.concept_id
                WHERE ps.id = ?;
                """,
                (cursor.lastrowid,),
            ).fetchone()
            return _deserialize_practice_row(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("create_pending_practice_session", exc) from exc


def get_practice_session(
    session_id: int,
    *,
    student_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a single practice session by ID, optionally verifying student ownership."""
    _require_positive_int(session_id, "session_id")
    if student_id is not None:
        _require_positive_int(student_id, "student_id")

    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            if student_id is not None:
                row = conn.execute(
                    """
                    SELECT ps.*, ec.concept_name
                    FROM practice_sessions ps
                    JOIN extracted_concepts ec ON ec.id = ps.concept_id
                    WHERE ps.id = ? AND ps.student_id = ?;
                    """,
                    (session_id, student_id),
                ).fetchone()
            else:
                row = conn.execute(
                    """
                    SELECT ps.*, ec.concept_name
                    FROM practice_sessions ps
                    JOIN extracted_concepts ec ON ec.id = ps.concept_id
                    WHERE ps.id = ?;
                    """,
                    (session_id,),
                ).fetchone()
            return _deserialize_practice_row(row) if row is not None else None
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_practice_session", exc) from exc


def finalize_pending_practice_session_atomic(
    session_id: int,
    student_id: int,
    *,
    total_questions: int,
    correct_answers: int,
    accuracy: float,
    feedback: list[dict[str, Any]],
    update_performance: bool = True,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Atomically finalize a pending practice session and guard against duplicate submission."""
    _require_positive_int(session_id, "session_id")
    _require_positive_int(student_id, "student_id")
    validated_acc = _validate_accuracy(accuracy)
    assert validated_acc is not None

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM practice_sessions WHERE id = ? AND student_id = ?;",
                (session_id, student_id),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(
                    f"practice_session with id={session_id} for student_id={student_id} does not exist."
                )
            if row["status"] == "submitted":
                raise DuplicateRecordError(
                    f"Practice session id={session_id} has already been submitted."
                )

            concept_id = int(row["concept_id"])
            conn.execute(
                """
                UPDATE practice_sessions
                SET total_questions = ?,
                    correct_answers = ?,
                    accuracy = ?,
                    feedback_json = ?,
                    status = 'submitted',
                    submitted_at = CURRENT_TIMESTAMP
                WHERE id = ? AND student_id = ?;
                """,
                (
                    total_questions,
                    correct_answers,
                    validated_acc,
                    json.dumps(feedback),
                    session_id,
                    student_id,
                ),
            )
            if update_performance:
                _upsert_concept_performance_in_tx(
                    conn,
                    student_id,
                    concept_id,
                    total_inc=total_questions,
                    correct_inc=correct_answers,
                )
            conn.execute(
                """
                INSERT INTO learning_progress (
                    student_id, concept_id, activity_type, activity_reference_id, accuracy
                )
                VALUES (?, ?, 'practice', ?, ?);
                """,
                (student_id, concept_id, session_id, validated_acc),
            )
            updated = conn.execute(
                """
                SELECT ps.*, ec.concept_name
                FROM practice_sessions ps
                JOIN extracted_concepts ec ON ec.id = ps.concept_id
                WHERE ps.id = ?;
                """,
                (session_id,),
            ).fetchone()
            return _deserialize_practice_row(updated)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("finalize_pending_practice_session_atomic", exc) from exc


def save_practice_session_atomic(
    student_id: int,
    concept_id: int,
    *,
    total_questions: int,
    correct_answers: int,
    accuracy: Optional[float] = None,
    update_performance: bool = True,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Atomically save a completed practice session, update concept_performance, and record learning_progress."""
    _require_positive_int(student_id, "student_id")
    _require_positive_int(concept_id, "concept_id")
    if isinstance(total_questions, bool) or not isinstance(total_questions, int) or total_questions <= 0:
        raise DatabaseValidationError("total_questions must be a positive integer.")
    if isinstance(correct_answers, bool) or not isinstance(correct_answers, int) or correct_answers < 0:
        raise DatabaseValidationError("correct_answers must be a non-negative integer.")
    if correct_answers > total_questions:
        raise DatabaseValidationError("correct_answers cannot exceed total_questions.")

    computed_acc = (
        round((correct_answers / total_questions) * 100.0, 2)
        if accuracy is None
        else _validate_accuracy(accuracy)
    )
    assert computed_acc is not None

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            _ensure_exists(conn, "extracted_concepts", concept_id, "concept")

            cursor = conn.execute(
                """
                INSERT INTO practice_sessions (
                    student_id, concept_id, total_questions, correct_answers, accuracy,
                    status, submitted_at
                )
                VALUES (?, ?, ?, ?, ?, 'submitted', CURRENT_TIMESTAMP);
                """,
                (student_id, concept_id, total_questions, correct_answers, computed_acc),
            )
            session_id = int(cursor.lastrowid)

            if update_performance:
                _upsert_concept_performance_in_tx(
                    conn,
                    student_id,
                    concept_id,
                    total_inc=total_questions,
                    correct_inc=correct_answers,
                )

            conn.execute(
                """
                INSERT INTO learning_progress (
                    student_id, concept_id, activity_type, activity_reference_id, accuracy
                )
                VALUES (?, ?, 'practice', ?, ?);
                """,
                (student_id, concept_id, session_id, computed_acc),
            )

            row = conn.execute(
                "SELECT * FROM practice_sessions WHERE id = ?;", (session_id,)
            ).fetchone()
            return _deserialize_practice_row(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_practice_session_atomic", exc) from exc


def get_student_practice_sessions(
    student_id: int,
    *,
    concept_id: Optional[int] = None,
    include_pending: bool = False,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve practice sessions for a student with concept names (submitted-only by default)."""
    _require_positive_int(student_id, "student_id")
    if concept_id is not None:
        _require_positive_int(concept_id, "concept_id")

    ensure_database_initialized(db_path)
    clauses = ["ps.student_id = ?"]
    params: list[Any] = [student_id]
    if not include_pending:
        clauses.append("ps.status = 'submitted'")
    if concept_id is not None:
        clauses.append("ps.concept_id = ?")
        params.append(concept_id)

    where_sql = " AND ".join(clauses)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT ps.*, ec.concept_name
                FROM practice_sessions ps
                JOIN extracted_concepts ec ON ec.id = ps.concept_id
                WHERE {where_sql}
                ORDER BY ps.created_at DESC, ps.id DESC;
                """,
                params,
            ).fetchall()
            return [_deserialize_practice_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_practice_sessions", exc) from exc


# ---------------------------------------------------------------------------
# Study Plan Operations
# ---------------------------------------------------------------------------


def calculate_plan_completion_stats(activities: list[dict[str, Any]]) -> dict[str, Any]:
    """Calculate deterministic completion counts and percentage for study plan activities."""
    total_count = len(activities)
    active_items = [a for a in activities if a.get("completion_status") != "skipped"]
    denominator = len(active_items)
    completed_count = sum(1 for a in activities if a.get("completion_status") == "completed")
    skipped_count = sum(1 for a in activities if a.get("completion_status") == "skipped")
    in_progress_count = sum(1 for a in activities if a.get("completion_status") == "in_progress")
    pending_count = sum(1 for a in activities if a.get("completion_status") == "pending")
    total_minutes = sum(int(a.get("estimated_minutes") or 0) for a in active_items)
    completed_minutes = sum(
        int(a.get("estimated_minutes") or 0)
        for a in activities
        if a.get("completion_status") == "completed"
    )
    completion_pct = round((completed_count / denominator) * 100.0, 2) if denominator > 0 else 0.0
    return {
        "total_activities": total_count,
        "active_activities": denominator,
        "completed_activities": completed_count,
        "in_progress_activities": in_progress_count,
        "pending_activities": pending_count,
        "skipped_activities": skipped_count,
        "total_minutes": total_minutes,
        "completed_minutes": completed_minutes,
        "completion_percentage": completion_pct,
    }


def _deserialize_study_plan_row(
    plan_row: sqlite3.Row | dict[str, Any],
    activities: list[dict[str, Any]],
) -> dict[str, Any]:
    plan = dict(plan_row)
    raw_days = plan.get("preferred_days_json") or "[]"
    try:
        parsed_days = json.loads(raw_days) if isinstance(raw_days, str) else list(raw_days)
    except (ValueError, TypeError):
        parsed_days = []
    plan["preferred_days"] = [str(d) for d in parsed_days] if isinstance(parsed_days, list) else []
    plan["is_starter_plan"] = bool(plan.get("is_starter_plan", 0))
    plan["activities"] = activities
    plan.update(calculate_plan_completion_stats(activities))
    return plan


def _insert_study_activities_in_tx(
    conn: sqlite3.Connection,
    study_plan_id: int,
    activities: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    inserted_ids: list[int] = []
    for idx, item in enumerate(activities):
        if not isinstance(item, dict):
            raise DatabaseValidationError("Each activity must be a dictionary.")
        concept_id = item.get("concept_id")
        if concept_id is not None:
            _ensure_exists(conn, "extracted_concepts", concept_id, "concept")

        activity_title = _require_non_empty_str(
            item.get("activity_title"), "activity_title"
        )
        priority = _validate_choice(
            item.get("priority", "medium"), VALID_PRIORITIES, "priority"
        )
        activity_type = _validate_choice(
            item.get("activity_type", "study"),
            VALID_STUDY_ACTIVITY_TYPES,
            "activity_type",
        )
        estimated_minutes = item.get("estimated_minutes", 30)
        if (
            isinstance(estimated_minutes, bool)
            or not isinstance(estimated_minutes, int)
            or estimated_minutes <= 0
        ):
            raise DatabaseValidationError(
                "estimated_minutes must be a positive integer."
            )
        completion_status = _validate_choice(
            item.get("completion_status", "pending"),
            VALID_COMPLETION_STATUSES,
            "completion_status",
        )
        day_index = item.get("day_index")
        if day_index is not None and (
            isinstance(day_index, bool) or not isinstance(day_index, int) or day_index < 1
        ):
            raise DatabaseValidationError("day_index must be a positive integer or None.")
        sort_order = item.get("sort_order", idx)
        if isinstance(sort_order, bool) or not isinstance(sort_order, int):
            raise DatabaseValidationError("sort_order must be an integer.")

        cursor = conn.execute(
            """
            INSERT INTO study_plan_activities (
                study_plan_id, concept_id, concept_name, activity_title, activity_type,
                description, priority, estimated_minutes, scheduled_date, day_index,
                sort_order, recommended_resource, recommendation_reason,
                completion_status, completed_at
            )
            VALUES (
                ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?,
                CASE WHEN ? = 'completed' THEN CURRENT_TIMESTAMP ELSE NULL END
            );
            """,
            (
                study_plan_id,
                concept_id,
                item.get("concept_name"),
                activity_title,
                activity_type,
                item.get("description"),
                priority,
                estimated_minutes,
                item.get("scheduled_date"),
                day_index,
                sort_order,
                item.get("recommended_resource"),
                item.get("recommendation_reason"),
                completion_status,
                completion_status,
            ),
        )
        inserted_ids.append(int(cursor.lastrowid))

    conn.execute(
        "UPDATE study_plans SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
        (study_plan_id,),
    )
    placeholders = ",".join("?" for _ in inserted_ids)
    rows = conn.execute(
        f"""
        SELECT * FROM study_plan_activities
        WHERE id IN ({placeholders})
        ORDER BY COALESCE(scheduled_date, '9999-12-31') ASC, COALESCE(sort_order, 0) ASC, id ASC;
        """,
        inserted_ids,
    ).fetchall()
    return [dict(r) for r in rows]


def create_study_plan(
    student_id: int,
    title: str,
    *,
    description: Optional[str] = None,
    status: str = "active",
    daily_minutes: int = 30,
    duration_days: int = 7,
    intensity: str = "Balanced",
    preferred_days: Optional[list[str]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    is_starter_plan: bool = False,
    ai_guidance: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create a study plan header for a student."""
    _require_positive_int(student_id, "student_id")
    clean_title = _require_non_empty_str(title, "title")
    valid_status = _validate_choice(status, VALID_STUDY_PLAN_STATUSES, "status")
    _require_positive_int(daily_minutes, "daily_minutes")
    _require_positive_int(duration_days, "duration_days")
    valid_intensity = _validate_choice(intensity, VALID_STUDY_INTENSITIES, "intensity")
    preferred_days_json = json.dumps(list(preferred_days or []))

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            cursor = conn.execute(
                """
                INSERT INTO study_plans (
                    student_id, title, description, status, daily_minutes,
                    duration_days, intensity, preferred_days_json, start_date,
                    end_date, is_starter_plan, ai_guidance
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    clean_title,
                    description,
                    valid_status,
                    daily_minutes,
                    duration_days,
                    valid_intensity,
                    preferred_days_json,
                    start_date,
                    end_date,
                    1 if is_starter_plan else 0,
                    ai_guidance,
                ),
            )
            row = conn.execute(
                "SELECT * FROM study_plans WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            return _deserialize_study_plan_row(row, [])
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("create_study_plan", exc) from exc


def save_study_activities(
    study_plan_id: int,
    activities: list[dict[str, Any]],
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Atomically store study plan activities and update plan timestamp."""
    _require_positive_int(study_plan_id, "study_plan_id")
    if not isinstance(activities, list) or not activities:
        raise DatabaseValidationError("activities must be a non-empty list of dicts.")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "study_plans", study_plan_id, "study_plan")
            return _insert_study_activities_in_tx(conn, study_plan_id, activities)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_study_activities", exc) from exc


def save_generated_study_plan_atomic(
    student_id: int,
    title: str,
    activities: list[dict[str, Any]],
    *,
    description: Optional[str] = None,
    daily_minutes: int = 30,
    duration_days: int = 7,
    intensity: str = "Balanced",
    preferred_days: Optional[list[str]] = None,
    start_date: Optional[str] = None,
    end_date: Optional[str] = None,
    is_starter_plan: bool = False,
    ai_guidance: Optional[str] = None,
    archive_previous_active: bool = True,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Atomically persist a generated study plan, optionally archiving older active plans."""
    _require_positive_int(student_id, "student_id")
    clean_title = _require_non_empty_str(title, "title")
    _require_positive_int(daily_minutes, "daily_minutes")
    _require_positive_int(duration_days, "duration_days")
    valid_intensity = _validate_choice(intensity, VALID_STUDY_INTENSITIES, "intensity")
    if not isinstance(activities, list) or not activities:
        raise DatabaseValidationError("activities must be a non-empty list of dicts.")

    preferred_days_json = json.dumps(list(preferred_days or []))
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            if archive_previous_active:
                conn.execute(
                    """
                    UPDATE study_plans
                    SET status = 'archived', updated_at = CURRENT_TIMESTAMP
                    WHERE student_id = ? AND status = 'active';
                    """,
                    (student_id,),
                )
            cursor = conn.execute(
                """
                INSERT INTO study_plans (
                    student_id, title, description, status, daily_minutes,
                    duration_days, intensity, preferred_days_json, start_date,
                    end_date, is_starter_plan, ai_guidance
                )
                VALUES (?, ?, ?, 'active', ?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    clean_title,
                    description,
                    daily_minutes,
                    duration_days,
                    valid_intensity,
                    preferred_days_json,
                    start_date,
                    end_date,
                    1 if is_starter_plan else 0,
                    ai_guidance,
                ),
            )
            plan_id = int(cursor.lastrowid)
            saved_activities = _insert_study_activities_in_tx(conn, plan_id, activities)
            plan_row = conn.execute(
                "SELECT * FROM study_plans WHERE id = ?;", (plan_id,)
            ).fetchone()
            return _deserialize_study_plan_row(plan_row, saved_activities)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_generated_study_plan_atomic", exc) from exc


def update_activity_status(
    activity_id: int,
    completion_status: str,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Update the completion status of a study plan activity."""
    _require_positive_int(activity_id, "activity_id")
    valid_status = _validate_choice(
        completion_status, VALID_COMPLETION_STATUSES, "completion_status"
    )

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            activity = _ensure_exists(
                conn, "study_plan_activities", activity_id, "study_plan_activity"
            )
            conn.execute(
                """
                UPDATE study_plan_activities
                SET completion_status = ?,
                    completed_at = CASE WHEN ? = 'completed' THEN CURRENT_TIMESTAMP ELSE NULL END
                WHERE id = ?;
                """,
                (valid_status, valid_status, activity_id),
            )
            conn.execute(
                "UPDATE study_plans SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (activity["study_plan_id"],),
            )
            row = conn.execute(
                "SELECT * FROM study_plan_activities WHERE id = ?;", (activity_id,)
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("update_activity_status", exc) from exc


def get_study_plan(
    study_plan_id: Optional[int] = None,
    *,
    student_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Fetch a study plan with its ordered activities by plan ID or latest for a student."""
    if study_plan_id is None and student_id is None:
        raise DatabaseValidationError("Either study_plan_id or student_id must be provided.")
    if study_plan_id is not None:
        _require_positive_int(study_plan_id, "study_plan_id")
    if student_id is not None:
        _require_positive_int(student_id, "student_id")

    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            if study_plan_id is not None:
                plan_row = conn.execute(
                    "SELECT * FROM study_plans WHERE id = ?;", (study_plan_id,)
                ).fetchone()
            else:
                plan_row = conn.execute(
                    """
                    SELECT * FROM study_plans
                    WHERE student_id = ?
                    ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,
                             created_at DESC,
                             id DESC
                    LIMIT 1;
                    """,
                    (student_id,),
                ).fetchone()

            if plan_row is None:
                return None

            activities = conn.execute(
                """
                SELECT * FROM study_plan_activities
                WHERE study_plan_id = ?
                ORDER BY COALESCE(scheduled_date, '9999-12-31') ASC,
                         COALESCE(sort_order, 0) ASC,
                         id ASC;
                """,
                (plan_row["id"],),
            ).fetchall()
            return _deserialize_study_plan_row(plan_row, [dict(a) for a in activities])
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_study_plan", exc) from exc


def get_active_study_plan(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Fetch the student's current active study plan and ordered activities, if any."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            plan_row = conn.execute(
                """
                SELECT * FROM study_plans
                WHERE student_id = ? AND status = 'active'
                ORDER BY created_at DESC, id DESC
                LIMIT 1;
                """,
                (student_id,),
            ).fetchone()
            if plan_row is None:
                return None
            activities = conn.execute(
                """
                SELECT * FROM study_plan_activities
                WHERE study_plan_id = ?
                ORDER BY COALESCE(scheduled_date, '9999-12-31') ASC,
                         COALESCE(sort_order, 0) ASC,
                         id ASC;
                """,
                (plan_row["id"],),
            ).fetchall()
            return _deserialize_study_plan_row(plan_row, [dict(a) for a in activities])
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_active_study_plan", exc) from exc


def get_student_study_plans(
    student_id: int,
    *,
    include_archived: bool = True,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """List a student's study plans ordered with active plans first and completion stats."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            if include_archived:
                plan_rows = conn.execute(
                    """
                    SELECT * FROM study_plans
                    WHERE student_id = ?
                    ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,
                             created_at DESC,
                             id DESC;
                    """,
                    (student_id,),
                ).fetchall()
            else:
                plan_rows = conn.execute(
                    """
                    SELECT * FROM study_plans
                    WHERE student_id = ? AND status != 'archived'
                    ORDER BY CASE status WHEN 'active' THEN 0 WHEN 'completed' THEN 1 ELSE 2 END,
                             created_at DESC,
                             id DESC;
                    """,
                    (student_id,),
                ).fetchall()

            results: list[dict[str, Any]] = []
            for prow in plan_rows:
                activities = conn.execute(
                    """
                    SELECT * FROM study_plan_activities
                    WHERE study_plan_id = ?
                    ORDER BY COALESCE(scheduled_date, '9999-12-31') ASC,
                             COALESCE(sort_order, 0) ASC,
                             id ASC;
                    """,
                    (prow["id"],),
                ).fetchall()
                results.append(
                    _deserialize_study_plan_row(prow, [dict(a) for a in activities])
                )
            return results
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_study_plans", exc) from exc


def update_study_plan_status(
    study_plan_id: int,
    status: str,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Update the status of a study plan ('active', 'completed', or 'archived')."""
    _require_positive_int(study_plan_id, "study_plan_id")
    valid_status = _validate_choice(status, VALID_STUDY_PLAN_STATUSES, "status")
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "study_plans", study_plan_id, "study_plan")
            conn.execute(
                """
                UPDATE study_plans
                SET status = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ?;
                """,
                (valid_status, study_plan_id),
            )
            plan_row = conn.execute(
                "SELECT * FROM study_plans WHERE id = ?;", (study_plan_id,)
            ).fetchone()
            activities = conn.execute(
                """
                SELECT * FROM study_plan_activities
                WHERE study_plan_id = ?
                ORDER BY COALESCE(scheduled_date, '9999-12-31') ASC,
                         COALESCE(sort_order, 0) ASC,
                         id ASC;
                """,
                (study_plan_id,),
            ).fetchall()
            return _deserialize_study_plan_row(plan_row, [dict(a) for a in activities])
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("update_study_plan_status", exc) from exc


def archive_study_plan(
    study_plan_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Archive a study plan non-destructively so its history remains preserved."""
    return update_study_plan_status(study_plan_id, "archived", db_path=db_path)


# ---------------------------------------------------------------------------
# Learning Progress Operations
# ---------------------------------------------------------------------------


def record_learning_progress(
    student_id: int,
    activity_type: str,
    *,
    concept_id: Optional[int] = None,
    activity_reference_id: Optional[int] = None,
    accuracy: Optional[float] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Record a timestamped learning progress event for analytics."""
    _require_positive_int(student_id, "student_id")
    _validate_choice(activity_type, VALID_ACTIVITY_TYPES, "activity_type")
    if concept_id is not None:
        _require_positive_int(concept_id, "concept_id")
    if activity_reference_id is not None:
        _require_positive_int(activity_reference_id, "activity_reference_id")
    validated_accuracy = _validate_accuracy(accuracy, allow_none=True)

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            if concept_id is not None:
                _ensure_exists(conn, "extracted_concepts", concept_id, "concept")

            cursor = conn.execute(
                """
                INSERT INTO learning_progress (
                    student_id, concept_id, activity_type,
                    activity_reference_id, accuracy
                )
                VALUES (?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    concept_id,
                    activity_type,
                    activity_reference_id,
                    validated_accuracy,
                ),
            )
            row = conn.execute(
                "SELECT * FROM learning_progress WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("record_learning_progress", exc) from exc


def get_learning_progress(
    student_id: int,
    *,
    concept_id: Optional[int] = None,
    activity_type: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve chronological learning progress records for a student."""
    _require_positive_int(student_id, "student_id")
    if concept_id is not None:
        _require_positive_int(concept_id, "concept_id")
    if activity_type is not None:
        _validate_choice(activity_type, VALID_ACTIVITY_TYPES, "activity_type")

    ensure_database_initialized(db_path)
    clauses = ["student_id = ?"]
    params: list[Any] = [student_id]
    if concept_id is not None:
        clauses.append("concept_id = ?")
        params.append(concept_id)
    if activity_type is not None:
        clauses.append("activity_type = ?")
        params.append(activity_type)

    where_sql = " AND ".join(clauses)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT * FROM learning_progress
                WHERE {where_sql}
                ORDER BY recorded_at ASC, id ASC;
                """,
                params,
            ).fetchall()
            return [dict(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_learning_progress", exc) from exc


# ---------------------------------------------------------------------------
# Chat Conversation & Message Operations (Phase 8)
# ---------------------------------------------------------------------------


def _serialize_json_object(value: Any, field_name: str) -> str:
    if value is None:
        return "{}"
    if isinstance(value, str):
        try:
            parsed = json.loads(value)
        except json.JSONDecodeError as exc:
            raise DatabaseValidationError(f"{field_name} must be valid JSON object: {exc}") from exc
        if not isinstance(parsed, dict):
            raise DatabaseValidationError(f"{field_name} JSON must decode to a dict.")
        return json.dumps(parsed)
    if not isinstance(value, dict):
        raise DatabaseValidationError(f"{field_name} must be a dict or JSON object string.")
    return json.dumps(value)


def _deserialize_chat_message_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    msg = dict(row)
    raw_refs = msg.get("source_references_json") or "[]"
    raw_meta = msg.get("metadata_json") or "{}"
    try:
        refs = json.loads(raw_refs) if isinstance(raw_refs, str) else list(raw_refs)
    except (ValueError, TypeError):
        refs = []
    try:
        meta = json.loads(raw_meta) if isinstance(raw_meta, str) else dict(raw_meta)
    except (ValueError, TypeError):
        meta = {}
    msg["source_references"] = refs if isinstance(refs, list) else []
    msg["metadata"] = meta if isinstance(meta, dict) else {}
    return msg


def _ensure_conversation_owned(
    conn: sqlite3.Connection,
    conversation_id: int,
    student_id: int,
) -> sqlite3.Row:
    _require_positive_int(conversation_id, "conversation_id")
    _require_positive_int(student_id, "student_id")
    row = conn.execute(
        "SELECT * FROM chat_conversations WHERE id = ? AND student_id = ?;",
        (conversation_id, student_id),
    ).fetchone()
    if row is None:
        raise RecordNotFoundError(
            f"chat_conversation with id={conversation_id} for student_id={student_id} does not exist."
        )
    return row


def create_chat_conversation(
    student_id: int,
    *,
    title: str = "New Conversation",
    document_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create a chat conversation owned by a student."""
    _require_positive_int(student_id, "student_id")
    clean_title = _require_non_empty_str(title, "title")[:160]
    if document_id is not None:
        _require_positive_int(document_id, "document_id")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            if document_id is not None:
                doc_row = _ensure_exists(conn, "uploaded_documents", document_id, "document")
                if int(doc_row["student_id"]) != student_id:
                    raise DatabaseValidationError(
                        f"Document id={document_id} does not belong to student_id={student_id}."
                    )
            cursor = conn.execute(
                """
                INSERT INTO chat_conversations (student_id, document_id, title, status)
                VALUES (?, ?, ?, 'active');
                """,
                (student_id, document_id, clean_title),
            )
            row = conn.execute(
                "SELECT * FROM chat_conversations WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            conv = dict(row)
            conv["messages"] = []
            return conv
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("create_chat_conversation", exc) from exc


def get_chat_conversation(
    conversation_id: int,
    *,
    student_id: int,
    include_messages: bool = True,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve a conversation strictly scoped to its owning student."""
    _require_positive_int(conversation_id, "conversation_id")
    _require_positive_int(student_id, "student_id")

    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM chat_conversations WHERE id = ? AND student_id = ?;",
                (conversation_id, student_id),
            ).fetchone()
            if row is None:
                return None
            conv = dict(row)
            if include_messages:
                msg_rows = conn.execute(
                    """
                    SELECT * FROM chat_messages
                    WHERE conversation_id = ?
                    ORDER BY created_at ASC, id ASC;
                    """,
                    (conversation_id,),
                ).fetchall()
                conv["messages"] = [_deserialize_chat_message_row(m) for m in msg_rows]
            return conv
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_chat_conversation", exc) from exc


def list_student_chat_conversations(
    student_id: int,
    *,
    include_archived: bool = False,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """List conversations belonging to a student ordered by most recently updated."""
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            status_clause = "" if include_archived else "AND c.status = 'active'"
            rows = conn.execute(
                f"""
                SELECT c.*,
                       (SELECT COUNT(*) FROM chat_messages m WHERE m.conversation_id = c.id) AS message_count
                FROM chat_conversations c
                WHERE c.student_id = ? {status_clause}
                ORDER BY c.updated_at DESC, c.id DESC;
                """,
                (student_id,),
            ).fetchall()
            return [dict(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("list_student_chat_conversations", exc) from exc


def rename_chat_conversation(
    conversation_id: int,
    student_id: int,
    title: str,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Rename a student's conversation."""
    clean_title = _require_non_empty_str(title, "title")[:160]
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_conversation_owned(conn, conversation_id, student_id)
            conn.execute(
                """
                UPDATE chat_conversations
                SET title = ?, updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND student_id = ?;
                """,
                (clean_title, conversation_id, student_id),
            )
            row = conn.execute(
                "SELECT * FROM chat_conversations WHERE id = ?;", (conversation_id,)
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("rename_chat_conversation", exc) from exc


def add_chat_message(
    conversation_id: int,
    student_id: int,
    role: str,
    content: str,
    *,
    source_references: Optional[list[dict[str, Any]]] = None,
    metadata: Optional[dict[str, Any]] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Persist a single chat message inside an explicit transaction."""
    valid_role = _validate_choice(role, VALID_CHAT_ROLES, "role")
    clean_content = _require_non_empty_str(content, "content")
    refs_json = json.dumps(list(source_references or []))
    meta_json = _serialize_json_object(metadata, "metadata")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_conversation_owned(conn, conversation_id, student_id)
            cursor = conn.execute(
                """
                INSERT INTO chat_messages (
                    conversation_id, role, content, source_references_json, metadata_json
                )
                VALUES (?, ?, ?, ?, ?);
                """,
                (conversation_id, valid_role, clean_content, refs_json, meta_json),
            )
            conn.execute(
                "UPDATE chat_conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                (conversation_id,),
            )
            row = conn.execute(
                "SELECT * FROM chat_messages WHERE id = ?;", (cursor.lastrowid,)
            ).fetchone()
            return _deserialize_chat_message_row(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("add_chat_message", exc) from exc


def save_chat_turn_atomic(
    conversation_id: int,
    student_id: int,
    user_content: str,
    assistant_content: str,
    *,
    assistant_source_references: Optional[list[dict[str, Any]]] = None,
    assistant_metadata: Optional[dict[str, Any]] = None,
    user_metadata: Optional[dict[str, Any]] = None,
    auto_title: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Atomically store a user question and verified assistant response in one transaction."""
    clean_user = _require_non_empty_str(user_content, "user_content")
    clean_assistant = _require_non_empty_str(assistant_content, "assistant_content")
    refs_json = json.dumps(list(assistant_source_references or []))
    user_meta_json = _serialize_json_object(user_metadata, "user_metadata")
    asst_meta_json = _serialize_json_object(assistant_metadata, "assistant_metadata")

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            conv_row = _ensure_conversation_owned(conn, conversation_id, student_id)
            u_cur = conn.execute(
                """
                INSERT INTO chat_messages (
                    conversation_id, role, content, source_references_json, metadata_json
                )
                VALUES (?, 'user', ?, '[]', ?);
                """,
                (conversation_id, clean_user, user_meta_json),
            )
            a_cur = conn.execute(
                """
                INSERT INTO chat_messages (
                    conversation_id, role, content, source_references_json, metadata_json
                )
                VALUES (?, 'assistant', ?, ?, ?);
                """,
                (conversation_id, clean_assistant, refs_json, asst_meta_json),
            )
            if auto_title and conv_row["title"] == "New Conversation":
                clean_title = _require_non_empty_str(auto_title, "auto_title")[:160]
                conn.execute(
                    """
                    UPDATE chat_conversations
                    SET title = ?, updated_at = CURRENT_TIMESTAMP
                    WHERE id = ?;
                    """,
                    (clean_title, conversation_id),
                )
            else:
                conn.execute(
                    "UPDATE chat_conversations SET updated_at = CURRENT_TIMESTAMP WHERE id = ?;",
                    (conversation_id,),
                )
            u_row = conn.execute(
                "SELECT * FROM chat_messages WHERE id = ?;", (u_cur.lastrowid,)
            ).fetchone()
            a_row = conn.execute(
                "SELECT * FROM chat_messages WHERE id = ?;", (a_cur.lastrowid,)
            ).fetchone()
            return _deserialize_chat_message_row(u_row), _deserialize_chat_message_row(a_row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("save_chat_turn_atomic", exc) from exc


def get_chat_messages(
    conversation_id: int,
    *,
    student_id: int,
    limit: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Fetch chronological messages for a student-owned conversation."""
    if limit is not None:
        _require_positive_int(limit, "limit")
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            _ensure_conversation_owned(conn, conversation_id, student_id)
            if limit is not None:
                rows = conn.execute(
                    """
                    SELECT * FROM (
                        SELECT * FROM chat_messages
                        WHERE conversation_id = ?
                        ORDER BY created_at DESC, id DESC
                        LIMIT ?
                    ) sub
                    ORDER BY created_at ASC, id ASC;
                    """,
                    (conversation_id, limit),
                ).fetchall()
            else:
                rows = conn.execute(
                    """
                    SELECT * FROM chat_messages
                    WHERE conversation_id = ?
                    ORDER BY created_at ASC, id ASC;
                    """,
                    (conversation_id,),
                ).fetchall()
            return [_deserialize_chat_message_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_chat_messages", exc) from exc


def clear_chat_conversation(
    conversation_id: int,
    student_id: int,
    *,
    delete_conversation: bool = False,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Clear all messages in a conversation or delete the conversation with cascade."""
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_conversation_owned(conn, conversation_id, student_id)
            if delete_conversation:
                conn.execute(
                    "DELETE FROM chat_conversations WHERE id = ? AND student_id = ?;",
                    (conversation_id, student_id),
                )
                return {"conversation_id": conversation_id, "deleted": True, "messages_cleared": True}
            conn.execute(
                "DELETE FROM chat_messages WHERE conversation_id = ?;",
                (conversation_id,),
            )
            conn.execute(
                """
                UPDATE chat_conversations
                SET updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND student_id = ?;
                """,
                (conversation_id, student_id),
            )
            return {"conversation_id": conversation_id, "deleted": False, "messages_cleared": True}
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("clear_chat_conversation", exc) from exc


def archive_chat_conversation(
    conversation_id: int,
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Archive a student's chat conversation cleanly."""
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_conversation_owned(conn, conversation_id, student_id)
            conn.execute(
                """
                UPDATE chat_conversations
                SET status = 'archived', updated_at = CURRENT_TIMESTAMP
                WHERE id = ? AND student_id = ?;
                """,
                (conversation_id, student_id),
            )
            row = conn.execute(
                "SELECT * FROM chat_conversations WHERE id = ?;", (conversation_id,)
            ).fetchone()
            return dict(row)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("archive_chat_conversation", exc) from exc


# ---------------------------------------------------------------------------
# Chunk Embedding Persistence Operations (Phase 9)
# ---------------------------------------------------------------------------


def _validate_embedding_vector(vector: Any) -> list[float]:
    if isinstance(vector, str):
        try:
            vector = json.loads(vector)
        except json.JSONDecodeError as exc:
            raise DatabaseValidationError(f"Invalid embedding_json: {exc}") from exc
    if not isinstance(vector, list) or not vector:
        raise DatabaseValidationError("embedding vector must be a non-empty list of floats.")
    cleaned: list[float] = []
    for val in vector:
        if isinstance(val, bool) or not isinstance(val, (int, float)):
            raise DatabaseValidationError("embedding values must be numeric.")
        num = float(val)
        if not math.isfinite(num):
            raise DatabaseValidationError("embedding values must be finite numbers.")
        cleaned.append(num)
    return cleaned


def _deserialize_chunk_embedding_row(row: sqlite3.Row | dict[str, Any]) -> dict[str, Any]:
    item = dict(row)
    raw_json = item.get("embedding_json") or "[]"
    try:
        parsed = json.loads(raw_json) if isinstance(raw_json, str) else list(raw_json)
    except (ValueError, TypeError):
        parsed = []
    item["embedding"] = parsed if isinstance(parsed, list) else []
    return item


def upsert_chunk_embeddings(
    student_id: int,
    records: list[dict[str, Any]],
    *,
    db_path: Optional[Path | str] = None,
) -> int:
    """Atomically store or update chunk embeddings strictly owned by ``student_id``."""
    _require_positive_int(student_id, "student_id")
    if not isinstance(records, list):
        raise DatabaseValidationError("records must be a list of dicts.")
    if not records:
        return 0

    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            upserted = 0
            for item in records:
                if not isinstance(item, dict):
                    raise DatabaseValidationError("Each embedding record must be a dict.")
                chunk_db_id = _require_positive_int(item.get("chunk_id"), "chunk_id")
                document_id = _require_positive_int(item.get("document_id"), "document_id")
                embedding_model = _require_non_empty_str(
                    item.get("embedding_model"), "embedding_model"
                )
                content_hash = _require_non_empty_str(
                    item.get("content_hash"), "content_hash"
                )
                vector = _validate_embedding_vector(item.get("embedding"))
                dims = len(vector)

                # Enforce chunk -> document -> student ownership before storing
                ownership = conn.execute(
                    """
                    SELECT c.id, c.document_id, d.student_id
                    FROM document_chunks c
                    JOIN uploaded_documents d ON d.id = c.document_id
                    WHERE c.id = ?;
                    """,
                    (chunk_db_id,),
                ).fetchone()
                if ownership is None:
                    raise RecordNotFoundError(
                        f"document_chunk with id={chunk_db_id} does not exist."
                    )
                if int(ownership["document_id"]) != document_id:
                    raise DatabaseValidationError(
                        f"Chunk id={chunk_db_id} does not belong to document_id={document_id}."
                    )
                if int(ownership["student_id"]) != student_id:
                    raise DatabaseValidationError(
                        f"Access denied: chunk id={chunk_db_id} does not belong to student_id={student_id}."
                    )

                conn.execute(
                    """
                    INSERT INTO chunk_embeddings (
                        chunk_id, document_id, student_id, embedding_model,
                        dimensions, content_hash, embedding_json
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?)
                    ON CONFLICT(chunk_id) DO UPDATE SET
                        document_id = excluded.document_id,
                        student_id = excluded.student_id,
                        embedding_model = excluded.embedding_model,
                        dimensions = excluded.dimensions,
                        content_hash = excluded.content_hash,
                        embedding_json = excluded.embedding_json,
                        updated_at = CURRENT_TIMESTAMP;
                    """,
                    (
                        chunk_db_id,
                        document_id,
                        student_id,
                        embedding_model,
                        dims,
                        content_hash,
                        json.dumps(vector),
                    ),
                )
                upserted += 1
            return upserted
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("upsert_chunk_embeddings", exc) from exc


def get_student_chunk_embeddings(
    student_id: int,
    *,
    document_id: Optional[int] = None,
    embedding_model: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve stored chunk embeddings paired with chunk metadata, scoped strictly to student_id."""
    _require_positive_int(student_id, "student_id")
    if document_id is not None:
        _require_positive_int(document_id, "document_id")

    ensure_database_initialized(db_path)
    clauses = ["e.student_id = ?", "d.student_id = ?"]
    params: list[Any] = [student_id, student_id]
    if document_id is not None:
        clauses.append("e.document_id = ?")
        params.append(document_id)
    if embedding_model is not None and embedding_model.strip():
        clauses.append("e.embedding_model = ?")
        params.append(embedding_model.strip())

    where_sql = " AND ".join(clauses)
    try:
        with get_db_connection(db_path) as conn:
            rows = conn.execute(
                f"""
                SELECT e.id AS embedding_row_id,
                       e.chunk_id AS chunk_db_id,
                       e.document_id,
                       e.student_id,
                       e.embedding_model,
                       e.dimensions,
                       e.content_hash,
                       e.embedding_json,
                       e.updated_at,
                       c.chunk_uid,
                       c.chunk_index,
                       c.text_content,
                       c.start_page,
                       c.end_page,
                       d.filename AS document_name
                FROM chunk_embeddings e
                JOIN document_chunks c ON c.id = e.chunk_id
                JOIN uploaded_documents d ON d.id = e.document_id
                WHERE {where_sql}
                ORDER BY e.document_id ASC, c.chunk_index ASC;
                """,
                params,
            ).fetchall()
            return [_deserialize_chunk_embedding_row(r) for r in rows]
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("get_student_chunk_embeddings", exc) from exc


def get_document_chunk_embeddings(
    document_id: int,
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Retrieve stored embeddings for a specific document owned by ``student_id``."""
    return get_student_chunk_embeddings(
        student_id, document_id=document_id, db_path=db_path
    )


def count_student_embedding_status(
    student_id: int,
    *,
    document_id: Optional[int] = None,
    embedding_model: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, int]:
    """Return total chunks vs up-to-date embedded chunks for a student cleanly."""
    _require_positive_int(student_id, "student_id")
    if document_id is not None:
        _require_positive_int(document_id, "document_id")

    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            doc_filter = "AND d.id = ?" if document_id is not None else ""
            params: list[Any] = [student_id]
            if document_id is not None:
                params.append(document_id)

            total_chunks = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM document_chunks c
                    JOIN uploaded_documents d ON d.id = c.document_id
                    WHERE d.student_id = ? {doc_filter};
                    """,
                    params,
                ).fetchone()[0]
            )
            emb_params = list(params)
            model_filter = ""
            if embedding_model and embedding_model.strip():
                model_filter = "AND e.embedding_model = ?"
                emb_params.append(embedding_model.strip())
            embedded_chunks = int(
                conn.execute(
                    f"""
                    SELECT COUNT(*) FROM chunk_embeddings e
                    JOIN uploaded_documents d ON d.id = e.document_id
                    WHERE e.student_id = ? AND d.student_id = ? {doc_filter} {model_filter};
                    """,
                    [student_id] + emb_params,
                ).fetchone()[0]
            )
            return {
                "total_chunks": total_chunks,
                "embedded_chunks": embedded_chunks,
                "missing_chunks": max(0, total_chunks - embedded_chunks),
            }
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("count_student_embedding_status", exc) from exc


def delete_document_embeddings(
    document_id: int,
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> int:
    """Explicitly remove stored embeddings for a student's document."""
    _require_positive_int(document_id, "document_id")
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            doc = _ensure_exists(conn, "uploaded_documents", document_id, "document")
            if int(doc["student_id"]) != student_id:
                raise DatabaseValidationError(
                    f"Access denied: document id={document_id} does not belong to student_id={student_id}."
                )
            cursor = conn.execute(
                "DELETE FROM chunk_embeddings WHERE document_id = ? AND student_id = ?;",
                (document_id, student_id),
            )
            return int(cursor.rowcount)
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("delete_document_embeddings", exc) from exc


# ---------------------------------------------------------------------------
# Study Plan Deletion & Auth Token Revocation Operations (API Readiness)
# ---------------------------------------------------------------------------


def delete_study_plan(
    study_plan_id: int,
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Delete a student-owned study plan and cascade its activities safely."""
    _require_positive_int(study_plan_id, "study_plan_id")
    _require_positive_int(student_id, "student_id")
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            row = conn.execute(
                "SELECT * FROM study_plans WHERE id = ? AND student_id = ?;",
                (study_plan_id, student_id),
            ).fetchone()
            if row is None:
                raise RecordNotFoundError(
                    f"study_plan with id={study_plan_id} for student_id={student_id} does not exist."
                )
            conn.execute(
                "DELETE FROM study_plans WHERE id = ? AND student_id = ?;",
                (study_plan_id, student_id),
            )
            return {"study_plan_id": study_plan_id, "deleted": True}
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("delete_study_plan", exc) from exc


def revoke_auth_token(
    jti: str,
    student_id: int,
    expires_at: int,
    *,
    db_path: Optional[Path | str] = None,
) -> None:
    """Persist a revoked token ID (jti) so logout immediately invalidates bearer tokens."""
    clean_jti = _require_non_empty_str(jti, "jti")
    _require_positive_int(student_id, "student_id")
    _require_positive_int(expires_at, "expires_at")
    ensure_database_initialized(db_path)
    try:
        with transaction(db_path) as conn:
            _ensure_exists(conn, "students", student_id, "student")
            conn.execute(
                """
                INSERT INTO auth_revoked_tokens (jti, student_id, expires_at)
                VALUES (?, ?, ?)
                ON CONFLICT(jti) DO NOTHING;
                """,
                (clean_jti, student_id, expires_at),
            )
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("revoke_auth_token", exc) from exc


def is_token_revoked(
    jti: str,
    *,
    db_path: Optional[Path | str] = None,
) -> bool:
    """Check whether a bearer token ID has been revoked."""
    if not isinstance(jti, str) or not jti.strip():
        return True
    ensure_database_initialized(db_path)
    try:
        with get_db_connection(db_path) as conn:
            row = conn.execute(
                "SELECT 1 FROM auth_revoked_tokens WHERE jti = ? LIMIT 1;",
                (jti.strip(),),
            ).fetchone()
            return row is not None
    except sqlite3.Error as exc:
        raise _handle_sqlite_error("is_token_revoked", exc) from exc
