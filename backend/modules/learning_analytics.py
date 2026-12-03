"""Deterministic student learning analytics, trend calculations, and CSV export."""

from __future__ import annotations

from collections import defaultdict
import csv
from datetime import date, datetime, timedelta
import io
import logging
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from database.db import RecordNotFoundError
from database.operations import (
    get_quiz,
    get_student,
    get_student_attempts,
    get_student_concepts,
    get_student_practice_sessions,
    get_student_question_history,
    get_student_study_plans,
)
from modules.ai_engine import AIEngineError, GeminiAIEngine
from modules.knowledge_gap_detector import ConceptGapAnalysis, detect_student_knowledge_gaps
from utils.logger import log_event, redact_sensitive_data

DateRangeOption = Literal["7d", "30d", "90d", "all"]
DATE_RANGE_LABELS: dict[str, str] = {
    "7d": "Last 7 Days",
    "30d": "Last 30 Days",
    "90d": "Last 90 Days",
    "all": "All Available History",
}
_RANGE_DAYS: dict[str, Optional[int]] = {
    "7d": 7,
    "30d": 30,
    "90d": 90,
    "all": None,
}


class LearningAnalyticsError(Exception):
    """Raised when analytics validation or retrieval fails."""


class LearningAnalyticsOverview(BaseModel):
    """High-level learner metrics separating diagnostic quiz accuracy from practice accuracy."""

    student_id: int
    student_name: str
    has_quiz_history: bool = False
    has_practice_history: bool = False
    total_quizzes_attempted: int = 0
    total_questions_answered: int = 0
    diagnostic_quiz_accuracy: Optional[float] = None
    total_practice_sessions: int = 0
    practice_questions_answered: int = 0
    practice_accuracy: Optional[float] = None
    total_extracted_concepts: int = 0
    concepts_studied: int = 0
    strong_concepts_count: int = 0
    improving_concepts_count: int = 0
    needs_revision_count: int = 0
    critical_gaps_count: int = 0
    active_study_plans_count: int = 0
    completed_study_plans_count: int = 0
    total_study_plans_count: int = 0
    study_plan_completion_pct: Optional[float] = None


class TrendPoint(BaseModel):
    """Single chronological metric observation grounded in database timestamps."""

    step: int
    timestamp: str
    date_label: str
    label: str
    accuracy: float
    total_items: int = 0
    correct_items: int = 0


class DailyActivityPoint(BaseModel):
    """Daily activity volume grouped strictly by real recorded dates."""

    date: str
    quizzes_completed: int = 0
    practice_sessions: int = 0
    study_activities_completed: int = 0
    total_actions: int = 0


class LearningTrendsReport(BaseModel):
    """Time-series trends scoped to the requested date range."""

    date_range: DateRangeOption
    quiz_accuracy_trend: list[TrendPoint] = Field(default_factory=list)
    practice_accuracy_trend: list[TrendPoint] = Field(default_factory=list)
    learning_activity_trend: list[DailyActivityPoint] = Field(default_factory=list)
    study_plan_completion_trend: list[TrendPoint] = Field(default_factory=list)


class ConceptMasteryDetail(BaseModel):
    """Concept-level mastery analytics reusing Phase 6 gap detection classifications."""

    concept_id: int
    concept_name: str
    latest_accuracy: Optional[float] = None
    previous_accuracy: Optional[float] = None
    overall_accuracy: float
    accuracy_delta: Optional[float] = None
    accuracy_trend: str
    classification: str
    attempt_count: int
    confidence: float
    confidence_label: str
    has_sufficient_data: bool
    repeated_mistakes: int = 0


class LearningInsightsSummary(BaseModel):
    """Deterministic progress insights derived strictly from student performance history."""

    improving_concepts: list[str] = Field(default_factory=list)
    declining_concepts: list[str] = Field(default_factory=list)
    consistently_strong_concepts: list[str] = Field(default_factory=list)
    repeated_practice_concepts: list[str] = Field(default_factory=list)
    insufficient_attempt_concepts: list[str] = Field(default_factory=list)
    bullet_insights: list[str] = Field(default_factory=list)


class IncompleteActivityItem(BaseModel):
    """Reliable record of a pending or delayed study plan activity."""

    activity_id: int
    concept_name: Optional[str] = None
    activity_title: str
    priority: str
    scheduled_date: Optional[str] = None
    estimated_minutes: int
    completion_status: str
    overdue_days: int = 0


