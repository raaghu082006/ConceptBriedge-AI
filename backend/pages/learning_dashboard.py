"""Streamlit Learning Dashboard page showing knowledge gaps, progress, and recommendations."""

from __future__ import annotations

import sys
from pathlib import Path

import pandas as pd
import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from components.sidebar import render_student_sidebar
from database.db import ensure_database_initialized
from database.operations import get_student_practice_sessions
from modules.learning_profile import build_student_learning_profile
from modules.learning_recommender import generate_learning_recommendations
from utils.session import init_common_session_state


def render_learning_dashboard_page() -> None:
    """Render the Adaptive Learning Dashboard from real SQLite performance history."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()

    st.title("Learning Dashboard")
    st.caption(
        "ConceptBridge AI — Deterministic knowledge-gap analysis, progress trends, "
        "and personalized next study recommendations."
    )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to view your learning dashboard.")
        return

    profile = build_student_learning_profile(student_id)
    practice_sessions = get_student_practice_sessions(student_id)
    recommendations = generate_learning_recommendations(
        profile, practice_sessions=practice_sessions
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Overall Accuracy", f"{profile.overall_accuracy:.1f}%")
    m2.metric("Total Quizzes", profile.total_quizzes_attempted)
    m3.metric("Strong Concepts", len(profile.strong_concepts))
    m4.metric("Weak Concepts", len(profile.weak_concepts))

    if not profile.has_history:
        st.info(
            "No completed quiz attempts or practice sessions yet. "
            "Upload a PDF, extract concepts, and take a diagnostic quiz to populate your learning profile."
        )
        st.subheader("Recommended Next Steps")
        for rec in recommendations:
            with st.container(border=True):
                st.markdown(f"**[{rec.priority}] {rec.title}**")
                st.write(rec.description)
                st.caption(rec.rationale)
        return

    st.markdown("---")
    st.subheader("Knowledge Gap Summary")

    gap_rows = [
        {
            "Concept": g.concept_name,
            "Status": g.status,
            "Accuracy (%)": g.accuracy,
            "Correct": g.correct_count,
            "Incorrect": g.incorrect_count,
            "Attempts": g.attempt_count,
            "Confidence": f"{g.confidence_label} ({g.confidence * 100:.0f}%)",
            "Trend": g.trend.replace("_", " ").title(),
        }
        for g in profile.all_concept_gaps
    ]
    st.dataframe(pd.DataFrame(gap_rows), width="stretch", hide_index=True)

    c_left, c_right = st.columns(2)
    with c_left:
        st.markdown("#### Strong & Improving Concepts")
        if profile.strong_concepts or profile.improving_concepts:
            for g in [*profile.strong_concepts, *profile.improving_concepts]:
                suff_note = "" if g.has_sufficient_data else " *(low sample size)*"
                st.success(
                    f"**{g.concept_name}** — {g.status} ({g.accuracy:.1f}%, {g.attempt_count} Qs){suff_note}"
                )
        else:
            st.info("No Strong or Improving concepts yet.")

    with c_right:
        st.markdown("#### Weak Concepts (Needs Attention)")
        if profile.weak_concepts:
            for g in profile.weak_concepts:
                if g.status == "Critical Gap":
                    st.error(
                        f"**{g.concept_name}** — Critical Gap ({g.accuracy:.1f}%, {g.attempt_count} Qs)"
                    )
                else:
                    st.warning(
                        f"**{g.concept_name}** — Needs Revision ({g.accuracy:.1f}%, {g.attempt_count} Qs)"
                    )
        else:
            st.success("No weak concepts detected right now.")

    st.markdown("---")
    st.subheader("Progress Trends & Difficulty Breakdown")

    t_col1, t_col2 = st.columns(2)
    with t_col1:
        st.markdown("#### Accuracy Over Time")
        if profile.progress_over_time:
            trend_df = pd.DataFrame(
                [
                    {
                        "Step": p.step,
                        "Accuracy (%)": p.accuracy,
                        "Activity": p.label,
                    }
                    for p in profile.progress_over_time
                ]
            ).set_index("Step")
            st.line_chart(trend_df[["Accuracy (%)"]])
        else:
            st.info("Not enough activity points for a progress chart yet.")

    with t_col2:
        st.markdown("#### Performance by Difficulty")
        if profile.difficulty_performance:
            diff_df = pd.DataFrame(
                [
                    {
                        "Difficulty": d.difficulty,
                        "Questions": d.total_questions,
                        "Correct": d.correct_answers,
                        "Accuracy (%)": d.accuracy,
                    }
                    for d in profile.difficulty_performance
                ]
            )
            st.dataframe(diff_df, width="stretch", hide_index=True)
        else:
            st.info("No per-question difficulty data recorded yet.")

    st.markdown("---")
    st.subheader("Recommended Next Actions")
    for rec in recommendations:
        with st.container(border=True):
            r_c1, r_c2 = st.columns([4, 1])
            with r_c1:
                st.markdown(f"**{rec.title}**")
                st.write(rec.description)
                st.caption(rec.rationale)
            with r_c2:
                st.markdown(f"Priority: **{rec.priority}**")

    if profile.recent_activity:
        st.markdown("---")
        st.subheader("Recent Learning Activity")
        st.dataframe(pd.DataFrame(profile.recent_activity), width="stretch", hide_index=True)


if __name__ == "__main__":
    st.set_page_config(
        page_title="Learning Dashboard | ConceptBridge AI",
        page_icon="📈",
        layout="wide",
    )
    render_learning_dashboard_page()
