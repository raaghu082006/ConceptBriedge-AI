"""Automated tests for Phase 7 Study Planner module, database persistence, and Streamlit UI."""

from __future__ import annotations

from datetime import date, datetime, timedelta
import json
from pathlib import Path
import sqlite3
from types import SimpleNamespace

import pytest
import pymupdf as fitz
from streamlit.testing.v1 import AppTest

from config.settings import Settings
from database.db import init_db, verify_schema
from database.operations import (
    archive_study_plan,
    create_quiz,
    create_quiz_attempt,
    create_student,
    get_active_study_plan,
    get_student_study_plans,
    get_study_plan,
    save_concepts,
    save_quiz_questions,
    update_activity_status,
)
from modules.ai_engine import AIGenerationResult, AINetworkError, GeminiAIEngine
from modules.pdf_processor import save_processed_document
from modules.quiz_evaluator import submit_quiz_and_evaluate
from modules.study_planner import (
    NoConceptsForPlanError,
    StudyPlanRequest,
    WEEKDAY_NAMES,
    build_study_plan_preview,
    generate_and_save_study_plan,
    get_student_active_and_past_plans,
)


def _make_sample_pdf_bytes() -> bytes:
    doc = fitz.open()
    page = doc.new_page()
    page.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        (
            "Algorithmic Complexity and Data Structures. "
            "Binary Search locates items in O(log n) steps on sorted arrays. "
            "Hash Tables support O(1) average lookup using a hash function. "
            "Dynamic Programming reuses overlapping subproblems to avoid recomputation. "
            "Recursion solves problems via base cases and smaller self-similar calls."
        ),
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()
    return pdf_bytes


def _seed_student_with_concepts(db_file: Path, pdf_dir: Path) -> tuple[int, int, list[dict]]:
    init_db(db_file)
    student = create_student("Planner Tester", email="planner@example.com", db_path=db_file)
    pdf_rep = save_processed_document(
        student["id"],
        _make_sample_pdf_bytes(),
        filename="algorithms.pdf",
        upload_dir=pdf_dir / "uploads",
        db_path=db_file,
    )
    concepts = save_concepts(
        pdf_rep.document_id,
        student["id"],
        [
            {
                "concept_name": "Dynamic Programming",
                "definition": "Solves overlapping subproblems via memoization or tabulation.",
                "difficulty_label": "Advanced",
                "importance_score": 0.95,
                "confidence": 0.92,
                "source_evidence": [
                    "Dynamic Programming reuses overlapping subproblems to avoid recomputation."
                ],
                "source_pages": [1],
            },
            {
                "concept_name": "Recursion",
                "definition": "Solves problems via base cases and self-similar calls.",
                "difficulty_label": "Intermediate",
                "importance_score": 0.85,
                "confidence": 0.9,
                "source_evidence": [
                    "Recursion solves problems via base cases and smaller self-similar calls."
                ],
                "source_pages": [1],
            },
            {
                "concept_name": "Hash Tables",
                "definition": "Key-value structure with O(1) average lookup.",
                "difficulty_label": "Intermediate",
                "importance_score": 0.8,
                "confidence": 0.9,
                "source_evidence": [
                    "Hash Tables support O(1) average lookup using a hash function."
                ],
                "source_pages": [1],
            },
            {
                "concept_name": "Binary Search",
                "definition": "Divide-and-conquer search on sorted arrays in O(log n).",
                "difficulty_label": "Beginner",
                "importance_score": 0.9,
                "confidence": 0.95,
                "source_evidence": [
                    "Binary Search locates items in O(log n) steps on sorted arrays."
                ],
                "source_pages": [1],
            },
        ],
        db_path=db_file,
    )
    return student["id"], pdf_rep.document_id, concepts