class StudyPlanEffectiveness(BaseModel):
    """Effectiveness metrics strictly derived from persisted study plans and activities."""

    has_plans: bool = False
    plan_title: Optional[str] = None
    plan_status: Optional[str] = None
    activities_completed: int = 0
    activities_pending: int = 0
    activities_in_progress: int = 0
    activities_skipped: int = 0
    total_active_activities: int = 0
    completion_percentage: Optional[float] = None
    planned_minutes: int = 0
    completed_minutes: int = 0
    remaining_minutes: int = 0
    delayed_count: int = 0
    most_delayed_or_incomplete: list[IncompleteActivityItem] = Field(default_factory=list)


class StudentLearningAnalyticsReport(BaseModel):
    """Complete deterministic Phase 9 analytics payload for a single student."""

    student_id: int
    student_name: str
    date_range: DateRangeOption
    generated_at: str
    overview: LearningAnalyticsOverview
    trends: LearningTrendsReport
    concept_mastery: list[ConceptMasteryDetail] = Field(default_factory=list)
    insights: LearningInsightsSummary
    study_plan_effectiveness: StudyPlanEffectiveness


def _parse_timestamp(raw: Any) -> Optional[datetime]:
    """Parse SQLite CURRENT_TIMESTAMP or ISO date strings safely."""
    if not raw or not isinstance(raw, str):
        return None
    cleaned = raw.strip()
    if not cleaned:
        return None
    for candidate in (cleaned, cleaned.replace("Z", "+00:00")):
        try:
            dt = datetime.fromisoformat(candidate)
            return dt.replace(tzinfo=None)
        except ValueError:
            pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d"):
        try:
            return datetime.strptime(cleaned, fmt)
        except ValueError:
            continue
    return None


def _within_date_range(
    raw_ts: Any,
    date_range: DateRangeOption,
    reference_dt: datetime,
) -> bool:
    days = _RANGE_DAYS.get(date_range)
    if days is None:
        return True
    parsed = _parse_timestamp(raw_ts)
    if parsed is None:
        return False
    cutoff = reference_dt - timedelta(days=days)
    return parsed >= cutoff


def _compute_concept_chronology(
    question_history: list[dict[str, Any]],
    practice_sessions: list[dict[str, Any]],
) -> dict[int, tuple[Optional[float], Optional[float]]]:
    """Compute (latest_accuracy, previous_accuracy) per concept from ordered diagnostic attempts,
    falling back to practice sessions only when no diagnostic quiz attempts exist for that concept."""
    attempt_groups: dict[tuple[int, int], list[dict[str, Any]]] = defaultdict(list)
    for row in question_history:
        cid = row.get("concept_id")
        att_id = row.get("attempt_id")
        if cid is not None and att_id is not None:
            attempt_groups[(int(cid), int(att_id))].append(row)

    quiz_events_by_cid: dict[int, list[tuple[tuple[str, int], float]]] = defaultdict(list)
    for (cid, att_id), rows in attempt_groups.items():
        ts = str(rows[0].get("submitted_at") or rows[0].get("answered_at") or "")
        total = len(rows)
        correct = sum(1 for r in rows if r.get("is_correct"))
        acc = round((correct / total) * 100.0, 2) if total > 0 else 0.0
        quiz_events_by_cid[cid].append(((ts, att_id), acc))

    practice_events_by_cid: dict[int, list[tuple[tuple[str, int], float]]] = defaultdict(list)
    for ps in practice_sessions:
        cid = ps.get("concept_id")
        if cid is not None:
            ts = str(ps.get("created_at") or "")
            acc = round(float(ps.get("accuracy") or 0.0), 2)
            practice_events_by_cid[int(cid)].append(((ts, int(ps["id"])), acc))

    result: dict[int, tuple[Optional[float], Optional[float]]] = {}
    all_cids = set(quiz_events_by_cid.keys()) | set(practice_events_by_cid.keys())
    for cid in all_cids:
        events = quiz_events_by_cid.get(cid) or practice_events_by_cid.get(cid, [])
        events.sort(key=lambda item: item[0])
        latest = events[-1][1]
        previous = events[-2][1] if len(events) >= 2 else None
        result[cid] = (latest, previous)
    return result


