"""SQLite connection, transaction, and schema management for ConceptBridge AI."""

from __future__ import annotations

import sqlite3
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator, Optional

from config.settings import get_settings
from utils.logger import log_database_error, log_event

SCHEMA_FILE = Path(__file__).resolve().parent / "schema.sql"

EXPECTED_TABLES: tuple[str, ...] = (
    "students",
    "uploaded_documents",
    "document_chunks",
    "extracted_concepts",
    "quizzes",
    "quiz_questions",
    "quiz_attempts",
    "student_answers",
    "concept_performance",
    "practice_sessions",
    "study_plans",
    "study_plan_activities",
    "learning_progress",
    "chat_conversations",
    "chat_messages",
    "chunk_embeddings",
    "auth_revoked_tokens",
    "subjects",
    "chapters",
    "student_subscriptions",
    "trial_claims",
    "payment_orders",
    "payment_transactions",
    "payment_webhook_events",
)


class DatabaseError(Exception):
    """Base exception for database-layer errors."""


class DatabaseValidationError(DatabaseError):
    """Raised when input data fails validation before or during persistence."""


class DatabaseIntegrityError(DatabaseError):
    """Raised when a database integrity or foreign-key constraint fails."""


class DuplicateRecordError(DatabaseIntegrityError):
    """Raised when attempting to insert a duplicate unique record."""


class RecordNotFoundError(DatabaseError):
    """Raised when a referenced record does not exist."""


def resolve_db_path(db_path: Optional[Path | str] = None) -> Path | str:
    """Resolve database path from explicit argument or application settings."""
    if db_path is None:
        return get_settings().database_path
    if str(db_path) == ":memory:":
        return ":memory:"
    return Path(db_path).resolve()


