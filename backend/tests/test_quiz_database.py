"""Automated database tests for Phase 5 quiz persistence, migrations, and integrity."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from database.db import DatabaseIntegrityError, DuplicateRecordError, init_db, verify_schema
from database.operations import (
    create_quiz_attempt,
    create_student,
    delete_quiz,
    get_quiz,
    get_quiz_questions,
    get_quiz_with_questions,
    get_quizzes_by_document,
    get_student_quizzes,
    save_concepts,
    save_document,
    save_generated_quiz_atomic,
)


def test_quiz_persistence_listing_and_safe_deletion(tmp_path: Path) -> None:
    db_file = tmp_path / "quiz_db.db"
    init_db(db_file)
    student = create_student("DB Quiz User", "dbq@biet.edu", db_path=db_file)
    doc = save_document(student["id"], "db_notes.pdf", page_count=3, db_path=db_file)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [{"concept_name": "ACID Properties", "source_pages": [1]}],
        db_path=db_file,
    )

    quiz_bundle = save_generated_quiz_atomic(
        student["id"],
        "ACID Quiz",
        [
            {
                "concept_id": concepts[0]["id"],
                "concept_name": "ACID Properties",
                "question_text": "What does the A in ACID stand for?",
                "options": ["Atomicity", "Availability", "Associativity", "Asynchrony"],
                "correct_answer": "Atomicity",
                "explanation": "Atomicity ensures all-or-nothing transaction execution.",
                "difficulty": "Beginner",
                "source_pages": [1],
                "source_evidence": ["ACID Properties"],
                "confidence": 0.95,
            }
        ],
        document_id=doc["id"],
        difficulty="Beginner",
        status="ready",
        model_used="gemini-3.5-flash-lite",
        db_path=db_file,
    )

    quiz_id = quiz_bundle["id"]
    assert quiz_bundle["total_questions"] == 1
    assert quiz_bundle["status"] == "ready"
    assert len(get_quizzes_by_document(doc["id"], db_path=db_file)) == 1
    assert len(get_student_quizzes(student["id"], db_path=db_file)) == 1

    hidden = get_quiz_with_questions(quiz_id, include_answers=False, db_path=db_file)
    assert "correct_answer" not in hidden["questions"][0]
    assert "explanation" not in hidden["questions"][0]

    # Deleting unattempted quiz succeeds and cascades quiz_questions
    assert delete_quiz(quiz_id, db_path=db_file) is True
    assert get_quiz(quiz_id, db_path=db_file) is None
    assert get_quiz_questions(quiz_id, db_path=db_file) == []


def test_quiz_with_attempts_cannot_be_deleted_and_atomic_rollback(tmp_path: Path) -> None:
    db_file = tmp_path / "quiz_fk.db"
    init_db(db_file)
    student = create_student("FK Quiz User", db_path=db_file)
    doc = save_document(student["id"], "os.pdf", page_count=2, db_path=db_file)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [{"concept_name": "Paging", "source_pages": [1]}],
        db_path=db_file,
    )

    # Atomic rollback if second question references invalid concept_id
    with pytest.raises(Exception):
        save_generated_quiz_atomic(
            student["id"],
            "Should Rollback",
            [
                {
                    "concept_id": concepts[0]["id"],
                    "question_text": "Valid Q1?",
                    "options": ["A", "B", "C", "D"],
                    "correct_answer": "A",
                },
                {
                    "concept_id": 99999,
                    "question_text": "Invalid Q2?",
                    "options": ["A", "B", "C", "D"],
                    "correct_answer": "A",
                },
            ],
            document_id=doc["id"],
            db_path=db_file,
        )
    assert get_student_quizzes(student["id"], db_path=db_file) == []

    # Saved quiz with attempt cannot be deleted
    saved = save_generated_quiz_atomic(
        student["id"],
        "Attempted Quiz",
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "What is a fixed-size block in physical memory called?",
                "options": ["Frame", "Segment", "Thread", "Socket"],
                "correct_answer": "Frame",
                "explanation": "Physical memory is divided into frames.",
                "difficulty": "Intermediate",
                "source_pages": [1],
                "source_evidence": ["Paging"],
            }
        ],
        document_id=doc["id"],
        db_path=db_file,
    )
    create_quiz_attempt(student["id"], saved["id"], db_path=db_file)
    with pytest.raises(DatabaseIntegrityError):
        delete_quiz(saved["id"], db_path=db_file)


def test_legacy_quizzes_and_questions_safe_migration(tmp_path: Path) -> None:
    legacy_db = tmp_path / "legacy_quiz.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        CREATE TABLE uploaded_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            file_path TEXT,
            file_size INTEGER NOT NULL DEFAULT 0,
            page_count INTEGER NOT NULL DEFAULT 0,
            extracted_text TEXT,
            extraction_status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        CREATE TABLE extracted_concepts (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            document_id INTEGER NOT NULL,
            student_id INTEGER NOT NULL,
            concept_name TEXT NOT NULL,
            description TEXT,
            detailed_explanation TEXT,
            keywords TEXT NOT NULL DEFAULT '[]',
            difficulty TEXT NOT NULL DEFAULT 'medium',
            source_pages TEXT NOT NULL DEFAULT '[]',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        CREATE TABLE quizzes (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            document_id INTEGER,
            title TEXT NOT NULL,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            total_questions INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        CREATE TABLE quiz_questions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            quiz_id INTEGER NOT NULL,
            concept_id INTEGER,
            question_text TEXT NOT NULL,
            question_type TEXT NOT NULL DEFAULT 'mcq',
            options TEXT NOT NULL DEFAULT '[]',
            correct_answer TEXT NOT NULL,
            explanation TEXT,
            difficulty TEXT NOT NULL DEFAULT 'medium',
            source_reference TEXT
        );
        INSERT INTO students (name) VALUES ('Legacy Quiz Student');
        INSERT INTO quizzes (student_id, title, difficulty, total_questions) VALUES (1, 'Old Quiz', 'medium', 1);
        INSERT INTO quiz_questions (quiz_id, question_text, options, correct_answer)
        VALUES (1, 'Old question?', '["A","B","C","D"]', 'A');
        """
    )
    conn.close()

    init_db(legacy_db)
    assert verify_schema(legacy_db)["is_valid"] is True
    q = get_quiz(1, db_path=legacy_db)
    assert q is not None
    assert q["title"] == "Old Quiz"
    assert q["status"] == "ready"
    qs = get_quiz_questions(1, db_path=legacy_db)
    assert len(qs) == 1
    assert qs[0]["correct_answer"] == "A"