def _build_insights_summary(
    mastery_items: list[ConceptMasteryDetail],
    all_extracted_concepts: list[dict[str, Any]],
    overview: LearningAnalyticsOverview,
) -> LearningInsightsSummary:
    improving: list[str] = []
    declining: list[str] = []
    strong: list[str] = []
    repeated_practice: list[str] = []
    insufficient: list[str] = []

    assessed_cids = {m.concept_id for m in mastery_items}
    for m in mastery_items:
        if m.classification == "Improving" or m.accuracy_trend == "improving":
            improving.append(m.concept_name)
        if m.accuracy_trend == "declining":
            declining.append(m.concept_name)
        if m.classification == "Strong" and m.has_sufficient_data:
            strong.append(m.concept_name)
        if m.repeated_mistakes > 0 or m.classification in ("Critical Gap", "Needs Revision"):
            repeated_practice.append(m.concept_name)
        if not m.has_sufficient_data:
            insufficient.append(m.concept_name)

    for c in all_extracted_concepts:
        cid = int(c["id"])
        if cid not in assessed_cids:
            insufficient.append(str(c["concept_name"]))

    bullets: list[str] = []
    if not overview.has_quiz_history and not overview.has_practice_history:
        bullets.append(
            "No completed quizzes or practice drills recorded yet. Complete a diagnostic quiz or practice session to unlock personalized trends."
        )
    else:
        if overview.diagnostic_quiz_accuracy is not None:
            bullets.append(
                f"Diagnostic quiz accuracy stands at {overview.diagnostic_quiz_accuracy:.1f}% across {overview.total_quizzes_attempted} submitted quiz(zes)."
            )
        if overview.practice_accuracy is not None:
            bullets.append(
                f"Targeted practice accuracy is {overview.practice_accuracy:.1f}% across {overview.total_practice_sessions} practice session(s)."
            )
        if declining:
            bullets.append(
                f"Declining accuracy detected in: {', '.join(declining[:4])}. Prioritize adaptive explanations before re-testing."
            )
        if improving:
            bullets.append(
                f"Positive momentum in: {', '.join(improving[:4])}."
            )
        if repeated_practice:
            bullets.append(
                f"Repeated practice recommended for: {', '.join(repeated_practice[:4])}."
            )
        if strong:
            bullets.append(
                f"Consistent mastery achieved in: {', '.join(strong[:4])}."
            )
        if insufficient:
            bullets.append(
                f"More attempts needed for reliable confidence in: {', '.join(insufficient[:4])}."
            )

    return LearningInsightsSummary(
        improving_concepts=improving,
        declining_concepts=declining,
        consistently_strong_concepts=strong,
        repeated_practice_concepts=repeated_practice,
        insufficient_attempt_concepts=insufficient,
        bullet_insights=bullets,
    )


