"""Automated tests for Phase 9 modules/learning_analytics.py and analytics/dashboard UI."""

from __future__ import annotations

import csv
from datetime import datetime, timedelta
import io
from pathlib import Path

import pytest
import pymupdf as fitz
from streamlit.testing.v1 import AppTest

from config import settings as settings_mod
from database.db import get_db_connection, init_db
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    save_concepts,
    save_generated_study_plan_atomic,
    save_practice_session_atomic,
    save_quiz_questions,
    update_activity_status,
)
from modules.learning_analytics import (
    build_student_learning_analytics,
    export_student_analytics_csv,
)
from modules.pdf_processor import save_processed_document
from modules.quiz_evaluator import submit_quiz_and_evaluate


def _make_pdf_bytes() -> bytes:
    doc = fitz.open()
    p = doc.new_page()
    p.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        "Binary Search halves a sorted array in O(log n). Recursion needs a base case. Hashing gives O(1) lookup.",
        fontsize=11,
    )
    raw = doc.tobytes()
    doc.close()
    return raw


def test_empty_student_history_produces_no_fabricated_metrics(tmp_path: Path) -> None:
    db_file = tmp_path / "analytics_empty.db"
    init_db(db_file)
    student = create_student("Empty Learner", db_path=db_file)

    rep = build_student_learning_analytics(student["id"], db_path=db_file)
    assert rep.overview.has_quiz_history is False
    assert rep.overview.has_practice_history is False
    assert rep.overview.total_quizzes_attempted == 0
    assert rep.overview.diagnostic_quiz_accuracy is None
    assert rep.overview.practice_accuracy is None
    assert rep.overview.study_plan_completion_pct is None
    assert rep.trends.quiz_accuracy_trend == []
    assert rep.trends.practice_accuracy_trend == []
    assert rep.concept_mastery == []
    assert rep.study_plan_effectiveness.has_plans is False


