"""Student learning profile builder from stored quiz, practice, and progress history."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from database.db import RecordNotFoundError
from database.operations import (
    get_quiz,
    get_student,
    get_student_attempts,
    get_student_detailed_concept_performance,
    get_student_practice_sessions,
    get_student_question_history,
)
from modules.knowledge_gap_detector import ConceptGapAnalysis, analyze_concept_gaps


class DifficultyPerformance(BaseModel):
    difficulty: str
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    accuracy: float


class ProgressPoint(BaseModel):
    step: int
    timestamp: str
    activity_type: str
    label: str
    accuracy: float


class StudentLearningProfile(BaseModel):
    """Comprehensive, non-fabricated learner profile built from SQLite history."""

    student_id: int
    student_name: str
    has_history: bool = False
    total_quizzes_attempted: int = 0
    total_questions_answered: int = 0
    total_practice_sessions: int = 0
    overall_accuracy: float = 0.0
    strong_concepts: list[ConceptGapAnalysis] = Field(default_factory=list)
    improving_concepts: list[ConceptGapAnalysis] = Field(default_factory=list)
    weak_concepts: list[ConceptGapAnalysis] = Field(default_factory=list)
    all_concept_gaps: list[ConceptGapAnalysis] = Field(default_factory=list)
    recent_activity: list[dict[str, Any]] = Field(default_factory=list)
    difficulty_performance: list[DifficultyPerformance] = Field(default_factory=list)
    progress_over_time: list[ProgressPoint] = Field(default_factory=list)


def build_student_learning_profile(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> StudentLearningProfile:
    """Construct a student's learning profile strictly from stored database records."""
    student = get_student(student_id, db_path=db_path)
    if student is None:
        raise RecordNotFoundError(f"Student with id={student_id} does not exist.")

    all_attempts = get_student_attempts(student_id, db_path=db_path)
    submitted_attempts = [a for a in all_attempts if a.get("status") == "submitted"]
    question_history = get_student_question_history(student_id, db_path=db_path)
    performances = get_student_detailed_concept_performance(student_id, db_path=db_path)
    practice_sessions = get_student_practice_sessions(student_id, db_path=db_path)

    gap_analyses = analyze_concept_gaps(performances, question_history, practice_sessions)

    strong = [g for g in gap_analyses if g.status == "Strong"]
    improving = [g for g in gap_analyses if g.status == "Improving"]
    weak = [g for g in gap_analyses if g.status in ("Needs Revision", "Critical Gap")]

    # Overall accuracy from submitted quiz attempts (weighted by total_questions)
    total_q_in_attempts = sum(int(a.get("total_questions") or 0) for a in submitted_attempts)
    total_score_in_attempts = sum(int(a.get("score") or 0) for a in submitted_attempts)
    if total_q_in_attempts > 0:
        overall_acc = round((total_score_in_attempts / total_q_in_attempts) * 100.0, 2)
    elif question_history:
        correct_q = sum(1 for row in question_history if row.get("is_correct"))
        overall_acc = round((correct_q / len(question_history)) * 100.0, 2)
    elif performances:
        tot = sum(int(p.get("total_attempts") or 0) for p in performances)
        cor = sum(int(p.get("correct_answers") or 0) for p in performances)
        overall_acc = round((cor / tot) * 100.0, 2) if tot > 0 else 0.0
    else:
        overall_acc = 0.0

    # Difficulty-wise performance from actual answered questions
    diff_buckets: dict[str, dict[str, int]] = defaultdict(
        lambda: {"total": 0, "correct": 0}
    )
    for row in question_history:
        diff_label = str(row.get("question_difficulty_label") or "Intermediate")
        diff_buckets[diff_label]["total"] += 1
        if row.get("is_correct"):
            diff_buckets[diff_label]["correct"] += 1

    difficulty_perf: list[DifficultyPerformance] = []
    for label in ("Beginner", "Intermediate", "Advanced"):
        if label in diff_buckets:
            tot = diff_buckets[label]["total"]
            cor = diff_buckets[label]["correct"]
            inc = tot - cor
            acc = round((cor / tot) * 100.0, 2) if tot > 0 else 0.0
            difficulty_perf.append(
                DifficultyPerformance(
                    difficulty=label,
                    total_questions=tot,
                    correct_answers=cor,
                    incorrect_answers=inc,
                    accuracy=acc,
                )
            )

    # Recent activity & chronological progress points
    quiz_title_cache: dict[int, str] = {}
    activity_events: list[dict[str, Any]] = []

    for att in submitted_attempts:
        qid = int(att["quiz_id"])
        if qid not in quiz_title_cache:
            q_row = get_quiz(qid, db_path=db_path)
            quiz_title_cache[qid] = q_row["title"] if q_row else f"Quiz #{qid}"
        ts = str(att.get("submitted_at") or att.get("started_at") or "")
        activity_events.append(
            {
                "timestamp": ts,
                "activity_type": "Quiz",
                "title": quiz_title_cache[qid],
                "score_text": f"{att['score']}/{att['total_questions']}",
                "accuracy": round(float(att["accuracy"]), 2),
                "sort_key": (ts, 1, int(att["id"])),
            }
        )

    for ps in practice_sessions:
        ts = str(ps.get("created_at") or "")
        activity_events.append(
            {
                "timestamp": ts,
                "activity_type": "Practice",
                "title": f"Practice: {ps['concept_name']}",
                "score_text": f"{ps['correct_answers']}/{ps['total_questions']}",
                "accuracy": round(float(ps["accuracy"]), 2),
                "sort_key": (ts, 2, int(ps["id"])),
            }
        )

    chronological = sorted(activity_events, key=lambda e: e["sort_key"])
    progress_points = [
        ProgressPoint(
            step=idx,
            timestamp=ev["timestamp"],
            activity_type=ev["activity_type"],
            label=ev["title"],
            accuracy=ev["accuracy"],
        )
        for idx, ev in enumerate(chronological, start=1)
    ]

    recent_activity = [
        {k: v for k, v in ev.items() if k != "sort_key"}
        for ev in reversed(chronological[-15:])
    ]

    has_history = bool(submitted_attempts or practice_sessions or gap_analyses)

    return StudentLearningProfile(
        student_id=student_id,
        student_name=str(student["name"]),
        has_history=has_history,
        total_quizzes_attempted=len(submitted_attempts),
        total_questions_answered=len(question_history),
        total_practice_sessions=len(practice_sessions),
        overall_accuracy=overall_acc,
        strong_concepts=strong,
        improving_concepts=improving,
        weak_concepts=weak,
        all_concept_gaps=gap_analyses,
        recent_activity=recent_activity,
        difficulty_performance=difficulty_perf,
        progress_over_time=progress_points,
    )
