"""Automated tests for modules/learning_recommender.py."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace
import json

import pymupdf as fitz

from config.settings import Settings
from database.db import init_db
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    save_concepts,
    save_quiz_questions,
)
from modules.adaptive_explainer import generate_adaptive_explanation
from modules.ai_engine import GeminiAIEngine
from modules.knowledge_gap_detector import ConceptGapAnalysis, detect_student_knowledge_gaps
from modules.learning_profile import StudentLearningProfile, build_student_learning_profile
from modules.learning_recommender import (
    generate_learning_recommendations,
    get_recommendations_for_student,
)
from modules.pdf_processor import save_processed_document
from modules.practice_generator import (
    PracticeGenerationRequest,
    generate_practice_questions,
    submit_practice_session,
)
from modules.quiz_evaluator import submit_quiz_and_evaluate


def test_recommendations_for_empty_history(tmp_path: Path) -> None:
    db_file = tmp_path / "rec_empty.db"
    init_db(db_file)
    student = create_student("Empty Rec Student", db_path=db_file)
    recs = get_recommendations_for_student(student["id"], db_path=db_file)
    assert len(recs) == 1
    assert recs[0].action_type == "upload_material"


def test_recommendations_prioritization_and_practice_awareness() -> None:
    gaps = [
        ConceptGapAnalysis(
            concept_id=1,
            concept_name="Dynamic Programming",
            difficulty="Advanced",
            accuracy=25.0,
            attempt_count=4,
            correct_count=1,
            incorrect_count=3,
            repeated_mistakes=3,
            trend="declining",
            status="Critical Gap",
            confidence=0.72,
            confidence_label="Medium",
            has_sufficient_data=True,
            recommended_action="Revise Dynamic Programming.",
        ),
        ConceptGapAnalysis(
            concept_id=2,
            concept_name="Binary Search",
            difficulty="Beginner",
            accuracy=55.0,
            attempt_count=4,
            correct_count=2,
            incorrect_count=2,
            repeated_mistakes=2,
            trend="stable",
            status="Needs Revision",
            confidence=0.72,
            confidence_label="Medium",
            has_sufficient_data=True,
            recommended_action="Practise Binary Search.",
        ),
        ConceptGapAnalysis(
            concept_id=3,
            concept_name="Merge Sort",
            difficulty="Intermediate",
            accuracy=92.0,
            attempt_count=5,
            correct_count=5,
            incorrect_count=0,
            repeated_mistakes=0,
            trend="stable",
            status="Strong",
            confidence=0.79,
            confidence_label="High",
            has_sufficient_data=True,
            recommended_action="Advance Merge Sort.",
        ),
    ]
    profile = StudentLearningProfile(
        student_id=1,
        student_name="Test",
        has_history=True,
        total_quizzes_attempted=2,
        overall_accuracy=60.0,
        strong_concepts=[gaps[2]],
        weak_concepts=[gaps[0], gaps[1]],
        all_concept_gaps=gaps,
    )
    practice = [{"concept_id": 2, "accuracy": 80.0}]

    recs = generate_learning_recommendations(profile, practice_sessions=practice)
    assert recs[0].priority == "Critical"
    assert recs[0].concept_name == "Dynamic Programming"
    assert recs[1].priority == "High"
    assert recs[1].action_type == "diagnostic_quiz"
    assert recs[2].priority == "Low"
    assert recs[2].action_type == "advance_difficulty"


def test_end_to_end_mocked_adaptive_learning_workflow(tmp_path: Path) -> None:
    """E2E: PDF -> concepts -> quiz attempt -> gap detection -> recs -> explanation -> practice -> updated mastery."""
    settings = Settings(
        app_env="testing",
        database_path=tmp_path / "e2e_adaptive.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key="AIzaAdaptiveE2EMock123",
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )
    init_db(settings.database_path)
    student = create_student("Adaptive E2E", "ae2e@biet.edu", db_path=settings.database_path)

    doc = fitz.open()
    p = doc.new_page()
    p.insert_textbox(
        fitz.Rect(50, 50, 540, 780),
        "Binary Search halves a sorted array in O(log n) time. "
        "Hashing maps keys to buckets in O(1) average time.",
        fontsize=11,
    )
    pdf_bytes = doc.tobytes()
    doc.close()

    pdf_rep = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="e2e_adaptive.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )
    concepts = save_concepts(
        pdf_rep.document_id,
        student["id"],
        [
            {
                "concept_name": "Binary Search",
                "definition": "Halves sorted array in O(log n) time.",
                "explanation": "Compares middle element to discard half of the array.",
                "source_pages": [1],
                "source_evidence": ["Binary Search halves a sorted array in O(log n) time"],
            },
            {
                "concept_name": "Hashing",
                "definition": "Maps keys to buckets in O(1) average time.",
                "explanation": "Uses a hash function to compute array bucket indices.",
                "source_pages": [1],
                "source_evidence": ["Hashing maps keys to buckets in O(1) average time"],
            },
        ],
        db_path=settings.database_path,
    )
    c_bs, c_hash = concepts[0], concepts[1]

    quiz = create_quiz(
        student["id"], "Diagnostic", document_id=pdf_rep.document_id, db_path=settings.database_path
    )
    qs = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": c_bs["id"],
                "question_text": "Complexity of Binary Search?",
                "options": ["O(log n)", "O(n)", "O(n^2)", "O(1)"],
                "correct_answer": "O(log n)",
            },
            {
                "concept_id": c_hash["id"],
                "question_text": "Average lookup time of Hashing?",
                "options": ["O(1)", "O(n)", "O(n log n)", "O(2^n)"],
                "correct_answer": "O(1)",
            },
        ],
        db_path=settings.database_path,
    )
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=settings.database_path)
    submit_quiz_and_evaluate(
        attempt["id"],
        {qs[0]["id"]: "O(log n)", qs[1]["id"]: "O(n)"},
        db_path=settings.database_path,
    )

    gaps = detect_student_knowledge_gaps(student["id"], db_path=settings.database_path)
    assert gaps[0].concept_name == "Hashing"
    assert gaps[0].status == "Critical Gap"

    recs = get_recommendations_for_student(student["id"], db_path=settings.database_path)
    assert recs[0].concept_name == "Hashing"
    assert recs[0].priority == "Critical"

    # Mocked Adaptive Explanation for weak concept
    exp_json = json.dumps(
        {
            "summary": "Hashing uses a hash function to jump directly to a bucket in O(1) average time.",
            "explanation": "Instead of scanning every key, Hashing maps keys to buckets in O(1) average time.",
            "step_by_step_points": ["1. Apply hash function", "2. Index bucket"],
            "example_or_analogy": "Like looking up a locker by locker number.",
            "key_takeaways": ["O(1) average lookup"],
            "source_pages": [1],
            "grounded_evidence": ["Hashing maps keys to buckets in O(1) average time"],
        }
    )
    exp_engine = GeminiAIEngine(
        settings=settings,
        client=SimpleNamespace(
            models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text=exp_json))
        ),
    )
    exp_res = generate_adaptive_explanation(
        c_hash["id"],
        "Explain Like I'm a Beginner",
        ai_engine=exp_engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert exp_res.concept_name == "Hashing"

    # Mocked Practice Drill (3/3 correct -> lifts Hashing mastery!)
    prac_json = json.dumps(
        {
            "questions": [
                {
                    "question_text": f"Practice Q{i}: What average time complexity does Hashing achieve?",
                    "question_type": "mcq",
                    "options": ["O(1)", "O(n)", "O(n^2)", "O(log n)"],
                    "correct_answer": "O(1)",
                    "explanation": "Hashing maps keys to buckets in O(1) average time.",
                    "difficulty": "Beginner",
                    "concept_id": c_hash["id"],
                    "concept_name": "Hashing",
                    "source_evidence": ["Hashing maps keys to buckets in O(1) average time"],
                    "source_pages": [1],
                    "confidence": 0.9,
                }
                for i in (1, 2, 3)
            ]
        }
    )
    prac_engine = GeminiAIEngine(
        settings=settings,
        client=SimpleNamespace(
            models=SimpleNamespace(generate_content=lambda **kw: SimpleNamespace(text=prac_json))
        ),
    )
    prac_report = generate_practice_questions(
        PracticeGenerationRequest(student_id=student["id"], concept_id=c_hash["id"], question_count=3),
        ai_engine=prac_engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert prac_report.generated_count == 3

    submit_practice_session(
        student["id"],
        c_hash["id"],
        prac_report.questions,
        {0: "O(1)", 1: "O(1)", 2: "O(1)"},
        db_path=settings.database_path,
    )

    updated_profile = build_student_learning_profile(student["id"], db_path=settings.database_path)
    assert updated_profile.total_practice_sessions == 1
    hashing_gap = next(g for g in updated_profile.all_concept_gaps if g.concept_id == c_hash["id"])
    # 0/1 quiz + 3/3 practice = 3/4 (75% -> Improving!)
    assert hashing_gap.accuracy == 75.0
    assert hashing_gap.status == "Improving"