def test_separated_quiz_practice_trends_date_filtering_isolation_and_csv(tmp_path: Path) -> None:
    db_file = tmp_path / "analytics_full.db"
    init_db(db_file)
    s1 = create_student("Alice Analytics", email="alice@example.com", db_path=db_file)
    s2 = create_student("Bob Isolated", email="bob@example.com", db_path=db_file)

    rep_doc = save_processed_document(
        s1["id"],
        _make_pdf_bytes(),
        filename="notes.pdf",
        upload_dir=tmp_path / "uploads",
        db_path=db_file,
    )
    concepts = save_concepts(
        rep_doc.document_id,
        s1["id"],
        [
            {
                "concept_name": "Binary Search",
                "definition": "Halves sorted array.",
                "difficulty_label": "Beginner",
                "source_evidence": ["Binary Search halves a sorted array in O(log n)."],
                "source_pages": [1],
            },
            {
                "concept_name": "Recursion",
                "definition": "Base case termination.",
                "difficulty_label": "Intermediate",
                "source_evidence": ["Recursion needs a base case."],
                "source_pages": [1],
            },
        ],
        db_path=db_file,
    )
    c_bs, c_rec = concepts[0], concepts[1]

    # Quiz 1 (40 days ago): BS 0/2 (0%), Rec 2/2 (100%) -> Quiz1=50%
    q1 = create_quiz(s1["id"], "Diag 1", document_id=rep_doc.document_id, db_path=db_file)
    qs1 = save_quiz_questions(
        q1["id"],
        [
            {
                "concept_id": c_bs["id"],
                "question_text": "BS Q1",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Binary Search halves a sorted array in O(log n)."],
                "source_pages": [1],
            },
            {
                "concept_id": c_bs["id"],
                "question_text": "BS Q2",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Binary Search halves a sorted array in O(log n)."],
                "source_pages": [1],
            },
            {
                "concept_id": c_rec["id"],
                "question_text": "Rec Q1",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Recursion needs a base case."],
                "source_pages": [1],
            },
            {
                "concept_id": c_rec["id"],
                "question_text": "Rec Q2",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Recursion needs a base case."],
                "source_pages": [1],
            },
        ],
        db_path=db_file,
    )
    a1 = create_quiz_attempt(s1["id"], q1["id"], db_path=db_file)
    submit_quiz_and_evaluate(
        a1["id"],
        {qs1[0]["id"]: "B", qs1[1]["id"]: "B", qs1[2]["id"]: "A", qs1[3]["id"]: "A"},
        db_path=db_file,
    )

    # Quiz 2 (2 days ago): BS 2/2 (improving!), Rec 0/2 (declining!) -> Quiz2=50%
    q2 = create_quiz(s1["id"], "Diag 2", document_id=rep_doc.document_id, db_path=db_file)
    qs2 = save_quiz_questions(
        q2["id"],
        [
            {
                "concept_id": c_bs["id"],
                "question_text": "BS Q3",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Binary Search halves a sorted array in O(log n)."],
                "source_pages": [1],
            },
            {
                "concept_id": c_bs["id"],
                "question_text": "BS Q4",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Binary Search halves a sorted array in O(log n)."],
                "source_pages": [1],
            },
            {
                "concept_id": c_rec["id"],
                "question_text": "Rec Q3",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Recursion needs a base case."],
                "source_pages": [1],
            },
            {
                "concept_id": c_rec["id"],
                "question_text": "Rec Q4",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "source_evidence": ["Recursion needs a base case."],
                "source_pages": [1],
            },
        ],
        db_path=db_file,
    )
    a2 = create_quiz_attempt(s1["id"], q2["id"], db_path=db_file)
    submit_quiz_and_evaluate(
        a2["id"],
        {qs2[0]["id"]: "A", qs2[1]["id"]: "A", qs2[2]["id"]: "B", qs2[3]["id"]: "B"},
        db_path=db_file,
    )

    # Practice session (2 days ago): 4/4 = 100% practice accuracy (strictly separate from 50% diagnostic!)
    ps = save_practice_session_atomic(
        student_id=s1["id"],
        concept_id=c_bs["id"],
        total_questions=4,
        correct_answers=4,
        accuracy=100.0,
        update_performance=False,
        db_path=db_file,
    )

    now_ref = datetime(2026, 12, 3, 15, 0, 0)
    ts_old = (now_ref - timedelta(days=45)).strftime("%Y-%m-%d %H:%M:%S")
    ts_recent = (now_ref - timedelta(days=2)).strftime("%Y-%m-%d %H:%M:%S")
    with get_db_connection(db_file) as conn:
        conn.execute(
            "UPDATE quiz_attempts SET submitted_at = ? WHERE id = ?;", (ts_old, a1["id"])
        )
        conn.execute(
            "UPDATE quiz_attempts SET submitted_at = ? WHERE id = ?;", (ts_recent, a2["id"])
        )
        conn.execute(
            "UPDATE practice_sessions SET created_at = ? WHERE id = ?;", (ts_recent, ps["id"])
        )
        conn.commit()

    # Study plan with 1 completed (20m) and 1 overdue pending (15m)
    overdue_date = (now_ref.date() - timedelta(days=3)).isoformat()
    today_date = now_ref.date().isoformat()
    plan = save_generated_study_plan_atomic(
        student_id=s1["id"],
        title="Analytics Study Plan",
        activities=[
            {
                "concept_id": c_bs["id"],
                "concept_name": "Binary Search",
                "activity_title": "Review BS",
                "activity_type": "concept_review",
                "priority": "high",
                "estimated_minutes": 20,
                "scheduled_date": today_date,
                "day_index": 1,
                "sort_order": 0,
            },
            {
                "concept_id": c_rec["id"],
                "concept_name": "Recursion",
                "activity_title": "Practice Recursion",
                "activity_type": "practice_drill",
                "priority": "critical",
                "estimated_minutes": 15,
                "scheduled_date": overdue_date,
                "day_index": 1,
                "sort_order": 1,
            },
        ],
        start_date=overdue_date,
        end_date=today_date,
        db_path=db_file,
    )
    review_bs_act = next(a for a in plan["activities"] if a["activity_title"] == "Review BS")
    update_activity_status(review_bs_act["id"], "completed", db_path=db_file)

    # Full history check
    rep_all = build_student_learning_analytics(
        s1["id"], date_range="all", reference_now=now_ref, db_path=db_file
    )
    assert rep_all.overview.total_quizzes_attempted == 2
    assert rep_all.overview.diagnostic_quiz_accuracy == 50.0
    assert rep_all.overview.total_practice_sessions == 1
    assert rep_all.overview.practice_accuracy == 100.0
    assert len(rep_all.trends.quiz_accuracy_trend) == 2
    assert len(rep_all.trends.practice_accuracy_trend) == 1

    # Date filter 7d excludes the 45-day-old quiz
    rep_7d = build_student_learning_analytics(
        s1["id"], date_range="7d", reference_now=now_ref, db_path=db_file
    )
    assert len(rep_7d.trends.quiz_accuracy_trend) == 1
    assert rep_7d.trends.quiz_accuracy_trend[0].label == "Diag 2"

    # Concept mastery trends (improving vs declining)
    by_name = {c.concept_name: c for c in rep_all.concept_mastery}
    assert by_name["Binary Search"].latest_accuracy == 100.0
    assert by_name["Binary Search"].previous_accuracy == 0.0
    assert by_name["Binary Search"].accuracy_delta == 100.0
    assert "Recursion" in rep_all.insights.declining_concepts

    # Study plan effectiveness
    sp = rep_all.study_plan_effectiveness
    assert sp.has_plans is True
    assert sp.activities_completed == 1
    assert sp.activities_pending == 1
    assert sp.completion_percentage == 50.0
    assert sp.planned_minutes == 35
    assert sp.completed_minutes == 20
    assert sp.delayed_count == 1
    assert sp.most_delayed_or_incomplete[0].activity_title == "Practice Recursion"

    # Student isolation check (Bob has empty data)
    rep_bob = build_student_learning_analytics(s2["id"], db_path=db_file)
    assert rep_bob.overview.total_quizzes_attempted == 0
    assert rep_bob.overview.diagnostic_quiz_accuracy is None
    assert rep_bob.concept_mastery == []

    # CSV export correctness
    csv_text = export_student_analytics_csv(rep_all)
    rows = list(csv.reader(io.StringIO(csv_text)))
    assert rows[0] == ["Section", "Item", "Metric", "Value", "Details"]
    joined = "\n".join(",".join(r) for r in rows)
    assert "Diagnostic Quiz Accuracy (%),50.00" in joined
    assert "Practice Accuracy (%),100.00" in joined
    assert "Binary Search" in joined
    assert "Bob Isolated" not in joined


