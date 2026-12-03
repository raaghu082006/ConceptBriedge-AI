"""Deterministic personalized study planner with optional Gemini wording polish."""

from __future__ import annotations

from datetime import date, timedelta
import json
import logging
import math
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from database.operations import (
    get_active_study_plan,
    get_student,
    get_student_concepts,
    get_student_practice_sessions,
    get_student_study_plans,
    save_generated_study_plan_atomic,
)
from modules.ai_engine import AIEngineError, GeminiAIEngine
from modules.knowledge_gap_detector import ConceptGapAnalysis, detect_student_knowledge_gaps
from modules.learning_profile import StudentLearningProfile, build_student_learning_profile
from utils.logger import log_event, redact_sensitive_data

DAILY_MINUTE_OPTIONS: tuple[int, ...] = (15, 30, 45, 60, 90)
DURATION_DAY_OPTIONS: tuple[int, ...] = (7, 14, 30)
INTENSITY_OPTIONS: tuple[str, ...] = ("Light", "Balanced", "Intensive")
WEEKDAY_NAMES: tuple[str, ...] = ("Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun")

_DIFFICULTY_ORDER = {"Beginner": 0, "Intermediate": 1, "Advanced": 2}
_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "study_plan_personalization.txt"

IntensityType = Literal["Light", "Balanced", "Intensive"]
PriorityType = Literal["critical", "high", "medium", "low"]
ActivityType = Literal[
    "concept_review",
    "adaptive_explanation",
    "practice_drill",
    "quiz_check",
    "revision",
    "progress_review",
    "starter_study",
    "study",
]


class StudyPlannerError(Exception):
    """Raised when study plan validation or generation fails."""


class NoConceptsForPlanError(StudyPlannerError):
    """Raised when a student has no extracted concepts available to schedule."""


class StudyPlanRequest(BaseModel):
    """Validated user configuration for generating a personalized study plan."""

    student_id: int = Field(gt=0)
    daily_minutes: int = Field(default=30, ge=10, le=240)
    duration_days: int = Field(default=7, ge=1, le=60)
    intensity: IntensityType = "Balanced"
    preferred_days: list[str] = Field(default_factory=list)
    start_date: Optional[date] = None
    use_ai_personalization: bool = False
    title: Optional[str] = None

    @field_validator("preferred_days")
    @classmethod
    def _validate_preferred_days(cls, value: list[str]) -> list[str]:
        cleaned: list[str] = []
        seen: set[str] = set()
        for day in value:
            normalized = day.strip()[:3].title()
            if normalized not in WEEKDAY_NAMES:
                raise ValueError(
                    f"Invalid preferred day {day!r}. Expected one of {WEEKDAY_NAMES}."
                )
            if normalized not in seen:
                seen.add(normalized)
                cleaned.append(normalized)
        return cleaned

    @field_validator("start_date")
    @classmethod
    def _validate_start_date(cls, value: Optional[date]) -> Optional[date]:
        if value is not None and value < date.today():
            raise ValueError("start_date cannot be in the past.")
        return value


class ConceptPlanScore(BaseModel):
    """Transparent deterministic priority score explaining why a concept was ranked."""

    concept_id: int
    concept_name: str
    priority_score: float
    priority_label: PriorityType
    gap_status: str
    accuracy: Optional[float] = None
    attempt_count: int = 0
    repeated_mistakes: int = 0
    consecutive_mistakes: int = 0
    trend: str = "no_data"
    confidence: float = 0.0
    difficulty_label: str = "Intermediate"
    reason: str


class PlannedStudyActivity(BaseModel):
    """Single scheduled study activity tied cleanly to a date and minute budget."""

    concept_id: Optional[int] = None
    concept_name: Optional[str] = None
    activity_title: str
    activity_type: ActivityType
    description: str
    priority: PriorityType
    estimated_minutes: int = Field(gt=0)
    scheduled_date: str
    day_index: int = Field(ge=1)
    sort_order: int = Field(ge=0)
    recommended_resource: str
    recommendation_reason: str
    completion_status: Literal["pending", "in_progress", "completed", "skipped"] = "pending"


