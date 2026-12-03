"""Deterministic quiz evaluation, concept-wise scoring, and attempt persistence."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Optional

from pydantic import BaseModel, Field

from database.db import RecordNotFoundError
from database.operations import (
    get_attempt_answers,
    get_quiz_attempt,
    get_quiz_with_questions,
    submit_quiz_evaluation_atomic,
)
from utils.logger import log_event


class QuestionFeedback(BaseModel):
    question_id: int
    question_text: str
    options: list[str]
    selected_answer: str
    correct_answer: str
    is_correct: bool
    explanation: str
    difficulty: str
    concept_id: Optional[int] = None
    concept_name: str = "General"
    source_pages: list[int] = Field(default_factory=list)
    source_reference: Optional[str] = None
    source_evidence: list[str] = Field(default_factory=list)


class ConceptPerformanceSummary(BaseModel):
    concept_id: Optional[int] = None
    concept_name: str
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    accuracy: float
    needs_revision: bool


class QuizEvaluationResult(BaseModel):
    attempt_id: Optional[int] = None
    quiz_id: Optional[int] = None
    quiz_title: str = ""
    difficulty: str = "Intermediate"
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    score_percentage: float
    question_feedback: list[QuestionFeedback] = Field(default_factory=list)
    concept_performance: list[ConceptPerformanceSummary] = Field(default_factory=list)
    areas_requiring_revision: list[ConceptPerformanceSummary] = Field(default_factory=list)
    submitted_at: Optional[str] = None


def evaluate_quiz_answers(
    questions: list[dict[str, Any]],
    selected_answers: dict[int, str],
    *,
    quiz_title: str = "",
    quiz_difficulty: str = "Intermediate",
    revision_threshold: float = 70.0,
) -> QuizEvaluationResult:
    """Deterministically evaluate student answers against stored question answer keys."""
    if not questions:
        raise ValueError("Cannot evaluate a quiz with zero questions.")

    feedback_list: list[QuestionFeedback] = []
    concept_buckets: dict[tuple[Optional[int], str], dict[str, int]] = defaultdict(
        lambda: {"total": 0, "correct": 0, "incorrect": 0}
    )

    correct_total = 0
    for q in questions:
        qid = int(q["id"])
        correct_answer = str(q["correct_answer"]).strip()
        selected = str(selected_answers.get(qid, "")).strip()
        is_correct = bool(selected) and (selected == correct_answer)
        if is_correct:
            correct_total += 1

        concept_id = q.get("concept_id")
        concept_name = str(q.get("concept_name") or "General Concept")
        diff_label = str(q.get("difficulty_label") or q.get("difficulty") or "Intermediate")

        feedback_list.append(
            QuestionFeedback(
                question_id=qid,
                question_text=str(q["question_text"]),
                options=list(q.get("options") or []),
                selected_answer=selected,
                correct_answer=correct_answer,
                is_correct=is_correct,
                explanation=str(q.get("explanation") or "No explanation provided."),
                difficulty=diff_label,
                concept_id=concept_id,
                concept_name=concept_name,
                source_pages=list(q.get("source_pages") or []),
                source_reference=q.get("source_reference"),
                source_evidence=list(q.get("source_evidence") or []),
            )
        )

        bucket = concept_buckets[(concept_id, concept_name)]
        bucket["total"] += 1
        if is_correct:
            bucket["correct"] += 1
        else:
            bucket["incorrect"] += 1

    total_q = len(questions)
    incorrect_total = total_q - correct_total
    score_pct = round((correct_total / total_q) * 100.0, 2) if total_q > 0 else 0.0

    concept_summaries: list[ConceptPerformanceSummary] = []
    for (cid, cname), counts in concept_buckets.items():
        c_total = counts["total"]
        c_correct = counts["correct"]
        c_incorrect = counts["incorrect"]
        c_acc = round((c_correct / c_total) * 100.0, 2) if c_total > 0 else 0.0
        concept_summaries.append(
            ConceptPerformanceSummary(
                concept_id=cid,
                concept_name=cname,
                total_questions=c_total,
                correct_answers=c_correct,
                incorrect_answers=c_incorrect,
                accuracy=c_acc,
                needs_revision=c_acc < revision_threshold,
            )
        )

    revision_areas = sorted(
        [c for c in concept_summaries if c.needs_revision],
        key=lambda c: (c.accuracy, c.concept_name),
    )

    return QuizEvaluationResult(
        quiz_title=quiz_title,
        difficulty=quiz_difficulty,
        total_questions=total_q,
        correct_answers=correct_total,
        incorrect_answers=incorrect_total,
        score_percentage=score_pct,
        question_feedback=feedback_list,
        concept_performance=concept_summaries,
        areas_requiring_revision=revision_areas,
    )


def submit_quiz_and_evaluate(
    attempt_id: int,
    selected_answers: dict[int, str],
    *,
    revision_threshold: float = 70.0,
    db_path: Optional[Path | str] = None,
) -> QuizEvaluationResult:
    """Evaluate a quiz attempt deterministically and persist answers, scores, and concept performance."""
    attempt = get_quiz_attempt(attempt_id, db_path=db_path)
    if attempt is None:
        raise RecordNotFoundError(f"Quiz attempt id={attempt_id} does not exist.")

    quiz_id = int(attempt["quiz_id"])
    quiz_data = get_quiz_with_questions(quiz_id, include_answers=True, db_path=db_path)
    if quiz_data is None:
        raise RecordNotFoundError(f"Quiz id={quiz_id} does not exist.")

    evaluation = evaluate_quiz_answers(
        quiz_data["questions"],
        selected_answers,
        quiz_title=str(quiz_data["title"]),
        quiz_difficulty=str(quiz_data.get("difficulty_label") or quiz_data["difficulty"]),
        revision_threshold=revision_threshold,
    )

    evaluated_answers_payload = [
        {
            "question_id": fb.question_id,
            "selected_answer": fb.selected_answer,
            "is_correct": fb.is_correct,
        }
        for fb in evaluation.question_feedback
    ]
    concept_updates_payload = [
        {
            "concept_id": c.concept_id,
            "total_questions": c.total_questions,
            "correct_answers": c.correct_answers,
            "incorrect_answers": c.incorrect_answers,
            "accuracy": c.accuracy,
        }
        for c in evaluation.concept_performance
        if c.concept_id is not None
    ]

    submitted_attempt = submit_quiz_evaluation_atomic(
        attempt_id,
        evaluated_answers_payload,
        score=evaluation.correct_answers,
        total_questions=evaluation.total_questions,
        accuracy=evaluation.score_percentage,
        concept_updates=concept_updates_payload,
        db_path=db_path,
    )

    evaluation.attempt_id = attempt_id
    evaluation.quiz_id = quiz_id
    evaluation.submitted_at = submitted_attempt.get("submitted_at")

    log_event(
        f"Evaluated quiz attempt_id={attempt_id}, quiz_id={quiz_id}: "
        f"score={evaluation.correct_answers}/{evaluation.total_questions} ({evaluation.score_percentage}%)",
        logger_name="quiz_evaluator",
    )
    return evaluation


def get_attempt_evaluation_results(
    attempt_id: int,
    *,
    revision_threshold: float = 70.0,
    db_path: Optional[Path | str] = None,
) -> Optional[QuizEvaluationResult]:
    """Reconstruct evaluation results from a stored quiz attempt in SQLite."""
    attempt = get_quiz_attempt(attempt_id, db_path=db_path)
    if attempt is None:
        return None

    quiz_id = int(attempt["quiz_id"])
    quiz_data = get_quiz_with_questions(quiz_id, include_answers=True, db_path=db_path)
    if quiz_data is None:
        return None

    stored_answers = get_attempt_answers(attempt_id, db_path=db_path)
    selected_map = {
        int(a["question_id"]): str(a["selected_answer"]) for a in stored_answers
    }

    evaluation = evaluate_quiz_answers(
        quiz_data["questions"],
        selected_map,
        quiz_title=str(quiz_data["title"]),
        quiz_difficulty=str(quiz_data.get("difficulty_label") or quiz_data["difficulty"]),
        revision_threshold=revision_threshold,
    )
    evaluation.attempt_id = attempt_id
    evaluation.quiz_id = quiz_id
    evaluation.submitted_at = attempt.get("submitted_at")
    return evaluation