def test_analytics_and_dashboard_streamlit_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "ui_analytics.db"
    init_db(db_file)
    s1 = create_student("UI Student", db_path=db_file)
    s_empty = create_student("UI Empty", db_path=db_file)

    rep_doc = save_processed_document(
        s1["id"],
        _make_pdf_bytes(),
        filename="ui.pdf",
        upload_dir=tmp_path / "uploads",
        db_path=db_file,
    )
    concepts = save_concepts(
        rep_doc.document_id,
        s1["id"],
        [
            {
                "concept_name": "Binary Search",
                "definition": "Halves sorted array.",
                "source_evidence": ["Binary Search halves a sorted array in O(log n)."],
                "source_pages": [1],
            }
        ],
        db_path=db_file,
    )
    save_practice_session_atomic(
        student_id=s1["id"],
        concept_id=concepts[0]["id"],
        total_questions=3,
        correct_answers=3,
        accuracy=100.0,
        db_path=db_file,
    )

    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    settings_mod.get_settings.cache_clear()
    project_root = Path(__file__).resolve().parent.parent
    try:
        # Guarantee zero Gemini calls during page load on Dashboard and Learning Analytics
        import modules.ai_engine as ai_mod

        class _ForbidGemini:
            def __init__(self, *args, **kwargs):
                raise AssertionError("Gemini must not be called automatically on page load!")

        monkeypatch.setattr(ai_mod, "GeminiAIEngine", _ForbidGemini)

        # 1. Empty state on Learning Analytics
        at_empty = AppTest.from_file(str(project_root / "pages" / "learning_analytics.py"))
        at_empty.session_state["active_student_id"] = s_empty["id"]
        at_empty.run(timeout=15)
        assert not at_empty.exception
        assert "No quiz attempts, practice sessions, or study plans" in " ".join(
            x.value for x in at_empty.info
        )

        # 2. Populated state + date filter on Learning Analytics
        at = AppTest.from_file(str(project_root / "pages" / "learning_analytics.py"))
        at.session_state["active_student_id"] = s1["id"]
        at.run(timeout=15)
        assert not at.exception
        metric_labels = [m.label for m in at.metric]
        assert "Diagnostic Quiz Accuracy" in metric_labels
        assert "Practice Accuracy (Separate)" in metric_labels
        at.selectbox[0].select("7d").run(timeout=15)
        assert not at.exception

        # 3. Dashboard page renders cleanly with populated student
        at_dash = AppTest.from_file(str(project_root / "pages" / "dashboard.py"))
        at_dash.session_state["active_student_id"] = s1["id"]
        at_dash.run(timeout=15)
        assert not at_dash.exception

        # 4. Multipage grouped app.py renders cleanly
        at_app = AppTest.from_file(str(project_root / "app.py"))
        at_app.run(timeout=15)
        assert not at_app.exception
    finally:
        settings_mod.get_settings.cache_clear()
