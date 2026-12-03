"""Deterministic knowledge gap detection engine for ConceptBridge AI."""

from __future__ import annotations

from collections import defaultdict
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from database.db import RecordNotFoundError
from database.operations import (
    get_student,
    get_student_detailed_concept_performance,
    get_student_practice_sessions,
    get_student_question_history,
)

GapStatus = Literal["Strong", "Improving", "Needs Revision", "Critical Gap"]
ConfidenceLabel = Literal["Low", "Medium", "High"]
TrendLabel = Literal["improving", "declining", "stable", "insufficient_data"]

_STATUS_SORT_ORDER: dict[GapStatus, int] = {
    "Critical Gap": 0,
    "Needs Revision": 1,
    "Improving": 2,
    "Strong": 3,
}


class ConceptGapAnalysis(BaseModel):
    """Structured diagnostic classification for a single concept."""

    concept_id: int
    concept_name: str
    difficulty: str = "Intermediate"
    accuracy: float
    attempt_count: int
    correct_count: int
    incorrect_count: int
    repeated_mistakes: int = 0
    consecutive_mistakes: int = 0
    trend: TrendLabel = "insufficient_data"
    status: GapStatus
    confidence: float = Field(ge=0.0, le=1.0)
    confidence_label: ConfidenceLabel
    has_sufficient_data: bool
    recommended_action: str


def classify_accuracy_status(accuracy: float) -> GapStatus:
    """Apply transparent deterministic accuracy thresholds."""
    if accuracy >= 85.0:
        return "Strong"
    if accuracy >= 70.0:
        return "Improving"
    if accuracy >= 40.0:
        return "Needs Revision"
    return "Critical Gap"


def compute_classification_confidence(
    attempt_count: int,
) -> tuple[float, ConfidenceLabel, bool]:
    """Compute confidence score & sufficiency flag without over-claiming on 1-2 questions."""
    if attempt_count <= 1:
        return 0.30, "Low", False
    if attempt_count == 2:
        return 0.50, "Low", False
    if attempt_count <= 4:
        return 0.72, "Medium", True
    conf = min(0.98, round(0.75 + 0.04 * (attempt_count - 4), 2))
    return conf, "High", True