def _build_study_plan_effectiveness(
    study_plans: list[dict[str, Any]],
    *,
    today_date: date,
) -> StudyPlanEffectiveness:
    if not study_plans:
        return StudyPlanEffectiveness(has_plans=False)

    # Prefer latest active plan; fall back to most recent plan
    target_plan = next((p for p in study_plans if p.get("status") == "active"), study_plans[0])
    activities = list(target_plan.get("activities") or [])

    completed = sum(1 for a in activities if a.get("completion_status") == "completed")
    pending = sum(1 for a in activities if a.get("completion_status") == "pending")
    in_progress = sum(1 for a in activities if a.get("completion_status") == "in_progress")
    skipped = sum(1 for a in activities if a.get("completion_status") == "skipped")
    active_items = [a for a in activities if a.get("completion_status") != "skipped"]
    planned_minutes = sum(int(a.get("estimated_minutes") or 0) for a in active_items)
    completed_minutes = sum(
        int(a.get("estimated_minutes") or 0)
        for a in activities
        if a.get("completion_status") == "completed"
    )
    completion_pct = (
        round((completed / len(active_items)) * 100.0, 2) if active_items else 0.0
    )

    incomplete_records: list[IncompleteActivityItem] = []
    delayed_count = 0
    prio_rank = {"critical": 0, "high": 1, "medium": 2, "low": 3}

    for act in activities:
        status = str(act.get("completion_status") or "pending")
        if status not in ("pending", "in_progress"):
            continue
        sched = act.get("scheduled_date")
        overdue_days = 0
        if isinstance(sched, str) and sched.strip():
            parsed = _parse_timestamp(sched)
            if parsed is not None and parsed.date() < today_date:
                overdue_days = (today_date - parsed.date()).days
                delayed_count += 1
        incomplete_records.append(
            IncompleteActivityItem(
                activity_id=int(act["id"]),
                concept_name=act.get("concept_name"),
                activity_title=str(act["activity_title"]),
                priority=str(act.get("priority") or "medium"),
                scheduled_date=sched,
                estimated_minutes=int(act.get("estimated_minutes") or 0),
                completion_status=status,
                overdue_days=overdue_days,
            )
        )

    incomplete_records.sort(
        key=lambda item: (
            -item.overdue_days,
            prio_rank.get(item.priority, 2),
            item.scheduled_date or "9999-12-31",
            item.activity_id,
        )
    )

    return StudyPlanEffectiveness(
        has_plans=True,
        plan_title=str(target_plan["title"]),
        plan_status=str(target_plan.get("status") or "active"),
        activities_completed=completed,
        activities_pending=pending,
        activities_in_progress=in_progress,
        activities_skipped=skipped,
        total_active_activities=len(active_items),
        completion_percentage=completion_pct,
        planned_minutes=planned_minutes,
        completed_minutes=completed_minutes,
        remaining_minutes=max(0, planned_minutes - completed_minutes),
        delayed_count=delayed_count,
        most_delayed_or_incomplete=incomplete_records[:10],
    )


