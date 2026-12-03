"""SQLite subject, chapter, and React workspace persistence mapped onto ConceptBridge schemas."""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Optional

from database.db import (
    DatabaseValidationError,
    RecordNotFoundError,
    ensure_database_initialized,
    transaction,
)
from utils.logger import log_event

_WORKSPACE_ANCHOR_FILENAME = "__workspace_concepts__.txt"


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def _safe_json_loads(raw: Any, fallback: Any) -> Any:
    if raw is None:
        return fallback
    if isinstance(raw, (list, dict)):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return fallback
    try:
        return json.loads(raw)
    except json.JSONDecodeError:
        return fallback


def infer_pedagogy_for_subject(name: str, category: str) -> str:
    """Return balanced adaptive pedagogy guidance for a subject stream."""
    combined = f"{name} {category}".lower()
    if any(k in combined for k in ("math", "calculus", "algebra", "statistics", "discrete")):
        return "Prioritize intuition before symbolic proofs, step-by-step derivations, and problem variation."
    if any(k in combined for k in ("physics", "mechanics", "thermodynamics", "electromagnet", "quantum")):
        return "Connect physical laws to real-world intuition, units/limits checks, and worked derivations."
    if any(k in combined for k in ("computer", "algorithm", "data structure", "software", "programming", "ai", "ml")):
        return "Emphasize asymptotic complexity, trace walkthroughs, invariant checks, and edge cases."
    if any(k in combined for k in ("biology", "chemistry", "medicine", "anatomy", "organic")):
        return "Link structural mechanisms to biological/chemical function and cause-effect pathways."
    if any(k in combined for k in ("commerce", "economics", "finance", "accounting", "business")):
        return "Balance conceptual models, numerical examples, and decision-making trade-offs."
    return "Build prerequisite clarity first, verify intuition with examples, and reinforce via spaced recall."


def backend_diff_to_frontend(value: Optional[str]) -> str:
    low = (value or "intermediate").strip().lower()
    if low in {"beginner", "easy", "foundational"}:
        return "foundational"
    if low in {"hard", "advanced"}:
        return "advanced"
    return "intermediate"


def frontend_diff_to_backend(value: Optional[str]) -> str:
    low = (value or "intermediate").strip().lower()
    if low in {"foundational", "beginner", "easy"}:
        return "beginner"
    if low in {"advanced", "hard"}:
        return "advanced"
    return "intermediate"


def _status_from_mastery(mastery: int, current_status: Optional[str] = None) -> str:
    if current_status in {"mastered", "in_progress", "needs_revision", "not_started"}:
        return str(current_status)
    if mastery >= 75:
        return "mastered"
    if mastery >= 45:
        return "in_progress"
    if mastery > 0:
        return "needs_revision"
    return "not_started"


def _ensure_subject_workspace_document(
    conn: sqlite3.Connection,
    student_id: int,
    subject_id: int,
) -> int:
    """Return an anchor document_id for manually added concepts under a subject."""
    row = conn.execute(
        """
        SELECT id FROM uploaded_documents
        WHERE student_id = ? AND subject_id = ? AND filename = ?
        ORDER BY id ASC
        LIMIT 1;
        """,
        (student_id, subject_id, _WORKSPACE_ANCHOR_FILENAME),
    ).fetchone()
    if row is not None:
        return int(row["id"])

    cursor = conn.execute(
        """
        INSERT INTO uploaded_documents (
            student_id, subject_id, filename, file_size, page_count,
            extracted_text, raw_text, extraction_status, concept_extraction_status,
            title, mime_type, summary
        )
        VALUES (?, ?, ?, 0, 1, '', '', 'completed', 'completed', ?, 'text/plain', '');
        """,
        (student_id, subject_id, _WORKSPACE_ANCHOR_FILENAME, "Manual Workspace Concepts"),
    )
    assert cursor.lastrowid is not None
    return int(cursor.lastrowid)