def _seed_quiz_performance(
    db_file: Path,
    student_id: int,
    doc_id: int,
    concepts: list[dict],
) -> dict[str, int]:
    """Create deterministic quiz attempts yielding Critical Gap, Needs Revision, Improving, and Strong."""
    by_name = {c["concept_name"]: c["id"] for c in concepts}
    quiz = create_quiz(
        student_id=student_id,
        document_id=doc_id,
        title="Diagnostic Quiz 1",
        difficulty="mixed",
        total_questions=8,
        status="ready",
        db_path=db_file,
    )
    questions = save_quiz_questions(
        quiz["id"],
        [
            # Dynamic Programming -> 0/2 (0%, Critical Gap)
            {
                "concept_id": by_name["Dynamic Programming"],
                "question_text": "DP Q1",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "advanced",
                "source_evidence": ["Dynamic Programming reuses overlapping subproblems to avoid recomputation."],
                "source_pages": [1],
            },
            {
                "concept_id": by_name["Dynamic Programming"],
                "question_text": "DP Q2",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "advanced",
                "source_evidence": ["Dynamic Programming reuses overlapping subproblems to avoid recomputation."],
                "source_pages": [1],
            },
            # Recursion -> 1/2 (50%, Needs Revision)
            {
                "concept_id": by_name["Recursion"],
                "question_text": "Rec Q1",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "intermediate",
                "source_evidence": ["Recursion solves problems via base cases and smaller self-similar calls."],
                "source_pages": [1],
            },
            {
                "concept_id": by_name["Recursion"],
                "question_text": "Rec Q2",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "intermediate",
                "source_evidence": ["Recursion solves problems via base cases and smaller self-similar calls."],
                "source_pages": [1],
            },
            # Hash Tables -> 3/4? We'll use 2 questions -> 1/2 or let's make 4 questions -> 3/4 = 75% Improving
            {
                "concept_id": by_name["Hash Tables"],
                "question_text": "HT Q1",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "intermediate",
                "source_evidence": ["Hash Tables support O(1) average lookup using a hash function."],
                "source_pages": [1],
            },
            {
                "concept_id": by_name["Hash Tables"],
                "question_text": "HT Q2",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "intermediate",
                "source_evidence": ["Hash Tables support O(1) average lookup using a hash function."],
                "source_pages": [1],
            },
            {
                "concept_id": by_name["Hash Tables"],
                "question_text": "HT Q3",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "intermediate",
                "source_evidence": ["Hash Tables support O(1) average lookup using a hash function."],
                "source_pages": [1],
            },
            {
                "concept_id": by_name["Hash Tables"],
                "question_text": "HT Q4",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "intermediate",
                "source_evidence": ["Hash Tables support O(1) average lookup using a hash function."],
                "source_pages": [1],
            },
            # Binary Search -> 2/2 (100%, Strong)
            {
                "concept_id": by_name["Binary Search"],
                "question_text": "BS Q1",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "beginner",
                "source_evidence": ["Binary Search locates items in O(log n) steps on sorted arrays."],
                "source_pages": [1],
            },
            {
                "concept_id": by_name["Binary Search"],
                "question_text": "BS Q2",
                "question_type": "mcq",
                "options": ["A", "B", "C", "D"],
                "correct_answer": "A",
                "explanation": "Exp",
                "difficulty": "beginner",
                "source_evidence": ["Binary Search locates items in O(log n) steps on sorted arrays."],
                "source_pages": [1],
            },
        ],
        db_path=db_file,
    )
    attempt = create_quiz_attempt(quiz["id"], student_id, db_path=db_file)
    answers = {
        questions[0]["id"]: "B",  # DP wrong
        questions[1]["id"]: "B",  # DP wrong -> 0% Critical Gap
        questions[2]["id"]: "A",  # Rec right
        questions[3]["id"]: "B",  # Rec wrong -> 50% Needs Revision
        questions[4]["id"]: "A",  # HT right
        questions[5]["id"]: "A",  # HT right
        questions[6]["id"]: "A",  # HT right
        questions[7]["id"]: "B",  # HT wrong -> 75% Improving
        questions[8]["id"]: "A",  # BS right
        questions[9]["id"]: "A",  # BS right -> 100% Strong
    }
    submit_quiz_and_evaluate(attempt["id"], answers, db_path=db_file)
    return by_name


def _make_mock_engine(response_text: str | Exception) -> GeminiAIEngine:
    settings = Settings(
        llm_provider="google",
        llm_model="gemini-3.5-flash-lite",
        llm_api_key="dummy-test-key",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )

    class _FakeModels:
        def generate_content(self, **kwargs):
            if isinstance(response_text, Exception):
                raise response_text
            return SimpleNamespace(text=response_text)

    fake_client = SimpleNamespace(models=_FakeModels())
    return GeminiAIEngine(settings=settings, client=fake_client)


def test_no_concepts_raises_clean_error(tmp_path: Path) -> None:
    db_file = tmp_path / "no_concepts.db"
    init_db(db_file)
    student = create_student("New Student", db_path=db_file)

    with pytest.raises(NoConceptsForPlanError):
        build_study_plan_preview(
            StudyPlanRequest(student_id=student["id"]),
            db_path=db_file,
        )


