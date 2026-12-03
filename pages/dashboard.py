"""Main Streamlit Dashboard home overview for ConceptBridge AI."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import format_status_label, render_page_header
from components.metric_cards import render_action_card, render_kpi_row
from components.sidebar import render_student_sidebar
from database.db import ensure_database_initialized
from database.operations import (
    get_student_concepts,
    get_student_documents,
    list_student_chat_conversations,
)
from modules.document_embeddings import get_embedding_coverage
from modules.learning_analytics import build_student_learning_analytics
from modules.learning_recommender import get_recommendations_for_student
from utils.session import init_common_session_state


def render_dashboard_page() -> None:
    """Render the unified student overview dashboard using real SQLite records."""
    ensure_database_initialized()
    init_common_session_state()

    render_page_header(
        "Dashboard",
        "Your centralized workspace for uploaded notes, diagnostics, adaptive tutoring, and study schedules.",
        show_ai_status=True,
    )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info(
            "Create or select a student profile in the sidebar to inspect materials, quizzes, analytics, and personalized plans."
        )
        return

    documents = get_student_documents(student_id)
    concepts = get_student_concepts(student_id)
    conversations = list_student_chat_conversations(student_id, include_archived=False)
    emb_cov = get_embedding_coverage(student_id)
    analytics = build_student_learning_analytics(student_id, date_range="all")
    ov = analytics.overview
    recs = get_recommendations_for_student(student_id)

    diag_str = (
        f"{ov.diagnostic_quiz_accuracy:.1f}%"
        if ov.diagnostic_quiz_accuracy is not None
        else "N/A"
    )
    prac_str = (
        f"{ov.practice_accuracy:.1f}%"
        if ov.practice_accuracy is not None
        else "N/A"
    )
    plan_str = (
        f"{ov.study_plan_completion_pct:.0f}%"
        if ov.study_plan_completion_pct is not None
        else "No Plan"
    )

    st.subheader(f"Learner Overview — {ov.student_name}")
    render_kpi_row(
        [
            ("Uploaded Documents", len(documents), None),
            ("Extracted Concepts", len(concepts), None),
            ("Diagnostic Quiz Accuracy", diag_str, None),
            ("Practice Accuracy", prac_str, None),
            ("Study Plan Progress", plan_str, None),
        ]
    )

    c_info1, c_info2 = st.columns(2)
    with c_info1:
        with st.container(border=True):
            st.markdown("**Knowledge & Study Summary**")
            if ov.has_quiz_history or ov.has_practice_history:
                st.write(
                    f"- **Strong:** {ov.strong_concepts_count} · **Improving:** {ov.improving_concepts_count} · "
                    f"**Needs Revision:** {ov.needs_revision_count} · **Critical Gaps:** {ov.critical_gaps_count}"
                )
            else:
                st.info("No completed quizzes or practice drills yet — start with a diagnostic quiz or practice session.")
            st.caption(
                f"Active Chat Threads: **{len(conversations)}** · "
                f"Semantic Search Indexed Chunks: **{emb_cov['embedded_chunks']} / {emb_cov['total_chunks']}**"
            )

    with c_info2:
        with st.container(border=True):
            st.markdown("**Top Recommended Next Steps**")
            if recs:
                for rec in recs[:3]:
                    st.write(f"- **[{rec.priority}] {rec.title}** — {rec.description}")
            else:
                st.caption("Upload a document and extract concepts to receive tailored study recommendations.")

    st.markdown("---")
    st.subheader("Quick Actions")
    q1, q2, q3 = st.columns(3)
    with q1:
        render_action_card(
            "1. Upload & Index PDFs",
            "Upload textbooks or notes, extract chunks, and index semantic embeddings.",
            "Open Upload Material",
            "upload_material",
            "Upload Material",
            key="dash_go_upload",
        )
        render_action_card(
            "4. Practice Zone",
            "Drill weak concepts with targeted remedial MCQ practice.",
            "Open Practice Zone",
            "practice_zone",
            "Practice Zone",
            key="dash_go_practice",
        )
    with q2:
        render_action_card(
            "2. Concept Analysis",
            "Extract and inspect grounded concepts with page citations.",
            "Open Concept Analysis",
            "concept_analysis",
            "Concept Analysis",
            key="dash_go_concepts",
        )
        render_action_card(
            "5. Study Planner",
            "Build a balanced daily schedule prioritized by knowledge gaps.",
            "Open Study Planner",
            "study_planner",
            "Study Planner",
            key="dash_go_planner",
        )
    with q3:
        render_action_card(
            "3. Quizzes & Analytics",
            "Generate diagnostic quizzes or inspect deep progress trends & CSV export.",
            "Open Learning Analytics",
            "learning_analytics",
            "Learning Analytics",
            key="dash_go_analytics",
        )
        render_action_card(
            "6. Learning Assistant",
            "Chat with your grounded AI tutor using hybrid semantic + keyword retrieval.",
            "Open Learning Assistant",
            "learning_assistant",
            "Learning Assistant",
            key="dash_go_assistant",
        )

    if analytics.concept_mastery:
        st.markdown("---")
        st.subheader("Concept Status Snapshot")
        for cm in analytics.concept_mastery[:6]:
            st.write(
                f"- **{cm.concept_name}**: {format_status_label(cm.classification)} "
                f"({cm.overall_accuracy:.1f}% across {cm.attempt_count} attempt(s))"
            )


if __name__ == "__main__":
    st.set_page_config(
        page_title="Dashboard | ConceptBridge AI",
        page_icon="📘",
        layout="wide",
    )
    render_dashboard_page()
