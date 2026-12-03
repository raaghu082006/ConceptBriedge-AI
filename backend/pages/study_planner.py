"""Streamlit Study Planner & Smart Learning Schedule page."""

from __future__ import annotations

import sys
from collections import defaultdict
from datetime import date, datetime
from pathlib import Path
from typing import Any, Optional

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from components.sidebar import render_student_sidebar
from config.settings import get_settings
from database.db import DatabaseError, ensure_database_initialized
from database.operations import (
    archive_study_plan,
    get_student_concepts,
    get_student_documents,
    update_activity_status,
    update_study_plan_status,
)
from modules.knowledge_gap_detector import detect_student_knowledge_gaps
from modules.learning_profile import build_student_learning_profile
from modules.study_planner import (
    DAILY_MINUTE_OPTIONS,
    DURATION_DAY_OPTIONS,
    INTENSITY_OPTIONS,
    WEEKDAY_NAMES,
    NoConceptsForPlanError,
    StudyPlanRequest,
    StudyPlannerError,
    generate_and_save_study_plan,
    get_student_active_and_past_plans,
    score_concepts_for_study_plan,
)
from utils.logger import log_event, log_unexpected_exception, redact_sensitive_data
from utils.session import init_common_session_state

_PRIORITY_BADGES = {
    "critical": "🔴 CRITICAL",
    "high": "🟠 HIGH",
    "medium": "🔵 MEDIUM",
    "low": "🟢 LOW",
}

_RESOURCE_TO_PAGE_KEY = {
    "Adaptive Explanation": "adaptive_explanation",
    "Practice Zone": "practice_zone",
    "Quiz Generator": "quiz_generator",
    "Concept Analysis": "concept_analysis",
    "Learning Dashboard": "learning_dashboard",
    "Upload Material": "upload_material",
}


def _navigate_to_resource(resource_name: str, concept_id: Optional[int] = None) -> None:
    """Pre-select concept context if applicable and navigate when page registry exists."""
    page_key = _RESOURCE_TO_PAGE_KEY.get(resource_name)
    if not page_key:
        return

    if page_key == "adaptive_explanation" and concept_id is not None:
        st.session_state["adaptive_exp_concept"] = concept_id
    elif page_key == "practice_zone" and concept_id is not None:
        st.session_state["practice_show_all_concepts"] = True
        st.session_state["practice_concept_select"] = concept_id

    nav_pages = st.session_state.get("nav_pages")
    if isinstance(nav_pages, dict) and page_key in nav_pages:
        st.switch_page(nav_pages[page_key])
    else:
        st.info(f"Open **{resource_name}** from the sidebar navigation to continue.")


def _format_schedule_date_heading(date_str: str, day_num: int, total_minutes: int) -> str:
    try:
        parsed = datetime.strptime(date_str, "%Y-%m-%d").date()
        pretty = parsed.strftime("%a, %b %d, %Y")
    except ValueError:
        pretty = date_str
    return f"Day {day_num} — {pretty} ({total_minutes} min planned)"


def _execute_plan_generation(request: StudyPlanRequest) -> bool:
    """Run plan generation + persistence safely and surface any fallback notes."""
    try:
        with st.spinner("Building your personalized study schedule..."):
            generated = generate_and_save_study_plan(request)
        st.session_state.confirm_regenerate_study_plan = False
        if generated.ai_fallback_note:
            st.session_state.study_plan_ai_notice = generated.ai_fallback_note
        elif generated.ai_personalized:
            st.session_state.study_plan_ai_notice = (
                "Study descriptions were personalized with Gemini while keeping the deterministic schedule."
            )
        else:
            st.session_state.study_plan_ai_notice = None
        return True
    except NoConceptsForPlanError as exc:
        st.warning(str(exc))
    except StudyPlannerError as exc:
        st.error(f"Could not generate study plan: {redact_sensitive_data(str(exc))}")
    except DatabaseError as exc:
        st.error(f"Database error saving study plan: {redact_sensitive_data(str(exc))}")
    except Exception as exc:
        log_unexpected_exception("render_study_planner_page.generate", exc)
        st.error("Unexpected error while building your study plan. Check logs for details.")
    return False


