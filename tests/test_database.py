"""Comprehensive pytest suite for ConceptBridge AI Phase 2 backend & database."""

from __future__ import annotations

import logging
import sqlite3
from pathlib import Path

import pytest

from config.settings import ConfigurationError, load_settings
from database.db import (
    EXPECTED_TABLES,
    DatabaseIntegrityError,
    DatabaseValidationError,
    DuplicateRecordError,
    RecordNotFoundError,
    get_db_connection,
    init_db,
    transaction,
    verify_schema,
)
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    create_study_plan,
    get_all_students,
    get_concept_performance,
    get_document,
    get_document_concepts,
    get_learning_progress,
    get_quiz,
    get_quiz_questions,
    get_student,
    get_student_attempts,
    get_student_concepts,
    get_student_documents,
    get_study_plan,
    record_learning_progress,
    save_concepts,
    save_document,
    save_quiz_questions,
    save_student_answer,
    save_study_activities,
    submit_quiz_attempt,
    update_activity_status,
    update_concept_performance,
    update_student,
)
from utils.logger import redact_sensitive_data, setup_logging


@pytest.fixture()
def temp_db(tmp_path: Path) -> Path:
    """Create and initialize an isolated temporary SQLite database per test."""
    db_file = tmp_path / "test_conceptbridge.db"
    init_db(db_file)
    return db_file


# ---------------------------------------------------------------------------
# 1-3: Database Initialization, Schema & Foreign Keys
# ---------------------------------------------------------------------------


def test_database_initialization(tmp_path: Path) -> None:
    db_file = tmp_path / "nested" / "init_test.db"
    result_path = init_db(db_file)
    assert Path(result_path).exists()
    # Idempotent re-initialization succeeds cleanly.
    init_db(db_file)


def test_all_required_tables_exist(temp_db: Path) -> None:
    report = verify_schema(temp_db)
    assert report["is_valid"] is True
    assert report["missing_tables"] == []
    assert report["foreign_key_violations"] == []
    for table_name in EXPECTED_TABLES:
        assert table_name in report["existing_tables"]


def test_foreign_keys_are_enforced(temp_db: Path) -> None:
    with get_db_connection(temp_db) as conn:
        fk_state = conn.execute("PRAGMA foreign_keys;").fetchone()[0]
        assert fk_state == 1
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute(
                "INSERT INTO uploaded_documents (student_id, filename) VALUES (?, ?);",
                (99999, "ghost.pdf"),
            )


# ---------------------------------------------------------------------------
# 4-6: Student CRUD Operations
# ---------------------------------------------------------------------------


def test_student_creation(temp_db: Path) -> None:
    student = create_student("Aarav Sharma", "Aarav@Example.com", db_path=temp_db)
    assert student["id"] > 0
    assert student["name"] == "Aarav Sharma"
    assert student["email"] == "aarav@example.com"
    assert student["created_at"]
    assert student["updated_at"]


def test_student_retrieval(temp_db: Path) -> None:
    s1 = create_student("Diya Rao", "diya@example.com", db_path=temp_db)
    s2 = create_student("Kabir Patel", None, db_path=temp_db)

    fetched = get_student(s1["id"], db_path=temp_db)
    assert fetched is not None
    assert fetched["name"] == "Diya Rao"
    assert get_student(99999, db_path=temp_db) is None

    all_students = get_all_students(db_path=temp_db)
    assert [s["id"] for s in all_students] == [s1["id"], s2["id"]]


def test_student_updates(temp_db: Path) -> None:
    student = create_student("Meera Nair", "meera@example.com", db_path=temp_db)
    updated = update_student(
        student["id"],
        name="Meera K. Nair",
        email="meera.k@example.com",
        db_path=temp_db,
    )
    assert updated["name"] == "Meera K. Nair"
    assert updated["email"] == "meera.k@example.com"


# ---------------------------------------------------------------------------
# 7-8: Document & Concept Storage
# ---------------------------------------------------------------------------


def test_document_storage(temp_db: Path) -> None:
    student = create_student("Rohan", db_path=temp_db)
    doc = save_document(
        student["id"],
        "operating_systems.pdf",
        file_path="uploads/operating_systems.pdf",
        file_size=204800,
        page_count=18,
        extracted_text="Deadlocks require mutual exclusion, hold and wait, no preemption, circular wait.",
        extraction_status="completed",
        db_path=temp_db,
    )
    assert doc["id"] > 0
    assert doc["extraction_status"] == "completed"

    fetched = get_document(doc["id"], db_path=temp_db)
    assert fetched is not None
    assert fetched["filename"] == "operating_systems.pdf"
    docs = get_student_documents(student["id"], db_path=temp_db)
    assert len(docs) == 1