class GeneratedStudyPlan(BaseModel):
    """Complete generated study plan including priority ranking and daily schedule."""

    plan_id: Optional[int] = None
    student_id: int
    title: str
    description: str
    status: Literal["active", "completed", "archived"] = "active"
    daily_minutes: int
    duration_days: int
    intensity: IntensityType
    preferred_days: list[str] = Field(default_factory=list)
    start_date: str
    end_date: str
    is_starter_plan: bool
    has_quiz_history: bool
    ai_personalized: bool = False
    ai_guidance: Optional[str] = None
    ai_fallback_note: Optional[str] = None
    concept_priorities: list[ConceptPlanScore]
    activities: list[PlannedStudyActivity]


class _AIActivityRewrite(BaseModel):
    sort_order: int = Field(ge=0)
    activity_title: str = Field(min_length=3, max_length=120)
    description: str = Field(min_length=5, max_length=360)


class _AIPersonalizationResponse(BaseModel):
    plan_summary: str = Field(min_length=5, max_length=500)
    activity_rewrites: list[_AIActivityRewrite] = Field(default_factory=list)


def _priority_tier_score(
    gap: Optional[ConceptGapAnalysis],
    concept: dict[str, Any],
    *,
    has_quiz_history: bool,
) -> ConceptPlanScore:
    """Compute transparent deterministic priority score for a single concept."""
    cid = int(concept["id"])
    cname = str(concept["concept_name"])
    difficulty = str(concept.get("difficulty_label") or "Intermediate")
    importance = float(concept.get("importance_score") or 0.5)

    if not has_quiz_history or gap is None:
        if not has_quiz_history:
            # Starter plan: rank foundational concepts first without inventing gaps.
            diff_bonus = (2 - _DIFFICULTY_ORDER.get(difficulty, 1)) * 25.0
            score = round(200.0 + diff_bonus + (importance * 10.0), 2)
            return ConceptPlanScore(
                concept_id=cid,
                concept_name=cname,
                priority_score=score,
                priority_label="medium",
                gap_status="Not Assessed",
                accuracy=None,
                attempt_count=0,
                repeated_mistakes=0,
                consecutive_mistakes=0,
                trend="no_data",
                confidence=0.0,
                difficulty_label=difficulty,
                reason=(
                    f"Starter study sequence ({difficulty} concept; no quiz attempts yet)."
                ),
            )

        # Student has quiz history overall, but this concept hasn't been quizzed yet.
        score = round(450.0 + (importance * 10.0), 2)
        return ConceptPlanScore(
            concept_id=cid,
            concept_name=cname,
            priority_score=score,
            priority_label="medium",
            gap_status="Not Assessed",
            accuracy=None,
            attempt_count=0,
            repeated_mistakes=0,
            consecutive_mistakes=0,
            trend="no_data",
            confidence=0.0,
            difficulty_label=difficulty,
            reason="Not yet assessed in a quiz; scheduled for baseline study and check.",
        )

    tier_base = {
        "Critical Gap": 1000.0,
        "Needs Revision": 700.0,
        "Improving": 300.0,
        "Strong": 100.0,
    }.get(gap.status, 300.0)

    mistake_bonus = min(gap.repeated_mistakes, 10) * 18.0 + min(gap.consecutive_mistakes, 5) * 12.0
    deficit_bonus = (100.0 - gap.accuracy) * 0.8
    trend_bonus = 35.0 if gap.trend == "declining" else (-10.0 if gap.trend == "improving" else 0.0)
    confidence_bonus = 10.0 if not gap.has_sufficient_data else 0.0
    score = round(tier_base + mistake_bonus + deficit_bonus + trend_bonus + confidence_bonus + importance * 5.0, 2)

    priority_label: PriorityType = {
        "Critical Gap": "critical",
        "Needs Revision": "high",
        "Improving": "medium",
        "Strong": "low",
    }.get(gap.status, "medium")

    reason_parts = [f"{gap.status} ({gap.accuracy:.0f}% accuracy across {gap.attempt_count} Qs)"]
    if gap.repeated_mistakes > 0:
        reason_parts.append(f"{gap.repeated_mistakes} repeated mistake(s)")
    if gap.trend == "declining":
        reason_parts.append("declining accuracy trend")
    elif gap.trend == "improving":
        reason_parts.append("improving trend")
    if not gap.has_sufficient_data:
        reason_parts.append("low attempt confidence")

    return ConceptPlanScore(
        concept_id=cid,
        concept_name=cname,
        priority_score=score,
        priority_label=priority_label,
        gap_status=gap.status,
        accuracy=gap.accuracy,
        attempt_count=gap.attempt_count,
        repeated_mistakes=gap.repeated_mistakes,
        consecutive_mistakes=gap.consecutive_mistakes,
        trend=gap.trend,
        confidence=gap.confidence,
        difficulty_label=difficulty,
        reason="; ".join(reason_parts) + ".",
    )


