"""Automated tests for modules/knowledge_gap_detector.py."""

from __future__ import annotations

from pathlib import Path

from database.db import init_db
from database.operations import (
    create_quiz,
    create_quiz_attempt,
    create_student,
    save_concepts,
    save_document,
    save_quiz_questions,
)
from modules.knowledge_gap_detector import (
    analyze_concept_gaps,
    classify_accuracy_status,
    detect_student_knowledge_gaps,
)
from modules.quiz_evaluator import submit_quiz_and_evaluate


def test_classification_boundaries() -> None:
    assert classify_accuracy_status(100.0) == "Strong"
    assert classify_accuracy_status(85.0) == "Strong"
    assert classify_accuracy_status(84.99) == "Improving"
    assert classify_accuracy_status(70.0) == "Improving"
    assert classify_accuracy_status(69.99) == "Needs Revision"
    assert classify_accuracy_status(40.0) == "Needs Revision"
    assert classify_accuracy_status(39.99) == "Critical Gap"
    assert classify_accuracy_status(0.0) == "Critical Gap"


def test_insufficient_data_repeated_mistakes_and_trends() -> None:
    performances = [
        {"concept_id": 1, "concept_name": "Single Question Topic", "total_attempts": 1, "correct_answers": 1, "incorrect_answers": 0, "accuracy": 100.0, "difficulty_label": "Beginner"},
        {"concept_id": 2, "concept_name": "Repeated Mistakes Topic", "total_attempts": 5, "correct_answers": 1, "incorrect_answers": 4, "accuracy": 20.0, "difficulty_label": "Intermediate"},
        {"concept_id": 3, "concept_name": "Improving Topic", "total_attempts": 4, "correct_answers": 3, "incorrect_answers": 1, "accuracy": 75.0, "difficulty_label": "Intermediate"},
        {"concept_id": 4, "concept_name": "Declining Topic", "total_attempts": 4, "correct_answers": 2, "incorrect_answers": 2, "accuracy": 50.0, "difficulty_label": "Advanced"},
    ]
    history = [
        {"concept_id": 1, "concept_name": "Single Question Topic", "is_correct": True, "question_difficulty_label": "Beginner"},
        # 2: repeated trailing mistakes
        {"concept_id": 2, "concept_name": "Repeated Mistakes Topic", "is_correct": True, "question_difficulty_label": "Intermediate"},
        {"concept_id": 2, "concept_name": "Repeated Mistakes Topic", "is_correct": False, "question_difficulty_label": "Intermediate"},
        {"concept_id": 2, "concept_name": "Repeated Mistakes Topic", "is_correct": False, "question_difficulty_label": "Intermediate"},
        {"concept_id": 2, "concept_name": "Repeated Mistakes Topic", "is_correct": False, "question_difficulty_label": "Intermediate"},
        {"concept_id": 2, "concept_name": "Repeated Mistakes Topic", "is_correct": False, "question_difficulty_label": "Intermediate"},
        # 3: improving trend (False then True, True, True)
        {"concept_id": 3, "concept_name": "Improving Topic", "is_correct": False, "question_difficulty_label": "Intermediate"},
        {"concept_id": 3, "concept_name": "Improving Topic", "is_correct": True, "question_difficulty_label": "Intermediate"},
        {"concept_id": 3, "concept_name": "Improving Topic", "is_correct": True, "question_difficulty_label": "Intermediate"},
        {"concept_id": 3, "concept_name": "Improving Topic", "is_correct": True, "question_difficulty_label": "Intermediate"},
        # 4: declining trend (True, True then False, False)
        {"concept_id": 4, "concept_name": "Declining Topic", "is_correct": True, "question_difficulty_label": "Advanced"},
        {"concept_id": 4, "concept_name": "Declining Topic", "is_correct": True, "question_difficulty_label": "Advanced"},
        {"concept_id": 4, "concept_name": "Declining Topic", "is_correct": False, "question_difficulty_label": "Advanced"},
        {"concept_id": 4, "concept_name": "Declining Topic", "is_correct": False, "question_difficulty_label": "Advanced"},
    ]

    gaps = analyze_concept_gaps(performances, history)
    by_id = {g.concept_id: g for g in gaps}

    # 1 question -> never confidently classified
    assert by_id[1].has_sufficient_data is False
    assert by_id[1].confidence_label == "Low"
    assert by_id[1].trend == "insufficient_data"

    # Critical Gap with repeated mistakes
    assert by_id[2].status == "Critical Gap"
    assert by_id[2].repeated_mistakes == 4
    assert by_id[2].consecutive_mistakes == 4
    assert by_id[2].confidence_label == "High"

    # Improving trend
    assert by_id[3].status == "Improving"
    assert by_id[3].trend == "improving"

    # Declining trend
    assert by_id[4].status == "Needs Revision"
    assert by_id[4].trend == "declining"
    assert "declining" in by_id[4].recommended_action.lower()


def test_detect_student_knowledge_gaps_from_sqlite(tmp_path: Path) -> None:
    db_file = tmp_path / "gap_db.db"
    init_db(db_file)
    student = create_student("Gap Student", "gap@biet.edu", db_path=db_file)
    doc = save_document(student["id"], "ds.pdf", page_count=2, db_path=db_file)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {"concept_name": "Stacks", "difficulty": "beginner", "source_pages": [1]},
            {"concept_name": "Graphs", "difficulty": "advanced", "source_pages": [2]},
        ],
        db_path=db_file,
    )
    quiz = create_quiz(student["id"], "DS Quiz", document_id=doc["id"], db_path=db_file)
    qs = save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "Stack ordering?",
                "options": ["LIFO", "FIFO", "Random", "Sorted"],
                "correct_answer": "LIFO",
            },
            {
                "concept_id": concepts[1]["id"],
                "question_text": "BFS data structure?",
                "options": ["Queue", "Stack", "Heap", "Tree"],
                "correct_answer": "Queue",
            },
        ],
        db_path=db_file,
    )
    attempt = create_quiz_attempt(student["id"], quiz["id"], db_path=db_file)
    submit_quiz_and_evaluate(
        attempt["id"],
        {qs[0]["id"]: "LIFO", qs[1]["id"]: "Stack"},
        db_path=db_file,
    )

    gaps = detect_student_knowledge_gaps(student["id"], db_path=db_file)
    assert len(gaps) == 2
    assert gaps[0].concept_name == "Graphs"
    assert gaps[0].status == "Critical Gap"
    assert gaps[1].concept_name == "Stacks"
    assert gaps[1].status == "Strong"
    assert gaps[1].has_sufficient_data is False