def test_concept_storage(temp_db: Path) -> None:
    student = create_student("Rohan", db_path=temp_db)
    doc = save_document(student["id"], "notes.pdf", db_path=temp_db)

    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {
                "concept_name": "Deadlock",
                "description": "Permanent blocking of processes competing for resources.",
                "detailed_explanation": "Occurs when all four Coffman conditions hold.",
                "keywords": ["coffman", "mutex", "cycle"],
                "difficulty": "medium",
                "source_pages": [3, 4],
            },
            {
                "concept_name": "Banker's Algorithm",
                "description": "Deadlock avoidance resource allocation check.",
                "keywords": ["safe state", "need matrix"],
                "difficulty": "hard",
                "source_pages": [7],
            },
        ],
        db_path=temp_db,
    )
    assert len(concepts) == 2
    assert concepts[0]["keywords"] == ["coffman", "mutex", "cycle"]
    assert concepts[0]["source_pages"] == [3, 4]

    assert len(get_document_concepts(doc["id"], db_path=temp_db)) == 2
    assert len(get_student_concepts(student["id"], db_path=temp_db)) == 2


# ---------------------------------------------------------------------------
# 9-13: Quiz, Questions, Attempts, Answers & Submission
# ---------------------------------------------------------------------------


def _seed_quiz_fixture(temp_db: Path):
    student = create_student("Ananya", "ananya@example.com", db_path=temp_db)
    doc = save_document(student["id"], "algo.pdf", db_path=temp_db)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {"concept_name": "Binary Search", "difficulty": "easy"},
            {"concept_name": "Dynamic Programming", "difficulty": "hard"},
        ],
        db_path=temp_db,
    )
    quiz = create_quiz(
        student["id"],
        "Algorithms Diagnostic",
        document_id=doc["id"],
        difficulty="mixed",
        db_path=temp_db,
    )
    questions = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "What is the worst-case time complexity of binary search?",
                "question_type": "mcq",
                "options": ["O(1)", "O(log n)", "O(n)", "O(n log n)"],
                "correct_answer": "O(log n)",
                "explanation": "Search interval halves each step.",
                "difficulty": "easy",
                "source_reference": "Page 2",
            },
            {
                "concept_id": concepts[1]["id"],
                "question_text": "Which property enables memoization in DP?",
                "question_type": "mcq",
                "options": [
                    "Overlapping subproblems",
                    "Greedy choice",
                    "Randomized pivot",
                    "Topological sort",
                ],
                "correct_answer": "Overlapping subproblems",
                "difficulty": "medium",
                "source_reference": "Page 9",
            },
        ],
        db_path=temp_db,
    )
    return student, doc, concepts, quiz, questions


def test_quiz_creation_and_question_storage(temp_db: Path) -> None:
    student, doc, concepts, quiz, questions = _seed_quiz_fixture(temp_db)
    fetched_quiz = get_quiz(quiz["id"], db_path=temp_db)
    assert fetched_quiz is not None
    assert fetched_quiz["total_questions"] == 2
    assert fetched_quiz["document_id"] == doc["id"]

    fetched_questions = get_quiz_questions(quiz["id"], db_path=temp_db)
    assert len(fetched_questions) == 2
    assert fetched_questions[0]["options"] == ["O(1)", "O(log n)", "O(n)", "O(n log n)"]


def test_quiz_attempt_answers_and_submission(temp_db: Path) -> None:
    student, _, _, quiz, questions = _seed_quiz_fixture(temp_db)

    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=temp_db)
    assert attempt["status"] == "in_progress"
    assert attempt["total_questions"] == 2

    ans1 = save_student_answer(
        attempt["id"], questions[0]["id"], "O(log n)", True, db_path=temp_db
    )
    ans2 = save_student_answer(
        attempt["id"], questions[1]["id"], "Greedy choice", False, db_path=temp_db
    )
    assert ans1["is_correct"] is True
    assert ans2["is_correct"] is False

    submitted = submit_quiz_attempt(attempt["id"], db_path=temp_db)
    assert submitted["status"] == "submitted"
    assert submitted["score"] == 1
    assert submitted["total_questions"] == 2
    assert submitted["accuracy"] == 50.0
    assert submitted["submitted_at"] is not None

    attempts = get_student_attempts(student["id"], quiz_id=quiz["id"], db_path=temp_db)
    assert len(attempts) == 1
    assert attempts[0]["status"] == "submitted"