def _analyze_trend_and_mistakes(
    outcomes: list[bool],
    practice_accuracies: Optional[list[float]] = None,
) -> tuple[TrendLabel, int, int]:
    """Inspect chronological answer booleans + practice accuracy for trends & repeated mistakes."""
    incorrect_total = sum(1 for ok in outcomes if not ok)
    consecutive = 0
    for ok in reversed(outcomes):
        if not ok:
            consecutive += 1
        else:
            break
    repeated_mistakes = max(consecutive, incorrect_total if incorrect_total >= 2 else 0)

    series = [100.0 if ok else 0.0 for ok in outcomes]
    if practice_accuracies:
        series.extend(practice_accuracies)

    if len(series) < 2:
        return "insufficient_data", repeated_mistakes, consecutive

    split_idx = max(1, len(series) // 2)
    earlier = series[:split_idx]
    recent = series[split_idx:]
    if not recent:
        return "insufficient_data", repeated_mistakes, consecutive

    earlier_avg = sum(earlier) / len(earlier)
    recent_avg = sum(recent) / len(recent)
    delta = recent_avg - earlier_avg

    if delta >= 15.0:
        return "improving", repeated_mistakes, consecutive
    if delta <= -15.0:
        return "declining", repeated_mistakes, consecutive
    return "stable", repeated_mistakes, consecutive


def _build_recommended_action(
    *,
    concept_name: str,
    status: GapStatus,
    has_sufficient_data: bool,
    difficulty: str,
    trend: TrendLabel,
    repeated_mistakes: int,
) -> str:
    if not has_sufficient_data:
        return (
            f"Attempt 2–3 more diagnostic or practice questions on {concept_name} "
            f"to establish reliable mastery confidence."
        )
    if status == "Critical Gap":
        extra = (
            f" ({repeated_mistakes} repeated mistakes detected)"
            if repeated_mistakes >= 2
            else ""
        )
        return (
            f"Revise {concept_name} fundamentals with an Adaptive Explanation "
            f"(Beginner / Step-by-Step){extra} and complete targeted practice."
        )
    if status == "Needs Revision":
        if trend == "declining":
            return (
                f"Performance on {concept_name} is declining; review core examples and "
                f"complete a 5-question practice set."
            )
        return f"Practise {concept_name} with targeted questions and review missed explanations."
    if status == "Improving":
        return (
            f"Continue practicing {concept_name} to solidify understanding and push accuracy above 85%."
        )
    # Strong
    if difficulty == "Beginner":
        return f"Move to Intermediate or Advanced {concept_name} questions to deepen mastery."
    if trend == "declining":
        return f"Do a quick refresher on {concept_name} to maintain strong accuracy."
    return f"Maintain mastery of {concept_name} and progress to advanced applications."


def analyze_concept_gaps(
    concept_performances: list[dict[str, Any]],
    question_history: list[dict[str, Any]],
    practice_sessions: Optional[list[dict[str, Any]]] = None,
) -> list[ConceptGapAnalysis]:
    """Deterministically classify concepts from performance summaries and question history."""
    outcomes_by_concept: dict[int, list[bool]] = defaultdict(list)
    meta_by_concept: dict[int, dict[str, str]] = {}

    for row in question_history:
        cid = row.get("concept_id")
        if cid is None:
            continue
        cid_int = int(cid)
        outcomes_by_concept[cid_int].append(bool(row.get("is_correct")))
        meta_by_concept[cid_int] = {
            "concept_name": str(row.get("concept_name") or f"Concept #{cid_int}"),
            "difficulty": str(
                row.get("question_difficulty_label")
                or row.get("concept_difficulty")
                or "Intermediate"
            ),
        }

    practice_by_concept: dict[int, list[float]] = defaultdict(list)
    for ps in practice_sessions or []:
        cid = ps.get("concept_id")
        if cid is not None:
            practice_by_concept[int(cid)].append(float(ps.get("accuracy", 0.0)))

    perf_by_concept: dict[int, dict[str, Any]] = {}
    for perf in concept_performances:
        cid = int(perf["concept_id"])
        perf_by_concept[cid] = perf
        if cid not in meta_by_concept:
            meta_by_concept[cid] = {
                "concept_name": str(perf.get("concept_name") or f"Concept #{cid}"),
                "difficulty": str(
                    perf.get("difficulty_label")
                    or perf.get("concept_difficulty")
                    or "Intermediate"
                ),
            }

    all_concept_ids = sorted(set(perf_by_concept.keys()) | set(outcomes_by_concept.keys()))
    analyses: list[ConceptGapAnalysis] = []

    for cid in all_concept_ids:
        perf = perf_by_concept.get(cid)
        outcomes = outcomes_by_concept.get(cid, [])

        if perf is not None and int(perf.get("total_attempts", 0)) > 0:
            attempt_count = int(perf["total_attempts"])
            correct_count = int(perf["correct_answers"])
            incorrect_count = int(perf["incorrect_answers"])
            accuracy = round(float(perf["accuracy"]), 2)
        elif outcomes:
            attempt_count = len(outcomes)
            correct_count = sum(1 for ok in outcomes if ok)
            incorrect_count = attempt_count - correct_count
            accuracy = round((correct_count / attempt_count) * 100.0, 2)
        else:
            continue

        meta = meta_by_concept.get(
            cid, {"concept_name": f"Concept #{cid}", "difficulty": "Intermediate"}
        )
        concept_name = meta["concept_name"]
        difficulty = meta["difficulty"]

        status = classify_accuracy_status(accuracy)
        confidence, confidence_label, has_sufficient_data = compute_classification_confidence(
            attempt_count
        )
        # Practice sessions ordered newest-first in DB; reverse for chronological trend
        practice_chronological = list(reversed(practice_by_concept.get(cid, [])))
        trend, repeated_mistakes, consecutive_mistakes = _analyze_trend_and_mistakes(
            outcomes, practice_accuracies=practice_chronological
        )
        # If no question history (e.g. direct concept_performance updates), still surface mistake count
        if not outcomes and incorrect_count >= 2:
            repeated_mistakes = incorrect_count

        recommended_action = _build_recommended_action(
            concept_name=concept_name,
            status=status,
            has_sufficient_data=has_sufficient_data,
            difficulty=difficulty,
            trend=trend,
            repeated_mistakes=repeated_mistakes,
        )

        analyses.append(
            ConceptGapAnalysis(
                concept_id=cid,
                concept_name=concept_name,
                difficulty=difficulty,
                accuracy=accuracy,
                attempt_count=attempt_count,
                correct_count=correct_count,
                incorrect_count=incorrect_count,
                repeated_mistakes=repeated_mistakes,
                consecutive_mistakes=consecutive_mistakes,
                trend=trend,
                status=status,
                confidence=confidence,
                confidence_label=confidence_label,
                has_sufficient_data=has_sufficient_data,
                recommended_action=recommended_action,
            )
        )

    analyses.sort(
        key=lambda a: (
            _STATUS_SORT_ORDER[a.status],
            a.accuracy,
            -a.attempt_count,
            a.concept_name.lower(),
        )
    )
    return analyses


def detect_student_knowledge_gaps(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> list[ConceptGapAnalysis]:
    """Load student performance & attempt history from SQLite and classify concept gaps."""
    student = get_student(student_id, db_path=db_path)
    if student is None:
        raise RecordNotFoundError(f"Student with id={student_id} does not exist.")

    performances = get_student_detailed_concept_performance(student_id, db_path=db_path)
    history = get_student_question_history(student_id, db_path=db_path)
    practice_sessions = get_student_practice_sessions(student_id, db_path=db_path)

    return analyze_concept_gaps(performances, history, practice_sessions)