def build_student_learning_analytics(
    student_id: int,
    *,
    date_range: DateRangeOption = "all",
    reference_now: Optional[datetime] = None,
    db_path: Optional[Path | str] = None,
) -> StudentLearningAnalyticsReport:
    """Build comprehensive deterministic Phase 9 analytics for a single student."""
    if date_range not in _RANGE_DAYS:
        raise LearningAnalyticsError(
            f"Invalid date_range {date_range!r}. Expected one of {tuple(_RANGE_DAYS.keys())}."
        )

    student = get_student(student_id, db_path=db_path)
    if student is None:
        raise RecordNotFoundError(f"Student with id={student_id} does not exist.")

    now_dt = reference_now or datetime.now()

    all_attempts = get_student_attempts(student_id, db_path=db_path)
    submitted_attempts = [a for a in all_attempts if a.get("status") == "submitted"]
    question_history = get_student_question_history(student_id, db_path=db_path)
    practice_sessions = get_student_practice_sessions(student_id, db_path=db_path)
    extracted_concepts = get_student_concepts(student_id, db_path=db_path)
    study_plans = get_student_study_plans(student_id, include_archived=True, db_path=db_path)
    gaps: list[ConceptGapAnalysis] = detect_student_knowledge_gaps(student_id, db_path=db_path)

    # Separate Diagnostic Quiz Accuracy vs Practice Accuracy strictly (all-time overview)
    quiz_total_q = sum(int(a.get("total_questions") or 0) for a in submitted_attempts)
    quiz_correct_q = sum(int(a.get("score") or 0) for a in submitted_attempts)
    diag_accuracy = (
        round((quiz_correct_q / quiz_total_q) * 100.0, 2) if quiz_total_q > 0 else None
    )

    practice_total_q = sum(int(ps.get("total_questions") or 0) for ps in practice_sessions)
    practice_correct_q = sum(int(ps.get("correct_answers") or 0) for ps in practice_sessions)
    practice_accuracy = (
        round((practice_correct_q / practice_total_q) * 100.0, 2)
        if practice_total_q > 0
        else None
    )

    active_plans = [p for p in study_plans if p.get("status") == "active"]
    completed_plans = [p for p in study_plans if p.get("status") == "completed"]
    effectiveness = _build_study_plan_effectiveness(study_plans, today_date=now_dt.date())

    overview = LearningAnalyticsOverview(
        student_id=student_id,
        student_name=str(student["name"]),
        has_quiz_history=bool(submitted_attempts or question_history),
        has_practice_history=bool(practice_sessions),
        total_quizzes_attempted=len(submitted_attempts),
        total_questions_answered=len(question_history),
        diagnostic_quiz_accuracy=diag_accuracy,
        total_practice_sessions=len(practice_sessions),
        practice_questions_answered=practice_total_q,
        practice_accuracy=practice_accuracy,
        total_extracted_concepts=len(extracted_concepts),
        concepts_studied=len(gaps),
        strong_concepts_count=sum(1 for g in gaps if g.status == "Strong"),
        improving_concepts_count=sum(1 for g in gaps if g.status == "Improving"),
        needs_revision_count=sum(1 for g in gaps if g.status == "Needs Revision"),
        critical_gaps_count=sum(1 for g in gaps if g.status == "Critical Gap"),
        active_study_plans_count=len(active_plans),
        completed_study_plans_count=len(completed_plans),
        total_study_plans_count=len(study_plans),
        study_plan_completion_pct=effectiveness.completion_percentage,
    )

    # Filtered Date-Range Trends
    quiz_titles: dict[int, str] = {}
    filtered_attempts = sorted(
        [
            a
            for a in submitted_attempts
            if _within_date_range(a.get("submitted_at") or a.get("started_at"), date_range, now_dt)
        ],
        key=lambda a: (str(a.get("submitted_at") or a.get("started_at") or ""), int(a["id"])),
    )
    quiz_trend: list[TrendPoint] = []
    daily_counts: dict[str, dict[str, int]] = defaultdict(
        lambda: {"quiz": 0, "practice": 0, "study": 0}
    )

    for idx, att in enumerate(filtered_attempts, start=1):
        qid = int(att["quiz_id"])
        if qid not in quiz_titles:
            q_row = get_quiz(qid, db_path=db_path)
            quiz_titles[qid] = str(q_row["title"]) if q_row else f"Quiz #{qid}"
        raw_ts = str(att.get("submitted_at") or att.get("started_at") or "")
        parsed = _parse_timestamp(raw_ts)
        date_str = parsed.date().isoformat() if parsed else raw_ts[:10]
        daily_counts[date_str]["quiz"] += 1
        quiz_trend.append(
            TrendPoint(
                step=idx,
                timestamp=raw_ts,
                date_label=date_str,
                label=quiz_titles[qid],
                accuracy=round(float(att.get("accuracy") or 0.0), 2),
                total_items=int(att.get("total_questions") or 0),
                correct_items=int(att.get("score") or 0),
            )
        )

    filtered_practice = sorted(
        [
            ps
            for ps in practice_sessions
            if _within_date_range(ps.get("created_at"), date_range, now_dt)
        ],
        key=lambda ps: (str(ps.get("created_at") or ""), int(ps["id"])),
    )
    practice_trend: list[TrendPoint] = []
    for idx, ps in enumerate(filtered_practice, start=1):
        raw_ts = str(ps.get("created_at") or "")
        parsed = _parse_timestamp(raw_ts)
        date_str = parsed.date().isoformat() if parsed else raw_ts[:10]
        daily_counts[date_str]["practice"] += 1
        practice_trend.append(
            TrendPoint(
                step=idx,
                timestamp=raw_ts,
                date_label=date_str,
                label=f"Practice: {ps.get('concept_name') or 'Concept'}",
                accuracy=round(float(ps.get("accuracy") or 0.0), 2),
                total_items=int(ps.get("total_questions") or 0),
                correct_items=int(ps.get("correct_answers") or 0),
            )
        )

    # Study plan completion milestones (strictly real completed_at timestamps)
    plan_completion_trend: list[TrendPoint] = []
    focus_plan = next((p for p in study_plans if p.get("status") == "active"), study_plans[0] if study_plans else None)
    if focus_plan:
        all_acts = list(focus_plan.get("activities") or [])
        denom = sum(1 for a in all_acts if a.get("completion_status") != "skipped")
        completed_events = sorted(
            [
                a
                for a in all_acts
                if a.get("completion_status") == "completed" and a.get("completed_at")
            ],
            key=lambda a: (str(a["completed_at"]), int(a["id"])),
        )
        cum_done = 0
        for act in completed_events:
            cum_done += 1
            raw_ts = str(act["completed_at"])
            parsed = _parse_timestamp(raw_ts)
            date_str = parsed.date().isoformat() if parsed else raw_ts[:10]
            if _within_date_range(raw_ts, date_range, now_dt):
                daily_counts[date_str]["study"] += 1
                pct = round((cum_done / denom) * 100.0, 2) if denom > 0 else 0.0
                plan_completion_trend.append(
                    TrendPoint(
                        step=len(plan_completion_trend) + 1,
                        timestamp=raw_ts,
                        date_label=date_str,
                        label=str(act["activity_title"]),
                        accuracy=pct,
                        total_items=denom,
                        correct_items=cum_done,
                    )
                )

    activity_trend = [
        DailyActivityPoint(
            date=day_key,
            quizzes_completed=daily_counts[day_key]["quiz"],
            practice_sessions=daily_counts[day_key]["practice"],
            study_activities_completed=daily_counts[day_key]["study"],
            total_actions=(
                daily_counts[day_key]["quiz"]
                + daily_counts[day_key]["practice"]
                + daily_counts[day_key]["study"]
            ),
        )
        for day_key in sorted(daily_counts.keys())
        if day_key
    ]

    trends = LearningTrendsReport(
        date_range=date_range,
        quiz_accuracy_trend=quiz_trend,
        practice_accuracy_trend=practice_trend,
        learning_activity_trend=activity_trend,
        study_plan_completion_trend=plan_completion_trend,
    )

    chronology_map = _compute_concept_chronology(question_history, practice_sessions)
    concept_mastery: list[ConceptMasteryDetail] = []
    for g in gaps:
        latest_acc, prev_acc = chronology_map.get(g.concept_id, (g.accuracy, None))
        delta = (
            round(latest_acc - prev_acc, 2)
            if latest_acc is not None and prev_acc is not None
            else None
        )
        concept_mastery.append(
            ConceptMasteryDetail(
                concept_id=g.concept_id,
                concept_name=g.concept_name,
                latest_accuracy=latest_acc,
                previous_accuracy=prev_acc,
                overall_accuracy=g.accuracy,
                accuracy_delta=delta,
                accuracy_trend=g.trend,
                classification=g.status,
                attempt_count=g.attempt_count,
                confidence=g.confidence,
                confidence_label=g.confidence_label,
                has_sufficient_data=g.has_sufficient_data,
                repeated_mistakes=g.repeated_mistakes,
            )
        )

    insights = _build_insights_summary(concept_mastery, extracted_concepts, overview)

    return StudentLearningAnalyticsReport(
        student_id=student_id,
        student_name=str(student["name"]),
        date_range=date_range,
        generated_at=now_dt.isoformat(timespec="seconds"),
        overview=overview,
        trends=trends,
        concept_mastery=concept_mastery,
        insights=insights,
        study_plan_effectiveness=effectiveness,
    )