# ---------------------------------------------------------------------------
# 14-17: Concept Performance, Study Plans, Activities & Progress
# ---------------------------------------------------------------------------


def test_concept_performance_updates(temp_db: Path) -> None:
    student, _, concepts, _, _ = _seed_quiz_fixture(temp_db)
    cid = concepts[0]["id"]

    p1 = update_concept_performance(student["id"], cid, is_correct=True, db_path=temp_db)
    assert p1["total_attempts"] == 1
    assert p1["correct_answers"] == 1
    assert p1["accuracy"] == 100.0
    assert p1["mastery_status"] == "mastered"

    p2 = update_concept_performance(student["id"], cid, is_correct=False, db_path=temp_db)
    assert p2["total_attempts"] == 2
    assert p2["correct_answers"] == 1
    assert p2["incorrect_answers"] == 1
    assert p2["accuracy"] == 50.0
    assert p2["mastery_status"] == "developing"

    fetched = get_concept_performance(student["id"], concept_id=cid, db_path=temp_db)
    assert len(fetched) == 1
    assert fetched[0]["accuracy"] == 50.0


def test_study_plan_and_activity_completion(temp_db: Path) -> None:
    student, _, concepts, _, _ = _seed_quiz_fixture(temp_db)
    plan = create_study_plan(
        student["id"],
        "Week 1 Gap Bridge Plan",
        description="Focus on DP fundamentals.",
        db_path=temp_db,
    )
    activities = save_study_activities(
        plan["id"],
        [
            {
                "concept_id": concepts[1]["id"],
                "activity_title": "Review Memoization vs Tabulation",
                "priority": "high",
                "estimated_minutes": 40,
            },
            {
                "concept_id": concepts[0]["id"],
                "activity_title": "Solve 3 Binary Search Boundary Cases",
                "priority": "low",
                "estimated_minutes": 20,
            },
        ],
        db_path=temp_db,
    )
    assert len(activities) == 2
    assert activities[0]["completion_status"] == "pending"

    completed = update_activity_status(activities[0]["id"], "completed", db_path=temp_db)
    assert completed["completion_status"] == "completed"
    assert completed["completed_at"] is not None

    loaded_plan = get_study_plan(plan["id"], db_path=temp_db)
    assert loaded_plan is not None
    assert len(loaded_plan["activities"]) == 2
    assert loaded_plan["activities"][0]["completion_status"] == "completed"


def test_progress_retrieval(temp_db: Path) -> None:
    student, _, concepts, quiz, _ = _seed_quiz_fixture(temp_db)
    record_learning_progress(
        student["id"],
        "quiz",
        concept_id=concepts[0]["id"],
        activity_reference_id=quiz["id"],
        accuracy=100.0,
        db_path=temp_db,
    )
    record_learning_progress(
        student["id"],
        "practice",
        concept_id=concepts[1]["id"],
        accuracy=40.0,
        db_path=temp_db,
    )

    all_progress = get_learning_progress(student["id"], db_path=temp_db)
    assert len(all_progress) == 2
    quiz_only = get_learning_progress(
        student["id"], activity_type="quiz", db_path=temp_db
    )
    assert len(quiz_only) == 1
    assert quiz_only[0]["accuracy"] == 100.0


# ---------------------------------------------------------------------------
# 18-20: Invalid Operations, Duplicates & Transaction Rollback
# ---------------------------------------------------------------------------


def test_invalid_database_operations(temp_db: Path) -> None:
    # Invalid student IDs
    with pytest.raises(DatabaseValidationError):
        get_student(0, db_path=temp_db)
    with pytest.raises(RecordNotFoundError):
        save_document(999, "missing_student.pdf", db_path=temp_db)

    student = create_student("Tester", db_path=temp_db)
    doc = save_document(student["id"], "doc.pdf", db_path=temp_db)
    concepts = save_concepts(
        doc["id"], student["id"], [{"concept_name": "Graphs"}], db_path=temp_db
    )
    quiz = create_quiz(student["id"], "Quiz 1", db_path=temp_db)
    other_quiz = create_quiz(student["id"], "Quiz 2", db_path=temp_db)
    q_other = save_quiz_questions(
        other_quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "Other quiz question?",
                "options": ["A", "B"],
                "correct_answer": "A",
            }
        ],
        db_path=temp_db,
    )
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=temp_db)

    # Question from a different quiz cannot be answered under this attempt
    with pytest.raises(DatabaseIntegrityError):
        save_student_answer(attempt["id"], q_other[0]["id"], "A", True, db_path=temp_db)

    # Invalid accuracy values
    with pytest.raises(DatabaseValidationError):
        update_concept_performance(
            student["id"], concepts[0]["id"], accuracy=120.0, db_path=temp_db
        )
    with pytest.raises(DatabaseValidationError):
        record_learning_progress(
            student["id"], "quiz", accuracy=-5.0, db_path=temp_db
        )

    # Invalid completion status
    plan = create_study_plan(student["id"], "Plan", db_path=temp_db)
    acts = save_study_activities(
        plan["id"], [{"activity_title": "Read notes"}], db_path=temp_db
    )
    with pytest.raises(DatabaseValidationError):
        update_activity_status(acts[0]["id"], "invalid_status", db_path=temp_db)

    # Missing document / invalid concept reference
    with pytest.raises(RecordNotFoundError):
        save_concepts(8888, student["id"], [{"concept_name": "X"}], db_path=temp_db)
    with pytest.raises(RecordNotFoundError):
        update_concept_performance(student["id"], 8888, is_correct=True, db_path=temp_db)