def get_connection(db_path: Optional[Path | str] = None) -> sqlite3.Connection:
    """Open a configured SQLite connection with foreign keys enforced."""
    resolved = resolve_db_path(db_path)
    is_memory = resolved == ":memory:"

    if not is_memory:
        assert isinstance(resolved, Path)
        resolved.parent.mkdir(parents=True, exist_ok=True)

    try:
        conn = sqlite3.connect(
            str(resolved),
            timeout=30.0,
            isolation_level=None,
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys = ON;")
        conn.execute("PRAGMA busy_timeout = 5000;")
        if not is_memory:
            conn.execute("PRAGMA journal_mode = WAL;")
        return conn
    except sqlite3.Error as exc:
        log_database_error("get_connection", exc)
        raise DatabaseError(f"Failed to connect to SQLite database: {exc}") from exc


@contextmanager
def get_db_connection(db_path: Optional[Path | str] = None) -> Iterator[sqlite3.Connection]:
    """Context manager that yields a SQLite connection and ensures closure."""
    conn = get_connection(db_path)
    try:
        yield conn
    finally:
        conn.close()


@contextmanager
def transaction(
    db_path: Optional[Path | str] = None,
    conn: Optional[sqlite3.Connection] = None,
) -> Iterator[sqlite3.Connection]:
    """Execute database operations inside an atomic transaction.

    If ``conn`` is supplied, uses a named SQLite SAVEPOINT so callers can compose
    multiple operations atomically without prematurely closing the connection.
    """
    owns_connection = conn is None
    active_conn = get_connection(db_path) if owns_connection else conn
    assert active_conn is not None

    try:
        if owns_connection:
            active_conn.execute("BEGIN;")
        else:
            active_conn.execute("SAVEPOINT cb_tx;")

        yield active_conn

        if owns_connection:
            active_conn.execute("COMMIT;")
        else:
            active_conn.execute("RELEASE SAVEPOINT cb_tx;")
    except Exception as exc:
        try:
            if owns_connection:
                if active_conn.in_transaction:
                    active_conn.execute("ROLLBACK;")
            else:
                active_conn.execute("ROLLBACK TO SAVEPOINT cb_tx;")
                active_conn.execute("RELEASE SAVEPOINT cb_tx;")
        except sqlite3.Error:
            pass
        if isinstance(exc, sqlite3.Error):
            log_database_error("transaction", exc)
        raise
    finally:
        if owns_connection:
            active_conn.close()


def _migrate_uploaded_documents_if_needed(conn: sqlite3.Connection) -> None:
    """Safely migrate legacy uploaded_documents table without losing existing rows."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'uploaded_documents';"
    ).fetchone()
    if row is None or not row["sql"]:
        return

    existing_cols = {
        col["name"]
        for col in conn.execute("PRAGMA table_info(uploaded_documents);").fetchall()
    }
    has_new_columns = {
        "raw_text",
        "pages_json",
        "pdf_title",
        "pdf_author",
        "pdf_creation_date",
        "processed_page_count",
        "empty_page_count",
        "warnings_json",
        "extracted_at",
    }.issubset(existing_cols)
    has_new_statuses = "'requires_ocr'" in row["sql"] and "'uploaded'" in row["sql"]

    if not has_new_columns or not has_new_statuses:
        log_event(
            "Applying safe schema migration to uploaded_documents table.",
            logger_name="database",
        )
        conn.execute("PRAGMA foreign_keys = OFF;")
        try:
            conn.execute("BEGIN;")
            conn.execute(
                """
                CREATE TABLE uploaded_documents_migrated (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    student_id INTEGER NOT NULL,
                    filename TEXT NOT NULL CHECK (length(trim(filename)) > 0),
                    file_path TEXT,
                    file_size INTEGER NOT NULL DEFAULT 0 CHECK (file_size >= 0),
                    page_count INTEGER NOT NULL DEFAULT 0 CHECK (page_count >= 0),
                    extracted_text TEXT,
                    raw_text TEXT,
                    pages_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(pages_json)),
                    pdf_title TEXT,
                    pdf_author TEXT,
                    pdf_creation_date TEXT,
                    processed_page_count INTEGER NOT NULL DEFAULT 0 CHECK (processed_page_count >= 0),
                    empty_page_count INTEGER NOT NULL DEFAULT 0 CHECK (empty_page_count >= 0),
                    warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
                    extraction_status TEXT NOT NULL DEFAULT 'pending'
                        CHECK (extraction_status IN ('pending', 'uploaded', 'processing', 'completed', 'failed', 'requires_ocr')),
                    concept_extraction_status TEXT NOT NULL DEFAULT 'not_extracted'
                        CHECK (concept_extraction_status IN ('not_extracted', 'processing', 'completed', 'failed', 'requires_ocr')),
                    concept_extracted_at TEXT,
                    concept_extraction_error TEXT,
                    extracted_at TEXT,
                    created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                    FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE
                );
                """
            )
            conn.execute(
                """
                INSERT INTO uploaded_documents_migrated (
                    id, student_id, filename, file_path, file_size, page_count,
                    extracted_text, extraction_status, created_at
                )
                SELECT
                    id, student_id, filename, file_path, file_size, page_count,
                    extracted_text, extraction_status, created_at
                FROM uploaded_documents;
                """
            )
            conn.execute("DROP TABLE uploaded_documents;")
            conn.execute("ALTER TABLE uploaded_documents_migrated RENAME TO uploaded_documents;")
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_uploaded_documents_student_id ON uploaded_documents(student_id);"
            )
            conn.execute(
                "CREATE INDEX IF NOT EXISTS idx_uploaded_documents_status ON uploaded_documents(extraction_status);"
            )
            conn.execute("COMMIT;")
        except Exception:
            if conn.in_transaction:
                conn.execute("ROLLBACK;")
            raise
        finally:
            conn.execute("PRAGMA foreign_keys = ON;")
    else:
        # Table already migrated for Phase 3; add Phase 4 concept tracking columns if missing.
        if "concept_extraction_status" not in existing_cols:
            conn.execute(
                "ALTER TABLE uploaded_documents ADD COLUMN concept_extraction_status TEXT NOT NULL DEFAULT 'not_extracted' "
                "CHECK (concept_extraction_status IN ('not_extracted', 'processing', 'completed', 'failed', 'requires_ocr'));"
            )
        if "concept_extracted_at" not in existing_cols:
            conn.execute("ALTER TABLE uploaded_documents ADD COLUMN concept_extracted_at TEXT;")
        if "concept_extraction_error" not in existing_cols:
            conn.execute("ALTER TABLE uploaded_documents ADD COLUMN concept_extraction_error TEXT;")


def _migrate_extracted_concepts_if_needed(conn: sqlite3.Connection) -> None:
    """Safely migrate extracted_concepts table to support rich Phase 4 fields."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'extracted_concepts';"
    ).fetchone()
    if row is None or not row["sql"]:
        return

    existing_cols = {
        col["name"]
        for col in conn.execute("PRAGMA table_info(extracted_concepts);").fetchall()
    }
    has_new_columns = {
        "importance",
        "key_points",
        "examples",
        "related_concepts",
        "confidence",
        "source_evidence",
        "extraction_source",
    }.issubset(existing_cols)
    has_intermediate = "'intermediate'" in row["sql"]

    if has_new_columns and has_intermediate:
        return

    log_event(
        "Applying safe schema migration to extracted_concepts table.",
        logger_name="database",
    )
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN;")
        conn.execute(
            """
            CREATE TABLE extracted_concepts_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                document_id INTEGER NOT NULL,
                student_id INTEGER NOT NULL,
                concept_name TEXT NOT NULL CHECK (length(trim(concept_name)) > 0),
                description TEXT,
                detailed_explanation TEXT,
                importance TEXT,
                key_points TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(key_points)),
                examples TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(examples)),
                keywords TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(keywords)),
                difficulty TEXT NOT NULL DEFAULT 'medium'
                    CHECK (difficulty IN ('beginner', 'easy', 'intermediate', 'medium', 'hard', 'advanced')),
                source_pages TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_pages)),
                related_concepts TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(related_concepts)),
                confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
                source_evidence TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_evidence)),
                extraction_source TEXT NOT NULL DEFAULT 'gemini',
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE RESTRICT ON UPDATE CASCADE,
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
                UNIQUE (document_id, concept_name)
            );
            """
        )
        conn.execute(
            """
            INSERT INTO extracted_concepts_migrated (
                id, document_id, student_id, concept_name, description,
                detailed_explanation, keywords, difficulty, source_pages, created_at
            )
            SELECT
                id, document_id, student_id, concept_name, description,
                detailed_explanation, keywords, difficulty, source_pages, created_at
            FROM extracted_concepts;
            """
        )
        conn.execute("DROP TABLE extracted_concepts;")
        conn.execute("ALTER TABLE extracted_concepts_migrated RENAME TO extracted_concepts;")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_extracted_concepts_document_id ON extracted_concepts(document_id);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_extracted_concepts_student_id ON extracted_concepts(student_id);"
        )
        conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _migrate_quizzes_if_needed(conn: sqlite3.Connection) -> None:
    """Safely migrate quizzes table to support status, model metadata, and Intermediate difficulty."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'quizzes';"
    ).fetchone()
    if row is None or not row["sql"]:
        return

    existing_cols = {
        col["name"] for col in conn.execute("PRAGMA table_info(quizzes);").fetchall()
    }
    has_cols = {"status", "generation_source", "model_used", "warnings_json"}.issubset(
        existing_cols
    )
    has_intermediate = "'intermediate'" in row["sql"]
    if has_cols and has_intermediate:
        return

    log_event("Applying safe schema migration to quizzes table.", logger_name="database")
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN;")
        conn.execute(
            """
            CREATE TABLE quizzes_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                document_id INTEGER,
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                difficulty TEXT NOT NULL DEFAULT 'medium'
                    CHECK (difficulty IN ('beginner', 'easy', 'intermediate', 'medium', 'hard', 'advanced', 'mixed')),
                total_questions INTEGER NOT NULL DEFAULT 0 CHECK (total_questions >= 0),
                status TEXT NOT NULL DEFAULT 'ready'
                    CHECK (status IN ('draft', 'ready', 'partial', 'archived')),
                generation_source TEXT NOT NULL DEFAULT 'gemini',
                model_used TEXT,
                warnings_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(warnings_json)),
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE,
                FOREIGN KEY (document_id) REFERENCES uploaded_documents(id) ON DELETE RESTRICT ON UPDATE CASCADE
            );
            """
        )
        conn.execute(
            """
            INSERT INTO quizzes_migrated (
                id, student_id, document_id, title, difficulty, total_questions, created_at
            )
            SELECT
                id, student_id, document_id, title, difficulty, total_questions, created_at
            FROM quizzes;
            """
        )
        conn.execute("DROP TABLE quizzes;")
        conn.execute("ALTER TABLE quizzes_migrated RENAME TO quizzes;")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_quizzes_student_id ON quizzes(student_id);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_quizzes_document_id ON quizzes(document_id);"
        )
        conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _migrate_quiz_questions_if_needed(conn: sqlite3.Connection) -> None:
    """Safely migrate quiz_questions table to support evidence, pages, and Intermediate difficulty."""
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'quiz_questions';"
    ).fetchone()
    if row is None or not row["sql"]:
        return

    existing_cols = {
        col["name"]
        for col in conn.execute("PRAGMA table_info(quiz_questions);").fetchall()
    }
    has_cols = {
        "concept_name",
        "source_evidence",
        "source_pages",
        "confidence",
    }.issubset(existing_cols)
    has_intermediate = "'intermediate'" in row["sql"]
    if has_cols and has_intermediate:
        return

    log_event(
        "Applying safe schema migration to quiz_questions table.",
        logger_name="database",
    )
    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN;")
        conn.execute(
            """
            CREATE TABLE quiz_questions_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                quiz_id INTEGER NOT NULL,
                concept_id INTEGER,
                concept_name TEXT,
                question_text TEXT NOT NULL CHECK (length(trim(question_text)) > 0),
                question_type TEXT NOT NULL DEFAULT 'mcq'
                    CHECK (question_type IN ('mcq', 'true_false', 'short_answer', 'fill_blank')),
                options TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(options)),
                correct_answer TEXT NOT NULL CHECK (length(trim(correct_answer)) > 0),
                explanation TEXT,
                difficulty TEXT NOT NULL DEFAULT 'medium'
                    CHECK (difficulty IN ('beginner', 'easy', 'intermediate', 'medium', 'hard', 'advanced')),
                source_reference TEXT,
                source_evidence TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_evidence)),
                source_pages TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(source_pages)),
                confidence REAL NOT NULL DEFAULT 1.0 CHECK (confidence >= 0.0 AND confidence <= 1.0),
                FOREIGN KEY (quiz_id) REFERENCES quizzes(id) ON DELETE CASCADE ON UPDATE CASCADE,
                FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE
            );
            """
        )
        conn.execute(
            """
            INSERT INTO quiz_questions_migrated (
                id, quiz_id, concept_id, question_text, question_type,
                options, correct_answer, explanation, difficulty, source_reference
            )
            SELECT
                id, quiz_id, concept_id, question_text, question_type,
                options, correct_answer, explanation, difficulty, source_reference
            FROM quiz_questions;
            """
        )
        conn.execute("DROP TABLE quiz_questions;")
        conn.execute("ALTER TABLE quiz_questions_migrated RENAME TO quiz_questions;")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_quiz_questions_quiz_id ON quiz_questions(quiz_id);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_quiz_questions_concept_id ON quiz_questions(concept_id);"
        )
        conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _migrate_study_plans_if_needed(conn: sqlite3.Connection) -> None:
    """Upgrade legacy study_plans schema non-destructively to Phase 7 columns."""
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(study_plans);").fetchall()
    }
    if not columns or {
        "status",
        "daily_minutes",
        "duration_days",
        "intensity",
        "preferred_days_json",
        "start_date",
        "end_date",
        "is_starter_plan",
        "ai_guidance",
    }.issubset(columns):
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_study_plans_status ON study_plans(status);"
        )
        return

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute(
            """
            CREATE TABLE study_plans_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                student_id INTEGER NOT NULL,
                title TEXT NOT NULL CHECK (length(trim(title)) > 0),
                description TEXT,
                status TEXT NOT NULL DEFAULT 'active'
                    CHECK (status IN ('active', 'completed', 'archived')),
                daily_minutes INTEGER NOT NULL DEFAULT 30 CHECK (daily_minutes > 0),
                duration_days INTEGER NOT NULL DEFAULT 7 CHECK (duration_days > 0),
                intensity TEXT NOT NULL DEFAULT 'Balanced'
                    CHECK (intensity IN ('Light', 'Balanced', 'Intensive')),
                preferred_days_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(preferred_days_json)),
                start_date TEXT,
                end_date TEXT,
                is_starter_plan INTEGER NOT NULL DEFAULT 0 CHECK (is_starter_plan IN (0, 1)),
                ai_guidance TEXT,
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT ON UPDATE CASCADE
            );
            """
        )
        conn.execute(
            """
            INSERT INTO study_plans_migrated (
                id, student_id, title, description, created_at, updated_at
            )
            SELECT
                id, student_id, title, description, created_at, updated_at
            FROM study_plans;
            """
        )
        conn.execute("DROP TABLE study_plans;")
        conn.execute("ALTER TABLE study_plans_migrated RENAME TO study_plans;")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_study_plans_student_id ON study_plans(student_id);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_study_plans_status ON study_plans(status);"
        )
        conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _migrate_study_plan_activities_if_needed(conn: sqlite3.Connection) -> None:
    """Upgrade legacy study_plan_activities schema non-destructively to Phase 7 columns."""
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(study_plan_activities);").fetchall()
    }
    if not columns or {
        "concept_name",
        "activity_type",
        "scheduled_date",
        "day_index",
        "sort_order",
        "recommended_resource",
        "recommendation_reason",
    }.issubset(columns):
        return

    conn.execute("PRAGMA foreign_keys = OFF;")
    try:
        conn.execute("BEGIN IMMEDIATE;")
        conn.execute(
            """
            CREATE TABLE study_plan_activities_migrated (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                study_plan_id INTEGER NOT NULL,
                concept_id INTEGER,
                concept_name TEXT,
                activity_title TEXT NOT NULL CHECK (length(trim(activity_title)) > 0),
                activity_type TEXT NOT NULL DEFAULT 'study'
                    CHECK (activity_type IN ('concept_review', 'adaptive_explanation', 'practice_drill', 'quiz_check', 'revision', 'progress_review', 'starter_study', 'study')),
                description TEXT,
                priority TEXT NOT NULL DEFAULT 'medium'
                    CHECK (priority IN ('low', 'medium', 'high', 'critical')),
                estimated_minutes INTEGER NOT NULL DEFAULT 30 CHECK (estimated_minutes > 0),
                scheduled_date TEXT,
                day_index INTEGER CHECK (day_index IS NULL OR day_index >= 1),
                sort_order INTEGER NOT NULL DEFAULT 0,
                recommended_resource TEXT,
                recommendation_reason TEXT,
                completion_status TEXT NOT NULL DEFAULT 'pending'
                    CHECK (completion_status IN ('pending', 'in_progress', 'completed', 'skipped')),
                created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
                completed_at TEXT,
                FOREIGN KEY (study_plan_id) REFERENCES study_plans(id) ON DELETE CASCADE ON UPDATE CASCADE,
                FOREIGN KEY (concept_id) REFERENCES extracted_concepts(id) ON DELETE RESTRICT ON UPDATE CASCADE
            );
            """
        )
        conn.execute(
            """
            INSERT INTO study_plan_activities_migrated (
                id, study_plan_id, concept_id, activity_title, description,
                priority, estimated_minutes, completion_status, created_at, completed_at
            )
            SELECT
                id, study_plan_id, concept_id, activity_title, description,
                priority, estimated_minutes, completion_status, created_at, completed_at
            FROM study_plan_activities;
            """
        )
        conn.execute("DROP TABLE study_plan_activities;")
        conn.execute(
            "ALTER TABLE study_plan_activities_migrated RENAME TO study_plan_activities;"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_study_plan_activities_plan_id ON study_plan_activities(study_plan_id);"
        )
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_study_plan_activities_concept_id ON study_plan_activities(concept_id);"
        )
        conn.execute("COMMIT;")
    except Exception:
        if conn.in_transaction:
            conn.execute("ROLLBACK;")
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON;")


def _migrate_students_if_needed(conn: sqlite3.Connection) -> None:
    """Safely add API authentication columns to legacy students table without data loss."""
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(students);").fetchall()
    }
    if not columns:
        return
    if "password_hash" not in columns:
        conn.execute("ALTER TABLE students ADD COLUMN password_hash TEXT;")
    if "is_active" not in columns:
        conn.execute(
            "ALTER TABLE students ADD COLUMN is_active INTEGER NOT NULL DEFAULT 1;"
        )


def _migrate_practice_sessions_if_needed(conn: sqlite3.Connection) -> None:
    """Safely add stateful REST lifecycle columns to legacy practice_sessions table."""
    columns = {
        row["name"]
        for row in conn.execute("PRAGMA table_info(practice_sessions);").fetchall()
    }
    if not columns:
        return
    if "status" not in columns:
        conn.execute(
            "ALTER TABLE practice_sessions ADD COLUMN status TEXT NOT NULL DEFAULT 'submitted';"
        )
    if "difficulty" not in columns:
        conn.execute(
            "ALTER TABLE practice_sessions ADD COLUMN difficulty TEXT NOT NULL DEFAULT 'intermediate';"
        )
    if "questions_json" not in columns:
        conn.execute(
            "ALTER TABLE practice_sessions ADD COLUMN questions_json TEXT NOT NULL DEFAULT '[]';"
        )
    if "feedback_json" not in columns:
        conn.execute(
            "ALTER TABLE practice_sessions ADD COLUMN feedback_json TEXT NOT NULL DEFAULT '[]';"
        )
    if "submitted_at" not in columns:
        conn.execute("ALTER TABLE practice_sessions ADD COLUMN submitted_at TEXT;")


def _add_column_if_missing(
    conn: sqlite3.Connection,
    table_name: str,
    column_name: str,
    column_sql: str,
) -> None:
    cols = {
        row["name"]
        for row in conn.execute(f"PRAGMA table_info({table_name});").fetchall()
    }
    if cols and column_name not in cols:
        conn.execute(f"ALTER TABLE {table_name} ADD COLUMN {column_name} {column_sql};")


def _migrate_frontend_workspace_columns(conn: sqlite3.Connection) -> None:
    """Safely add additive columns supporting subjects, chapters, languages, and React workspace sync."""
    _add_column_if_missing(conn, "students", "is_demo", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "students", "preferred_language", "TEXT")
    _add_column_if_missing(conn, "students", "language_onboarded_at", "TEXT")
    _add_column_if_missing(conn, "students", "tts_voice_preference", "TEXT")
    _add_column_if_missing(conn, "students", "billing_address", "TEXT")
    _add_column_if_missing(conn, "students", "billing_state", "TEXT")
    _add_column_if_missing(conn, "students", "billing_pincode", "TEXT")

    _add_column_if_missing(conn, "payment_orders", "tax_paise", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "payment_orders", "total_paise", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "payment_orders", "billing_name", "TEXT")
    _add_column_if_missing(conn, "payment_orders", "billing_email", "TEXT")
    _add_column_if_missing(conn, "payment_orders", "billing_address", "TEXT")
    _add_column_if_missing(conn, "payment_orders", "billing_state", "TEXT")
    _add_column_if_missing(conn, "payment_orders", "billing_pincode", "TEXT")

    _add_column_if_missing(conn, "payment_transactions", "plan_code", "TEXT")
    _add_column_if_missing(conn, "payment_transactions", "tax_paise", "INTEGER NOT NULL DEFAULT 0")
    _add_column_if_missing(conn, "payment_transactions", "receipt_number", "TEXT")
    _add_column_if_missing(conn, "payment_transactions", "billing_name", "TEXT")
    _add_column_if_missing(conn, "payment_transactions", "billing_email", "TEXT")
    _add_column_if_missing(conn, "payment_transactions", "billing_address", "TEXT")
    _add_column_if_missing(conn, "payment_transactions", "billing_state", "TEXT")
    _add_column_if_missing(conn, "payment_transactions", "billing_pincode", "TEXT")

    _add_column_if_missing(conn, "uploaded_documents", "subject_id", "INTEGER")
    _add_column_if_missing(conn, "uploaded_documents", "file_hash", "TEXT")
    _add_column_if_missing(conn, "uploaded_documents", "title", "TEXT")
    _add_column_if_missing(conn, "uploaded_documents", "mime_type", "TEXT")
    _add_column_if_missing(conn, "uploaded_documents", "source_format", "TEXT NOT NULL DEFAULT 'pdf'")
    _add_column_if_missing(conn, "uploaded_documents", "summary", "TEXT")
    _add_column_if_missing(
        conn, "uploaded_documents", "chapters_detected_json", "TEXT NOT NULL DEFAULT '[]'"
    )

    _add_column_if_missing(conn, "extracted_concepts", "subject_id", "INTEGER")
    _add_column_if_missing(conn, "extracted_concepts", "chapter_id", "INTEGER")
    _add_column_if_missing(conn, "extracted_concepts", "topic", "TEXT")
    _add_column_if_missing(
        conn, "extracted_concepts", "prerequisites_json", "TEXT NOT NULL DEFAULT '[]'"
    )
    _add_column_if_missing(conn, "extracted_concepts", "mastery", "INTEGER NOT NULL DEFAULT 25")
    _add_column_if_missing(
        conn, "extracted_concepts", "status_label", "TEXT NOT NULL DEFAULT 'not_started'"
    )
    _add_column_if_missing(conn, "extracted_concepts", "last_reviewed_at", "TEXT")
    _add_column_if_missing(conn, "extracted_concepts", "next_revision_at", "TEXT")
    _add_column_if_missing(
        conn, "extracted_concepts", "practice_count", "INTEGER NOT NULL DEFAULT 0"
    )
    _add_column_if_missing(
        conn, "extracted_concepts", "revision_history_json", "TEXT NOT NULL DEFAULT '[]'"
    )

    _add_column_if_missing(conn, "chat_conversations", "subject_id", "INTEGER")
    _add_column_if_missing(conn, "chat_messages", "mode", "TEXT NOT NULL DEFAULT 'explain'")
    _add_column_if_missing(conn, "chat_messages", "concept_id", "INTEGER")

    _add_column_if_missing(conn, "quizzes", "subject_id", "INTEGER")
    _add_column_if_missing(conn, "quizzes", "concept_ids_json", "TEXT NOT NULL DEFAULT '[]'")

    _add_column_if_missing(
        conn, "quiz_attempts", "weak_concept_ids_json", "TEXT NOT NULL DEFAULT '[]'"
    )
    _add_column_if_missing(conn, "quiz_attempts", "misconception_analysis", "TEXT")
    _add_column_if_missing(
        conn, "quiz_attempts", "recommendations_json", "TEXT NOT NULL DEFAULT '[]'"
    )
    _add_column_if_missing(conn, "quiz_attempts", "time_taken_seconds", "INTEGER")

    conn.execute("CREATE INDEX IF NOT EXISTS idx_uploaded_docs_subject_id ON uploaded_documents(subject_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_extracted_concepts_subject_id ON extracted_concepts(subject_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_chat_conversations_subject_id ON chat_conversations(subject_id);")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_quizzes_subject_id ON quizzes(subject_id);")


def init_db(
    db_path: Optional[Path | str] = None,
    schema_path: Optional[Path | str] = None,
) -> Path | str:
    """Initialize the SQLite database schema and run safe migrations idempotently."""
    resolved_db = resolve_db_path(db_path)
    resolved_schema = Path(schema_path) if schema_path is not None else SCHEMA_FILE

    if not resolved_schema.is_file():
        raise DatabaseError(f"Schema file not found: {resolved_schema}")

    schema_sql = resolved_schema.read_text(encoding="utf-8")

    with get_db_connection(resolved_db) as conn:
        try:
            conn.executescript(schema_sql)
            _migrate_students_if_needed(conn)
            _migrate_uploaded_documents_if_needed(conn)
            _migrate_extracted_concepts_if_needed(conn)
            _migrate_quizzes_if_needed(conn)
            _migrate_quiz_questions_if_needed(conn)
            _migrate_practice_sessions_if_needed(conn)
            _migrate_study_plans_if_needed(conn)
            _migrate_study_plan_activities_if_needed(conn)
            _migrate_frontend_workspace_columns(conn)
            conn.execute("PRAGMA foreign_keys = ON;")
        except sqlite3.Error as exc:
            log_database_error("init_db", exc)
            raise DatabaseError(f"Failed to initialize database schema: {exc}") from exc

    log_event(f"SQLite database initialized at {resolved_db}", logger_name="database")
    return resolved_db


def ensure_database_initialized(db_path: Optional[Path | str] = None) -> Path | str:
    """Ensure the database exists and has all required tables and migrations applied."""
    resolved = resolve_db_path(db_path)
    if resolved == ":memory:":
        return init_db(resolved)

    assert isinstance(resolved, Path)
    if not resolved.exists() or resolved.stat().st_size == 0:
        return init_db(resolved)

    with get_db_connection(resolved) as conn:
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table';"
        ).fetchall()
        existing_tables = {row["name"] for row in rows}
        student_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(students);").fetchall()
        } if "students" in existing_tables else set()
        doc_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(uploaded_documents);").fetchall()
        } if "uploaded_documents" in existing_tables else set()
        concept_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(extracted_concepts);").fetchall()
        } if "extracted_concepts" in existing_tables else set()
        quiz_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(quizzes);").fetchall()
        } if "quizzes" in existing_tables else set()
        question_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(quiz_questions);").fetchall()
        } if "quiz_questions" in existing_tables else set()
        practice_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(practice_sessions);").fetchall()
        } if "practice_sessions" in existing_tables else set()
        plan_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(study_plans);").fetchall()
        } if "study_plans" in existing_tables else set()
        activity_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(study_plan_activities);").fetchall()
        } if "study_plan_activities" in existing_tables else set()
        order_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(payment_orders);").fetchall()
        } if "payment_orders" in existing_tables else set()
        tx_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(payment_transactions);").fetchall()
        } if "payment_transactions" in existing_tables else set()
        attempt_cols = {
            col["name"]
            for col in conn.execute("PRAGMA table_info(quiz_attempts);").fetchall()
        } if "quiz_attempts" in existing_tables else set()

    if (
        not set(EXPECTED_TABLES).issubset(existing_tables)
        or "password_hash" not in student_cols
        or "is_demo" not in student_cols
        or "preferred_language" not in student_cols
        or "language_onboarded_at" not in student_cols
        or "billing_address" not in student_cols
        or "tax_paise" not in order_cols
        or "receipt_number" not in tx_cols
        or "time_taken_seconds" not in attempt_cols
        or "concept_extraction_status" not in doc_cols
        or "subject_id" not in doc_cols
        or "source_format" not in doc_cols
        or "source_evidence" not in concept_cols
        or "subject_id" not in concept_cols
        or "revision_history_json" not in concept_cols
        or "status" not in quiz_cols
        or "subject_id" not in quiz_cols
        or "source_evidence" not in question_cols
        or "status" not in practice_cols
        or "status" not in plan_cols
        or "scheduled_date" not in activity_cols
    ):
        return init_db(resolved)

    return resolved


def verify_schema(db_path: Optional[Path | str] = None) -> dict[str, Any]:
    """Verify all required tables exist and foreign keys pass integrity checks."""
    with get_db_connection(db_path) as conn:
        fk_enabled = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        rows = conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%' ORDER BY name;"
        ).fetchall()
        existing_tables = [row["name"] for row in rows]
        fk_violations = conn.execute("PRAGMA foreign_key_check;").fetchall()

    missing_tables = [t for t in EXPECTED_TABLES if t not in existing_tables]
    return {
        "foreign_keys_enabled": bool(fk_enabled),
        "existing_tables": existing_tables,
        "missing_tables": missing_tables,
        "foreign_key_violations": [dict(v) for v in fk_violations],
        "is_valid": bool(fk_enabled) and not missing_tables and not fk_violations,
    }
