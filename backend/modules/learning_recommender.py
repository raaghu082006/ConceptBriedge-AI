"""Deterministic personalized learning recommendation engine."""

from __future__ import annotations

from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from database.operations import get_student_practice_sessions
from modules.knowledge_gap_detector import ConceptGapAnalysis
from modules.learning_profile import StudentLearningProfile, build_student_learning_profile

RecommendationPriority = Literal["Critical", "High", "Medium", "Low"]
ActionType = Literal[
    "adaptive_explanation",
    "practice_zone",
    "diagnostic_quiz",
    "advance_difficulty",
    "upload_material",
]


class LearningRecommendation(BaseModel):
    """Actionable, deterministically selected study recommendation."""

    title: str
    description: str
    priority: RecommendationPriority
    action_type: ActionType
    concept_id: Optional[int] = None
    concept_name: Optional[str] = None
    rationale: str


def _recommend_for_concept(
    gap: ConceptGapAnalysis,
    practice_count: int,
    latest_practice_acc: Optional[float],
) -> LearningRecommendation:
    if gap.status == "Critical Gap":
        practice_note = (
            f" Recent practice accuracy is {latest_practice_acc:.0f}%."
            if latest_practice_acc is not None
            else ""
        )
        mistake_note = (
            f" ({gap.repeated_mistakes} repeated mistakes)"
            if gap.repeated_mistakes >= 2
            else ""
        )
        return LearningRecommendation(
            title=f"Revise {gap.concept_name} fundamentals",
            description=(
                f"Generate a Beginner or Step-by-Step Adaptive Explanation for {gap.concept_name}, "
                f"then complete a 5-question Practice Zone drill."
            ),
            priority="Critical",
            action_type="adaptive_explanation",
            concept_id=gap.concept_id,
            concept_name=gap.concept_name,
            rationale=(
                f"Classified as Critical Gap with {gap.accuracy:.1f}% accuracy across "
                f"{gap.attempt_count} question(s){mistake_note}.{practice_note}"
            ),
        )

    if gap.status == "Needs Revision":
        if practice_count > 0 and latest_practice_acc is not None and latest_practice_acc >= 75.0:
            desc = (
                f"Great practice progress on {gap.concept_name} ({latest_practice_acc:.0f}%). "
                f"Retake a diagnostic quiz to validate improvement."
            )
            action: ActionType = "diagnostic_quiz"
        else:
            desc = (
                f"Practise {gap.concept_name} in the Practice Zone with 5 targeted questions "
                f"and review supporting PDF evidence."
            )
            action = "practice_zone"
        return LearningRecommendation(
            title=f"Practise {gap.concept_name}",
            description=desc,
            priority="High",
            action_type=action,
            concept_id=gap.concept_id,
            concept_name=gap.concept_name,
            rationale=(
                f"Classified as Needs Revision ({gap.accuracy:.1f}% accuracy, trend: {gap.trend})."
            ),
        )

    if not gap.has_sufficient_data:
        return LearningRecommendation(
            title=f"Verify mastery of {gap.concept_name}",
            description=(
                f"Attempt more diagnostic or practice questions on {gap.concept_name} "
                f"because classification confidence is currently Low ({gap.attempt_count} attempt)."
            ),
            priority="Medium",
            action_type="practice_zone",
            concept_id=gap.concept_id,
            concept_name=gap.concept_name,
            rationale=(
                f"Only {gap.attempt_count} question(s) attempted so far ({gap.accuracy:.1f}% accuracy)."
            ),
        )

    if gap.status == "Improving":
        return LearningRecommendation(
            title=f"Reinforce {gap.concept_name} examples",
            description=(
                f"Review Real-World Examples for {gap.concept_name} and solve 3–5 practice "
                f"questions to reach Strong mastery (85%+)."
            ),
            priority="Medium",
            action_type="practice_zone",
            concept_id=gap.concept_id,
            concept_name=gap.concept_name,
            rationale=(
                f"Currently Improving at {gap.accuracy:.1f}% accuracy across {gap.attempt_count} questions."
            ),
        )

    # Strong
    return LearningRecommendation(
        title=f"Move to advanced {gap.concept_name} questions",
        description=(
            f"Challenge yourself with Advanced difficulty questions on {gap.concept_name} "
            f"or focus study time on weaker concepts."
        ),
        priority="Low",
        action_type="advance_difficulty",
        concept_id=gap.concept_id,
        concept_name=gap.concept_name,
        rationale=(
            f"Strong mastery ({gap.accuracy:.1f}% accuracy, confidence: {gap.confidence_label})."
        ),
    )


def generate_learning_recommendations(
    profile: StudentLearningProfile,
    *,
    practice_sessions: Optional[list[dict]] = None,
    max_recommendations: int = 8,
) -> list[LearningRecommendation]:
    """Generate prioritized, deterministic learning recommendations from a student profile."""
    if not profile.has_history or not profile.all_concept_gaps:
        return [
            LearningRecommendation(
                title="Complete your first diagnostic quiz",
                description=(
                    "Upload study materials, extract concepts with Gemini, and complete a diagnostic quiz "
                    "to unlock personalized knowledge-gap detection and recommendations."
                ),
                priority="Medium",
                action_type="upload_material",
                rationale="No quiz attempts or concept performance records exist yet.",
            )
        ]

    practice_counts: dict[int, int] = {}
    latest_practice_acc: dict[int, float] = {}
    for ps in practice_sessions or []:
        cid = ps.get("concept_id")
        if cid is None:
            continue
        cid_int = int(cid)
        practice_counts[cid_int] = practice_counts.get(cid_int, 0) + 1
        if cid_int not in latest_practice_acc:
            latest_practice_acc[cid_int] = float(ps.get("accuracy", 0.0))

    recommendations = [
        _recommend_for_concept(
            gap,
            practice_counts.get(gap.concept_id, 0),
            latest_practice_acc.get(gap.concept_id),
        )
        for gap in profile.all_concept_gaps
    ]

    priority_rank = {"Critical": 0, "High": 1, "Medium": 2, "Low": 3}
    recommendations.sort(key=lambda r: priority_rank[r.priority])
    return recommendations[:max_recommendations]


def get_recommendations_for_student(
    student_id: int,
    *,
    max_recommendations: int = 8,
    db_path: Optional[Path | str] = None,
) -> list[LearningRecommendation]:
    """Build profile + practice context from SQLite and return deterministic recommendations."""
    profile = build_student_learning_profile(student_id, db_path=db_path)
    practice_sessions = get_student_practice_sessions(student_id, db_path=db_path)
    return generate_learning_recommendations(
        profile,
        practice_sessions=practice_sessions,
        max_recommendations=max_recommendations,
    )