def test_duplicate_records(temp_db: Path) -> None:
    create_student("Dup Student", "dup@example.com", db_path=temp_db)
    with pytest.raises(DuplicateRecordError):
        create_student("Another Name", "DUP@example.com", db_path=temp_db)

    student, _, _, quiz, questions = _seed_quiz_fixture(temp_db)
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=temp_db)
    save_student_answer(attempt["id"], questions[0]["id"], "O(log n)", True, db_path=temp_db)

    # Duplicate answer for same question in same attempt
    with pytest.raises(DuplicateRecordError):
        save_student_answer(attempt["id"], questions[0]["id"], "O(1)", False, db_path=temp_db)

    submit_quiz_attempt(attempt["id"], db_path=temp_db)
    # Duplicate submission
    with pytest.raises(DuplicateRecordError):
        submit_quiz_attempt(attempt["id"], db_path=temp_db)

    # Submitting prevents further answer additions
    with pytest.raises(DatabaseIntegrityError):
        save_student_answer(
            attempt["id"], questions[1]["id"], "Overlapping subproblems", True, db_path=temp_db
        )


def test_transaction_rollback(temp_db: Path) -> None:
    student = create_student("Rollback User", db_path=temp_db)
    doc = save_document(student["id"], "tx.pdf", db_path=temp_db)

    # Atomic batch rollback: second concept is invalid, so first must NOT be persisted.
    with pytest.raises(DatabaseValidationError):
        save_concepts(
            doc["id"],
            student["id"],
            [
                {"concept_name": "Valid First Concept"},
                {"concept_name": "   "},
            ],
            db_path=temp_db,
        )
    assert get_document_concepts(doc["id"], db_path=temp_db) == []

    # Direct transaction context manager rollback
    with pytest.raises(RuntimeError):
        with transaction(temp_db) as conn:
            conn.execute(
                "INSERT INTO students (name, email) VALUES (?, ?);",
                ("Temp Rollback", "rollback@example.com"),
            )
            raise RuntimeError("Simulated crash mid-transaction")

    names = [s["name"] for s in get_all_students(db_path=temp_db)]
    assert "Temp Rollback" not in names


# ---------------------------------------------------------------------------
# Phase 2 Section 11: End-to-End Database Smoke Test (Temporary DB)
# ---------------------------------------------------------------------------


