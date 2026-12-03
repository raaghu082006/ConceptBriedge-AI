"""Automated tests for modules/practice_generator.py and Practice Zone UI."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from config.settings import PROJECT_ROOT, Settings, get_settings, reload_settings
from database.db import init_db
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    get_concept_performance,
    get_learning_progress,
    get_student_practice_sessions,
    save_concepts,
    save_document,
    save_quiz_questions,
)
from modules.ai_engine import AIConfigurationError, GeminiAIEngine
from modules.practice_generator import (
    PracticeGenerationRequest,
    generate_practice_questions,
    submit_practice_session,
)
from modules.quiz_evaluator import submit_quiz_and_evaluate


class _FakePracticeClient:
    def __init__(self, payload: object) -> None:
        self._payload = payload
        self.prompts: list[str] = []
        self.models = self

    def generate_content(self, **kwargs):
        self.prompts.append(str(kwargs.get("contents", "")))
        if isinstance(self._payload, Exception):
            raise self._payload
        return SimpleNamespace(text=self._payload)


def _make_settings(tmp_path: Path, *, api_key: str | None = "AIzaPracticeMockKey1234") -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "practice.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key=api_key,
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )


def _seed_weak_concept(settings: Settings):
    init_db(settings.database_path)
    student = create_student("Practice Learner", "pl@biet.edu", db_path=settings.database_path)
    doc = save_document(student["id"], "queues.pdf", page_count=2, db_path=settings.database_path)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {
                "concept_name": "Queue (FIFO)",
                "definition": "A linear data structure following First-In-First-Out ordering.",
                "explanation": "Enqueue inserts at the rear and dequeue removes from the front in O(1) time.",
                "source_pages": [1],
                "source_evidence": ["Enqueue inserts at the rear and dequeue removes from the front"],
            }
        ],
        db_path=settings.database_path,
    )
    quiz = create_quiz(student["id"], "Queue Quiz", document_id=doc["id"], db_path=settings.database_path)
    qs = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "Where does enqueue insert elements in a standard Queue?",
                "options": ["At the rear", "At the front", "In the middle", "Randomly"],
                "correct_answer": "At the rear",
                "explanation": "Enqueue inserts at the rear.",
                "source_pages": [1],
                "source_evidence": ["Enqueue inserts at the rear"],
            }
        ],
        db_path=settings.database_path,
    )
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=settings.database_path)
    submit_quiz_and_evaluate(
        attempt["id"], {qs[0]["id"]: "At the front"}, db_path=settings.database_path
    )
    return student, concepts[0]


def test_practice_generation_grounding_dedup_and_persistence(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    student, concept = _seed_weak_concept(settings)
    cid = concept["id"]

    mock_json = json.dumps(
        {
            "questions": [
                # Duplicate of previously attempted quiz question -> must be filtered!
                {
                    "question_text": "Where does enqueue insert elements in a standard Queue?",
                    "question_type": "mcq",
                    "options": ["At the rear", "At the front", "In the middle", "Randomly"],
                    "correct_answer": "At the rear",
                    "explanation": "Enqueue inserts at the rear.",
                    "difficulty": "Beginner",
                    "concept_id": cid,
                    "concept_name": "Queue (FIFO)",
                    "source_evidence": ["Enqueue inserts at the rear"],
                    "source_pages": [1],
                    "confidence": 0.9,
                },
                # Valid new practice question #1
                {
                    "question_text": "Which operation removes an element from the front of a FIFO Queue?",
                    "question_type": "mcq",
                    "options": ["Dequeue", "Push", "Pop", "Peek"],
                    "correct_answer": "Dequeue",
                    "explanation": "Dequeue removes the front element in O(1) time.",
                    "difficulty": "Beginner",
                    "concept_id": cid,
                    "concept_name": "Queue (FIFO)",
                    "source_evidence": ["dequeue removes from the front in O(1) time"],
                    "source_pages": [1],
                    "confidence": 0.93,
                },
                # Valid new practice question #2
                {
                    "question_text": "What ordering principle governs Queue insertion and removal?",
                    "question_type": "mcq",
                    "options": ["First-In-First-Out (FIFO)", "Last-In-First-Out (LIFO)", "Random", "Priority"],
                    "correct_answer": "First-In-First-Out (FIFO)",
                    "explanation": "Queues follow First-In-First-Out ordering.",
                    "difficulty": "Beginner",
                    "concept_id": cid,
                    "concept_name": "Queue (FIFO)",
                    "source_evidence": ["linear data structure following First-In-First-Out ordering"],
                    "source_pages": [1],
                    "confidence": 0.94,
                },
                # Valid new practice question #3
                {
                    "question_text": "What is the time complexity of enqueue and dequeue in a standard Queue?",
                    "question_type": "mcq",
                    "options": ["O(1)", "O(n)", "O(log n)", "O(n log n)"],
                    "correct_answer": "O(1)",
                    "explanation": "Both enqueue and dequeue execute in constant O(1) time.",
                    "difficulty": "Beginner",
                    "concept_id": cid,
                    "concept_name": "Queue (FIFO)",
                    "source_evidence": ["dequeue removes from the front in O(1) time"],
                    "source_pages": [1],
                    "confidence": 0.91,
                },
            ]
        }
    )

    client = _FakePracticeClient(mock_json)
    engine = GeminiAIEngine(settings=settings, client=client)
    report = generate_practice_questions(
        PracticeGenerationRequest(student_id=student["id"], concept_id=cid, question_count=3),
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )

    assert report.status == "completed"
    assert report.gap_status == "Critical Gap"
    assert report.generated_count == 3
    assert report.duplicates_removed_count == 1
    assert "Where does enqueue insert elements" in client.prompts[0]

    # Submit practice answers (2/3 correct) and verify persistence
    res = submit_practice_session(
        student["id"],
        cid,
        report.questions,
        {0: "Dequeue", 1: "First-In-First-Out (FIFO)", 2: "O(n)"},
        db_path=settings.database_path,
    )
    assert res.correct_answers == 2
    assert res.accuracy == 66.67

    sessions = get_student_practice_sessions(student["id"], db_path=settings.database_path)
    assert len(sessions) == 1
    assert sessions[0]["correct_answers"] == 2

    perf = get_concept_performance(student["id"], concept_id=cid, db_path=settings.database_path)
    # 1 initial quiz attempt (0/1) + 3 practice questions (2/3) = 2/4 (50%)
    assert perf[0]["total_attempts"] == 4
    assert perf[0]["correct_answers"] == 2
    assert perf[0]["accuracy"] == 50.0

    prog = get_learning_progress(student["id"], activity_type="practice", db_path=settings.database_path)
    assert len(prog) == 1


def test_practice_generation_fails_cleanly_without_api_key(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, api_key=None)
    student, concept = _seed_weak_concept(settings)
    with pytest.raises(AIConfigurationError):
        generate_practice_questions(
            PracticeGenerationRequest(student_id=student["id"], concept_id=concept["id"], question_count=3),
            settings=settings,
            db_path=settings.database_path,
        )


def test_practice_zone_ui_renders_without_calling_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "ui_prac.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LLM_API_KEY", "")
    reload_settings()

    try:
        settings = get_settings()
        _seed_weak_concept(settings)
        at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "practice_zone.py"))
        at.run(timeout=30)
        assert len(at.exception) == 0
        assert [t.value for t in at.title] == ["Practice Zone"]
        assert len(at.button) >= 1
    finally:
        get_settings.cache_clear()