def export_student_analytics_csv(report: StudentLearningAnalyticsReport) -> str:
    """Export a single student's verified analytics report to a structured CSV string."""
    buf = io.StringIO()
    writer = csv.writer(buf)
    writer.writerow(["Section", "Item", "Metric", "Value", "Details"])

    ov = report.overview
    overview_rows = [
        ("Overview", ov.student_name, "Date Range", report.date_range, DATE_RANGE_LABELS[report.date_range]),
        ("Overview", "Quizzes", "Total Quizzes Attempted", ov.total_quizzes_attempted, ""),
        ("Overview", "Quizzes", "Total Questions Answered", ov.total_questions_answered, ""),
        (
            "Overview",
            "Quizzes",
            "Diagnostic Quiz Accuracy (%)",
            f"{ov.diagnostic_quiz_accuracy:.2f}" if ov.diagnostic_quiz_accuracy is not None else "N/A",
            "Separated from practice accuracy",
        ),
        ("Overview", "Practice", "Total Practice Sessions", ov.total_practice_sessions, ""),
        ("Overview", "Practice", "Practice Questions Answered", ov.practice_questions_answered, ""),
        (
            "Overview",
            "Practice",
            "Practice Accuracy (%)",
            f"{ov.practice_accuracy:.2f}" if ov.practice_accuracy is not None else "N/A",
            "Separated from diagnostic quiz accuracy",
        ),
        ("Overview", "Concepts", "Total Extracted Concepts", ov.total_extracted_concepts, ""),
        ("Overview", "Concepts", "Concepts Studied", ov.concepts_studied, ""),
        ("Overview", "Concepts", "Strong Concepts", ov.strong_concepts_count, ""),
        ("Overview", "Concepts", "Improving Concepts", ov.improving_concepts_count, ""),
        ("Overview", "Concepts", "Needs Revision Concepts", ov.needs_revision_count, ""),
        ("Overview", "Concepts", "Critical Gaps", ov.critical_gaps_count, ""),
        ("Overview", "Study Plans", "Active Study Plans", ov.active_study_plans_count, ""),
        (
            "Overview",
            "Study Plans",
            "Study Plan Completion (%)",
            f"{ov.study_plan_completion_pct:.2f}" if ov.study_plan_completion_pct is not None else "N/A",
            "",
        ),
    ]
    for r in overview_rows:
        writer.writerow(r)

    for cm in report.concept_mastery:
        writer.writerow(
            [
                "Concept Mastery",
                cm.concept_name,
                cm.classification,
                f"{cm.overall_accuracy:.2f}%",
                (
                    f"Latest={cm.latest_accuracy if cm.latest_accuracy is not None else 'N/A'}%, "
                    f"Previous={cm.previous_accuracy if cm.previous_accuracy is not None else 'N/A'}%, "
                    f"Trend={cm.accuracy_trend}, Attempts={cm.attempt_count}, Confidence={cm.confidence_label}"
                ),
            ]
        )

    for qp in report.trends.quiz_accuracy_trend:
        writer.writerow(
            [
                "Quiz Trend",
                qp.label,
                "Quiz Accuracy (%)",
                f"{qp.accuracy:.2f}",
                f"Date={qp.date_label}, Score={qp.correct_items}/{qp.total_items}",
            ]
        )

    for pp in report.trends.practice_accuracy_trend:
        writer.writerow(
            [
                "Practice Trend",
                pp.label,
                "Practice Accuracy (%)",
                f"{pp.accuracy:.2f}",
                f"Date={pp.date_label}, Score={pp.correct_items}/{pp.total_items}",
            ]
        )

    sp = report.study_plan_effectiveness
    if sp.has_plans:
        writer.writerow(
            [
                "Study Plan Effectiveness",
                sp.plan_title or "Study Plan",
                "Completion (%)",
                f"{sp.completion_percentage:.2f}" if sp.completion_percentage is not None else "0.00",
                (
                    f"Completed={sp.activities_completed}, Pending={sp.activities_pending}, "
                    f"InProgress={sp.activities_in_progress}, PlannedMin={sp.planned_minutes}, "
                    f"CompletedMin={sp.completed_minutes}, Delayed={sp.delayed_count}"
                ),
            ]
        )

    return buf.getvalue()