def test_starter_plan_when_no_quiz_history(tmp_path: Path) -> None:
    db_file = tmp_path / "starter.db"
    student_id, _, _ = _seed_student_with_concepts(db_file, tmp_path)

    plan = build_study_plan_preview(
        StudyPlanRequest(
            student_id=student_id,
            daily_minutes=30,
            duration_days=7,
            intensity="Balanced",
        ),
        db_path=db_file,
    )

    assert plan.is_starter_plan is True
    assert plan.has_quiz_history is False
    assert all(p.gap_status == "Not Assessed" for p in plan.concept_priorities)
    assert all(p.priority_label == "medium" for p in plan.concept_priorities)
    # Foundational Beginner concept ("Binary Search") should rank ahead of "Advanced" ("Dynamic Programming")
    assert plan.concept_priorities[0].concept_name == "Binary Search"
    assert len(plan.activities) >= 4
    assert any(a.activity_type == "quiz_check" for a in plan.activities)


def test_priority_ordering_and_deterministic_repeatability(tmp_path: Path) -> None:
    db_file = tmp_path / "priority.db"
    student_id, doc_id, concepts = _seed_student_with_concepts(db_file, tmp_path)
    _seed_quiz_performance(db_file, student_id, doc_id, concepts)

    req = StudyPlanRequest(
        student_id=student_id,
        daily_minutes=45,
        duration_days=7,
        intensity="Balanced",
        use_ai_personalization=False,
    )
    plan_a = build_study_plan_preview(req, db_path=db_file)
    plan_b = build_study_plan_preview(req, db_path=db_file)

    assert plan_a.is_starter_plan is False
    assert plan_a.has_quiz_history is True
    assert [p.concept_name for p in plan_a.concept_priorities] == [
        "Dynamic Programming",
        "Recursion",
        "Hash Tables",
        "Binary Search",
    ]
    assert [p.gap_status for p in plan_a.concept_priorities] == [
        "Critical Gap",
        "Needs Revision",
        "Improving",
        "Strong",
    ]
    assert plan_a.model_dump() == plan_b.model_dump()
    # Critical Gap activities appear at the front of the schedule before Strong ones
    first_dp_idx = next(i for i, a in enumerate(plan_a.activities) if a.concept_name == "Dynamic Programming")
    first_bs_idx = next(i for i, a in enumerate(plan_a.activities) if a.concept_name == "Binary Search")
    assert first_dp_idx < first_bs_idx


@pytest.mark.parametrize("daily_minutes", [15, 30, 60])
@pytest.mark.parametrize("intensity", ["Light", "Balanced", "Intensive"])
def test_daily_time_budget_and_intensity_respected(
    tmp_path: Path, daily_minutes: int, intensity: str
) -> None:
    db_file = tmp_path / f"budget_{daily_minutes}_{intensity}.db"
    student_id, doc_id, concepts = _seed_student_with_concepts(db_file, tmp_path)
    _seed_quiz_performance(db_file, student_id, doc_id, concepts)

    plan = build_study_plan_preview(
        StudyPlanRequest(
            student_id=student_id,
            daily_minutes=daily_minutes,
            duration_days=7,
            intensity=intensity,  # type: ignore[arg-type]
        ),
        db_path=db_file,
    )

    assert plan.activities
    by_day: dict[str, int] = {}
    for act in plan.activities:
        assert act.estimated_minutes <= daily_minutes
        by_day[act.scheduled_date] = by_day.get(act.scheduled_date, 0) + act.estimated_minutes
    for scheduled_day, total_mins in by_day.items():
        assert total_mins <= daily_minutes, f"{scheduled_day} exceeded {daily_minutes}: {total_mins}"


def test_preferred_days_and_future_dates_only(tmp_path: Path) -> None:
    db_file = tmp_path / "dates.db"
    student_id, doc_id, concepts = _seed_student_with_concepts(db_file, tmp_path)
    _seed_quiz_performance(db_file, student_id, doc_id, concepts)

    start = date.today() + timedelta(days=1)
    preferred = ["Mon", "Wed", "Fri"]
    plan = build_study_plan_preview(
        StudyPlanRequest(
            student_id=student_id,
            daily_minutes=30,
            duration_days=14,
            intensity="Balanced",
            preferred_days=preferred,
            start_date=start,
        ),
        db_path=db_file,
    )

    for act in plan.activities:
        d = datetime.strptime(act.scheduled_date, "%Y-%m-%d").date()
        assert d >= start
        assert WEEKDAY_NAMES[d.weekday()] in preferred

    with pytest.raises(ValueError):
        StudyPlanRequest(
            student_id=student_id,
            start_date=date.today() - timedelta(days=1),
        )