def score_concepts_for_study_plan(
    concepts: list[dict[str, Any]],
    gaps: list[ConceptGapAnalysis],
    *,
    has_quiz_history: bool,
) -> list[ConceptPlanScore]:
    """Deterministically rank all extracted concepts for study scheduling."""
    gap_by_cid = {g.concept_id: g for g in gaps}
    scores = [
        _priority_tier_score(
            gap_by_cid.get(int(c["id"])),
            c,
            has_quiz_history=has_quiz_history,
        )
        for c in concepts
    ]
    scores.sort(key=lambda s: (-s.priority_score, s.concept_name.lower(), s.concept_id))
    return scores


def _build_study_dates(
    start_date: date,
    duration_days: int,
    preferred_days: list[str],
) -> list[date]:
    """Build ordered non-past scheduled study dates respecting preferred weekdays."""
    window_dates = [start_date + timedelta(days=offset) for offset in range(duration_days)]
    if not preferred_days:
        return window_dates

    preferred_set = set(preferred_days)
    filtered = [d for d in window_dates if WEEKDAY_NAMES[d.weekday()] in preferred_set]
    if filtered:
        return filtered

    # If a short duration (e.g., 1-2 days) misses all preferred weekdays, advance up to 7 days
    # to find the nearest preferred weekday without violating the preferred-days choice.
    cursor = start_date
    for _ in range(7):
        if WEEKDAY_NAMES[cursor.weekday()] in preferred_set:
            return [cursor]
        cursor += timedelta(days=1)
    return window_dates


def _intensity_settings(daily_minutes: int, intensity: IntensityType) -> tuple[int, int, int]:
    """Return (target_daily_minutes, max_activities_per_day, max_block_minutes)."""
    if intensity == "Light":
        target = min(daily_minutes, max(15 if daily_minutes >= 15 else daily_minutes, int(round(daily_minutes * 0.75))))
        return target, 2, min(20, target)
    if intensity == "Intensive":
        return daily_minutes, 4, min(35, daily_minutes)
    return daily_minutes, 3, min(25, daily_minutes)


def _cap_minutes(desired: int, daily_budget: int, max_block: int) -> int:
    """Bound an activity duration strictly within the configured daily study budget."""
    capped = min(desired, daily_budget, max_block)
    return max(5 if daily_budget >= 5 else daily_budget, capped)