def generate_analytics_narrative(
    report: StudentLearningAnalyticsReport,
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
) -> tuple[str, bool]:
    """Optionally summarize deterministic analytics using Gemini without inventing numbers."""
    ov = report.overview
    if not ov.has_quiz_history and not ov.has_practice_history and not report.study_plan_effectiveness.has_plans:
        return (
            "Complete at least one diagnostic quiz or practice session to unlock personalized coaching commentary.",
            False,
        )

    prompt = (
        "You are an academic coach summarizing strictly verified student learning analytics.\n"
        "RULES: Only reference the exact numbers and concept classifications supplied below. "
        "NEVER invent statistics, dates, or concept names. Write 3 concise encouraging coaching sentences.\n\n"
        f"Overview: Quizzes={ov.total_quizzes_attempted}, DiagnosticQuizAccuracy={ov.diagnostic_quiz_accuracy}, "
        f"PracticeSessions={ov.total_practice_sessions}, PracticeAccuracy={ov.practice_accuracy}, "
        f"Strong={ov.strong_concepts_count}, NeedsRevision={ov.needs_revision_count}, CriticalGaps={ov.critical_gaps_count}.\n"
        f"Insights: {report.insights.bullet_insights}\n"
    )
    try:
        engine = ai_engine or GeminiAIEngine()
        res = engine.generate_text(prompt, temperature=0.2, max_output_tokens=240)
        return res.text.strip(), True
    except (AIEngineError, Exception) as exc:
        log_event(
            f"Analytics narrative skipped (safe deterministic fallback): {redact_sensitive_data(str(exc))}",
            level=logging.WARNING,
            logger_name="learning_analytics",
        )
        return " ".join(report.insights.bullet_insights[:3]), False