def test_optional_gemini_personalization_and_safe_fallback(tmp_path: Path) -> None:
    db_file = tmp_path / "ai_polish.db"
    student_id, doc_id, concepts = _seed_student_with_concepts(db_file, tmp_path)
    _seed_quiz_performance(db_file, student_id, doc_id, concepts)

    base_req = StudyPlanRequest(
        student_id=student_id,
        daily_minutes=30,
        duration_days=7,
        intensity="Balanced",
        use_ai_personalization=False,
    )
    baseline = build_study_plan_preview(base_req, db_path=db_file)

    payload = json.dumps(
        {
            "plan_summary": "Focus first on Dynamic Programming and Recursion before reviewing Hash Tables.",
            "activity_rewrites": [
                {
                    "sort_order": baseline.activities[0].sort_order,
                    "activity_title": "Master Overlapping Subproblems in DP",
                    "description": "Walk through two DP recurrence examples carefully.",
                }
            ],
        }
    )
    polished_engine = _make_mock_engine(payload)
    ai_req = base_req.model_copy(update={"use_ai_personalization": True})
    polished = build_study_plan_preview(ai_req, db_path=db_file, ai_engine=polished_engine)

    assert polished.ai_personalized is True
    assert "Dynamic Programming" in (polished.ai_guidance or "")
    assert polished.activities[0].activity_title == "Master Overlapping Subproblems in DP"
    # Deterministic schedule metadata must stay unchanged!
    assert polished.activities[0].concept_id == baseline.activities[0].concept_id
    assert polished.activities[0].priority == baseline.activities[0].priority
    assert polished.activities[0].estimated_minutes == baseline.activities[0].estimated_minutes
    assert polished.activities[0].scheduled_date == baseline.activities[0].scheduled_date

    # Failure fallback: Gemini throws network error -> deterministic plan preserved cleanly
    failing_engine = _make_mock_engine(AINetworkError("Simulated timeout"))
    fallback = build_study_plan_preview(ai_req, db_path=db_file, ai_engine=failing_engine)

    assert fallback.ai_personalized is False
    assert fallback.ai_fallback_note is not None
    assert [a.concept_id for a in fallback.activities] == [a.concept_id for a in baseline.activities]
    assert [a.scheduled_date for a in fallback.activities] == [a.scheduled_date for a in baseline.activities]


def test_sqlite_persistence_completion_undo_and_archival(tmp_path: Path) -> None:
    db_file = tmp_path / "persistence.db"
    student_id, doc_id, concepts = _seed_student_with_concepts(db_file, tmp_path)
    _seed_quiz_performance(db_file, student_id, doc_id, concepts)

    saved_first = generate_and_save_study_plan(
        StudyPlanRequest(student_id=student_id, daily_minutes=30, duration_days=7, intensity="Balanced"),
        db_path=db_file,
    )
    assert saved_first.plan_id is not None

    active = get_active_study_plan(student_id, db_path=db_file)
    assert active is not None
    assert active["id"] == saved_first.plan_id
    assert active["completion_percentage"] == 0.0
    assert len(active["activities"]) == len(saved_first.activities)

    first_act_id = active["activities"][0]["id"]
    completed_row = update_activity_status(first_act_id, "completed", db_path=db_file)
    assert completed_row["completion_status"] == "completed"
    assert completed_row["completed_at"] is not None

    updated_plan = get_study_plan(saved_first.plan_id, db_path=db_file)
    assert updated_plan is not None
    assert updated_plan["completed_activities"] == 1
    assert updated_plan["completion_percentage"] > 0.0

    # Undo restores pending and clears completed_at
    undone_row = update_activity_status(first_act_id, "pending", db_path=db_file)
    assert undone_row["completion_status"] == "pending"
    assert undone_row["completed_at"] is None

    # Generate a second plan -> first plan is archived, NOT deleted
    saved_second = generate_and_save_study_plan(
        StudyPlanRequest(student_id=student_id, daily_minutes=60, duration_days=14, intensity="Intensive"),
        db_path=db_file,
    )
    active_after, past_plans = get_student_active_and_past_plans(student_id, db_path=db_file)
    assert active_after is not None and active_after["id"] == saved_second.plan_id
    assert len(past_plans) == 1
    assert past_plans[0]["id"] == saved_first.plan_id
    assert past_plans[0]["status"] == "archived"

    archived_second = archive_study_plan(saved_second.plan_id, db_path=db_file)
    assert archived_second["status"] == "archived"
    assert get_active_study_plan(student_id, db_path=db_file) is None
    assert len(get_student_study_plans(student_id, db_path=db_file)) == 2


