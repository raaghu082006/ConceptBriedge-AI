"""Automated tests for modules/learning_profile.py and Learning Dashboard UI."""

from __future__ import annotations

from pathlib import Path

import pytest
from streamlit.testing.v1 import AppTest

from config.settings import PROJECT_ROOT, get_settings, reload_settings
from database.db import init_db
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    save_concepts,
    save_document,
    save_practice_session_atomic,
    save_quiz_questions,
)
from modules.learning_profile import build_student_learning_profile
from modules.quiz_evaluator import submit_quiz_and_evaluate


def test_empty_student_history_profile(tmp_path: Path) -> None:
    db_file = tmp_path / "empty_profile.db"
    init_db(db_file)
    student = create_student("New Student", "new@biet.edu", db_path=db_file)

    profile = build_student_learning_profile(student["id"], db_path=db_file)
    assert profile.has_history is False
    assert profile.total_quizzes_attempted == 0
    assert profile.overall_accuracy == 0.0
    assert profile.strong_concepts == []
    assert profile.weak_concepts == []
    assert profile.progress_over_time == []


def test_populated_student_learning_profile(tmp_path: Path) -> None:
    db_file = tmp_path / "full_profile.db"
    init_db(db_file)
    student = create_student("Active Student", "active@biet.edu", db_path=db_file)
    doc = save_document(student["id"], "algo.pdf", page_count=2, db_path=db_file)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {"concept_name": "Binary Search", "difficulty": "beginner", "source_pages": [1]},
            {"concept_name": "Dynamic Programming", "difficulty": "advanced", "source_pages": [2]},
        ],
        db_path=db_file,
    )
    quiz = create_quiz(student["id"], "Algo Diagnostic", document_id=doc["id"], db_path=db_file)
    qs = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "Binary search complexity?",
                "options": ["O(log n)", "O(n)", "O(n^2)", "O(1)"],
                "correct_answer": "O(log n)",
                "difficulty": "Beginner",
            },
            {
                "concept_id": concepts[1]["id"],
                "question_text": "DP property?",
                "options": ["Overlapping subproblems", "Random walk", "Greedy only", "Sorting"],
                "correct_answer": "Overlapping subproblems",
                "difficulty": "Advanced",
            },
        ],
        db_path=db_file,
    )

    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=db_file)
    submit_quiz_and_evaluate(
        attempt["id"],
        {qs[0]["id"]: "O(log n)", qs[1]["id"]: "Greedy only"},
        db_path=db_file,
    )
    save_practice_session_atomic(
        student["id"],
        concepts[1]["id"],
        total_questions=3,
        correct_answers=2,
        db_path=db_file,
    )

    profile = build_student_learning_profile(student["id"], db_path=db_file)
    assert profile.has_history is True
    assert profile.total_quizzes_attempted == 1
    assert profile.total_practice_sessions == 1
    assert profile.overall_accuracy == 50.0
    assert len(profile.strong_concepts) == 1
    assert len(profile.weak_concepts) == 1
    assert len(profile.difficulty_performance) == 2
    assert len(profile.progress_over_time) == 2
    assert len(profile.recent_activity) == 2


def test_learning_dashboard_streamlit_renders_empty_and_populated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "ui_dash.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LLM_API_KEY", "")
    reload_settings()

    try:
        db_path = get_settings().database_path
        init_db(db_path)
        create_student("Dash Student", "dash@biet.edu", db_path=db_path)

        at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "learning_dashboard.py"))
        at.run(timeout=30)
        assert len(at.exception) == 0
        assert [t.value for t in at.title] == ["Learning Dashboard"]
        assert len(at.metric) == 4
    finally:
        get_settings.cache_clear()