def _build_activity_templates(
    ranked_concepts: list[ConceptPlanScore],
    *,
    is_starter_plan: bool,
    daily_minutes: int,
    intensity: IntensityType,
    total_study_days: int,
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Create deterministic core study tasks and spaced revision tasks."""
    target_daily, _, max_block = _intensity_settings(daily_minutes, intensity)
    total_budget = total_study_days * target_daily
    compact_mode = total_budget <= 120 and len(ranked_concepts) >= 3
    core_tasks: list[dict[str, Any]] = []
    revision_tasks: list[dict[str, Any]] = []

    for idx, score in enumerate(ranked_concepts):
        cname = score.concept_name
        cid = score.concept_id

        if is_starter_plan:
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Explore Core Concept: {cname}",
                    "activity_type": "starter_study",
                    "description": (
                        f"Review the extracted definition, source evidence, and an adaptive explanation for {cname}."
                    ),
                    "priority": "medium",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Adaptive Explanation",
                    "recommendation_reason": score.reason,
                    "min_day_idx": 0,
                    "concept_rank": idx,
                }
            )
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Starter Diagnostic Check: {cname}",
                    "activity_type": "quiz_check",
                    "description": (
                        f"Generate or take a short beginner quiz covering {cname} to establish your baseline accuracy."
                    ),
                    "priority": "medium",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Quiz Generator",
                    "recommendation_reason": "Establishes initial diagnostic accuracy without assuming gaps.",
                    "min_day_idx": min(1, max(0, total_study_days - 1)),
                    "concept_rank": idx,
                }
            )
            if intensity in ("Balanced", "Intensive") and total_study_days >= 3:
                revision_tasks.append(
                    {
                        "concept_id": cid,
                        "concept_name": cname,
                        "activity_title": f"Spaced Recap: {cname}",
                        "activity_type": "revision",
                        "description": (
                            f"Revisit key source points for {cname} to strengthen long-term retention."
                        ),
                        "priority": "low",
                        "estimated_minutes": _cap_minutes(10, daily_minutes, max_block),
                        "recommended_resource": "Concept Analysis",
                        "recommendation_reason": "Spaced starter reinforcement.",
                        "min_day_idx": min(total_study_days - 1, max(2, idx + 2)),
                        "concept_rank": idx,
                    }
                )
            continue

        if score.gap_status == "Critical Gap":
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Guided Re-Learning: {cname}",
                    "activity_type": "adaptive_explanation",
                    "description": (
                        f"Use a step-by-step adaptive explanation for {cname} to clear recurring misconceptions."
                    ),
                    "priority": "critical",
                    "estimated_minutes": _cap_minutes(15 if compact_mode else 20, daily_minutes, max_block),
                    "recommended_resource": "Adaptive Explanation",
                    "recommendation_reason": score.reason,
                    "min_day_idx": 0,
                    "concept_rank": idx,
                }
            )
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Remedial Practice Drill: {cname}",
                    "activity_type": "practice_drill",
                    "description": (
                        f"Complete a targeted practice drill on {cname} and carefully review explanations for missed items."
                    ),
                    "priority": "critical",
                    "estimated_minutes": _cap_minutes(
                        10 if compact_mode else (20 if intensity == "Intensive" else 15),
                        daily_minutes,
                        max_block,
                    ),
                    "recommended_resource": "Practice Zone",
                    "recommendation_reason": score.reason,
                    "min_day_idx": 0,
                    "concept_rank": idx,
                }
            )
            revision_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Spaced Follow-Up Revision: {cname}",
                    "activity_type": "revision",
                    "description": (
                        f"Retest {cname} after a spacing interval to verify mistakes no longer repeat."
                    ),
                    "priority": "high",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Practice Zone",
                    "recommendation_reason": f"Spaced follow-up for Critical Gap ({score.accuracy:.0f}% accuracy).",
                    "min_day_idx": min(max(0, total_study_days - 1), 2),
                    "concept_rank": idx,
                }
            )
            if intensity == "Intensive" and total_study_days >= 5:
                revision_tasks.append(
                    {
                        "concept_id": cid,
                        "concept_name": cname,
                        "activity_title": f"Second Consolidation Check: {cname}",
                        "activity_type": "quiz_check",
                        "description": (
                            f"Take a mixed-difficulty check on {cname} to confirm durable mastery."
                        ),
                        "priority": "high",
                        "estimated_minutes": _cap_minutes(15, daily_minutes, max_block),
                        "recommended_resource": "Quiz Generator",
                        "recommendation_reason": "Intensive second spaced verification for Critical Gap.",
                        "min_day_idx": min(max(0, total_study_days - 1), 4),
                        "concept_rank": idx,
                    }
                )
        elif score.gap_status == "Needs Revision":
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Targeted Review: {cname}",
                    "activity_type": "concept_review",
                    "description": (
                        f"Review weak sub-points in {cname} using an Adaptive Explanation before practicing."
                    ),
                    "priority": "high",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Adaptive Explanation",
                    "recommendation_reason": score.reason,
                    "min_day_idx": 0,
                    "concept_rank": idx,
                }
            )
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Focused Practice Set: {cname}",
                    "activity_type": "practice_drill",
                    "description": (
                        f"Practice intermediate questions for {cname} in Practice Zone to lift accuracy above 80%."
                    ),
                    "priority": "high",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Practice Zone",
                    "recommendation_reason": score.reason,
                    "min_day_idx": 0,
                    "concept_rank": idx,
                }
            )
            revision_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Spaced Recall Check: {cname}",
                    "activity_type": "revision",
                    "description": (
                        f"Verify retention on {cname} with a brief spaced recall quiz."
                    ),
                    "priority": "medium",
                    "estimated_minutes": _cap_minutes(10, daily_minutes, max_block),
                    "recommended_resource": "Quiz Generator",
                    "recommendation_reason": f"Spaced revision for Needs Revision concept ({score.accuracy:.0f}%).",
                    "min_day_idx": min(max(0, total_study_days - 1), 2),
                    "concept_rank": idx,
                }
            )
        elif score.gap_status == "Not Assessed":
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Baseline Concept Study: {cname}",
                    "activity_type": "concept_review",
                    "description": (
                        f"Study key definitions and source evidence for {cname}, then run a quick check."
                    ),
                    "priority": "medium",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Adaptive Explanation",
                    "recommendation_reason": score.reason,
                    "min_day_idx": 0,
                    "concept_rank": idx,
                }
            )
        elif score.gap_status == "Improving":
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Consolidation Practice: {cname}",
                    "activity_type": "practice_drill",
                    "description": (
                        f"Complete a short practice set on {cname} to push mastery into the Strong tier."
                    ),
                    "priority": "medium",
                    "estimated_minutes": _cap_minutes(10 if compact_mode else 15, daily_minutes, max_block),
                    "recommended_resource": "Practice Zone",
                    "recommendation_reason": score.reason,
                    "min_day_idx": min(1, max(0, total_study_days - 1)),
                    "concept_rank": idx,
                }
            )
        else:  # Strong
            core_tasks.append(
                {
                    "concept_id": cid,
                    "concept_name": cname,
                    "activity_title": f"Advanced Challenge: {cname}",
                    "activity_type": "practice_drill",
                    "description": (
                        f"Maintain mastery of {cname} with a light advanced-level practice check."
                    ),
                    "priority": "low",
                    "estimated_minutes": _cap_minutes(10, daily_minutes, max_block),
                    "recommended_resource": "Practice Zone",
                    "recommendation_reason": score.reason,
                    "min_day_idx": min(2, max(0, total_study_days - 1)),
                    "concept_rank": idx,
                }
            )

    return core_tasks, revision_tasks


def _schedule_tasks_across_days(
    study_dates: list[date],
    core_tasks: list[dict[str, Any]],
    revision_tasks: list[dict[str, Any]],
    *,
    daily_minutes: int,
    intensity: IntensityType,
    is_starter_plan: bool,
) -> list[PlannedStudyActivity]:
    """Pack prioritized study tasks and revision checkpoints within daily minute budgets."""
    target_daily, max_per_day, max_block = _intensity_settings(daily_minutes, intensity)
    num_days = len(study_dates)
    used_minutes = [0] * num_days
    day_buckets: list[list[dict[str, Any]]] = [[] for _ in range(num_days)]

    # Reserve periodic / final progress review checkpoints early so they are never starved
    # out of tight daily budgets while strictly keeping every day <= daily_minutes.
    review_indices: list[int] = []
    if num_days >= 5:
        review_indices.append(num_days // 2)
    if num_days >= 2:
        review_indices.append(num_days - 1)
    elif num_days == 1:
        review_indices.append(0)

    reserved_reviews: dict[int, dict[str, Any]] = {}
    for r_idx in review_indices:
        review_mins = _cap_minutes(10 if daily_minutes >= 20 else 5, daily_minutes, max_block)
        if used_minutes[r_idx] + review_mins <= daily_minutes:
            reserved_reviews[r_idx] = {
                "concept_id": None,
                "concept_name": None,
                "activity_title": (
                    "Learning Progress Review & Next-Quiz Readiness"
                    if r_idx == num_days - 1
                    else "Mid-Plan Progress Checkpoint"
                ),
                "activity_type": "progress_review",
                "description": (
                    "Check updated mastery trends on the Learning Dashboard and verify readiness for your next diagnostic quiz."
                    if not is_starter_plan
                    else "Review completed starter lessons and launch a diagnostic quiz to unlock personalized gap detection."
                ),
                "priority": "medium",
                "estimated_minutes": review_mins,
                "recommended_resource": "Learning Dashboard",
                "recommendation_reason": "Scheduled periodic mastery and readiness check.",
            }
            used_minutes[r_idx] += review_mins

    def _can_place(d_idx: int, task: dict[str, Any], *, allow_full_cap: bool = False) -> bool:
        cap = daily_minutes if allow_full_cap else target_daily
        max_items = max_per_day + (1 if allow_full_cap and intensity == "Intensive" else 0)
        reserved_count = 1 if d_idx in reserved_reviews else 0
        if len(day_buckets[d_idx]) + reserved_count >= max_items + reserved_count:
            return False
        if used_minutes[d_idx] + task["estimated_minutes"] > cap:
            return False
        same_concept_same_type = any(
            existing.get("concept_id") == task.get("concept_id")
            and existing.get("activity_type") == task.get("activity_type")
            for existing in day_buckets[d_idx]
        )
        return not same_concept_same_type

    def _place_task(task: dict[str, Any], start_idx: int) -> bool:
        for d_idx in range(start_idx, num_days):
            if _can_place(d_idx, task, allow_full_cap=False):
                day_buckets[d_idx].append(task)
                used_minutes[d_idx] += task["estimated_minutes"]
                return True
        for d_idx in range(start_idx, num_days):
            if _can_place(d_idx, task, allow_full_cap=True):
                day_buckets[d_idx].append(task)
                used_minutes[d_idx] += task["estimated_minutes"]
                return True
        return False

    # Place core tasks in priority order, and ensure critical/high spaced revisions are interleaved
    # right after core tasks so they are not crowded out by lower-priority tail items on tight schedules.
    high_prio_revisions = [t for t in revision_tasks if t["priority"] in ("critical", "high")]
    other_revisions = [t for t in revision_tasks if t["priority"] not in ("critical", "high")]

    for task in core_tasks:
        min_idx = min(int(task.get("min_day_idx", 0)), max(0, num_days - 1))
        _place_task(task, min_idx)

    for task in high_prio_revisions:
        min_idx = min(int(task.get("min_day_idx", 0)), max(0, num_days - 1))
        _place_task(task, min_idx)

    for task in other_revisions:
        min_idx = min(int(task.get("min_day_idx", 0)), max(0, num_days - 1))
        _place_task(task, min_idx)

    # Append reserved progress review slots at the end of their scheduled days
    for r_idx, review_task in reserved_reviews.items():
        day_buckets[r_idx].append(review_task)

    # If the schedule is still long and extra empty study days remain (e.g. 30-day plan with 3 concepts),
    # cycle high-priority reinforcement/revision across remaining open days respecting budget & intensity.
    if not is_starter_plan:
        revisit_candidates = [
            t
            for t in core_tasks + revision_tasks
            if t["priority"] in ("critical", "high", "medium")
        ]
        if revisit_candidates:
            cand_idx = 0
            for d_idx in range(num_days):
                if not day_buckets[d_idx]:
                    template = dict(revisit_candidates[cand_idx % len(revisit_candidates)])
                    cand_idx += 1
                    template["activity_title"] = f"Spaced Reinforcement: {template['concept_name']}"
                    template["activity_type"] = "revision"
                    template["estimated_minutes"] = min(
                        template["estimated_minutes"],
                        target_daily,
                    )
                    if template["estimated_minutes"] >= 5:
                        day_buckets[d_idx].append(template)
                        used_minutes[d_idx] += template["estimated_minutes"]

    scheduled: list[PlannedStudyActivity] = []
    sort_counter = 0
    base_start = study_dates[0]
    for d_idx, day_date in enumerate(study_dates):
        day_offset = (day_date - base_start).days + 1
        for item in day_buckets[d_idx]:
            scheduled.append(
                PlannedStudyActivity(
                    concept_id=item.get("concept_id"),
                    concept_name=item.get("concept_name"),
                    activity_title=item["activity_title"],
                    activity_type=item["activity_type"],
                    description=item["description"],
                    priority=item["priority"],
                    estimated_minutes=int(item["estimated_minutes"]),
                    scheduled_date=day_date.isoformat(),
                    day_index=max(1, day_offset),
                    sort_order=sort_counter,
                    recommended_resource=item["recommended_resource"],
                    recommendation_reason=item["recommendation_reason"],
                    completion_status="pending",
                )
            )
            sort_counter += 1

    return scheduled


def _apply_optional_gemini_personalization(
    plan: GeneratedStudyPlan,
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
) -> GeneratedStudyPlan:
    """Optionally polish descriptions via Gemini without altering priorities, dates, or durations."""
    if not _PROMPT_PATH.is_file():
        return plan.model_copy(
            update={
                "ai_personalized": False,
                "ai_fallback_note": "Prompt template missing; kept deterministic wording.",
            }
        )

    compact_activities = [
        {
            "sort_order": act.sort_order,
            "concept_name": act.concept_name or "Overall Progress",
            "activity_type": act.activity_type,
            "priority": act.priority,
            "estimated_minutes": act.estimated_minutes,
            "scheduled_date": act.scheduled_date,
            "activity_title": act.activity_title,
            "description": act.description,
        }
        for act in plan.activities[:30]
    ]
    prompt_template = _PROMPT_PATH.read_text(encoding="utf-8")
    prompt = prompt_template.format(
        plan_title=plan.title,
        plan_mode="Starter Learning Plan (No Quiz History Yet)"
        if plan.is_starter_plan
        else "Adaptive Gap-Targeted Study Plan",
        intensity=plan.intensity,
        daily_minutes=plan.daily_minutes,
        duration_days=plan.duration_days,
        activities_json=json.dumps(compact_activities, indent=2),
    )

    try:
        engine = ai_engine or GeminiAIEngine()
        result = engine.generate_text(
            prompt,
            temperature=0.3,
            response_mime_type="application/json",
        )
        raw_text = result.text.strip()
        if raw_text.startswith("```"):
            raw_text = raw_text.strip("`").removeprefix("json").strip()
        parsed = _AIPersonalizationResponse.model_validate_json(raw_text)
    except (AIEngineError, ValidationError, ValueError, Exception) as exc:
        safe_msg = redact_sensitive_data(str(exc))
        log_event(
            f"Study plan AI personalization fell back to deterministic mode: {safe_msg}",
            level=logging.WARNING,
            logger_name="ai_engine",
        )
        return plan.model_copy(
            update={
                "ai_personalized": False,
                "ai_fallback_note": (
                    "Optional AI wording personalization was unavailable; generated your complete deterministic study plan."
                ),
            }
        )

    rewrites_by_order = {
        rw.sort_order: rw for rw in parsed.activity_rewrites
    }
    updated_activities: list[PlannedStudyActivity] = []
    for act in plan.activities:
        rw = rewrites_by_order.get(act.sort_order)
        if rw is not None:
            # Preserve concept, priority, duration, scheduled_date, activity_type, and resource deterministically.
            updated_activities.append(
                act.model_copy(
                    update={
                        "activity_title": rw.activity_title.strip(),
                        "description": rw.description.strip(),
                    }
                )
            )
        else:
            updated_activities.append(act)

    return plan.model_copy(
        update={
            "ai_personalized": True,
            "ai_guidance": parsed.plan_summary.strip(),
            "ai_fallback_note": None,
            "activities": updated_activities,
        }
    )


def build_study_plan_preview(
    request: StudyPlanRequest,
    *,
    db_path: Optional[Path | str] = None,
    ai_engine: Optional[GeminiAIEngine] = None,
) -> GeneratedStudyPlan:
    """Build a deterministic study plan without persisting it yet."""
    student = get_student(request.student_id, db_path=db_path)
    if student is None:
        raise StudyPlannerError(f"Student {request.student_id} was not found.")

    concepts = get_student_concepts(request.student_id, db_path=db_path)
    if not concepts:
        raise NoConceptsForPlanError(
            "No extracted concepts found for this student. Upload a PDF and extract concepts first."
        )

    profile: StudentLearningProfile = build_student_learning_profile(
        request.student_id, db_path=db_path
    )
    gaps = detect_student_knowledge_gaps(request.student_id, db_path=db_path)
    # Also ensure practice sessions are loaded to confirm real history alignment
    _ = get_student_practice_sessions(request.student_id, db_path=db_path)

    has_quiz_history = bool(profile.has_history or gaps)
    is_starter_plan = not has_quiz_history

    ranked_concepts = score_concepts_for_study_plan(
        concepts,
        gaps,
        has_quiz_history=has_quiz_history,
    )

    effective_start = request.start_date or date.today()
    study_dates = _build_study_dates(
        effective_start, request.duration_days, request.preferred_days
    )
    end_date = study_dates[-1]

    core_tasks, revision_tasks = _build_study_templates_and_schedule(
        ranked_concepts=ranked_concepts,
        is_starter_plan=is_starter_plan,
        daily_minutes=request.daily_minutes,
        intensity=request.intensity,
        study_dates=study_dates,
    )
    _ = core_tasks  # returned as scheduled activities inside helper

    critical_count = sum(1 for c in ranked_concepts if c.gap_status == "Critical Gap")
    revision_count = sum(1 for c in ranked_concepts if c.gap_status == "Needs Revision")
    default_title = request.title or (
        f"{request.duration_days}-Day Starter Study Plan ({request.intensity})"
        if is_starter_plan
        else f"{request.duration_days}-Day Adaptive Study Plan ({request.intensity})"
    )
    if is_starter_plan:
        description = (
            f"Starter study schedule covering {len(ranked_concepts)} extracted concept(s) "
            f"at {request.daily_minutes} min/day across {len(study_dates)} study session(s). "
            "Complete the diagnostic checks to unlock personalized gap prioritization."
        )
    else:
        description = (
            f"Personalized {request.intensity.lower()} study schedule targeting {critical_count} critical gap(s) "
            f"and {revision_count} revision concept(s) within {request.daily_minutes} min/day."
        )

    plan = GeneratedStudyPlan(
        student_id=request.student_id,
        title=default_title,
        description=description,
        status="active",
        daily_minutes=request.daily_minutes,
        duration_days=request.duration_days,
        intensity=request.intensity,
        preferred_days=list(request.preferred_days),
        start_date=study_dates[0].isoformat(),
        end_date=end_date.isoformat(),
        is_starter_plan=is_starter_plan,
        has_quiz_history=has_quiz_history,
        concept_priorities=ranked_concepts,
        activities=revision_tasks,
    )

    if request.use_ai_personalization:
        plan = _apply_optional_gemini_personalization(plan, ai_engine=ai_engine)

    return plan


def _build_study_templates_and_schedule(
    *,
    ranked_concepts: list[ConceptPlanScore],
    is_starter_plan: bool,
    daily_minutes: int,
    intensity: IntensityType,
    study_dates: list[date],
) -> tuple[list[dict[str, Any]], list[PlannedStudyActivity]]:
    core_tasks, revision_tasks = _build_activity_templates(
        ranked_concepts,
        is_starter_plan=is_starter_plan,
        daily_minutes=daily_minutes,
        intensity=intensity,
        total_study_days=len(study_dates),
    )
    scheduled = _schedule_tasks_across_days(
        study_dates,
        core_tasks,
        revision_tasks,
        daily_minutes=daily_minutes,
        intensity=intensity,
        is_starter_plan=is_starter_plan,
    )
    return core_tasks, scheduled


def generate_and_save_study_plan(
    request: StudyPlanRequest,
    *,
    archive_previous_active: bool = True,
    db_path: Optional[Path | str] = None,
    ai_engine: Optional[GeminiAIEngine] = None,
) -> GeneratedStudyPlan:
    """Generate a personalized study plan and persist it atomically in SQLite."""
    plan = build_study_plan_preview(request, db_path=db_path, ai_engine=ai_engine)
    if not plan.activities:
        raise StudyPlannerError("Generated study plan contained no schedulable activities.")

    activity_dicts = [
        {
            "concept_id": act.concept_id,
            "concept_name": act.concept_name,
            "activity_title": act.activity_title,
            "activity_type": act.activity_type,
            "description": act.description,
            "priority": act.priority,
            "estimated_minutes": act.estimated_minutes,
            "scheduled_date": act.scheduled_date,
            "day_index": act.day_index,
            "sort_order": act.sort_order,
            "recommended_resource": act.recommended_resource,
            "recommendation_reason": act.recommendation_reason,
            "completion_status": act.completion_status,
        }
        for act in plan.activities
    ]

    saved = save_generated_study_plan_atomic(
        student_id=plan.student_id,
        title=plan.title,
        activities=activity_dicts,
        description=plan.description,
        daily_minutes=plan.daily_minutes,
        duration_days=plan.duration_days,
        intensity=plan.intensity,
        preferred_days=plan.preferred_days,
        start_date=plan.start_date,
        end_date=plan.end_date,
        is_starter_plan=plan.is_starter_plan,
        ai_guidance=plan.ai_guidance,
        archive_previous_active=archive_previous_active,
        db_path=db_path,
    )
    log_event(
        f"Saved study plan id={saved['id']} for student_id={plan.student_id} "
        f"with {len(saved['activities'])} activities (starter={plan.is_starter_plan}).",
        logger_name="study_planner",
    )
    return plan.model_copy(update={"plan_id": int(saved["id"])})


def get_student_active_and_past_plans(
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> tuple[Optional[dict[str, Any]], list[dict[str, Any]]]:
    """Return (active_plan, past_or_archived_plans) for a student."""
    active = get_active_study_plan(student_id, db_path=db_path)
    all_plans = get_student_study_plans(student_id, include_archived=True, db_path=db_path)
    active_id = active["id"] if active else None
    past_plans = [p for p in all_plans if p["id"] != active_id]
    return active, past_plans
