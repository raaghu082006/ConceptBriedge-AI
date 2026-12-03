"""Automated tests for modules/quiz_evaluator.py and quiz-taking/results UI."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pymupdf as fitz
import pytest
from streamlit.testing.v1 import AppTest

from config.settings import PROJECT_ROOT, Settings, get_settings, reload_settings
from database.db import DuplicateRecordError, init_db
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    get_attempt_answers,
    get_concept_performance,
    get_learning_progress,
    get_quiz_attempt,
    get_quiz_with_questions,
    save_concepts,
    save_document,
    save_quiz_questions,
)
from modules.ai_engine import GeminiAIEngine
from modules.pdf_processor import save_processed_document
from modules.quiz_evaluator import (
    evaluate_quiz_answers,
    get_attempt_evaluation_results,
    submit_quiz_and_evaluate,
)
from modules.quiz_generator import generate_quiz_for_document
from modules.quiz_schemas import QuizGenerationRequest


def _seed_quiz_for_eval(db_path: Path):
    init_db(db_path)
    student = create_student("Eval Student", "eval@biet.edu", db_path=db_path)
    doc = save_document(student["id"], "networks.pdf", page_count=2, db_path=db_path)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {"concept_name": "TCP Handshake", "source_pages": [1]},
            {"concept_name": "UDP Protocol", "source_pages": [2]},
        ],
        db_path=db_path,
    )
    quiz = create_quiz(
        student["id"],
        "Networking Quiz",
        document_id=doc["id"],
        difficulty="Intermediate",
        db_path=db_path,
    )
    questions = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "concept_name": "TCP Handshake",
                "question_text": "Which flag initiates a TCP three-way handshake?",
                "options": ["SYN", "FIN", "RST", "URG"],
                "correct_answer": "SYN",
                "explanation": "The client begins with a SYN segment.",
                "difficulty": "Beginner",
                "source_pages": [1],
                "source_evidence": ["TCP initiates connections with SYN"],
            },
            {
                "concept_id": concepts[1]["id"],
                "concept_name": "UDP Protocol",
                "question_text": "Why is UDP faster than TCP for live streaming?",
                "options": [
                    "It avoids connection setup and retransmission overhead",
                    "It encrypts every packet twice",
                    "It guarantees strict in-order delivery",
                    "It uses a four-way handshake",
                ],
                "correct_answer": "It avoids connection setup and retransmission overhead",
                "explanation": "UDP is connectionless with minimal header and no retransmission.",
                "difficulty": "Intermediate",
                "source_pages": [2],
                "source_evidence": ["UDP is connectionless without retransmission"],
            },
        ],
        db_path=db_path,
    )
    return student, concepts, quiz, questions


def test_deterministic_scoring_and_concept_performance(tmp_path: Path) -> None:
    db_file = tmp_path / "eval_test.db"
    student, concepts, quiz, questions = _seed_quiz_for_eval(db_file)

    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=db_file)
    selected = {
        questions[0]["id"]: "SYN",  # Correct (TCP Handshake)
        questions[1]["id"]: "It guarantees strict in-order delivery",  # Incorrect (UDP Protocol)
    }

    result = submit_quiz_and_evaluate(attempt["id"], selected, db_path=db_file)
    assert result.total_questions == 2
    assert result.correct_answers == 1
    assert result.incorrect_answers == 1
    assert result.score_percentage == 50.0
    assert len(result.areas_requiring_revision) == 1
    assert result.areas_requiring_revision[0].concept_name == "UDP Protocol"

    # Verify attempt, answers, concept_performance, and learning_progress persisted
    stored_attempt = get_quiz_attempt(attempt["id"], db_path=db_file)
    assert stored_attempt["status"] == "submitted"
    assert stored_attempt["score"] == 1
    assert stored_attempt["accuracy"] == 50.0

    stored_answers = get_attempt_answers(attempt["id"], db_path=db_file)
    assert len(stored_answers) == 2

    perf_tcp = get_concept_performance(
        student["id"], concept_id=concepts[0]["id"], db_path=db_file
    )
    perf_udp = get_concept_performance(
        student["id"], concept_id=concepts[1]["id"], db_path=db_file
    )
    assert perf_tcp[0]["accuracy"] == 100.0
    assert perf_udp[0]["accuracy"] == 0.0

    progress = get_learning_progress(student["id"], activity_type="quiz", db_path=db_file)
    assert len(progress) == 2

    reloaded = get_attempt_evaluation_results(attempt["id"], db_path=db_file)
    assert reloaded is not None
    assert reloaded.score_percentage == 50.0


def test_repeated_submission_protection(tmp_path: Path) -> None:
    db_file = tmp_path / "dup_submit.db"
    student, _, quiz, questions = _seed_quiz_for_eval(db_file)
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=db_file)

    selected = {questions[0]["id"]: "SYN", questions[1]["id"]: "It avoids connection setup and retransmission overhead"}
    submit_quiz_and_evaluate(attempt["id"], selected, db_path=db_file)

    with pytest.raises(DuplicateRecordError):
        submit_quiz_and_evaluate(attempt["id"], selected, db_path=db_file)


def test_evaluate_quiz_answers_pure_deterministic() -> None:
    questions = [
        {
            "id": 10,
            "concept_id": 1,
            "concept_name": "Graphs",
            "question_text": "Which structure does BFS use?",
            "options": ["Queue", "Stack", "Heap", "Trie"],
            "correct_answer": "Queue",
            "explanation": "BFS explores level by level using a FIFO queue.",
            "difficulty_label": "Beginner",
            "source_pages": [3],
            "source_evidence": ["BFS uses a FIFO queue"],
        }
    ]
    res = evaluate_quiz_answers(questions, {10: "Queue"})
    assert res.correct_answers == 1
    assert res.score_percentage == 100.0
    assert res.areas_requiring_revision == []


def test_end_to_end_mocked_pdf_to_quiz_results_pipeline(tmp_path: Path) -> None:
    """End-to-end: PDF -> concepts -> mocked Gemini quiz -> SQLite -> attempt -> evaluation -> results."""
    settings = Settings(
        app_env="testing",
        database_path=tmp_path / "e2e_quiz.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key="AIzaE2EMockKey1234",
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )
    init_db(settings.database_path)
    student = create_student("E2E Student", "e2e@biet.edu", db_path=settings.database_path)

    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        "Merge Sort splits arrays recursively into halves and merges sorted subarrays in O(n log n) time.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    pdf_rep = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="sorting.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )
    concepts = save_concepts(
        pdf_rep.document_id,
        student["id"],
        [
            {
                "concept_name": "Merge Sort",
                "definition": "Stable divide-and-conquer sorting algorithm.",
                "explanation": "Splits arrays recursively and merges sorted halves in O(n log n) time.",
                "difficulty": "intermediate",
                "source_pages": [1],
                "source_evidence": ["splits arrays recursively into halves and merges sorted subarrays"],
            }
        ],
        db_path=settings.database_path,
    )

    mocked_quiz_json = json.dumps(
        {
            "questions": [
                {
                    "question_text": "What is the worst-case time complexity of Merge Sort?",
                    "question_type": "mcq",
                    "options": ["O(n log n)", "O(n^2)", "O(log n)", "O(1)"],
                    "correct_answer": "O(n log n)",
                    "explanation": "Recursive splitting and linear merging take O(n log n) time.",
                    "difficulty": "Intermediate",
                    "concept_id": concepts[0]["id"],
                    "concept_name": "Merge Sort",
                    "source_evidence": ["merges sorted subarrays in O(n log n) time"],
                    "source_pages": [1],
                    "confidence": 0.95,
                }
            ]
        }
    )

    fake_client = SimpleNamespace(
        models=SimpleNamespace(
            generate_content=lambda **kwargs: SimpleNamespace(text=mocked_quiz_json)
        )
    )
    engine = GeminiAIEngine(settings=settings, client=fake_client)
    gen_report = generate_quiz_for_document(
        QuizGenerationRequest(document_id=pdf_rep.document_id, question_count=1),
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert gen_report.quiz_id is not None

    # Take quiz without exposing answer keys
    quiz_for_taking = get_quiz_with_questions(
        gen_report.quiz_id, include_answers=False, db_path=settings.database_path
    )
    assert "correct_answer" not in quiz_for_taking["questions"][0]

    attempt = create_quiz_attempt(
        student["id"], gen_report.quiz_id, db_path=settings.database_path
    )
    qid = quiz_for_taking["questions"][0]["id"]
    eval_result = submit_quiz_and_evaluate(
        attempt["id"], {qid: "O(n log n)"}, db_path=settings.database_path
    )
    assert eval_result.score_percentage == 100.0

    fetched_results = get_attempt_evaluation_results(
        attempt["id"], db_path=settings.database_path
    )
    assert fetched_results is not None
    assert fetched_results.question_feedback[0].correct_answer == "O(n log n)"
    assert fetched_results.question_feedback[0].source_pages == [1]


def test_take_quiz_and_results_streamlit_pages_render_safely(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "ui_quiz.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LLM_API_KEY", "")
    reload_settings()

    try:
        db_path = get_settings().database_path
        student, _, quiz, questions = _seed_quiz_for_eval(db_path)

        # Before submission, Take Quiz should render without exposing answer explanations
        at_take = AppTest.from_file(str(PROJECT_ROOT / "pages" / "take_quiz.py"))
        at_take.run(timeout=30)
        assert len(at_take.exception) == 0
        assert [t.value for t in at_take.title] == ["Take Quiz"]
        rendered_md = " ".join(m.value for m in at_take.markdown)
        assert "The client begins with a SYN segment." not in rendered_md

        # Submit an attempt, then render Quiz Results page
        attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=db_path)
        submit_quiz_and_evaluate(
            attempt["id"],
            {questions[0]["id"]: "SYN", questions[1]["id"]: "It guarantees strict in-order delivery"},
            db_path=db_path,
        )
        at_res = AppTest.from_file(str(PROJECT_ROOT / "pages" / "quiz_results.py"))
        at_res.run(timeout=30)
        assert len(at_res.exception) == 0
        assert [t.value for t in at_res.title] == ["Quiz Results"]
        assert len(at_res.metric) >= 4
    finally:
        get_settings.cache_clear()