def test_end_to_end_database_smoke_flow(tmp_path: Path) -> None:
    smoke_db = tmp_path / "smoke_conceptbridge.db"

    # 1. Initialize fresh database
    init_db(smoke_db)

    # 2. Create sample student
    student = create_student("Smoke Tester", "smoke@biet.edu", db_path=smoke_db)

    # 3. Save sample document
    doc = save_document(
        student["id"],
        "computer_networks.pdf",
        file_path="uploads/computer_networks.pdf",
        file_size=102400,
        page_count=12,
        extracted_text="TCP provides reliable ordered delivery; UDP is connectionless.",
        extraction_status="completed",
        db_path=smoke_db,
    )

    # 4. Save two sample concepts
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {"concept_name": "TCP Three-Way Handshake", "keywords": ["SYN", "ACK"]},
            {"concept_name": "UDP Datagram", "keywords": ["connectionless", "header"]},
        ],
        db_path=smoke_db,
    )
    assert len(concepts) == 2

    # 5-6. Create quiz & save questions
    quiz = create_quiz(
        student["id"], "Networks Smoke Quiz", document_id=doc["id"], db_path=smoke_db
    )
    questions = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "Which flag initiates a TCP connection?",
                "options": ["SYN", "FIN", "RST", "PSH"],
                "correct_answer": "SYN",
            },
            {
                "concept_id": concepts[1]["id"],
                "question_text": "Is UDP connection-oriented?",
                "question_type": "true_false",
                "options": ["True", "False"],
                "correct_answer": "False",
            },
        ],
        db_path=smoke_db,
    )

    # 7-8. Create attempt, save answers, submit
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=smoke_db)
    save_student_answer(attempt["id"], questions[0]["id"], "SYN", True, db_path=smoke_db)
    save_student_answer(attempt["id"], questions[1]["id"], "True", False, db_path=smoke_db)
    submitted = submit_quiz_attempt(attempt["id"], db_path=smoke_db)
    assert submitted["score"] == 1
    assert submitted["accuracy"] == 50.0

    # 9. Record concept performance
    update_concept_performance(student["id"], concepts[0]["id"], is_correct=True, db_path=smoke_db)
    update_concept_performance(student["id"], concepts[1]["id"], is_correct=False, db_path=smoke_db)

    # 10. Create study plan & activity + progress
    plan = create_study_plan(student["id"], "Networking Review", db_path=smoke_db)
    save_study_activities(
        plan["id"],
        [
            {
                "concept_id": concepts[1]["id"],
                "activity_title": "Revise UDP packet structure",
                "priority": "high",
                "estimated_minutes": 25,
            }
        ],
        db_path=smoke_db,
    )
    record_learning_progress(
        student["id"],
        "quiz",
        concept_id=concepts[1]["id"],
        activity_reference_id=attempt["id"],
        accuracy=0.0,
        db_path=smoke_db,
    )

    # 11-13. Retrieve all records & verify foreign-key integrity
    assert get_student(student["id"], db_path=smoke_db) is not None
    assert get_document(doc["id"], db_path=smoke_db) is not None
    assert len(get_student_concepts(student["id"], db_path=smoke_db)) == 2
    assert get_quiz(quiz["id"], db_path=smoke_db)["total_questions"] == 2
    assert len(get_quiz_questions(quiz["id"], db_path=smoke_db)) == 2
    assert len(get_student_attempts(student["id"], db_path=smoke_db)) == 1
    assert len(get_concept_performance(student["id"], db_path=smoke_db)) == 2
    assert len(get_study_plan(plan["id"], db_path=smoke_db)["activities"]) == 1
    assert len(get_learning_progress(student["id"], db_path=smoke_db)) == 1
    assert verify_schema(smoke_db)["is_valid"] is True


# ---------------------------------------------------------------------------
# Configuration & Logging Safety Tests
# ---------------------------------------------------------------------------


def test_config_loads_without_api_keys(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text(
        "\n".join(
            [
                "APP_NAME=ConceptBridge AI",
                "APP_ENV=testing",
                "DEBUG=False",
                f"DATABASE_PATH={tmp_path / 'data' / 'cb.db'}",
                f"UPLOAD_DIR={tmp_path / 'uploads'}",
                f"LOG_DIR={tmp_path / 'logs'}",
                "LLM_PROVIDER=",
                "LLM_API_KEY=",
                "LLM_MODEL=",
            ]
        ),
        encoding="utf-8",
    )
    for key in ("LLM_PROVIDER", "LLM_API_KEY", "LLM_MODEL", "APP_ENV", "DATABASE_PATH"):
        monkeypatch.delenv(key, raising=False)

    settings = load_settings(env_file=env_file)
    assert settings.app_name == "ConceptBridge AI"
    assert settings.app_env == "testing"
    assert settings.is_llm_configured is False
    assert settings.safe_summary()["llm_api_key"] == "not_set"
    assert (tmp_path / "data").is_dir()
    assert (tmp_path / "uploads").is_dir()
    assert (tmp_path / "logs").is_dir()


def test_invalid_config_raises_error(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("APP_ENV=invalid_env\n", encoding="utf-8")
    monkeypatch.delenv("APP_ENV", raising=False)

    with pytest.raises(ConfigurationError):
        load_settings(env_file=env_file)


def test_logger_redacts_sensitive_keys(tmp_path: Path) -> None:
    secret_msg = "Using llm_api_key=sk-supersecret123456789 and Bearer tok_abc123"
    redacted = redact_sensitive_data(secret_msg)
    assert "sk-supersecret123456789" not in redacted
    assert "tok_abc123" not in redacted

    logger = setup_logging(log_dir=tmp_path, log_file="test_redact.log", level=logging.INFO)
    logger.info("Test log api_key=my_secret_value_123")
    for h in logger.handlers:
        h.flush()
    log_contents = (tmp_path / "test_redact.log").read_text(encoding="utf-8")
    assert "my_secret_value_123" not in log_contents