def render_study_planner_page() -> None:
    """Render the Phase 7 Personalized Study Planner & Smart Learning Schedule."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()
    settings = get_settings()

    st.title("Study Planner")
    st.caption(
        "ConceptBridge AI — Deterministic, adaptive daily study schedules prioritized by "
        "knowledge gaps, mistake history, and your available time."
    )

    if settings.is_llm_configured:
        st.caption(
            f"AI Wording Polish (Optional): **Gemini** (`{settings.llm_model}`) ready — "
            "deterministic engine always runs the schedule."
        )
    else:
        st.caption(
            "AI Wording Polish is offline (no API key configured) — deterministic study planning works fully offline."
        )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to build a study plan.")
        return

    documents = get_student_documents(student_id)
    concepts = get_student_concepts(student_id)

    # F. Empty States when no materials or no extracted concepts exist
    if not documents:
        st.info(
            "No uploaded study materials found for this student yet. "
            "Upload a PDF in **Upload Material** and extract concepts in **Concept Analysis** first."
        )
        if st.button("Go to Upload Material", key="planner_empty_upload_btn"):
            _navigate_to_resource("Upload Material")
        return

    if not concepts:
        st.info(
            f"Found **{len(documents)}** uploaded document(s), but no extracted concepts yet. "
            "Run **Concept Analysis** on your material before generating a study plan."
        )
        if st.button("Go to Concept Analysis", key="planner_empty_concept_btn"):
            _navigate_to_resource("Concept Analysis")
        return

    profile = build_student_learning_profile(student_id)
    gaps = detect_student_knowledge_gaps(student_id)
    has_quiz_history = bool(profile.has_history or gaps)
    ranked_concepts = score_concepts_for_study_plan(
        concepts, gaps, has_quiz_history=has_quiz_history
    )
    active_plan, past_plans = get_student_active_and_past_plans(student_id)

    if st.session_state.get("study_plan_ai_notice"):
        st.info(str(st.session_state.study_plan_ai_notice))

    if not has_quiz_history:
        st.info(
            "No quiz history detected yet. Generating a plan will create a structured **Starter Study Plan** "
            "over your extracted concepts without assuming fake weaknesses."
        )

    # A. Plan Configuration
    st.subheader("1. Plan Configuration")
    cfg_c1, cfg_c2, cfg_c3, cfg_c4 = st.columns(4)
    with cfg_c1:
        daily_minutes = st.selectbox(
            "Daily Study Time (min)",
            options=list(DAILY_MINUTE_OPTIONS),
            index=1,
            key="planner_daily_minutes",
        )
    with cfg_c2:
        duration_days = st.selectbox(
            "Plan Duration (days)",
            options=list(DURATION_DAY_OPTIONS),
            index=0,
            key="planner_duration_days",
        )
    with cfg_c3:
        intensity = st.selectbox(
            "Study Intensity",
            options=list(INTENSITY_OPTIONS),
            index=1,
            key="planner_intensity",
        )
    with cfg_c4:
        start_date_val = st.date_input(
            "Start Date",
            value=date.today(),
            min_value=date.today(),
            key="planner_start_date",
        )

    opt_c1, opt_c2 = st.columns([2, 1])
    with opt_c1:
        preferred_days = st.multiselect(
            "Preferred Study Days (optional — leave empty for every day)",
            options=list(WEEKDAY_NAMES),
            default=[],
            key="planner_preferred_days",
        )
    with opt_c2:
        use_ai = st.checkbox(
            "Polish wording with Gemini AI (optional)",
            value=False,
            disabled=not settings.is_llm_configured,
            key="planner_use_ai",
            help="Calls Gemini only when you click Generate to refine wording. Never changes dates, minutes, or priorities.",
        )

    with st.expander("Preview Concept Priority Ranking (Deterministic)", expanded=False):
        preview_rows = [
            {
                "Rank": idx + 1,
                "Concept": s.concept_name,
                "Gap Status": s.gap_status,
                "Priority": s.priority_label.upper(),
                "Score": s.priority_score,
                "Accuracy": f"{s.accuracy:.1f}%" if s.accuracy is not None else "N/A",
                "Reason": s.reason,
            }
            for idx, s in enumerate(ranked_concepts)
        ]
        st.dataframe(pd.DataFrame(preview_rows), width="stretch", hide_index=True)

    generate_clicked = st.button(
        "Generate Study Plan" if active_plan is None else "Generate New Study Plan",
        type="primary",
        key="planner_generate_btn",
    )

    if generate_clicked:
        if active_plan is not None:
            st.session_state.confirm_regenerate_study_plan = True
        else:
            req = StudyPlanRequest(
                student_id=student_id,
                daily_minutes=int(daily_minutes),
                duration_days=int(duration_days),
                intensity=intensity,  # type: ignore[arg-type]
                preferred_days=list(preferred_days),
                start_date=start_date_val,
                use_ai_personalization=bool(use_ai),
            )
            if _execute_plan_generation(req):
                st.success("Personalized study plan generated and saved!")
                st.rerun()

    if st.session_state.get("confirm_regenerate_study_plan") and active_plan is not None:
        st.warning(
            f"You already have an active plan (**{active_plan['title']}**). "
            "Generating a new plan will archive the current plan while preserving its completion history."
        )
        rc1, rc2 = st.columns(2)
        if rc1.button("Confirm Archive & Generate New Plan", type="primary", key="confirm_regen_yes"):
            req = StudyPlanRequest(
                student_id=student_id,
                daily_minutes=int(daily_minutes),
                duration_days=int(duration_days),
                intensity=intensity,  # type: ignore[arg-type]
                preferred_days=list(preferred_days),
                start_date=start_date_val,
                use_ai_personalization=bool(use_ai),
            )
            if _execute_plan_generation(req):
                st.success("New study plan generated; previous plan archived in history!")
                st.rerun()
        if rc2.button("Cancel", key="confirm_regen_no"):
            st.session_state.confirm_regenerate_study_plan = False
            st.rerun()

    # Reload active & past plans after any generation state check
    if active_plan is None:
        st.markdown("---")
        st.info(
            "No active study plan yet. Choose your daily study time, duration, and intensity above, "
            "then click **Generate Study Plan**."
        )
        _render_past_plans_section(past_plans)
        return

    # B. Study Overview
    st.markdown("---")
    st.subheader(f"2. Study Overview — {active_plan['title']}")

    mode_label = "Starter Plan (No Quiz History)" if active_plan.get("is_starter_plan") else "Adaptive Gap Plan"
    pref_str = ", ".join(active_plan.get("preferred_days") or []) or "All Days"
    st.caption(
        f"Mode: **{mode_label}** · Intensity: **{active_plan.get('intensity', 'Balanced')}** · "
        f"Budget: **{active_plan.get('daily_minutes', 30)} min/day** · "
        f"Window: **{active_plan.get('start_date') or 'N/A'} → {active_plan.get('end_date') or 'N/A'}** · "
        f"Study Days: **{pref_str}**"
    )
    if active_plan.get("ai_guidance"):
        st.success(f"**Study Coach Note (Gemini):** {active_plan['ai_guidance']}")
    elif active_plan.get("description"):
        st.write(active_plan["description"])

    activities: list[dict[str, Any]] = active_plan.get("activities", [])
    scheduled_dates = sorted({a.get("scheduled_date") or "Unscheduled" for a in activities})

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Completion", f"{active_plan.get('completion_percentage', 0.0):.0f}%")
    m2.metric(
        "Activities Done",
        f"{active_plan.get('completed_activities', 0)} / {active_plan.get('active_activities', len(activities))}",
    )
    m3.metric("Study Days", len(scheduled_dates))
    m4.metric(
        "Minutes Completed",
        f"{active_plan.get('completed_minutes', 0)} / {active_plan.get('total_minutes', 0)}",
    )

    progress_ratio = min(1.0, max(0.0, float(active_plan.get("completion_percentage", 0.0)) / 100.0))
    st.progress(progress_ratio, text=f"Overall Plan Progress: {active_plan.get('completion_percentage', 0.0):.1f}%")

    # C & D. Daily Schedule & Activity Interaction
    st.markdown("---")
    st.subheader("3. Daily Schedule & Activities")

    status_filter = st.radio(
        "Filter Activities",
        options=["All", "Pending", "Completed"],
        horizontal=True,
        key="planner_activity_filter",
    )

    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for act in activities:
        if status_filter == "Pending" and act.get("completion_status") == "completed":
            continue
        if status_filter == "Completed" and act.get("completion_status") != "completed":
            continue
        grouped[act.get("scheduled_date") or "Unscheduled"].append(act)

    if not grouped:
        st.info(f"No activities match filter **{status_filter}**.")
    else:
        for d_idx, date_key in enumerate(sorted(grouped.keys()), start=1):
            day_items = grouped[date_key]
            day_minutes = sum(int(item.get("estimated_minutes") or 0) for item in day_items)
            day_num = int(day_items[0].get("day_index") or d_idx)
            heading = _format_schedule_date_heading(date_key, day_num, day_minutes)
            st.markdown(f"#### {heading}")

            for act in day_items:
                act_id = int(act["id"])
                is_done = act.get("completion_status") == "completed"
                prio = str(act.get("priority", "medium")).lower()
                badge = _PRIORITY_BADGES.get(prio, "🔵 MEDIUM")
                status_tag = "✅ COMPLETED" if is_done else "⏳ PENDING"
                resource = str(act.get("recommended_resource") or "Adaptive Explanation")
                concept_name = act.get("concept_name")

                with st.container(border=True):
                    top_l, top_r = st.columns([4, 1])
                    with top_l:
                        concept_suffix = f" · Concept: **{concept_name}**" if concept_name else ""
                        st.markdown(
                            f"{badge} · `{status_tag}` · **{act['activity_title']}** "
                            f"({act['estimated_minutes']} min){concept_suffix}"
                        )
                        if act.get("description"):
                            st.write(act["description"])
                        reason = act.get("recommendation_reason")
                        if reason:
                            st.caption(f"Why: {reason} · Resource: **{resource}**")
                        else:
                            st.caption(f"Resource: **{resource}**")

                    with top_r:
                        if is_done:
                            if st.button("Undo", key=f"undo_act_{act_id}", width="stretch"):
                                update_activity_status(act_id, "pending")
                                log_event(
                                    f"Undid completion for study_plan_activity id={act_id}.",
                                    logger_name="ui",
                                )
                                st.rerun()
                        else:
                            if st.button(
                                "Mark Completed",
                                type="primary",
                                key=f"done_act_{act_id}",
                                width="stretch",
                            ):
                                update_activity_status(act_id, "completed")
                                log_event(
                                    f"Marked study_plan_activity id={act_id} completed.",
                                    logger_name="ui",
                                )
                                st.rerun()

                        if resource in _RESOURCE_TO_PAGE_KEY:
                            if st.button(
                                f"Open {resource}",
                                key=f"open_res_{act_id}",
                                width="stretch",
                            ):
                                _navigate_to_resource(resource, act.get("concept_id"))

    # E. Plan Controls
    st.markdown("---")
    st.subheader("4. Plan Controls & History")
    ctrl_c1, ctrl_c2 = st.columns(2)
    with ctrl_c1:
        if active_plan.get("completion_percentage", 0.0) >= 100.0:
            if st.button("Mark Plan Completed & Archive", key="complete_active_plan_btn"):
                update_study_plan_status(int(active_plan["id"]), "completed")
                st.success("Study plan marked completed!")
                st.rerun()
        else:
            st.caption("Complete activities above or archive this plan anytime without losing history.")

    with ctrl_c2:
        if st.button("Archive Current Plan", key="archive_plan_btn"):
            st.session_state.confirm_archive_study_plan_id = int(active_plan["id"])

    if st.session_state.get("confirm_archive_study_plan_id") == int(active_plan["id"]):
        st.warning(
            f"Archive **{active_plan['title']}**? It will move to Previous Plans and stay viewable."
        )
        ac1, ac2 = st.columns(2)
        if ac1.button("Confirm Archive", type="primary", key="confirm_archive_yes"):
            archive_study_plan(int(active_plan["id"]))
            st.session_state.confirm_archive_study_plan_id = None
            log_event(f"Archived study_plan id={active_plan['id']}.", logger_name="ui")
            st.rerun()
        if ac2.button("Keep Active", key="confirm_archive_no"):
            st.session_state.confirm_archive_study_plan_id = None
            st.rerun()

    _render_past_plans_section(past_plans)


def _render_past_plans_section(past_plans: list[dict[str, Any]]) -> None:
    """Display historical / archived / completed study plans."""
    if not past_plans:
        return
    with st.expander(f"Previous & Archived Study Plans ({len(past_plans)})", expanded=False):
        for plan in past_plans:
            st.markdown(
                f"**{plan['title']}** · Status: `{str(plan.get('status', 'archived')).upper()}` · "
                f"Completion: **{plan.get('completion_percentage', 0.0):.0f}%** "
                f"({plan.get('completed_activities', 0)}/{plan.get('active_activities', len(plan.get('activities', [])))} activities) · "
                f"Dates: `{plan.get('start_date') or 'N/A'} → {plan.get('end_date') or 'N/A'}`"
            )
            if plan.get("description"):
                st.caption(plan["description"])
            st.markdown("---")


if __name__ == "__main__":
    render_study_planner_page()