def test_non_destructive_legacy_study_plan_migration(tmp_path: Path) -> None:
    db_file = tmp_path / "legacy_plan.db"
    init_db(db_file)
    conn = sqlite3.connect(db_file)
    conn.executescript(
        """
        PRAGMA foreign_keys = OFF;
        DROP TABLE study_plan_activities;
        DROP TABLE study_plans;
        CREATE TABLE study_plans (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            title TEXT NOT NULL,
            description TEXT,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        CREATE TABLE study_plan_activities (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            study_plan_id INTEGER NOT NULL,
            concept_id INTEGER,
            activity_title TEXT NOT NULL,
            description TEXT,
            priority TEXT NOT NULL DEFAULT 'medium',
            estimated_minutes INTEGER NOT NULL DEFAULT 30,
            completion_status TEXT NOT NULL DEFAULT 'pending',
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
            completed_at TEXT
        );
        INSERT INTO students (id, name) VALUES (1, 'Legacy Learner');
        INSERT INTO study_plans (id, student_id, title, description) VALUES (10, 1, 'Old Plan', 'Kept row');
        INSERT INTO study_plan_activities (id, study_plan_id, activity_title, priority, estimated_minutes)
            VALUES (100, 10, 'Legacy Task', 'high', 20);
        PRAGMA foreign_keys = ON;
        """
    )
    conn.commit()
    conn.close()

    init_db(db_file)
    check = verify_schema(db_file)
    assert check["is_valid"] is True

    migrated = get_study_plan(10, db_path=db_file)
    assert migrated is not None
    assert migrated["title"] == "Old Plan"
    assert migrated["status"] == "active"
    assert len(migrated["activities"]) == 1
    assert migrated["activities"][0]["activity_title"] == "Legacy Task"


def test_study_planner_streamlit_ui_renders_and_interacts(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "ui_planner.db"
    student_id, doc_id, concepts = _seed_student_with_concepts(db_file, tmp_path)
    _seed_quiz_performance(db_file, student_id, doc_id, concepts)

    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    from config import settings as settings_mod

    settings_mod.get_settings.cache_clear()
    try:
        project_root = Path(__file__).resolve().parent.parent
        # 1. Empty / first render with pre-seeded active student
        at = AppTest.from_file(str(project_root / "pages" / "study_planner.py"))
        at.session_state["active_student_id"] = student_id
        at.run(timeout=15)
        assert not at.exception
        info_texts = " ".join(elem.value for elem in at.info)
        assert "No active study plan yet" in info_texts

        # 2. Generate plan via explicit button click
        gen_btn = next(b for b in at.button if b.key == "planner_generate_btn")
        gen_btn.click()
        at.run(timeout=15)
        assert not at.exception

        active_plan = get_active_study_plan(student_id, db_path=db_file)
        assert active_plan is not None
        assert len(active_plan["activities"]) > 0
        first_act_id = active_plan["activities"][0]["id"]

        # 3. Mark first activity complete in UI
        done_btn = next(b for b in at.button if b.key == f"done_act_{first_act_id}")
        done_btn.click()
        at.run(timeout=15)
        assert not at.exception

        updated = get_active_study_plan(student_id, db_path=db_file)
        assert updated is not None
        assert updated["completed_activities"] == 1

        # 4. Undo completion in UI
        undo_btn = next(b for b in at.button if b.key == f"undo_act_{first_act_id}")
        undo_btn.click()
        at.run(timeout=15)
        assert not at.exception

        reverted = get_active_study_plan(student_id, db_path=db_file)
        assert reverted is not None
        assert reverted["completed_activities"] == 0

        # 5. Also verify app.py multipage entrypoint imports & runs cleanly
        app_at = AppTest.from_file(str(project_root / "app.py"))
        app_at.run(timeout=15)
        assert not app_at.exception
    finally:
        settings_mod.get_settings.cache_clear()
