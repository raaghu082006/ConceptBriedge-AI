"""Automated tests for modules/quiz_generator.py (all Gemini calls mocked)."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from streamlit.testing.v1 import AppTest

from config.settings import PROJECT_ROOT, Settings, get_settings, reload_settings
from database.db import init_db
from database.operations import create_student, get_quiz_with_questions, save_concepts
from modules.ai_engine import AIAuthenticationError, AIRateLimitError, GeminiAIEngine
from modules.pdf_processor import save_processed_document
from modules.quiz_generator import QuizGenerationError, generate_quiz_for_document
from modules.quiz_schemas import QuizGenerationRequest


class _FakeSequentialClient:
    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[dict[str, object]] = []
        self.models = self

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        item = self._outcomes.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item)


class _StatusError(Exception):
    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def _make_settings(tmp_path: Path, *, api_key: str | None = "AIzaQuizMockKey1234") -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "quiz_gen_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key=api_key,
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
        concept_max_malformed_retries=1,
    )


def _seed_doc_with_concepts(settings: Settings):
    init_db(settings.database_path)
    student = create_student("Quiz Learner", "ql@biet.edu", db_path=settings.database_path)

    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        "Binary Search locates elements in a sorted array by halving the interval in O(log n) time. "
        "Dynamic Programming caches overlapping subproblem solutions using memoization or tabulation.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    pdf_rep = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="algo_quiz_source.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )
    concepts = save_concepts(
        pdf_rep.document_id,
        student["id"],
        [
            {
                "concept_name": "Binary Search",
                "definition": "Divide-and-conquer search on sorted arrays.",
                "explanation": "Halves the search interval at each comparison achieving O(log n) time.",
                "difficulty": "beginner",
                "source_pages": [1],
                "source_evidence": ["locates elements in a sorted array by halving the interval"],
            },
            {
                "concept_name": "Dynamic Programming",
                "definition": "Optimization using cached solutions to overlapping subproblems.",
                "explanation": "Uses memoization or tabulation to avoid redundant recomputation.",
                "difficulty": "advanced",
                "source_pages": [1],
                "source_evidence": ["caches overlapping subproblem solutions using memoization"],
            },
        ],
        db_path=settings.database_path,
    )
    return student, pdf_rep.document_id, concepts


def test_valid_mcq_generation_and_persistence(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    _, doc_id, concepts = _seed_doc_with_concepts(settings)
    c1, c2 = concepts[0], concepts[1]

    payload = json.dumps(
        {
            "questions": [
                {
                    "question_text": "What precondition must hold for Binary Search to work reliably?",
                    "question_type": "mcq",
                    "options": [
                        "The input array must be sorted",
                        "The array must contain unique prime numbers",
                        "The array must be stored as a graph",
                        "The target must be at index zero",
                    ],
                    "correct_answer": "The input array must be sorted",
                    "explanation": "Binary Search relies on sorted ordering to discard half the interval.",
                    "difficulty": "Beginner",
                    "concept_id": c1["id"],
                    "concept_name": "Binary Search",
                    "source_evidence": ["Divide-and-conquer search on sorted arrays"],
                    "source_pages": [1],
                    "confidence": 0.92,
                },
                {
                    "question_text": "How does Dynamic Programming avoid recomputing overlapping subproblems?",
                    "question_type": "mcq",
                    "options": [
                        "By caching results via memoization or tabulation",
                        "By sorting the recursion tree alphabetically",
                        "By discarding base cases",
                        "By executing random restarts",
                    ],
                    "correct_answer": "By caching results via memoization or tabulation",
                    "explanation": "Memoization and tabulation store previously computed subproblem results.",
                    "difficulty": "Advanced",
                    "concept_id": c2["id"],
                    "concept_name": "Dynamic Programming",
                    "source_evidence": ["memoization or tabulation to avoid redundant recomputation"],
                    "source_pages": [1],
                    "confidence": 0.94,
                },
            ]
        }
    )

    engine = GeminiAIEngine(settings=settings, client=_FakeSequentialClient([payload]))
    report = generate_quiz_for_document(
        QuizGenerationRequest(document_id=doc_id, difficulty="Mixed", question_count=2),
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )

    assert report.status == "completed"
    assert report.quiz_id is not None
    assert report.generated_count == 2
    assert report.rejected_count == 0

    stored = get_quiz_with_questions(report.quiz_id, db_path=settings.database_path)
    assert stored is not None
    assert stored["total_questions"] == 2
    assert len(stored["questions"]) == 2


def test_invalid_concept_unsupported_evidence_duplicates_and_partial_generation(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    _, doc_id, concepts = _seed_doc_with_concepts(settings)
    c1 = concepts[0]

    payload = json.dumps(
        {
            "questions": [
                # Valid question #1
                {
                    "question_text": "What is the time complexity achieved by Binary Search when halving the interval?",
                    "question_type": "mcq",
                    "options": ["O(log n)", "O(n^2)", "O(n!)", "O(2^n)"],
                    "correct_answer": "O(log n)",
                    "explanation": "Halving the search space each comparison yields O(log n) complexity.",
                    "difficulty": "Intermediate",
                    "concept_id": c1["id"],
                    "concept_name": "Binary Search",
                    "source_evidence": ["Halves the search interval at each comparison achieving O(log n) time"],
                    "source_pages": [1],
                    "confidence": 0.9,
                },
                # Near-duplicate question
                {
                    "question_text": "What is the time complexity achieved by Binary Search when halving the search interval?",
                    "question_type": "mcq",
                    "options": ["O(log n)", "O(n^2)", "O(n!)", "O(2^n)"],
                    "correct_answer": "O(log n)",
                    "explanation": "Halving yields O(log n).",
                    "difficulty": "Intermediate",
                    "concept_id": c1["id"],
                    "concept_name": "Binary Search",
                    "source_evidence": ["Halves the search interval at each comparison achieving O(log n) time"],
                    "source_pages": [1],
                    "confidence": 0.9,
                },
                # Invalid concept ID
                {
                    "question_text": "Which invalid concept question references concept 9999?",
                    "question_type": "mcq",
                    "options": ["A", "B", "C", "D"],
                    "correct_answer": "A",
                    "explanation": "References nonexistent concept ID.",
                    "difficulty": "Intermediate",
                    "concept_id": 9999,
                    "concept_name": "Ghost Concept",
                    "source_evidence": ["Divide-and-conquer search on sorted arrays"],
                    "source_pages": [1],
                    "confidence": 0.9,
                },
                # Unsupported evidence
                {
                    "question_text": "How do quantum photonic registers optimize Binary Search?",
                    "question_type": "mcq",
                    "options": ["Laser cooling", "Entanglement", "Optical gates", "Cryogenics"],
                    "correct_answer": "Laser cooling",
                    "explanation": "Hallucinated evidence not in concept.",
                    "difficulty": "Intermediate",
                    "concept_id": c1["id"],
                    "concept_name": "Binary Search",
                    "source_evidence": ["Quantum photonic laser cooling entanglement gates"],
                    "source_pages": [1],
                    "confidence": 0.9,
                },
            ]
        }
    )

    engine = GeminiAIEngine(settings=settings, client=_FakeSequentialClient([payload]))
    report = generate_quiz_for_document(
        QuizGenerationRequest(document_id=doc_id, difficulty="Intermediate", question_count=5),
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )

    assert report.status == "partial"
    assert report.requested_count == 5
    assert report.generated_count == 1
    assert report.rejected_count == 3
    assert report.duplicates_removed_count == 1
    assert any("Generated 1 of 5" in w for w in report.warnings)


def test_malformed_gemini_response_repairs_and_raises_when_exhausted(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    _, doc_id, concepts = _seed_doc_with_concepts(settings)
    c1 = concepts[0]

    valid_json = json.dumps(
        {
            "questions": [
                {
                    "question_text": "Why is sorted input required for Binary Search?",
                    "question_type": "mcq",
                    "options": [
                        "To safely discard half of the search interval",
                        "To enable hash collisions",
                        "To build a spanning tree",
                        "To avoid recursion entirely",
                    ],
                    "correct_answer": "To safely discard half of the search interval",
                    "explanation": "Sorted order guarantees the target cannot be in the discarded half.",
                    "difficulty": "Beginner",
                    "concept_id": c1["id"],
                    "concept_name": "Binary Search",
                    "source_evidence": ["Divide-and-conquer search on sorted arrays"],
                    "source_pages": [1],
                    "confidence": 0.9,
                }
            ]
        }
    )

    repair_engine = GeminiAIEngine(
        settings=settings, client=_FakeSequentialClient(["{broken", valid_json])
    )
    repaired_report = generate_quiz_for_document(
        QuizGenerationRequest(document_id=doc_id, question_count=1),
        ai_engine=repair_engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert repaired_report.generated_count == 1
    assert any("Repaired malformed" in w for w in repaired_report.warnings)

    bad_engine = GeminiAIEngine(
        settings=settings, client=_FakeSequentialClient(["{broken", "{still-broken"])
    )
    with pytest.raises(QuizGenerationError, match="malformed quiz JSON"):
        generate_quiz_for_document(
            QuizGenerationRequest(document_id=doc_id, question_count=1),
            ai_engine=bad_engine,
            settings=settings,
            db_path=settings.database_path,
        )


def test_gemini_auth_and_quota_errors_propagate_without_fallback(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    _, doc_id, _ = _seed_doc_with_concepts(settings)

    auth_engine = GeminiAIEngine(
        settings=settings,
        client=_FakeSequentialClient([_StatusError("401 API_KEY_INVALID", code=401)]),
    )
    with pytest.raises(AIAuthenticationError):
        generate_quiz_for_document(
            QuizGenerationRequest(document_id=doc_id, question_count=2),
            ai_engine=auth_engine,
            settings=settings,
            db_path=settings.database_path,
        )

    quota_engine = GeminiAIEngine(
        settings=settings,
        client=_FakeSequentialClient(
            [
                _StatusError("429 RESOURCE_EXHAUSTED", code=429),
                _StatusError("429 RESOURCE_EXHAUSTED", code=429),
            ]
        ),
    )
    with pytest.raises(AIRateLimitError):
        generate_quiz_for_document(
            QuizGenerationRequest(document_id=doc_id, question_count=2),
            ai_engine=quota_engine,
            settings=settings,
            db_path=settings.database_path,
        )


def test_quiz_generator_streamlit_page_renders_without_gemini_call(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "ui_qgen.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LLM_API_KEY", "")
    reload_settings()

    try:
        settings = get_settings()
        _seed_doc_with_concepts(settings)

        at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "quiz_generator.py"))
        at.run(timeout=30)
        assert len(at.exception) == 0
        assert [t.value for t in at.title] == ["Quiz Generator"]
        assert len(at.button) >= 1
    finally:
        get_settings.cache_clear()