def _format_subject_from_conn(
    conn: sqlite3.Connection,
    row: sqlite3.Row,
    student_id: int,
) -> dict[str, Any]:
    subject_id = int(row["id"])

    # 1. Materials (excluding synthetic empty anchor doc)
    doc_rows = conn.execute(
        """
        SELECT id, filename, file_hash, title, mime_type, source_format, summary, extracted_text,
               page_count, chapters_detected_json, extraction_status, concept_extraction_status,
               concept_extraction_error, created_at
        FROM uploaded_documents
        WHERE subject_id = ? AND student_id = ? AND filename != ?
        ORDER BY created_at DESC, id DESC;
        """,
        (subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
    ).fetchall()

    doc_count_rows = conn.execute(
        """
        SELECT document_id, COUNT(*) AS cnt
        FROM extracted_concepts
        WHERE subject_id = ? AND student_id = ?
        GROUP BY document_id;
        """,
        (subject_id, student_id),
    ).fetchall()
    doc_concept_counts = {
        int(r["document_id"]): int(r["cnt"])
        for r in doc_count_rows
        if r["document_id"] is not None
    }

    materials: list[dict[str, Any]] = []
    for d in doc_rows:
        doc_int_id = int(d["id"])
        extracted = str(d["extracted_text"] or "")
        mime_val = str(d["mime_type"] or "application/pdf")
        fmt_val = str(d["source_format"] or "").strip() or (
            "pptx" if "presentationml" in mime_val or str(d["filename"]).lower().endswith(".pptx")
            else "ppt" if str(d["filename"]).lower().endswith(".ppt")
            else "image" if mime_val.startswith("image/")
            else "text" if mime_val.startswith("text/")
            else "pdf"
        )
        materials.append(
            {
                "id": str(doc_int_id),
                "title": str(d["title"] or d["filename"]),
                "fileName": str(d["filename"]),
                "fileHash": str(d["file_hash"] or ""),
                "mimeType": mime_val,
                "sourceFormat": fmt_val,
                "summary": str(d["summary"] or ""),
                "rawExcerpt": extracted[:600],
                "pageCount": max(1, int(d["page_count"] or 1)),
                "totalChars": len(extracted),
                "isScanned": str(d["extraction_status"] or "") == "requires_ocr",
                "extractionStatus": str(d["extraction_status"] or "completed"),
                "conceptStatus": str(d["concept_extraction_status"] or "completed"),
                "extractionError": d["concept_extraction_error"],
                "conceptCount": doc_concept_counts.get(doc_int_id, 0),
                "chaptersDetected": _safe_json_loads(d["chapters_detected_json"], []),
                "uploadedAt": str(d["created_at"]),
            }
        )

    # 2. Chapters
    chap_rows = conn.execute(
        """
        SELECT id, document_id, title, sort_order, topics_json
        FROM chapters
        WHERE subject_id = ? AND student_id = ?
        ORDER BY sort_order ASC, id ASC;
        """,
        (subject_id, student_id),
    ).fetchall()

    chapters = [
        {
            "id": str(c["id"]),
            "title": str(c["title"]),
            "order": int(c["sort_order"] or 1),
            "topics": _safe_json_loads(c["topics_json"], []),
            "materialId": str(c["document_id"]) if c["document_id"] is not None else None,
        }
        for c in chap_rows
    ]

    # 3. Concepts (merged with concept_performance accuracy when present)
    concept_rows = conn.execute(
        """
        SELECT ec.*, cp.accuracy AS perf_accuracy, cp.total_attempts AS perf_attempts,
               cp.mastery_status AS perf_mastery_status
        FROM extracted_concepts ec
        LEFT JOIN concept_performance cp
          ON cp.concept_id = ec.id AND cp.student_id = ec.student_id
        WHERE ec.subject_id = ? AND ec.student_id = ?
        ORDER BY ec.id ASC;
        """,
        (subject_id, student_id),
    ).fetchall()

    name_to_id: dict[str, str] = {}
    valid_concept_ids: set[str] = set()
    for cr in concept_rows:
        cid_str = str(cr["id"])
        valid_concept_ids.add(cid_str)
        name_to_id[str(cr["concept_name"]).strip().lower()] = cid_str

    concepts: list[dict[str, Any]] = []
    for cr in concept_rows:
        raw_prereqs = _safe_json_loads(cr["prerequisites_json"], [])
        prereq_ids: list[str] = []
        for p in raw_prereqs:
            p_str = str(p).strip()
            if p_str in valid_concept_ids:
                prereq_ids.append(p_str)
            elif p_str.lower() in name_to_id:
                mapped = name_to_id[p_str.lower()]
                if mapped != str(cr["id"]) and mapped not in prereq_ids:
                    prereq_ids.append(mapped)

        raw_related = _safe_json_loads(cr["related_concepts"], [])
        related_ids: list[str] = []
        for rel in raw_related:
            r_str = str(rel).strip()
            if r_str in valid_concept_ids:
                if r_str != str(cr["id"]) and r_str not in related_ids:
                    related_ids.append(r_str)
            elif r_str.lower() in name_to_id:
                mapped = name_to_id[r_str.lower()]
                if mapped != str(cr["id"]) and mapped not in related_ids:
                    related_ids.append(mapped)

        base_mastery = int(cr["mastery"] if cr["mastery"] is not None else 25)
        practice_count = int(cr["practice_count"] or 0)
        if cr["perf_attempts"] is not None and int(cr["perf_attempts"]) > practice_count:
            practice_count = int(cr["perf_attempts"])

        status_label = str(cr["status_label"] or "not_started")
        summary_text = str(cr["description"] or cr["detailed_explanation"] or "")
        concepts.append(
            {
                "id": str(cr["id"]),
                "name": str(cr["concept_name"]),
                "documentId": str(cr["document_id"]) if cr["document_id"] is not None else None,
                "chapterId": str(cr["chapter_id"]) if cr["chapter_id"] is not None else None,
                "topic": str(cr["topic"] or "Core Topic"),
                "summary": summary_text,
                "difficulty": backend_diff_to_frontend(cr["difficulty"]),
                "mastery": max(0, min(100, base_mastery)),
                "status": _status_from_mastery(base_mastery, status_label),
                "prerequisites": prereq_ids,
                "relatedConcepts": related_ids,
                "keywords": _safe_json_loads(cr["keywords"], []),
                "keyPoints": _safe_json_loads(cr["key_points"], []),
                "examples": _safe_json_loads(cr["examples"], []),
                "sourcePages": _safe_json_loads(cr["source_pages"], [1]),
                "sourceEvidence": _safe_json_loads(cr["source_evidence"], []),
                "revisionHistory": _safe_json_loads(
                    cr["revision_history_json"] if "revision_history_json" in cr.keys() else "[]",
                    [],
                ),
                "importance": str(cr["importance"] or ""),
                "importanceScore": float(cr["confidence"] if cr["confidence"] is not None else 0.7),
                "extractionSource": str(cr["extraction_source"] or "local_rule_engine"),
                "lastReviewedAt": cr["last_reviewed_at"],
                "nextRevisionAt": cr["next_revision_at"],
                "practiceCount": practice_count,
            }
        )

    # 4. Tutor conversation turns
    msg_rows = conn.execute(
        """
        SELECT cm.id, cm.role, cm.content, cm.mode, cm.concept_id, cm.created_at
        FROM chat_messages cm
        JOIN chat_conversations cc ON cc.id = cm.conversation_id
        WHERE cc.subject_id = ? AND cc.student_id = ? AND cm.role IN ('user', 'assistant')
        ORDER BY cm.created_at ASC, cm.id ASC;
        """,
        (subject_id, student_id),
    ).fetchall()

    conversations = [
        {
            "id": str(m["id"]),
            "role": "assistant" if str(m["role"]) == "assistant" else "user",
            "content": str(m["content"]),
            "mode": str(m["mode"] or "explain"),
            "conceptId": str(m["concept_id"]) if m["concept_id"] is not None else None,
            "createdAt": str(m["created_at"]),
        }
        for m in msg_rows
    ]

    # 5. Completed Assessments mapped from quizzes + quiz_attempts + quiz_questions + student_answers
    attempt_rows = conn.execute(
        """
        SELECT qa.id AS attempt_id, qa.quiz_id, qa.accuracy AS score_percentage, qa.started_at, qa.submitted_at,
               qa.time_taken_seconds, qa.weak_concept_ids_json, qa.misconception_analysis, qa.recommendations_json,
               q.title, q.subject_id, q.concept_ids_json, q.created_at
        FROM quiz_attempts qa
        JOIN quizzes q ON q.id = qa.quiz_id
        WHERE q.subject_id = ? AND qa.student_id = ? AND qa.status = 'submitted'
        ORDER BY COALESCE(qa.submitted_at, q.created_at) DESC, qa.id DESC;
        """,
        (subject_id, student_id),
    ).fetchall()

    assessments = [
        _build_assessment_review_payload(
            conn,
            ar,
            student_id=student_id,
            subject_name=str(row["name"]),
        )
        for ar in attempt_rows
    ]

    return {
        "id": str(subject_id),
        "name": str(row["name"]),
        "category": str(row["category"] or "Independent Learning"),
        "level": str(row["level"] or "Undergraduate"),
        "description": str(row["description"] or ""),
        "pedagogyFocus": str(row["pedagogy_focus"] or ""),
        "createdAt": str(row["created_at"]),
        "updatedAt": str(row["updated_at"]),
        "materials": materials,
        "chapters": chapters,
        "concepts": concepts,
        "conversations": conversations,
        "assessments": assessments,
    }


def list_subjects_for_student(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return all owned subjects in full React Subject payload format."""
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        rows = conn.execute(
            "SELECT * FROM subjects WHERE student_id = ? ORDER BY updated_at DESC, id DESC;",
            (student_id,),
        ).fetchall()
        return [_format_subject_from_conn(conn, row, student_id) for row in rows]


def get_subject_for_student(
    student_id: int,
    subject_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Return a single subject if owned by student_id, else None."""
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM subjects WHERE id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchone()
        if row is None:
            return None
        return _format_subject_from_conn(conn, row, student_id)


def require_subject_row(
    student_id: int,
    subject_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Check subject existence and enforce student ownership (raises 404 or 403 error markers)."""
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        if row is None:
            raise RecordNotFoundError(f"Subject {subject_id} not found.")
        if int(row["student_id"]) != int(student_id):
            raise PermissionError("You do not have permission to access this subject.")
        return dict(row)


def create_subject_record(
    student_id: int,
    *,
    name: str,
    category: Optional[str] = None,
    level: Optional[str] = None,
    description: Optional[str] = None,
    pedagogy_focus: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    clean_name = name.strip()
    if not clean_name:
        raise DatabaseValidationError("Subject name is required.")
    clean_cat = (category or "Independent Learning").strip() or "Independent Learning"
    clean_level = (level or "Undergraduate").strip() or "Undergraduate"
    clean_desc = (description or "").strip()
    clean_pedagogy = (pedagogy_focus or "").strip() or infer_pedagogy_for_subject(
        clean_name, clean_cat
    )
    now = _utc_now_iso()

    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        cursor = conn.execute(
            """
            INSERT INTO subjects (
                student_id, name, category, level, description, pedagogy_focus, created_at, updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (student_id, clean_name, clean_cat, clean_level, clean_desc, clean_pedagogy, now, now),
        )
        sid = int(cursor.lastrowid or 0)
        row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (sid,)).fetchone()
        assert row is not None
        return _format_subject_from_conn(conn, row, student_id)


def update_subject_record(
    student_id: int,
    subject_id: int,
    *,
    name: Optional[str] = None,
    category: Optional[str] = None,
    level: Optional[str] = None,
    description: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    existing = require_subject_row(student_id, subject_id, db_path=db_path)
    next_name = name.strip() if name is not None and name.strip() else str(existing["name"])
    next_cat = category.strip() if category is not None and category.strip() else str(existing["category"])
    next_level = level.strip() if level is not None and level.strip() else str(existing["level"])
    next_desc = description.strip() if description is not None else str(existing["description"] or "")
    now = _utc_now_iso()

    with transaction(db_path) as conn:
        conn.execute(
            """
            UPDATE subjects
            SET name = ?, category = ?, level = ?, description = ?, updated_at = ?
            WHERE id = ? AND student_id = ?;
            """,
            (next_name, next_cat, next_level, next_desc, now, subject_id, student_id),
        )
        row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert row is not None
        return _format_subject_from_conn(conn, row, student_id)


def delete_subject_record(
    student_id: int,
    subject_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> None:
    require_subject_row(student_id, subject_id, db_path=db_path)
    paths_to_unlink: list[Path] = []

    with transaction(db_path) as conn:
        doc_rows = conn.execute(
            "SELECT id, file_path FROM uploaded_documents WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchall()
        doc_ids = [int(r["id"]) for r in doc_rows]
        for r in doc_rows:
            if r["file_path"]:
                paths_to_unlink.append(Path(str(r["file_path"])))

        concept_rows = conn.execute(
            "SELECT id FROM extracted_concepts WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchall()
        concept_ids = [int(r["id"]) for r in concept_rows]

        quiz_rows = conn.execute(
            "SELECT id FROM quizzes WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchall()
        quiz_ids = [int(r["id"]) for r in quiz_rows]

        if quiz_ids:
            q_marks = ",".join("?" for _ in quiz_ids)
            conn.execute(
                f"DELETE FROM student_answers WHERE attempt_id IN (SELECT id FROM quiz_attempts WHERE quiz_id IN ({q_marks}));",
                tuple(quiz_ids),
            )
            conn.execute(f"DELETE FROM quiz_attempts WHERE quiz_id IN ({q_marks});", tuple(quiz_ids))
            conn.execute(f"DELETE FROM quiz_questions WHERE quiz_id IN ({q_marks});", tuple(quiz_ids))
            conn.execute(f"DELETE FROM quizzes WHERE id IN ({q_marks});", tuple(quiz_ids))

        if concept_ids:
            c_marks = ",".join("?" for _ in concept_ids)
            conn.execute(
                f"DELETE FROM student_answers WHERE question_id IN (SELECT id FROM quiz_questions WHERE concept_id IN ({c_marks}));",
                tuple(concept_ids),
            )
            conn.execute(f"DELETE FROM quiz_questions WHERE concept_id IN ({c_marks});", tuple(concept_ids))
            conn.execute(f"DELETE FROM practice_sessions WHERE concept_id IN ({c_marks});", tuple(concept_ids))
            conn.execute(f"DELETE FROM concept_performance WHERE concept_id IN ({c_marks});", tuple(concept_ids))
            conn.execute(f"DELETE FROM learning_progress WHERE concept_id IN ({c_marks});", tuple(concept_ids))
            conn.execute(
                f"UPDATE study_plan_activities SET concept_id = NULL WHERE concept_id IN ({c_marks});",
                tuple(concept_ids),
            )

        conv_rows = conn.execute(
            "SELECT id FROM chat_conversations WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchall()
        for cr in conv_rows:
            conn.execute("DELETE FROM chat_messages WHERE conversation_id = ?;", (int(cr["id"]),))
        conn.execute(
            "DELETE FROM chat_conversations WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        )

        if doc_ids:
            d_marks = ",".join("?" for _ in doc_ids)
            conn.execute(f"DELETE FROM extracted_concepts WHERE document_id IN ({d_marks});", tuple(doc_ids))
            conn.execute(f"DELETE FROM chunk_embeddings WHERE document_id IN ({d_marks});", tuple(doc_ids))
            conn.execute(f"DELETE FROM document_chunks WHERE document_id IN ({d_marks});", tuple(doc_ids))

        conn.execute(
            "DELETE FROM extracted_concepts WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        )
        conn.execute(
            "DELETE FROM chapters WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        )
        conn.execute(
            "DELETE FROM uploaded_documents WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        )
        conn.execute(
            "DELETE FROM subjects WHERE id = ? AND student_id = ?;",
            (subject_id, student_id),
        )

    for p in paths_to_unlink:
        try:
            if p.is_file():
                p.unlink()
        except OSError:
            pass


def add_concept_to_subject_record(
    student_id: int,
    subject_id: int,
    *,
    name: str,
    topic: Optional[str] = None,
    summary: Optional[str] = None,
    difficulty: str = "intermediate",
    prerequisites: Optional[list[str]] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    clean_name = name.strip()
    if not clean_name:
        raise DatabaseValidationError("Concept name is required.")
    require_subject_row(student_id, subject_id, db_path=db_path)
    now = _utc_now_iso()

    with transaction(db_path) as conn:
        dup = conn.execute(
            """
            SELECT id FROM extracted_concepts
            WHERE subject_id = ? AND student_id = ? AND lower(concept_name) = lower(?);
            """,
            (subject_id, student_id, clean_name),
        ).fetchone()
        if dup is not None:
            raise DatabaseValidationError(
                f"Concept '{clean_name}' already exists in this subject."
            )

        doc_id = _ensure_subject_workspace_document(conn, student_id, subject_id)
        be_diff = frontend_diff_to_backend(difficulty)
        prereqs_json = json.dumps(prerequisites or [])
        cursor = conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, concept_name, description,
                topic, difficulty, prerequisites_json, mastery, status_label,
                extraction_source, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, 20, 'not_started', 'manual', ?);
            """,
            (
                doc_id,
                student_id,
                subject_id,
                clean_name,
                (summary or f"Core concept under {topic or 'General'}.").strip(),
                (topic or "Core Topic").strip() or "Core Topic",
                be_diff,
                prereqs_json,
                now,
            ),
        )
        cid = int(cursor.lastrowid or 0)
        conn.execute(
            "UPDATE subjects SET updated_at = ? WHERE id = ?;",
            (now, subject_id),
        )
        subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert subj_row is not None
        subject_data = _format_subject_from_conn(conn, subj_row, student_id)
        created_concept = next(
            (c for c in subject_data["concepts"] if c["id"] == str(cid)),
            {},
        )
        return created_concept, subject_data


def update_concept_progress_record(
    student_id: int,
    subject_id: int,
    concept_id: int,
    *,
    mastery: int,
    status: str,
    last_reviewed_at: Optional[str] = None,
    next_revision_at: Optional[str] = None,
    increment_practice: bool = False,
    action: str = "studied",
    note: str = "",
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    require_subject_row(student_id, subject_id, db_path=db_path)
    clamped_mastery = max(0, min(100, int(mastery)))
    safe_status = _status_from_mastery(clamped_mastery, status)
    now = _utc_now_iso()

    with transaction(db_path) as conn:
        c_row = conn.execute(
            """
            SELECT * FROM extracted_concepts
            WHERE id = ? AND subject_id = ? AND student_id = ?;
            """,
            (concept_id, subject_id, student_id),
        ).fetchone()
        if c_row is None:
            raise RecordNotFoundError(f"Concept {concept_id} not found in subject {subject_id}.")

        next_practice = int(c_row["practice_count"] or 0) + (1 if increment_practice else 0)
        next_last_rev = last_reviewed_at if last_reviewed_at is not None else c_row["last_reviewed_at"]
        next_rev_at = next_revision_at if next_revision_at is not None else c_row["next_revision_at"]

        existing_hist = _safe_json_loads(
            c_row["revision_history_json"] if "revision_history_json" in c_row.keys() else "[]",
            [],
        )
        if not isinstance(existing_hist, list):
            existing_hist = []
        clean_action = str(action or "studied").strip().lower()
        if clean_action not in {"studied", "completed", "rescheduled", "practice"}:
            clean_action = "studied"
        existing_hist.insert(
            0,
            {
                "timestamp": now,
                "action": clean_action,
                "mastery": clamped_mastery,
                "nextRevisionAt": next_rev_at,
                "note": str(note or "").strip()[:240],
            },
        )
        history_json = json.dumps(existing_hist[:30])

        conn.execute(
            """
            UPDATE extracted_concepts
            SET mastery = ?, status_label = ?, last_reviewed_at = ?,
                next_revision_at = ?, practice_count = ?, revision_history_json = ?
            WHERE id = ? AND student_id = ?;
            """,
            (
                clamped_mastery,
                safe_status,
                next_last_rev,
                next_rev_at,
                next_practice,
                history_json,
                concept_id,
                student_id,
            ),
        )

        # Record real study/revision event into learning_progress for streak & analytics
        conn.execute(
            """
            INSERT INTO learning_progress (
                student_id, concept_id, activity_type, activity_reference_id, accuracy, recorded_at
            )
            VALUES (?, ?, 'study_activity', ?, ?, ?);
            """,
            (student_id, concept_id, subject_id, float(clamped_mastery), now),
        )

        # Keep Phase 6 concept_performance synchronized for adaptive analytics
        perf_status = (
            "mastered"
            if clamped_mastery >= 80
            else "proficient"
            if clamped_mastery >= 70
            else "developing"
            if clamped_mastery >= 55
            else "needs_review"
            if clamped_mastery >= 35
            else "weak"
            if clamped_mastery > 0
            else "not_started"
        )
        existing_perf = conn.execute(
            "SELECT id FROM concept_performance WHERE student_id = ? AND concept_id = ?;",
            (student_id, concept_id),
        ).fetchone()
        if existing_perf is not None:
            conn.execute(
                """
                UPDATE concept_performance
                SET accuracy = ?, mastery_status = ?, updated_at = ?
                WHERE student_id = ? AND concept_id = ?;
                """,
                (
                    float(clamped_mastery),
                    perf_status,
                    now,
                    student_id,
                    concept_id,
                ),
            )
        else:
            attempts_cnt = max(1, next_practice)
            correct_cnt = max(0, min(attempts_cnt, round(attempts_cnt * clamped_mastery / 100)))
            incorrect_cnt = max(0, attempts_cnt - correct_cnt)
            conn.execute(
                """
                INSERT INTO concept_performance (
                    student_id, concept_id, total_attempts, correct_answers, incorrect_answers,
                    accuracy, mastery_status, updated_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    student_id,
                    concept_id,
                    attempts_cnt,
                    correct_cnt,
                    incorrect_cnt,
                    float(clamped_mastery),
                    perf_status,
                    now,
                ),
            )

        conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, subject_id))
        subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert subj_row is not None
        subject_data = _format_subject_from_conn(conn, subj_row, student_id)
        updated_concept = next(
            (c for c in subject_data["concepts"] if c["id"] == str(concept_id)),
            {},
        )
        return updated_concept, subject_data


def apply_auto_schedule_updates_record(
    student_id: int,
    updates: list[dict[str, str]],
    *,
    db_path: Optional[Path | str] = None,
) -> int:
    """Persist scheduled nextRevisionAt dates exclusively for concepts owned by student_id."""
    if not updates:
        return 0
    ensure_database_initialized(db_path)
    now = _utc_now_iso()
    applied = 0
    with transaction(db_path) as conn:
        for upd in updates:
            try:
                sid = int(upd["subjectId"])
                cid = int(upd["conceptId"])
            except (KeyError, TypeError, ValueError):
                continue
            next_rev = str(upd.get("nextRevisionAt") or "").strip()
            if not next_rev:
                continue
            cur = conn.execute(
                """
                UPDATE extracted_concepts
                SET next_revision_at = ?
                WHERE id = ? AND subject_id = ? AND student_id = ?;
                """,
                (next_rev, cid, sid, student_id),
            )
            if cur.rowcount:
                conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, sid))
                applied += 1
    return applied


def find_duplicate_material_record(
    student_id: int,
    file_hash: str,
    *,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    if not file_hash:
        return None
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        row = conn.execute(
            """
            SELECT ud.id, ud.filename, ud.title, ud.subject_id, s.name AS subject_name
            FROM uploaded_documents ud
            LEFT JOIN subjects s ON s.id = ud.subject_id
            WHERE ud.student_id = ? AND ud.file_hash = ? AND ud.subject_id IS NOT NULL
            ORDER BY ud.id DESC
            LIMIT 1;
            """,
            (student_id, file_hash),
        ).fetchone()
        if row is None:
            return None
        return {
            "materialId": str(row["id"]),
            "title": str(row["title"] or row["filename"]),
            "fileName": str(row["filename"]),
            "subjectId": str(row["subject_id"]),
            "subjectName": str(row["subject_name"] or "Existing Subject"),
        }


def _persist_uploaded_file_copy(
    student_id: int,
    file_name: str,
    *,
    raw_bytes: Optional[bytes],
    extracted_text: str,
    upload_dir: Optional[Path],
) -> Optional[str]:
    """Store an isolated per-student copy of an uploaded study file on disk when upload_dir is provided."""
    if upload_dir is None:
        return None
    safe_base = re.sub(r"[^A-Za-z0-9._-]+", "_", Path(file_name).name).strip("._") or "study_material.txt"
    student_dir = Path(upload_dir) / f"student_{student_id}"
    student_dir.mkdir(parents=True, exist_ok=True)
    target = student_dir / f"{secrets.token_hex(6)}_{safe_base}"
    content = raw_bytes if raw_bytes is not None else extracted_text.encode("utf-8", errors="ignore")
    target.write_bytes(content)
    return str(target.resolve())


def confirm_material_to_subject(
    student_id: int,
    *,
    target_mode: str,
    existing_subject_id: Optional[int],
    custom_subject_name: str,
    custom_category: str,
    custom_level: str,
    file_name: str,
    file_hash: str,
    mime_type: str,
    extracted_text: str,
    raw_excerpt: str,
    page_count: int,
    chunks: list[dict[str, Any]],
    analysis: dict[str, Any],
    raw_bytes: Optional[bytes] = None,
    upload_dir: Optional[Path] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], int, list[int]]:
    """Save confirmed material, document chunks, chapters, and grounded concepts atomically."""
    ensure_database_initialized(db_path)
    now = _utc_now_iso()

    if target_mode == "existing" and existing_subject_id is not None:
        require_subject_row(student_id, existing_subject_id, db_path=db_path)
        subject_id = int(existing_subject_id)
    else:
        clean_subj = custom_subject_name.strip() or str(analysis.get("detectedSubject") or "New Subject").strip()
        created = create_subject_record(
            student_id,
            name=clean_subj,
            category=custom_category,
            level=custom_level,
            description=str(analysis.get("documentSummary") or "").strip(),
            pedagogy_focus=str(analysis.get("pedagogyFocus") or "").strip(),
            db_path=db_path,
        )
        subject_id = int(created["id"])

    clean_file = file_name.strip() or "study_notes.txt"
    clean_title = clean_file.rsplit(".", 1)[0]
    chapters_input = list(analysis.get("chapters") or [])
    chapter_titles = [str(ch.get("title") or "").strip() for ch in chapters_input if str(ch.get("title") or "").strip()]
    resolved_hash = file_hash.strip() or hashlib.sha256(extracted_text.encode("utf-8", errors="ignore")).hexdigest()
    doc_summary = str(analysis.get("documentSummary") or raw_excerpt[:300]).strip()
    saved_chunk_ids: list[int] = []
    stored_file_path = _persist_uploaded_file_copy(
        student_id,
        clean_file,
        raw_bytes=raw_bytes,
        extracted_text=extracted_text,
        upload_dir=upload_dir,
    )

    resolved_source_format = str(analysis.get("sourceFormat") or "").strip() or (
        "pptx" if "presentationml" in (mime_type or "") or clean_file.lower().endswith(".pptx")
        else "ppt" if clean_file.lower().endswith(".ppt")
        else "image" if (mime_type or "").startswith("image/")
        else "text" if (mime_type or "").startswith("text/")
        else "pdf"
    )

    with transaction(db_path) as conn:
        # Insert independent document record
        cur_doc = conn.execute(
            """
            INSERT INTO uploaded_documents (
                student_id, subject_id, filename, file_path, file_hash, file_size, page_count,
                extracted_text, raw_text, processed_page_count, empty_page_count,
                extraction_status, concept_extraction_status, concept_extracted_at,
                extracted_at, title, mime_type, source_format, summary, chapters_detected_json, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 0, 'completed', 'completed', ?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                student_id,
                subject_id,
                clean_file,
                stored_file_path,
                resolved_hash,
                len(raw_bytes) if raw_bytes is not None else len(extracted_text.encode("utf-8", errors="ignore")),
                max(1, int(page_count or 1)),
                extracted_text,
                extracted_text,
                max(1, int(page_count or 1)),
                now,
                now,
                clean_title,
                mime_type or "application/pdf",
                resolved_source_format,
                doc_summary,
                json.dumps(chapter_titles),
                now,
            ),
        )
        document_id = int(cur_doc.lastrowid or 0)

        # Persist chunks for Phase 8/9 hybrid retrieval
        for idx, ch in enumerate(chunks):
            chunk_text = str(ch.get("text_content") or ch.get("text") or "").strip()
            if not chunk_text:
                continue
            start_page = max(1, int(ch.get("start_page") or 1))
            end_page = max(start_page, int(ch.get("end_page") or start_page))
            cur_ch = conn.execute(
                """
                INSERT INTO document_chunks (
                    document_id, chunk_uid, chunk_index, text_content,
                    start_page, end_page, char_count, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?);
                """,
                (
                    document_id,
                    f"doc{document_id}_chunk{idx}",
                    idx,
                    chunk_text,
                    start_page,
                    end_page,
                    len(chunk_text),
                    now,
                ),
            )
            if cur_ch.lastrowid:
                saved_chunk_ids.append(int(cur_ch.lastrowid))

        # Insert chapters scoped to THIS document cleanly
        existing_chap_rows = conn.execute(
            "SELECT id, title, sort_order FROM chapters WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchall()
        doc_chap_rows = conn.execute(
            "SELECT id, title FROM chapters WHERE document_id = ? AND student_id = ?;",
            (document_id, student_id),
        ).fetchall()
        chap_title_to_id = {str(r["title"]).strip().lower(): int(r["id"]) for r in doc_chap_rows}
        subject_chap_map = {str(r["title"]).strip().lower(): int(r["id"]) for r in existing_chap_rows}
        next_order = max([int(r["sort_order"] or 0) for r in existing_chap_rows] + [0]) + 1

        for ch_obj in chapters_input:
            ctitle = str(ch_obj.get("title") or "").strip()
            if not ctitle:
                continue
            key = ctitle.lower()
            if key not in chap_title_to_id:
                topics = [str(t).strip() for t in (ch_obj.get("topics") or []) if str(t).strip()]
                c_cur = conn.execute(
                    """
                    INSERT INTO chapters (subject_id, student_id, document_id, title, sort_order, topics_json)
                    VALUES (?, ?, ?, ?, ?, ?);
                    """,
                    (subject_id, student_id, document_id, ctitle, next_order, json.dumps(topics)),
                )
                new_chap_id = int(c_cur.lastrowid or 0)
                chap_title_to_id[key] = new_chap_id
                subject_chap_map.setdefault(key, new_chap_id)
                next_order += 1

        # Insert concepts cleanly scoped to THIS document_id (never silently shadowed by PDF A)
        existing_concept_rows = conn.execute(
            "SELECT id, concept_name FROM extracted_concepts WHERE subject_id = ? AND student_id = ?;",
            (subject_id, student_id),
        ).fetchall()
        subject_cname_to_id = {str(r["concept_name"]).strip().lower(): int(r["id"]) for r in existing_concept_rows}
        doc_cname_to_id: dict[str, int] = {}

        concepts_input = list(analysis.get("concepts") or [])
        temp_id_to_real: dict[str, int] = {}
        inserted_temp_rows: list[tuple[int, dict[str, Any]]] = []

        for item in concepts_input:
            cname = str(item.get("name") or "").strip()
            if not cname:
                continue
            temp_id = str(item.get("tempId") or cname).strip()
            ckey = cname.lower()
            if ckey in doc_cname_to_id:
                temp_id_to_real[temp_id] = doc_cname_to_id[ckey]
                continue

            ch_title = str(item.get("chapterTitle") or "").strip().lower()
            chapter_id = chap_title_to_id.get(ch_title) or subject_chap_map.get(ch_title)
            if chapter_id is None and chap_title_to_id:
                chapter_id = next(iter(chap_title_to_id.values()))

            be_diff = frontend_diff_to_backend(str(item.get("difficulty") or "intermediate"))
            source_pages = [int(p) for p in (item.get("sourcePages") or [1]) if int(p) >= 1]
            evidence = [str(e).strip() for e in (item.get("sourceEvidence") or []) if str(e).strip()]
            keywords = [str(k).strip() for k in (item.get("keywords") or []) if str(k).strip()][:20]
            key_points = [str(k).strip() for k in (item.get("keyPoints") or []) if str(k).strip()][:15]
            examples = [str(k).strip() for k in (item.get("examples") or []) if str(k).strip()][:10]
            importance_text = str(
                item.get("importance")
                or "Extracted locally from study material."
            ).strip()[:600]
            try:
                conf_val = float(
                    item.get("importanceScore")
                    if item.get("importanceScore") is not None
                    else item.get("confidence", 0.7)
                )
            except (TypeError, ValueError):
                conf_val = 0.7
            conf_val = max(0.0, min(1.0, conf_val))
            extraction_source = str(item.get("extractionSource") or "local_rule_engine").strip() or "local_rule_engine"
            explanation_text = str(
                item.get("explanation") or item.get("summary") or cname
            ).strip()
            c_cur = conn.execute(
                """
                INSERT INTO extracted_concepts (
                    document_id, student_id, subject_id, chapter_id, concept_name,
                    description, detailed_explanation, importance, key_points, examples,
                    keywords, topic, difficulty, source_pages, confidence,
                    source_evidence, mastery, status_label, extraction_source, created_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 20, 'not_started', ?, ?);
                """,
                (
                    document_id,
                    student_id,
                    subject_id,
                    chapter_id,
                    cname,
                    str(item.get("summary") or cname).strip(),
                    explanation_text,
                    importance_text,
                    json.dumps(key_points),
                    json.dumps(examples),
                    json.dumps(keywords),
                    str(item.get("topic") or "Core Topic").strip() or "Core Topic",
                    be_diff,
                    json.dumps(source_pages or [1]),
                    conf_val,
                    json.dumps(evidence or [raw_excerpt[:160]] if raw_excerpt.strip() else []),
                    extraction_source,
                    now,
                ),
            )
            real_id = int(c_cur.lastrowid or 0)
            doc_cname_to_id[ckey] = real_id
            subject_cname_to_id.setdefault(ckey, real_id)
            temp_id_to_real[temp_id] = real_id
            inserted_temp_rows.append((real_id, item))

        # Second pass: resolve prerequisiteTempIds / relatedTempIds cleanly
        for real_id, item in inserted_temp_rows:
            prereq_ids: list[str] = []
            for t in (item.get("prerequisiteTempIds") or []):
                mapped = (
                    temp_id_to_real.get(str(t).strip())
                    or doc_cname_to_id.get(str(t).strip().lower())
                    or subject_cname_to_id.get(str(t).strip().lower())
                )
                if mapped and mapped != real_id and str(mapped) not in prereq_ids:
                    prereq_ids.append(str(mapped))

            related_ids: list[str] = []
            for t in (item.get("relatedTempIds") or []):
                mapped = (
                    temp_id_to_real.get(str(t).strip())
                    or doc_cname_to_id.get(str(t).strip().lower())
                    or subject_cname_to_id.get(str(t).strip().lower())
                )
                if mapped and mapped != real_id and str(mapped) not in related_ids:
                    related_ids.append(str(mapped))

            conn.execute(
                """
                UPDATE extracted_concepts
                SET prerequisites_json = ?, related_concepts = ?
                WHERE id = ?;
                """,
                (json.dumps(prereq_ids), json.dumps(related_ids), real_id),
            )

        conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, subject_id))
        subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert subj_row is not None
        return _format_subject_from_conn(conn, subj_row, student_id), document_id, saved_chunk_ids


def get_subject_document_chunks_map(
    student_id: int,
    subject_id: int,
    *,
    document_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return saved document chunks belonging to a student's subject (optionally filtered to one document)."""
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        if document_id is not None:
            rows = conn.execute(
                """
                SELECT dc.id, dc.document_id, dc.chunk_index, dc.text_content, dc.start_page, dc.end_page,
                       ud.filename, ud.title
                FROM document_chunks dc
                JOIN uploaded_documents ud ON ud.id = dc.document_id
                WHERE ud.subject_id = ? AND ud.student_id = ? AND dc.document_id = ?
                ORDER BY dc.chunk_index ASC;
                """,
                (subject_id, student_id, document_id),
            ).fetchall()
            return [dict(r) for r in rows]

        rows = conn.execute(
            """
            SELECT dc.id, dc.document_id, dc.chunk_index, dc.text_content, dc.start_page, dc.end_page,
                   ud.filename, ud.title
            FROM document_chunks dc
            JOIN uploaded_documents ud ON ud.id = dc.document_id
            WHERE ud.subject_id = ? AND ud.student_id = ? AND ud.filename != ?
            ORDER BY dc.chunk_index ASC, ud.id DESC;
            """,
            (subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchall()
        return [dict(r) for r in rows]


def get_or_create_subject_conversation_id(
    student_id: int,
    subject_id: int,
    subject_name: str,
    *,
    db_path: Optional[Path | str] = None,
) -> int:
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        row = conn.execute(
            """
            SELECT id FROM chat_conversations
            WHERE student_id = ? AND subject_id = ? AND status = 'active'
            ORDER BY id DESC LIMIT 1;
            """,
            (student_id, subject_id),
        ).fetchone()
        if row is not None:
            return int(row["id"])

        doc_row = conn.execute(
            """
            SELECT id FROM uploaded_documents
            WHERE student_id = ? AND subject_id = ? AND filename != ?
            ORDER BY id DESC LIMIT 1;
            """,
            (student_id, subject_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchone()
        doc_id = int(doc_row["id"]) if doc_row is not None else None
        now = _utc_now_iso()
        cur = conn.execute(
            """
            INSERT INTO chat_conversations (student_id, document_id, subject_id, title, status, created_at, updated_at)
            VALUES (?, ?, ?, ?, 'active', ?, ?);
            """,
            (student_id, doc_id, subject_id, f"{subject_name} AI Tutor", now, now),
        )
        assert cur.lastrowid is not None
        return int(cur.lastrowid)


def save_subject_tutor_turn(
    student_id: int,
    subject_id: int,
    subject_name: str,
    *,
    user_content: str,
    assistant_content: str,
    mode: str,
    concept_id: Optional[int],
    source_references: Optional[list[dict[str, Any]]] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    conv_id = get_or_create_subject_conversation_id(
        student_id, subject_id, subject_name, db_path=db_path
    )
    now = _utc_now_iso()
    refs_json = json.dumps(source_references or [])

    with transaction(db_path) as conn:
        cur_u = conn.execute(
            """
            INSERT INTO chat_messages (conversation_id, role, content, mode, concept_id, created_at)
            VALUES (?, 'user', ?, ?, ?, ?);
            """,
            (conv_id, user_content, mode, concept_id, now),
        )
        cur_a = conn.execute(
            """
            INSERT INTO chat_messages (conversation_id, role, content, mode, concept_id, source_references_json, created_at)
            VALUES (?, 'assistant', ?, ?, ?, ?, ?);
            """,
            (conv_id, assistant_content, mode, concept_id, refs_json, now),
        )
        conn.execute("UPDATE chat_conversations SET updated_at = ? WHERE id = ?;", (now, conv_id))
        conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, subject_id))

        user_msg = {
            "id": str(cur_u.lastrowid),
            "role": "user",
            "content": user_content,
            "mode": mode,
            "conceptId": str(concept_id) if concept_id is not None else None,
            "createdAt": now,
        }
        assistant_msg = {
            "id": str(cur_a.lastrowid),
            "role": "assistant",
            "content": assistant_content,
            "mode": mode,
            "conceptId": str(concept_id) if concept_id is not None else None,
            "createdAt": now,
        }
        return user_msg, assistant_msg


def ensure_demo_student_with_subjects(
    *,
    password_hash: str,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Create or fetch the demo student account (Alex Chen) with starter subjects in SQLite."""
    ensure_database_initialized(db_path)
    demo_email = "alex.chen@university.edu"

    with transaction(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM students WHERE lower(email) = ?;",
            (demo_email,),
        ).fetchone()
        if row is None:
            cur = conn.execute(
                """
                INSERT INTO students (name, email, password_hash, is_active, is_demo, preferred_language, language_onboarded_at)
                VALUES ('Alex Chen', ?, ?, 1, 1, 'english', CURRENT_TIMESTAMP);
                """,
                (demo_email, password_hash),
            )
            row = conn.execute("SELECT * FROM students WHERE id = ?;", (cur.lastrowid,)).fetchone()
        assert row is not None
        student_id = int(row["id"])
        conn.execute(
            """
            UPDATE students
            SET is_demo = 1,
                preferred_language = COALESCE(preferred_language, 'english'),
                language_onboarded_at = COALESCE(language_onboarded_at, CURRENT_TIMESTAMP)
            WHERE id = ?;
            """,
            (student_id,),
        )

        subj_count = conn.execute(
            "SELECT COUNT(*) AS cnt FROM subjects WHERE student_id = ?;",
            (student_id,),
        ).fetchone()["cnt"]

    if int(subj_count) == 0:
        _seed_demo_subjects(student_id, db_path=db_path)

    with transaction(db_path) as conn:
        fresh = conn.execute("SELECT * FROM students WHERE id = ?;", (student_id,)).fetchone()
        assert fresh is not None
        out = {k: fresh[k] for k in fresh.keys() if k != "password_hash"}
        out["is_demo"] = bool(out.get("is_demo", 1))
        return out


def _seed_demo_subjects(student_id: int, *, db_path: Optional[Path | str] = None) -> None:
    """Seed realistic starter subjects and concepts for the demo account inside real SQLite tables."""
    now_dt = datetime.now(timezone.utc)
    now = now_dt.replace(microsecond=0).isoformat().replace("+00:00", "Z")
    two_days_ago = (now_dt - timedelta(days=2)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    five_days_ago = (now_dt - timedelta(days=5)).replace(microsecond=0).isoformat().replace("+00:00", "Z")
    in_three_days = (now_dt + timedelta(days=3)).replace(microsecond=0).isoformat().replace("+00:00", "Z")

    s1 = create_subject_record(
        student_id,
        name="Data Structures & Algorithms",
        category="Engineering & Technology",
        level="Undergraduate",
        description="Core algorithmic paradigms, asymptotic analysis, trees, graphs, and dynamic programming.",
        pedagogy_focus="Emphasize asymptotic complexity, trace walkthroughs, invariant checks, and edge cases.",
        db_path=db_path,
    )
    sid1 = int(s1["id"])

    with transaction(db_path) as conn:
        doc_cur = conn.execute(
            """
            INSERT INTO uploaded_documents (
                student_id, subject_id, filename, file_hash, file_size, page_count,
                extracted_text, raw_text, processed_page_count, empty_page_count,
                extraction_status, concept_extraction_status, concept_extracted_at,
                extracted_at, title, mime_type, summary, chapters_detected_json, created_at
            )
            VALUES (?, ?, 'dsa_foundations_notes.pdf', 'demo-dsa-hash-1', 2048, 2, ?, ?, 2, 0,
                    'completed', 'completed', ?, ?, 'DSA Foundations Notes', 'application/pdf', ?, ?, ?);
            """,
            (
                student_id,
                sid1,
                (
                    "Binary Search finds elements in a sorted array by halving the search interval in O(log n) time. "
                    "Recursion decomposes a problem into smaller subproblems ending at a base case. "
                    "Dynamic Programming stores overlapping subproblem results via memoization or tabulation."
                ),
                (
                    "Binary Search finds elements in a sorted array by halving the search interval in O(log n) time. "
                    "Recursion decomposes a problem into smaller subproblems ending at a base case. "
                    "Dynamic Programming stores overlapping subproblem results via memoization or tabulation."
                ),
                now,
                now,
                "Foundational guide covering asymptotic notation, recursion trees, binary search, and DP memoization.",
                json.dumps(["Searching & Recursion", "Dynamic Programming"]),
                two_days_ago,
            ),
        )
        doc_id = int(doc_cur.lastrowid or 0)
        chunk_text = (
            "Binary Search locates a target inside a sorted array in O(log n) time by comparing with the middle element. "
            "Recursion breaks problems into smaller self-similar calls that terminate at a base case. "
            "Dynamic Programming avoids redundant recursive recomputation by storing subproblem solutions."
        )
        conn.execute(
            """
            INSERT INTO document_chunks (
                document_id, chunk_uid, chunk_index, text_content, start_page, end_page, char_count, created_at
            )
            VALUES (?, ?, 0, ?, 1, 2, ?, ?);
            """,
            (doc_id, f"doc{doc_id}_chunk0", chunk_text, len(chunk_text), now),
        )

        ch1 = conn.execute(
            "INSERT INTO chapters (subject_id, student_id, document_id, title, sort_order, topics_json) VALUES (?, ?, ?, 'Searching & Recursion', 1, ?);",
            (sid1, student_id, doc_id, json.dumps(["Asymptotic Complexity", "Binary Search", "Recursion"])),
        ).lastrowid
        ch2 = conn.execute(
            "INSERT INTO chapters (subject_id, student_id, document_id, title, sort_order, topics_json) VALUES (?, ?, ?, 'Dynamic Programming', 2, ?);",
            (sid1, student_id, doc_id, json.dumps(["Memoization", "Tabulation"])),
        ).lastrowid

        c1 = conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, chapter_id, concept_name,
                description, topic, difficulty, keywords, key_points, examples,
                source_pages, source_evidence, extraction_source, mastery, status_label,
                last_reviewed_at, next_revision_at, practice_count, revision_history_json
            )
            VALUES (?, ?, ?, ?, 'Binary Search',
                    'Divide-and-conquer search over sorted arrays running in O(log n) worst-case time.',
                    'Searching', 'beginner', ?, ?, ?, '[1]', ?, 'local_rule_engine',
                    86, 'mastered', ?, ?, 3, ?);
            """,
            (
                doc_id,
                student_id,
                sid1,
                ch1,
                json.dumps(["binary search", "sorted array", "logarithmic", "midpoint"]),
                json.dumps(["Requires sorted input sequence", "Eliminates half the range each iteration"]),
                json.dumps(["Dictionary binary lookup", "Sorted index lookup"]),
                json.dumps(["Binary Search finds elements in a sorted array by halving the search interval in O(log n) time."]),
                two_days_ago,
                in_three_days,
                json.dumps([
                    {
                        "action": "completed",
                        "mastery": 86,
                        "nextRevisionAt": in_three_days,
                        "note": "Demo initial review completed",
                        "timestamp": two_days_ago,
                    }
                ]),
            ),
        ).lastrowid
        c2 = conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, chapter_id, concept_name,
                description, topic, difficulty, keywords, key_points, examples,
                source_pages, source_evidence, extraction_source, mastery, status_label,
                last_reviewed_at, next_revision_at, practice_count, revision_history_json
            )
            VALUES (?, ?, ?, ?, 'Recursion & Call Stack',
                    'Self-similar problem decomposition requiring a base case and bounded stack depth.',
                    'Recursion', 'intermediate', ?, ?, ?, '[1]', ?, 'local_rule_engine',
                    52, 'needs_revision', ?, ?, 2, ?);
            """,
            (
                doc_id,
                student_id,
                sid1,
                ch1,
                json.dumps(["recursion", "base case", "call stack"]),
                json.dumps(["Always define a base case", "Each call consumes stack frame memory"]),
                json.dumps(["Factorial tree", "Tree DFS traversal"]),
                json.dumps(["Recursion decomposes a problem into smaller subproblems ending at a base case."]),
                five_days_ago,
                two_days_ago,
                json.dumps([
                    {
                        "action": "studied",
                        "mastery": 52,
                        "nextRevisionAt": two_days_ago,
                        "note": "Flagged for follow-up practice",
                        "timestamp": five_days_ago,
                    }
                ]),
            ),
        ).lastrowid
        c3 = conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, chapter_id, concept_name,
                description, topic, difficulty, keywords, key_points, examples,
                source_pages, source_evidence, extraction_source, prerequisites_json,
                mastery, status_label, practice_count
            )
            VALUES (?, ?, ?, ?, 'Dynamic Programming',
                    'Optimizes overlapping subproblems and optimal substructure using memoization or tabulation.',
                    'Optimization', 'advanced', ?, ?, ?, '[2]', ?, 'local_rule_engine', ?,
                    35, 'in_progress', 1);
            """,
            (
                doc_id,
                student_id,
                sid1,
                ch2,
                json.dumps(["dynamic programming", "memoization", "tabulation"]),
                json.dumps(["Optimal substructure", "Overlapping subproblems"]),
                json.dumps(["Fibonacci memoization", "0/1 Knapsack"]),
                json.dumps(["Dynamic Programming stores overlapping subproblem results via memoization or tabulation."]),
                json.dumps([str(c2)]),
            ),
        ).lastrowid

        conn.execute(
            "UPDATE extracted_concepts SET related_concepts = ? WHERE id = ?;",
            (json.dumps([str(c2)]), c1),
        )
        conn.execute(
            "UPDATE extracted_concepts SET related_concepts = ? WHERE id = ?;",
            (json.dumps([str(c1), str(c3)]), c2),
        )

        # Sample completed diagnostic quiz for Demo Mode so Practice & Analytics render populated demo data
        q_cur = conn.execute(
            """
            INSERT INTO quizzes (
                student_id, subject_id, document_id, title, difficulty,
                total_questions, status, concept_ids_json, created_at
            )
            VALUES (?, ?, ?, 'DSA Starter Check (Sample)', 'mixed', 2, 'ready', ?, ?);
            """,
            (student_id, sid1, doc_id, json.dumps([str(c1), str(c2)]), two_days_ago),
        )
        qid = int(q_cur.lastrowid or 0)
        qq1 = conn.execute(
            """
            INSERT INTO quiz_questions (
                quiz_id, concept_id, question_text, question_type, options,
                correct_answer, explanation, difficulty, source_pages, source_evidence
            )
            VALUES (?, ?, 'What is the worst-case runtime of Binary Search on a sorted array?',
                    'mcq', ?, 'O(log n)', 'Halving the search interval each step takes logarithmic time.',
                    'beginner', '[1]', '[]');
            """,
            (qid, c1, json.dumps(["O(log n)", "O(n)", "O(n^2)", "O(1)"])),
        ).lastrowid
        qq2 = conn.execute(
            """
            INSERT INTO quiz_questions (
                quiz_id, concept_id, question_text, question_type, options,
                correct_answer, explanation, difficulty, source_pages, source_evidence
            )
            VALUES (?, ?, 'Why must every recursive function define a terminating condition?',
                    'mcq', ?, 'To avoid infinite recursion and stack overflow',
                    'Without a base case, stack frames grow without bound.',
                    'intermediate', '[1]', '[]');
            """,
            (qid, c2, json.dumps(["To avoid infinite recursion and stack overflow", "To sort input data", "To double memory", "To skip loops"])),
        ).lastrowid
        att_id = conn.execute(
            """
            INSERT INTO quiz_attempts (
                quiz_id, student_id, score, total_questions, accuracy,
                status, started_at, submitted_at, weak_concept_ids_json,
                misconception_analysis, recommendations_json
            )
            VALUES (?, ?, 1, 2, 50.0, 'submitted', ?, ?, ?, ?, ?);
            """,
            (
                qid,
                student_id,
                two_days_ago,
                two_days_ago,
                json.dumps([str(c2)]),
                "Demo sample insight: Binary Search interval halving is strong; revise recursion base cases.",
                json.dumps(["Open Study Workspace on Recursion & Call Stack", "Run a quick 3-question concept drill"]),
            ),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO student_answers (
                attempt_id, question_id, selected_answer, is_correct, answered_at
            )
            VALUES (?, ?, 'O(log n)', 1, ?), (?, ?, 'To sort input data', 0, ?);
            """,
            (att_id, qq1, two_days_ago, att_id, qq2, two_days_ago),
        )

    # Seed second sample subject so multi-subject demo exploration & analytics shine
    s2 = create_subject_record(
        student_id,
        name="Thermodynamics & Physics (Demo)",
        category="Science",
        level="Undergraduate",
        description="Sample course illustrating laws of energy conservation, entropy, and reversible cycles.",
        pedagogy_focus="Connect physical laws to real-world intuition, units/limits checks, and worked derivations.",
        db_path=db_path,
    )
    sid2 = int(s2["id"])
    with transaction(db_path) as conn:
        doc2_id = int(
            conn.execute(
                """
                INSERT INTO uploaded_documents (
                    student_id, subject_id, filename, file_hash, file_size, page_count,
                    extracted_text, raw_text, processed_page_count, empty_page_count,
                    extraction_status, concept_extraction_status, concept_extracted_at,
                    extracted_at, title, mime_type, source_format, summary, chapters_detected_json, created_at
                )
                VALUES (?, ?, 'thermo_slides_sample.pptx', 'demo-thermo-hash-1', 1600, 2, ?, ?, 2, 0,
                        'completed', 'completed', ?, ?, 'Thermodynamics Overview Slides',
                        'application/vnd.openxmlformats-officedocument.presentationml.presentation', 'pptx',
                        ?, ?, ?);
                """,
                (
                    student_id,
                    sid2,
                    (
                        "First Law of Thermodynamics states that internal energy change equals heat added minus work done. "
                        "Entropy is a state function measuring microscopic disorder in a thermodynamic system."
                    ),
                    (
                        "First Law of Thermodynamics states that internal energy change equals heat added minus work done. "
                        "Entropy is a state function measuring microscopic disorder in a thermodynamic system."
                    ),
                    now,
                    now,
                    "Sample slide deck summarizing thermodynamic state functions.",
                    json.dumps(["Laws of Thermodynamics"]),
                    five_days_ago,
                ),
            ).lastrowid
            or 0
        )
        ch2_1 = conn.execute(
            "INSERT INTO chapters (subject_id, student_id, document_id, title, sort_order, topics_json) VALUES (?, ?, ?, 'Laws of Thermodynamics', 1, ?);",
            (sid2, student_id, doc2_id, json.dumps(["Energy Conservation", "Entropy"])),
        ).lastrowid
        conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, chapter_id, concept_name,
                description, topic, difficulty, source_pages, source_evidence, extraction_source,
                mastery, status_label, last_reviewed_at, next_revision_at, practice_count
            )
            VALUES (?, ?, ?, ?, 'First Law of Thermodynamics',
                    'Conservation of energy: ΔU = Q - W across closed thermodynamic processes.',
                    'Energy Conservation', 'beginner', '[1]', ?, 'local_rule_engine',
                    78, 'mastered', ?, ?, 2);
            """,
            (
                doc2_id,
                student_id,
                sid2,
                ch2_1,
                json.dumps(["First Law of Thermodynamics states that internal energy change equals heat added minus work done."]),
                two_days_ago,
                in_three_days,
            ),
        )
        conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, chapter_id, concept_name,
                description, topic, difficulty, source_pages, source_evidence, extraction_source,
                mastery, status_label, next_revision_at, practice_count
            )
            VALUES (?, ?, ?, ?, 'Entropy & Second Law',
                    'Total entropy of an isolated system never decreases during spontaneous processes.',
                    'Entropy', 'intermediate', '[2]', ?, 'local_rule_engine',
                    44, 'in_progress', ?, 1);
            """,
            (
                doc2_id,
                student_id,
                sid2,
                ch2_1,
                json.dumps(["Entropy is a state function measuring microscopic disorder in a thermodynamic system."]),
                now,
            ),
        )

    log_event(f"Seeded demo subjects for student_id={student_id}.", logger_name="database")



def update_student_language_record(
    student_id: int,
    language: str,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Persist preferred learning & voice language ('english'|'hindi'|'kannada') for a student."""
    clean_lang = str(language or "").strip().lower()
    if clean_lang not in {"english", "hindi", "kannada"}:
        raise DatabaseValidationError("Language must be one of: english, hindi, kannada.")
    ensure_database_initialized(db_path)
    now = _utc_now_iso()

    with transaction(db_path) as conn:
        row = conn.execute("SELECT id FROM students WHERE id = ?;", (student_id,)).fetchone()
        if row is None:
            raise RecordNotFoundError(f"Student id={student_id} not found.")
        conn.execute(
            """
            UPDATE students
            SET preferred_language = ?, language_onboarded_at = COALESCE(language_onboarded_at, ?), updated_at = ?
            WHERE id = ?;
            """,
            (clean_lang, now, now, student_id),
        )
        fresh = conn.execute("SELECT * FROM students WHERE id = ?;", (student_id,)).fetchone()
        assert fresh is not None
        out = {k: fresh[k] for k in fresh.keys() if k != "password_hash"}
        out["is_active"] = bool(out.get("is_active", 1))
        out["is_demo"] = bool(out.get("is_demo", 0))
        return out


def _clear_document_artifacts_in_conn(
    conn: Any,
    student_id: int,
    subject_id: int,
    material_id: int,
) -> None:
    """Cleanly remove chunks, chapters, and unreferenced concepts belonging to a document."""
    conn.execute(
        """
        UPDATE extracted_concepts
        SET chapter_id = NULL
        WHERE student_id = ? AND chapter_id IN (
            SELECT id FROM chapters WHERE document_id = ? AND student_id = ?
        );
        """,
        (student_id, material_id, student_id),
    )
    concept_rows = conn.execute(
        "SELECT id FROM extracted_concepts WHERE document_id = ? AND student_id = ?;",
        (material_id, student_id),
    ).fetchall()
    c_ids = [int(r["id"]) for r in concept_rows]
    if c_ids:
        marks = ",".join("?" for _ in c_ids)
        used_rows = conn.execute(
            f"SELECT DISTINCT concept_id FROM quiz_questions WHERE concept_id IN ({marks});",
            tuple(c_ids),
        ).fetchall()
        used_set = {int(r["concept_id"]) for r in used_rows if r["concept_id"] is not None}
        deletable = [cid for cid in c_ids if cid not in used_set]
        reanchor = [cid for cid in c_ids if cid in used_set]
        if deletable:
            d_marks = ",".join("?" for _ in deletable)
            conn.execute(f"DELETE FROM concept_performance WHERE concept_id IN ({d_marks});", tuple(deletable))
            conn.execute(f"DELETE FROM learning_progress WHERE concept_id IN ({d_marks});", tuple(deletable))
            conn.execute(f"DELETE FROM study_plan_activities WHERE concept_id IN ({d_marks});", tuple(deletable))
            conn.execute(f"DELETE FROM practice_sessions WHERE concept_id IN ({d_marks});", tuple(deletable))
            conn.execute(f"DELETE FROM extracted_concepts WHERE id IN ({d_marks});", tuple(deletable))
        if reanchor:
            anchor_doc_id = _ensure_subject_workspace_document(conn, student_id, subject_id)
            existing_anchor_names = {
                str(r["concept_name"]).strip().lower()
                for r in conn.execute(
                    "SELECT concept_name FROM extracted_concepts WHERE document_id = ?;",
                    (anchor_doc_id,),
                ).fetchall()
            }
            for rcid in reanchor:
                crow = conn.execute(
                    "SELECT concept_name FROM extracted_concepts WHERE id = ?;",
                    (rcid,),
                ).fetchone()
                cname = str(crow["concept_name"]) if crow else f"Concept {rcid}"
                if cname.strip().lower() in existing_anchor_names:
                    new_cname = f"{cname} (archived #{rcid})"
                    conn.execute(
                        "UPDATE extracted_concepts SET document_id = ?, concept_name = ? WHERE id = ?;",
                        (anchor_doc_id, new_cname, rcid),
                    )
                    existing_anchor_names.add(new_cname.strip().lower())
                else:
                    conn.execute(
                        "UPDATE extracted_concepts SET document_id = ? WHERE id = ?;",
                        (anchor_doc_id, rcid),
                    )
                    existing_anchor_names.add(cname.strip().lower())

    conn.execute("DELETE FROM chapters WHERE document_id = ? AND student_id = ?;", (material_id, student_id))
    conn.execute("DELETE FROM chunk_embeddings WHERE document_id = ?;", (material_id,))
    conn.execute("DELETE FROM document_chunks WHERE document_id = ?;", (material_id,))


def _write_document_analysis_in_conn(
    conn: Any,
    *,
    student_id: int,
    subject_id: int,
    material_id: int,
    extracted_text: str,
    chunks: list[dict[str, Any]],
    analysis: dict[str, Any],
    now: str,
) -> None:
    """Write document-scoped chunks, chapters, concepts, and concept relations."""
    for idx, ch in enumerate(chunks):
        chunk_text_val = str(ch.get("text_content") or ch.get("text") or "").strip()
        if not chunk_text_val:
            continue
        sp = max(1, int(ch.get("start_page") or 1))
        ep = max(sp, int(ch.get("end_page") or sp))
        conn.execute(
            """
            INSERT INTO document_chunks (
                document_id, chunk_uid, chunk_index, text_content,
                start_page, end_page, char_count, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?);
            """,
            (
                material_id,
                f"doc{material_id}_chunk{idx}",
                idx,
                chunk_text_val,
                sp,
                ep,
                len(chunk_text_val),
                now,
            ),
        )

    chapters_input = list(analysis.get("chapters") or [])
    chap_title_to_id: dict[str, int] = {}
    max_order_row = conn.execute(
        "SELECT COALESCE(MAX(sort_order), 0) AS mo FROM chapters WHERE subject_id = ? AND student_id = ?;",
        (subject_id, student_id),
    ).fetchone()
    next_order = int(max_order_row["mo"] if max_order_row else 0) + 1
    for ch_obj in chapters_input:
        ctitle = str(ch_obj.get("title") or "").strip()
        if not ctitle or ctitle.lower() in chap_title_to_id:
            continue
        topics = [str(t).strip() for t in (ch_obj.get("topics") or []) if str(t).strip()]
        c_cur = conn.execute(
            """
            INSERT INTO chapters (subject_id, student_id, document_id, title, sort_order, topics_json)
            VALUES (?, ?, ?, ?, ?, ?);
            """,
            (subject_id, student_id, material_id, ctitle, next_order, json.dumps(topics)),
        )
        chap_title_to_id[ctitle.lower()] = int(c_cur.lastrowid or 0)
        next_order += 1

    doc_cname_to_id: dict[str, int] = {}
    temp_id_to_real: dict[str, int] = {}
    inserted_temp_rows: list[tuple[int, dict[str, Any]]] = []
    for item in list(analysis.get("concepts") or []):
        cname = str(item.get("name") or "").strip()
        if not cname:
            continue
        ckey = cname.lower()
        temp_id = str(item.get("tempId") or cname).strip()
        if ckey in doc_cname_to_id:
            temp_id_to_real[temp_id] = doc_cname_to_id[ckey]
            continue

        ch_title = str(item.get("chapterTitle") or "").strip().lower()
        chapter_id = chap_title_to_id.get(ch_title)
        if chapter_id is None and chap_title_to_id:
            chapter_id = next(iter(chap_title_to_id.values()))
        be_diff = frontend_diff_to_backend(str(item.get("difficulty") or "intermediate"))
        source_pages = [int(p) for p in (item.get("sourcePages") or [1]) if int(p) >= 1]
        evidence = [str(e).strip() for e in (item.get("sourceEvidence") or []) if str(e).strip()]
        keywords = [str(k).strip() for k in (item.get("keywords") or []) if str(k).strip()][:20]
        key_points = [str(k).strip() for k in (item.get("keyPoints") or []) if str(k).strip()][:15]
        examples = [str(k).strip() for k in (item.get("examples") or []) if str(k).strip()][:10]
        importance_text = str(item.get("importance") or "Extracted locally from study material.").strip()[:600]
        try:
            conf_val = float(
                item.get("importanceScore")
                if item.get("importanceScore") is not None
                else item.get("confidence", 0.7)
            )
        except (TypeError, ValueError):
            conf_val = 0.7
        conf_val = max(0.0, min(1.0, conf_val))

        c_cur = conn.execute(
            """
            INSERT INTO extracted_concepts (
                document_id, student_id, subject_id, chapter_id, concept_name,
                description, detailed_explanation, importance, key_points, examples,
                keywords, topic, difficulty, source_pages, confidence,
                source_evidence, mastery, status_label, extraction_source, created_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, 20, 'not_started', ?, ?);
            """,
            (
                material_id,
                student_id,
                subject_id,
                chapter_id,
                cname,
                str(item.get("summary") or cname).strip(),
                str(item.get("explanation") or item.get("summary") or cname).strip(),
                importance_text,
                json.dumps(key_points),
                json.dumps(examples),
                json.dumps(keywords),
                str(item.get("topic") or "Core Topic").strip() or "Core Topic",
                be_diff,
                json.dumps(source_pages or [1]),
                conf_val,
                json.dumps(evidence or [extracted_text[:160]] if extracted_text.strip() else []),
                str(item.get("extractionSource") or "local_rule_engine").strip() or "local_rule_engine",
                now,
            ),
        )
        real_id = int(c_cur.lastrowid or 0)
        doc_cname_to_id[ckey] = real_id
        temp_id_to_real[temp_id] = real_id
        inserted_temp_rows.append((real_id, item))

    for real_id, item in inserted_temp_rows:
        prereq_ids = [
            str(temp_id_to_real[str(t).strip()])
            for t in (item.get("prerequisiteTempIds") or [])
            if str(t).strip() in temp_id_to_real and temp_id_to_real[str(t).strip()] != real_id
        ]
        related_ids = [
            str(temp_id_to_real[str(t).strip()])
            for t in (item.get("relatedTempIds") or [])
            if str(t).strip() in temp_id_to_real and temp_id_to_real[str(t).strip()] != real_id
        ]
        conn.execute(
            "UPDATE extracted_concepts SET prerequisites_json = ?, related_concepts = ? WHERE id = ?;",
            (json.dumps(prereq_ids), json.dumps(related_ids), real_id),
        )


def delete_material_record(
    student_id: int,
    subject_id: int,
    material_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Safely delete an owned uploaded material inside a subject without FK violations or cross-student leakage."""
    require_subject_row(student_id, subject_id, db_path=db_path)
    now = _utc_now_iso()
    disk_path: Optional[Path] = None

    with transaction(db_path) as conn:
        doc = conn.execute(
            """
            SELECT id, file_path FROM uploaded_documents
            WHERE id = ? AND subject_id = ? AND student_id = ? AND filename != ?;
            """,
            (material_id, subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchone()
        if doc is None:
            raise RecordNotFoundError(f"Material {material_id} not found in subject {subject_id}.")
        if doc["file_path"]:
            disk_path = Path(str(doc["file_path"]))

        # Detach any quizzes referencing this document_id so historical assessment attempts stay intact cleanly
        conn.execute(
            "UPDATE quizzes SET document_id = NULL WHERE document_id = ? AND student_id = ?;",
            (material_id, student_id),
        )
        _clear_document_artifacts_in_conn(conn, student_id, subject_id, material_id)
        conn.execute("DELETE FROM chat_conversations WHERE document_id = ? AND student_id = ?;", (material_id, student_id))
        conn.execute("DELETE FROM uploaded_documents WHERE id = ? AND student_id = ?;", (material_id, student_id))
        conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, subject_id))

        subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert subj_row is not None
        subject_data = _format_subject_from_conn(conn, subj_row, student_id)

    if disk_path is not None:
        try:
            if disk_path.is_file():
                disk_path.unlink()
        except OSError:
            pass
    return subject_data


def get_material_detail_record(
    student_id: int,
    subject_id: int,
    material_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Return full extracted text, status, metadata, and document-scoped concepts for a single uploaded material."""
    ensure_database_initialized(db_path)
    require_subject_row(student_id, subject_id, db_path=db_path)
    with transaction(db_path) as conn:
        doc = conn.execute(
            """
            SELECT ud.*, s.name AS subject_name
            FROM uploaded_documents ud
            JOIN subjects s ON s.id = ud.subject_id
            WHERE ud.id = ? AND ud.subject_id = ? AND ud.student_id = ? AND ud.filename != ?;
            """,
            (material_id, subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchone()
        if doc is None:
            raise RecordNotFoundError(f"Material {material_id} not found in subject {subject_id}.")

        c_rows = conn.execute(
            """
            SELECT id, concept_name, topic, difficulty, description, source_pages, mastery, status_label
            FROM extracted_concepts
            WHERE document_id = ? AND student_id = ?
            ORDER BY id ASC;
            """,
            (material_id, student_id),
        ).fetchall()

        concepts = [
            {
                "id": str(c["id"]),
                "documentId": str(material_id),
                "name": str(c["concept_name"]),
                "topic": str(c["topic"] or "Core Topic"),
                "difficulty": backend_diff_to_frontend(c["difficulty"]),
                "summary": str(c["description"] or ""),
                "sourcePages": _safe_json_loads(c["source_pages"], [1]),
                "mastery": int(c["mastery"] if c["mastery"] is not None else 25),
                "status": _status_from_mastery(
                    int(c["mastery"] if c["mastery"] is not None else 25),
                    str(c["status_label"] or "not_started"),
                ),
            }
            for c in c_rows
        ]
        extracted_text = str(doc["extracted_text"] or doc["raw_text"] or "")
        return {
            "id": str(doc["id"]),
            "subjectId": str(doc["subject_id"]),
            "subjectName": str(doc["subject_name"]),
            "fileName": str(doc["filename"]),
            "title": str(doc["title"] or doc["filename"]),
            "mimeType": str(doc["mime_type"] or "application/pdf"),
            "sourceFormat": str(doc["source_format"] or "pdf"),
            "fileSize": int(doc["file_size"] or 0),
            "pageCount": max(1, int(doc["page_count"] or 1)),
            "extractionStatus": str(doc["extraction_status"] or "completed"),
            "conceptStatus": str(doc["concept_extraction_status"] or "completed"),
            "extractionError": doc["concept_extraction_error"],
            "summary": str(doc["summary"] or ""),
            "extractedText": extracted_text,
            "concepts": concepts,
            "uploadedAt": str(doc["created_at"]),
            "extractedAt": doc["extracted_at"],
        }


def replace_material_record(
    student_id: int,
    subject_id: int,
    material_id: int,
    *,
    file_name: str,
    file_hash: str,
    mime_type: str,
    extracted_text: str,
    page_count: int,
    chunks: list[dict[str, Any]],
    analysis: dict[str, Any],
    raw_bytes: Optional[bytes] = None,
    upload_dir: Optional[Path] = None,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Atomically replace a material's file content, chunks, chapters, and concepts without mixing old concepts."""
    ensure_database_initialized(db_path)
    require_subject_row(student_id, subject_id, db_path=db_path)
    now = _utc_now_iso()
    clean_file = file_name.strip() or "replaced_material.pdf"
    clean_title = clean_file.rsplit(".", 1)[0]
    chapters_input = list(analysis.get("chapters") or [])
    chapter_titles = [str(ch.get("title") or "").strip() for ch in chapters_input if str(ch.get("title") or "").strip()]
    doc_summary = str(analysis.get("documentSummary") or extracted_text[:300]).strip()
    resolved_format = str(analysis.get("sourceFormat") or "").strip() or (
        "pptx" if clean_file.lower().endswith(".pptx")
        else "ppt" if clean_file.lower().endswith(".ppt")
        else "image" if (mime_type or "").startswith("image/")
        else "text" if (mime_type or "").startswith("text/")
        else "pdf"
    )
    new_disk_path = _persist_uploaded_file_copy(
        student_id,
        clean_file,
        raw_bytes=raw_bytes,
        extracted_text=extracted_text,
        upload_dir=upload_dir,
    )
    old_disk_path: Optional[Path] = None

    try:
        with transaction(db_path) as conn:
            doc = conn.execute(
                """
                SELECT id, file_path FROM uploaded_documents
                WHERE id = ? AND subject_id = ? AND student_id = ? AND filename != ?;
                """,
                (material_id, subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
            ).fetchone()
            if doc is None:
                raise RecordNotFoundError(f"Material {material_id} not found in subject {subject_id}.")
            if doc["file_path"]:
                old_disk_path = Path(str(doc["file_path"]))

            _clear_document_artifacts_in_conn(conn, student_id, subject_id, material_id)

            conn.execute(
                """
                UPDATE uploaded_documents
                SET filename = ?, file_path = ?, file_hash = ?, file_size = ?, page_count = ?,
                    extracted_text = ?, raw_text = ?, processed_page_count = ?, empty_page_count = 0,
                    extraction_status = 'completed', concept_extraction_status = 'completed',
                    concept_extraction_error = NULL, concept_extracted_at = ?, extracted_at = ?,
                    title = ?, mime_type = ?, source_format = ?, summary = ?, chapters_detected_json = ?
                WHERE id = ? AND student_id = ?;
                """,
                (
                    clean_file,
                    new_disk_path,
                    file_hash,
                    len(raw_bytes) if raw_bytes is not None else len(extracted_text.encode("utf-8", errors="ignore")),
                    max(1, int(page_count or 1)),
                    extracted_text,
                    extracted_text,
                    max(1, int(page_count or 1)),
                    now,
                    now,
                    clean_title,
                    mime_type or "application/pdf",
                    resolved_format,
                    doc_summary,
                    json.dumps(chapter_titles),
                    material_id,
                    student_id,
                ),
            )

            _write_document_analysis_in_conn(
                conn,
                student_id=student_id,
                subject_id=subject_id,
                material_id=material_id,
                extracted_text=extracted_text,
                chunks=chunks,
                analysis=analysis,
                now=now,
            )

            conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, subject_id))
            subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
            assert subj_row is not None
            updated_subject = _format_subject_from_conn(conn, subj_row, student_id)
    except Exception:
        if new_disk_path:
            try:
                Path(new_disk_path).unlink(missing_ok=True)
            except OSError:
                pass
        raise

    if old_disk_path and str(old_disk_path) != str(new_disk_path):
        try:
            if old_disk_path.is_file():
                old_disk_path.unlink()
        except OSError:
            pass

    return updated_subject


def get_material_reprocess_source(
    student_id: int,
    subject_id: int,
    material_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Retrieve stored source bytes path or text fallback needed to reprocess a document."""
    ensure_database_initialized(db_path)
    subj_row = require_subject_row(student_id, subject_id, db_path=db_path)
    with transaction(db_path) as conn:
        doc = conn.execute(
            """
            SELECT id, filename, file_path, mime_type, extracted_text, raw_text
            FROM uploaded_documents
            WHERE id = ? AND subject_id = ? AND student_id = ? AND filename != ?;
            """,
            (material_id, subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchone()
        if doc is None:
            raise RecordNotFoundError(f"Material {material_id} not found in subject {subject_id}.")
        return {
            "id": int(doc["id"]),
            "fileName": str(doc["filename"]),
            "filePath": str(doc["file_path"] or "").strip() or None,
            "mimeType": str(doc["mime_type"] or "application/pdf"),
            "storedText": str(doc["raw_text"] or doc["extracted_text"] or "").strip(),
            "subjectName": str(subj_row["name"]),
        }


def mark_material_reprocess_failed(
    student_id: int,
    subject_id: int,
    material_id: int,
    *,
    error_message: str,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Persist explicit failed status and error reason when document reprocessing fails."""
    ensure_database_initialized(db_path)
    require_subject_row(student_id, subject_id, db_path=db_path)
    now = _utc_now_iso()
    clean_err = error_message.strip()[:500] or "Reprocessing failed."
    with transaction(db_path) as conn:
        res = conn.execute(
            """
            UPDATE uploaded_documents
            SET extraction_status = 'failed',
                concept_extraction_status = 'failed',
                concept_extraction_error = ?,
                extracted_at = ?
            WHERE id = ? AND subject_id = ? AND student_id = ? AND filename != ?;
            """,
            (clean_err, now, material_id, subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
        )
        if res.rowcount == 0:
            raise RecordNotFoundError(f"Material {material_id} not found in subject {subject_id}.")
        subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert subj_row is not None
        return _format_subject_from_conn(conn, subj_row, student_id)


def reprocess_material_record(
    student_id: int,
    subject_id: int,
    material_id: int,
    *,
    extracted_text: str,
    page_count: int,
    chunks: list[dict[str, Any]],
    analysis: dict[str, Any],
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Re-run persistence of locally extracted chunks, chapters, and concepts for an existing document."""
    ensure_database_initialized(db_path)
    require_subject_row(student_id, subject_id, db_path=db_path)
    now = _utc_now_iso()
    chapters_input = list(analysis.get("chapters") or [])
    chapter_titles = [str(ch.get("title") or "").strip() for ch in chapters_input if str(ch.get("title") or "").strip()]
    doc_summary = str(analysis.get("documentSummary") or extracted_text[:300]).strip()

    with transaction(db_path) as conn:
        doc = conn.execute(
            """
            SELECT id FROM uploaded_documents
            WHERE id = ? AND subject_id = ? AND student_id = ? AND filename != ?;
            """,
            (material_id, subject_id, student_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchone()
        if doc is None:
            raise RecordNotFoundError(f"Material {material_id} not found in subject {subject_id}.")

        _clear_document_artifacts_in_conn(conn, student_id, subject_id, material_id)
        conn.execute(
            """
            UPDATE uploaded_documents
            SET page_count = ?, extracted_text = ?, raw_text = ?, processed_page_count = ?, empty_page_count = 0,
                extraction_status = 'completed', concept_extraction_status = 'completed',
                concept_extraction_error = NULL, concept_extracted_at = ?, extracted_at = ?,
                summary = ?, chapters_detected_json = ?
            WHERE id = ? AND student_id = ?;
            """,
            (
                max(1, int(page_count or 1)),
                extracted_text,
                extracted_text,
                max(1, int(page_count or 1)),
                now,
                now,
                doc_summary,
                json.dumps(chapter_titles),
                material_id,
                student_id,
            ),
        )
        _write_document_analysis_in_conn(
            conn,
            student_id=student_id,
            subject_id=subject_id,
            material_id=material_id,
            extracted_text=extracted_text,
            chunks=chunks,
            analysis=analysis,
            now=now,
        )
        conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, subject_id))
        subj_row = conn.execute("SELECT * FROM subjects WHERE id = ?;", (subject_id,)).fetchone()
        assert subj_row is not None
        return _format_subject_from_conn(conn, subj_row, student_id)


def reschedule_concept_revision_record(
    student_id: int,
    subject_id: int,
    concept_id: int,
    next_revision_at: str,
    *,
    note: str = "",
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], dict[str, Any]]:
    """Reschedule nextRevisionAt for an owned concept and log to revision history."""
    clean_date = str(next_revision_at or "").strip()
    if not clean_date:
        raise DatabaseValidationError("nextRevisionAt date/timestamp is required.")
    with transaction(db_path) as conn:
        row = conn.execute(
            "SELECT mastery, status_label FROM extracted_concepts WHERE id = ? AND subject_id = ? AND student_id = ?;",
            (concept_id, subject_id, student_id),
        ).fetchone()
        if row is None:
            raise RecordNotFoundError(f"Concept {concept_id} not found in subject {subject_id}.")
        cur_mastery = int(row["mastery"] if row["mastery"] is not None else 25)
        cur_status = str(row["status_label"] or "in_progress")

    return update_concept_progress_record(
        student_id,
        subject_id,
        concept_id,
        mastery=cur_mastery,
        status=cur_status,
        next_revision_at=clean_date,
        increment_practice=False,
        action="rescheduled",
        note=note or f"Rescheduled to {clean_date[:10]}",
        db_path=db_path,
    )


def get_student_dashboard_metrics(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Compute real streak, learning time, weekly activity, recent feed, and revision history."""
    ensure_database_initialized(db_path)
    today = datetime.now(timezone.utc).date()
    day_buckets: dict[str, dict[str, Any]] = {}
    for offset in range(6, -1, -1):
        d = today - timedelta(days=offset)
        iso = d.isoformat()
        day_buckets[iso] = {
            "date": iso,
            "label": d.strftime("%a"),
            "actions": 0,
            "minutes": 0,
            "quizzes": 0,
            "reviews": 0,
        }

    active_dates: set[str] = set()
    recent_events: list[dict[str, Any]] = []
    revision_history_items: list[dict[str, Any]] = []
    total_minutes = 0

    def _day_part(ts: Any) -> Optional[str]:
        s = str(ts or "").strip()
        if len(s) >= 10 and s[4] == "-" and s[7] == "-":
            return s[:10]
        return None

    with transaction(db_path) as conn:
        # Quiz attempts
        qa_rows = conn.execute(
            """
            SELECT qa.id, qa.accuracy, qa.submitted_at, q.title, q.subject_id
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            WHERE qa.student_id = ? AND qa.status = 'submitted'
            ORDER BY COALESCE(qa.submitted_at, qa.started_at) DESC LIMIT 40;
            """,
            (student_id,),
        ).fetchall()
        for r in qa_rows:
            ts = str(r["submitted_at"] or "")
            d_iso = _day_part(ts)
            if d_iso:
                active_dates.add(d_iso)
                if d_iso in day_buckets:
                    day_buckets[d_iso]["actions"] += 1
                    day_buckets[d_iso]["quizzes"] += 1
                    day_buckets[d_iso]["minutes"] += 6
            total_minutes += 6
            if ts:
                score = round(float(r["accuracy"] or 0.0))
                recent_events.append(
                    {
                        "id": f"quiz-{r['id']}",
                        "type": "assessment",
                        "title": f"Completed {r['title']}",
                        "detail": f"Score: {score}%",
                        "subjectId": str(r["subject_id"]) if r["subject_id"] is not None else None,
                        "timestamp": ts,
                    }
                )

        # Practice sessions
        ps_rows = conn.execute(
            """
            SELECT ps.id, ps.accuracy, ps.created_at, ps.submitted_at, ec.concept_name, ec.subject_id
            FROM practice_sessions ps
            LEFT JOIN extracted_concepts ec ON ec.id = ps.concept_id
            WHERE ps.student_id = ?
            ORDER BY COALESCE(ps.submitted_at, ps.created_at) DESC LIMIT 40;
            """,
            (student_id,),
        ).fetchall()
        for r in ps_rows:
            ts = str(r["submitted_at"] or r["created_at"] or "")
            d_iso = _day_part(ts)
            if d_iso:
                active_dates.add(d_iso)
                if d_iso in day_buckets:
                    day_buckets[d_iso]["actions"] += 1
                    day_buckets[d_iso]["minutes"] += 5
            total_minutes += 5
            if ts:
                recent_events.append(
                    {
                        "id": f"practice-{r['id']}",
                        "type": "practice",
                        "title": f"Practiced {r['concept_name'] or 'Concept Drill'}",
                        "detail": f"Accuracy: {round(float(r['accuracy'] or 0.0))}%",
                        "subjectId": str(r["subject_id"]) if r["subject_id"] is not None else None,
                        "timestamp": ts,
                    }
                )

        # Learning progress (study & revision completions)
        lp_rows = conn.execute(
            """
            SELECT lp.id, lp.activity_type, lp.accuracy, lp.recorded_at, ec.concept_name, ec.subject_id
            FROM learning_progress lp
            LEFT JOIN extracted_concepts ec ON ec.id = lp.concept_id
            WHERE lp.student_id = ?
            ORDER BY lp.recorded_at DESC LIMIT 60;
            """,
            (student_id,),
        ).fetchall()
        for r in lp_rows:
            ts = str(r["recorded_at"] or "")
            d_iso = _day_part(ts)
            if d_iso:
                active_dates.add(d_iso)
                if d_iso in day_buckets:
                    day_buckets[d_iso]["actions"] += 1
                    day_buckets[d_iso]["reviews"] += 1
                    day_buckets[d_iso]["minutes"] += 5
            total_minutes += 5
            if ts and str(r["activity_type"]) == "study_activity":
                recent_events.append(
                    {
                        "id": f"study-{r['id']}",
                        "type": "revision",
                        "title": f"Reviewed {r['concept_name'] or 'Concept'}",
                        "detail": (
                            f"Mastery: {round(float(r['accuracy']))}%"
                            if r["accuracy"] is not None
                            else "Progress updated"
                        ),
                        "subjectId": str(r["subject_id"]) if r["subject_id"] is not None else None,
                        "timestamp": ts,
                    }
                )

        # Uploaded materials
        doc_rows = conn.execute(
            """
            SELECT id, filename, title, subject_id, page_count, created_at
            FROM uploaded_documents
            WHERE student_id = ? AND filename != ?
            ORDER BY created_at DESC LIMIT 20;
            """,
            (student_id, _WORKSPACE_ANCHOR_FILENAME),
        ).fetchall()
        for r in doc_rows:
            ts = str(r["created_at"] or "")
            d_iso = _day_part(ts)
            if d_iso:
                active_dates.add(d_iso)
                if d_iso in day_buckets:
                    day_buckets[d_iso]["actions"] += 1
                    day_buckets[d_iso]["minutes"] += 4
            total_minutes += 4
            if ts:
                recent_events.append(
                    {
                        "id": f"doc-{r['id']}",
                        "type": "upload",
                        "title": f"Uploaded {r['filename']}",
                        "detail": f"{int(r['page_count'] or 1)} page(s)/slide(s) extracted locally",
                        "subjectId": str(r["subject_id"]) if r["subject_id"] is not None else None,
                        "timestamp": ts,
                    }
                )

        # Revision history from concepts
        rev_rows = conn.execute(
            """
            SELECT ec.id, ec.concept_name, ec.subject_id, s.name AS subject_name, ec.revision_history_json
            FROM extracted_concepts ec
            LEFT JOIN subjects s ON s.id = ec.subject_id
            WHERE ec.student_id = ?;
            """,
            (student_id,),
        ).fetchall()
        for r in rev_rows:
            hist = _safe_json_loads(r["revision_history_json"], [])
            if not isinstance(hist, list):
                continue
            for entry in hist:
                if not isinstance(entry, dict):
                    continue
                revision_history_items.append(
                    {
                        "conceptId": str(r["id"]),
                        "conceptName": str(r["concept_name"]),
                        "subjectId": str(r["subject_id"]) if r["subject_id"] is not None else "",
                        "subjectName": str(r["subject_name"] or "General"),
                        "action": str(entry.get("action") or "completed"),
                        "mastery": int(entry.get("mastery") or 0),
                        "nextRevisionAt": entry.get("nextRevisionAt"),
                        "note": str(entry.get("note") or ""),
                        "timestamp": str(entry.get("timestamp") or ""),
                    }
                )

    # Calculate consecutive day streak ending today or yesterday
    streak = 0
    cursor_date = today if today.isoformat() in active_dates else (today - timedelta(days=1))
    while cursor_date.isoformat() in active_dates:
        streak += 1
        cursor_date = cursor_date - timedelta(days=1)

    recent_events.sort(key=lambda e: str(e.get("timestamp") or ""), reverse=True)
    revision_history_items.sort(key=lambda e: str(e.get("timestamp") or ""), reverse=True)

    today_iso = today.isoformat()
    today_bucket = day_buckets.get(today_iso, {"actions": 0, "minutes": 0})

    return {
        "studyStreakDays": streak,
        "learningMinutesTotal": total_minutes,
        "todayActionsCount": int(today_bucket.get("actions", 0)),
        "todayMinutes": int(today_bucket.get("minutes", 0)),
        "weeklyLearningChart": list(day_buckets.values()),
        "recentActivity": recent_events[:12],
        "revisionHistory": revision_history_items[:40],
    }


def _compute_elapsed_seconds(
    explicit_seconds: Any,
    started_at: Optional[str],
    submitted_at: Optional[str],
) -> Optional[int]:
    if explicit_seconds is not None:
        try:
            val = int(explicit_seconds)
            if val >= 0:
                return val
        except (TypeError, ValueError):
            pass
    if started_at and submitted_at:
        try:
            s_norm = str(started_at).strip().replace("Z", "+00:00")
            e_norm = str(submitted_at).strip().replace("Z", "+00:00")
            s_dt = datetime.fromisoformat(s_norm)
            e_dt = datetime.fromisoformat(e_norm)
            diff = int((e_dt - s_dt).total_seconds())
            if diff > 0:
                return diff
        except ValueError:
            pass
    return None


def _performance_status_label(score_percent: int) -> str:
    if score_percent >= 80:
        return "Strong Mastery"
    if score_percent >= 65:
        return "Proficient"
    if score_percent >= 45:
        return "Needs Practice"
    return "Foundational Review Needed"


def _build_assessment_review_payload(
    conn: sqlite3.Connection,
    ar: sqlite3.Row,
    *,
    student_id: int,
    subject_name: str,
) -> dict[str, Any]:
    quiz_id = int(ar["quiz_id"])
    attempt_id = int(ar["attempt_id"])
    q_rows = conn.execute(
        "SELECT * FROM quiz_questions WHERE quiz_id = ? ORDER BY id ASC;",
        (quiz_id,),
    ).fetchall()
    ans_rows = conn.execute(
        "SELECT question_id, selected_answer FROM student_answers WHERE attempt_id = ?;",
        (attempt_id,),
    ).fetchall()
    ans_map = {int(r["question_id"]): str(r["selected_answer"]) for r in ans_rows}

    cids_raw = [int(qr["concept_id"]) for qr in q_rows if qr["concept_id"] is not None]
    concept_meta: dict[int, dict[str, Any]] = {}
    if cids_raw:
        marks = ",".join("?" for _ in set(cids_raw))
        c_rows = conn.execute(
            f"""
            SELECT ec.id, ec.concept_name, ec.topic, ec.source_pages, ch.title AS chapter_title
            FROM extracted_concepts ec
            LEFT JOIN chapters ch ON ch.id = ec.chapter_id
            WHERE ec.id IN ({marks}) AND ec.student_id = ?;
            """,
            (*set(cids_raw), student_id),
        ).fetchall()
        for cr in c_rows:
            concept_meta[int(cr["id"])] = {
                "name": str(cr["concept_name"]),
                "topic": str(cr["topic"] or ""),
                "chapter": str(cr["chapter_title"] or ""),
                "pages": _safe_json_loads(cr["source_pages"], []),
            }

    questions_out: list[dict[str, Any]] = []
    concept_ids_seen: list[str] = []
    chapters_seen: list[str] = []
    correct_count = 0
    incorrect_count = 0
    unanswered_count = 0
    topic_stats: dict[str, dict[str, Any]] = {}

    for idx, qr in enumerate(q_rows, start=1):
        opts = _safe_json_loads(qr["options"], [])
        correct_ans = str(qr["correct_answer"] or "")
        correct_idx: Optional[int]
        try:
            correct_idx = opts.index(correct_ans) if correct_ans in opts else None
        except ValueError:
            correct_idx = None

        selected_ans = ans_map.get(int(qr["id"]))
        selected_idx: Optional[int] = None
        if selected_ans is not None and selected_ans != "__UNANSWERED__":
            try:
                selected_idx = opts.index(selected_ans)
            except ValueError:
                selected_idx = None

        if selected_idx is None:
            q_status = "unanswered"
            unanswered_count += 1
        elif correct_idx is not None and selected_idx == correct_idx:
            q_status = "correct"
            correct_count += 1
        elif correct_idx is not None:
            q_status = "incorrect"
            incorrect_count += 1
        else:
            q_status = "unanswered"
            unanswered_count += 1

        cid_int = int(qr["concept_id"]) if qr["concept_id"] is not None else None
        cid_str = str(cid_int) if cid_int is not None else ""
        if cid_str and cid_str not in concept_ids_seen:
            concept_ids_seen.append(cid_str)

        cmeta = concept_meta.get(cid_int, {}) if cid_int is not None else {}
        cname = str(qr["concept_name"] or cmeta.get("name") or "").strip() or None
        ch_label = str(cmeta.get("chapter") or cmeta.get("topic") or "").strip()
        if ch_label and ch_label not in chapters_seen:
            chapters_seen.append(ch_label)

        topic_key = cname or ch_label or "General Concepts"
        bucket = topic_stats.setdefault(
            topic_key,
            {"topic": topic_key, "total": 0, "correct": 0, "incorrect": 0, "unanswered": 0},
        )
        bucket["total"] += 1
        bucket[q_status] += 1

        src_pages = _safe_json_loads(qr["source_pages"], []) if "source_pages" in qr.keys() else []
        if not src_pages and cmeta.get("pages"):
            src_pages = cmeta["pages"]
        src_ev = _safe_json_loads(qr["source_evidence"], []) if "source_evidence" in qr.keys() else []
        src_ref = str(qr["source_reference"] or "") if "source_reference" in qr.keys() and qr["source_reference"] else None

        questions_out.append(
            {
                "id": str(qr["id"]),
                "questionNumber": idx,
                "conceptId": cid_str,
                "conceptName": cname,
                "prompt": str(qr["question_text"]),
                "options": opts,
                "correctIndex": correct_idx,
                "explanation": str(qr["explanation"] or ""),
                "selectedIndex": selected_idx,
                "status": q_status,
                "difficulty": str(qr["difficulty"] or "intermediate"),
                "sourceReference": src_ref,
                "sourceEvidence": src_ev,
                "sourcePages": [int(p) for p in src_pages if isinstance(p, (int, float)) or str(p).isdigit()],
            }
        )

    topic_breakdown = [
        {
            **b,
            "accuracyPercent": round((b["correct"] / b["total"]) * 100) if b["total"] > 0 else 0,
        }
        for b in topic_stats.values()
    ]

    score_pct = round(float(ar["score_percentage"] or 0.0))
    stored_cids = _safe_json_loads(ar["concept_ids_json"], [])
    explicit_time = ar["time_taken_seconds"] if "time_taken_seconds" in ar.keys() else None
    started_at = ar["started_at"] if "started_at" in ar.keys() else None
    elapsed_sec = _compute_elapsed_seconds(explicit_time, started_at, ar["submitted_at"])

    return {
        "id": str(quiz_id),
        "subjectId": str(ar["subject_id"] or ""),
        "subjectName": subject_name,
        "chapterOrTopic": ", ".join(chapters_seen[:3]) if chapters_seen else subject_name,
        "title": str(ar["title"]),
        "conceptIds": [str(x) for x in stored_cids] if stored_cids else concept_ids_seen,
        "questions": questions_out,
        "totalQuestions": len(questions_out),
        "correctCount": correct_count,
        "incorrectCount": incorrect_count,
        "unansweredCount": unanswered_count,
        "scorePercent": score_pct,
        "accuracyPercent": score_pct,
        "performanceStatus": _performance_status_label(score_pct),
        "timeTakenSeconds": elapsed_sec,
        "completedAt": ar["submitted_at"],
        "weakConceptIds": [str(x) for x in _safe_json_loads(ar["weak_concept_ids_json"], [])],
        "misconceptionAnalysis": ar["misconception_analysis"],
        "recommendations": _safe_json_loads(ar["recommendations_json"], []),
        "topicBreakdown": topic_breakdown,
        "createdAt": str(ar["created_at"]),
    }


def list_completed_assessments_for_student(
    student_id: int,
    *,
    subject_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """List submitted assessment summaries strictly owned by the authenticated student."""
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        query = """
            SELECT qa.id AS attempt_id, qa.quiz_id, qa.accuracy AS score_percentage, qa.started_at,
                   qa.submitted_at, qa.time_taken_seconds, qa.weak_concept_ids_json,
                   qa.misconception_analysis, qa.recommendations_json,
                   q.title, q.subject_id, q.concept_ids_json, q.created_at,
                   COALESCE(s.name, 'General Study') AS subject_name
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            LEFT JOIN subjects s ON s.id = q.subject_id
            WHERE qa.student_id = ? AND q.student_id = ? AND qa.status = 'submitted'
        """
        params: list[Any] = [student_id, student_id]
        if subject_id is not None:
            query += " AND q.subject_id = ?"
            params.append(subject_id)
        query += " ORDER BY COALESCE(qa.submitted_at, q.created_at) DESC, qa.id DESC;"

        rows = conn.execute(query, tuple(params)).fetchall()
        return [
            _build_assessment_review_payload(
                conn,
                ar,
                student_id=student_id,
                subject_name=str(ar["subject_name"]),
            )
            for ar in rows
        ]


def get_assessment_review_for_student(
    student_id: int,
    assessment_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Retrieve complete grounded assessment review strictly enforcing student ownership."""
    ensure_database_initialized(db_path)
    with transaction(db_path) as conn:
        q_row = conn.execute(
            """
            SELECT q.id, q.student_id, q.subject_id, COALESCE(s.name, 'General Study') AS subject_name
            FROM quizzes q
            LEFT JOIN subjects s ON s.id = q.subject_id
            WHERE q.id = ?;
            """,
            (assessment_id,),
        ).fetchone()
        if q_row is None:
            raise RecordNotFoundError(f"Assessment id={assessment_id} was not found.")
        if int(q_row["student_id"]) != student_id:
            raise PermissionError("Access denied: you do not own this assessment.")

        attempt = conn.execute(
            """
            SELECT qa.id AS attempt_id, qa.quiz_id, qa.accuracy AS score_percentage, qa.started_at,
                   qa.submitted_at, qa.time_taken_seconds, qa.weak_concept_ids_json,
                   qa.misconception_analysis, qa.recommendations_json,
                   q.title, q.subject_id, q.concept_ids_json, q.created_at
            FROM quiz_attempts qa
            JOIN quizzes q ON q.id = qa.quiz_id
            WHERE qa.quiz_id = ? AND qa.student_id = ? AND qa.status = 'submitted'
            ORDER BY qa.id DESC LIMIT 1;
            """,
            (assessment_id, student_id),
        ).fetchone()
        if attempt is None:
            raise RecordNotFoundError(
                "This assessment has not been submitted yet, so the answer review is not available."
            )

        return _build_assessment_review_payload(
            conn,
            attempt,
            student_id=student_id,
            subject_name=str(q_row["subject_name"]),
        )
