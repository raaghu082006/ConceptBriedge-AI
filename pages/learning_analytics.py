"""Streamlit Advanced Learning Analytics page with separated metrics, trends, and CSV export."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.charts import render_activity_bar_chart, render_trend_line_chart
from components.header import format_status_label, render_page_header
from components.metric_cards import render_kpi_row
from components.sidebar import render_student_sidebar
from config.settings import get_settings
from database.db import ensure_database_initialized
from modules.learning_analytics import (
    DATE_RANGE_LABELS,
    build_student_learning_analytics,
    export_student_analytics_csv,
    generate_analytics_narrative,
)
from utils.session import init_common_session_state


def render_learning_analytics_page() -> None:
    """Render the Phase 9 Advanced Learning Analytics workspace."""
    ensure_database_initialized()
    init_common_session_state()

    render_page_header(
        "Learning Analytics",
        "Diagnostic vs. practice accuracy, chronological trends, mastery trajectories, and study-plan effectiveness.",
        show_ai_status=False,
    )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to view learning analytics.")
        return

    top_l, top_r = st.columns([2, 1])
    with top_l:
        range_options = list(DATE_RANGE_LABELS.keys())
        selected_range = st.selectbox(
            "Trend Date Range",
            options=range_options,
            index=3,
            format_func=lambda k: DATE_RANGE_LABELS[k],
            key="analytics_date_range",
        )

    report = build_student_learning_analytics(
        student_id,
        date_range=selected_range,  # type: ignore[arg-type]
    )
    ov = report.overview
    csv_payload = export_student_analytics_csv(report)

    with top_r:
        st.markdown("&nbsp;", unsafe_allow_html=True)
        st.download_button(
            "Download Analytics CSV",
            data=csv_payload,
            file_name=f"conceptbridge_analytics_student_{student_id}_{selected_range}.csv",
            mime="text/csv",
            key="analytics_csv_download_btn",
            width="stretch",
        )

    # 1. Student Learning Overview (separating diagnostic quiz accuracy from practice accuracy!)
    st.markdown("---")
    st.subheader("1. Student Learning Overview")
    diag_acc_str = (
        f"{ov.diagnostic_quiz_accuracy:.1f}%"
        if ov.diagnostic_quiz_accuracy is not None
        else "No Quiz Data"
    )
    prac_acc_str = (
        f"{ov.practice_accuracy:.1f}%"
        if ov.practice_accuracy is not None
        else "No Practice Data"
    )
    plan_pct_str = (
        f"{ov.study_plan_completion_pct:.1f}%"
        if ov.study_plan_completion_pct is not None
        else "N/A"
    )

    render_kpi_row(
        [
            ("Quizzes Attempted", ov.total_quizzes_attempted, None),
            ("Quiz Questions Answered", ov.total_questions_answered, None),
            ("Diagnostic Quiz Accuracy", diag_acc_str, None),
            ("Practice Sessions", ov.total_practice_sessions, None),
            ("Practice Accuracy (Separate)", prac_acc_str, None),
        ]
    )
    render_kpi_row(
        [
            ("Concepts Studied", f"{ov.concepts_studied}/{ov.total_extracted_concepts}", None),
            ("Strong Concepts", ov.strong_concepts_count, None),
            ("Needs Revision", ov.needs_revision_count, None),
            ("Critical Gaps", ov.critical_gaps_count, None),
            ("Active Plans / Completion", f"{ov.active_study_plans_count} ({plan_pct_str})", None),
        ]
    )

    if not ov.has_quiz_history and not ov.has_practice_history and not report.study_plan_effectiveness.has_plans:
        st.info(
            "No quiz attempts, practice sessions, or study plans recorded yet for this student. "
            "Upload study materials, extract concepts, and complete a diagnostic quiz to populate analytics."
        )
        return

    # 2. Learning Trends
    st.markdown("---")
    st.subheader(f"2. Learning Trends ({DATE_RANGE_LABELS[selected_range]})")
    tr_c1, tr_c2 = st.columns(2)
    with tr_c1:
        st.markdown("#### Diagnostic Quiz Accuracy Over Time")
        render_trend_line_chart(
            report.trends.quiz_accuracy_trend,
            y_label="Quiz Accuracy (%)",
            empty_message="No submitted diagnostic quizzes in this date range.",
        )
    with tr_c2:
        st.markdown("#### Practice Accuracy Over Time (Separate)")
        render_trend_line_chart(
            report.trends.practice_accuracy_trend,
            y_label="Practice Accuracy (%)",
            empty_message="No practice sessions recorded in this date range.",
        )

    tr_c3, tr_c4 = st.columns(2)
    with tr_c3:
        st.markdown("#### Learning Activity Over Time")
        render_activity_bar_chart(
            report.trends.learning_activity_trend,
            empty_message="No daily activity logged in this date range.",
        )
    with tr_c4:
        st.markdown("#### Study Plan Completion Progress")
        render_trend_line_chart(
            report.trends.study_plan_completion_trend,
            y_label="Plan Completion (%)",
            empty_message="No completed study plan activities recorded in this date range.",
        )

    # 3. Concept Mastery Analytics
    st.markdown("---")
    st.subheader("3. Concept Mastery Analytics")
    if report.concept_mastery:
        mastery_rows = [
            {
                "Concept": cm.concept_name,
                "Classification": format_status_label(cm.classification),
                "Overall (%)": f"{cm.overall_accuracy:.1f}%",
                "Latest (%)": f"{cm.latest_accuracy:.1f}%" if cm.latest_accuracy is not None else "N/A",
                "Previous (%)": f"{cm.previous_accuracy:.1f}%" if cm.previous_accuracy is not None else "N/A",
                "Trend": cm.accuracy_trend.replace("_", " ").title(),
                "Attempts": cm.attempt_count,
                "Confidence": f"{cm.confidence_label} ({cm.confidence * 100:.0f}%)",
            }
            for cm in report.concept_mastery
        ]
        st.dataframe(pd.DataFrame(mastery_rows), width="stretch", hide_index=True)
    else:
        st.info("No concept-level assessment history yet.")

    # 4. Deterministic Learning Progress Insights (+ Optional Explicit Gemini Summary)
    st.markdown("---")
    st.subheader("4. Learning Progress Insights")
    ins = report.insights
    i_c1, i_c2 = st.columns(2)
    with i_c1:
        st.markdown("**Key Findings (Deterministic)**")
        for bullet in ins.bullet_insights:
            st.write(f"- {bullet}")
    with i_c2:
        st.markdown("**Concept Breakdown**")
        st.write(f"- **Improving:** {', '.join(ins.improving_concepts) or 'None yet'}")
        st.write(f"- **Declining:** {', '.join(ins.declining_concepts) or 'None'}")
        st.write(f"- **Consistently Strong:** {', '.join(ins.consistently_strong_concepts) or 'None yet'}")
        st.write(f"- **Needs Repeated Practice:** {', '.join(ins.repeated_practice_concepts) or 'None'}")
        st.write(f"- **Insufficient Attempts:** {', '.join(ins.insufficient_attempt_concepts) or 'None'}")

    settings = get_settings()
    if settings.is_llm_configured:
        if st.button("Generate Optional AI Coaching Summary", key="analytics_ai_summary_btn"):
            with st.spinner("Summarizing verified analytics..."):
                narrative, used_ai = generate_analytics_narrative(report)
            st.session_state["analytics_ai_narrative"] = (narrative, used_ai)
        if "analytics_ai_narrative" in st.session_state:
            narr_text, used_ai = st.session_state["analytics_ai_narrative"]
            if used_ai:
                st.success(f"**AI Coaching Summary (Gemini):** {narr_text}")
            else:
                st.info(narr_text)

    # 5. Study Plan Effectiveness
    st.markdown("---")
    st.subheader("5. Study Plan Effectiveness")
    sp = report.study_plan_effectiveness
    if not sp.has_plans:
        st.info("No study plans created yet. Generate one in **Study Planner** to track completion and time.")
    else:
        st.caption(f"Plan: **{sp.plan_title}** · Status: `{str(sp.plan_status).upper()}`")
        render_kpi_row(
            [
                ("Activities Completed", sp.activities_completed, None),
                ("Activities Pending / Active", sp.activities_pending + sp.activities_in_progress, None),
                ("Completion Rate", f"{sp.completion_percentage or 0.0:.1f}%", None),
                ("Learning Time (Completed / Planned)", f"{sp.completed_minutes} / {sp.planned_minutes} min", None),
                ("Overdue Activities", sp.delayed_count, None),
            ]
        )
        if sp.most_delayed_or_incomplete:
            st.markdown("#### Pending & Delayed Activities")
            delay_df = pd.DataFrame(
                [
                    {
                        "Activity": item.activity_title,
                        "Concept": item.concept_name or "General",
                        "Priority": item.priority.upper(),
                        "Scheduled Date": item.scheduled_date or "N/A",
                        "Overdue (Days)": item.overdue_days,
                        "Minutes": item.estimated_minutes,
                        "Status": format_status_label(item.completion_status),
                    }
                    for item in sp.most_delayed_or_incomplete
                ]
            )
            st.dataframe(delay_df, width="stretch", hide_index=True)
        else:
            st.success("[DONE] All active study plan activities have been completed!")


if __name__ == "__main__":
    st.set_page_config(
        page_title="Learning Analytics | ConceptBridge AI",
        page_icon="📊",
        layout="wide",
    )
    render_learning_analytics_page()
