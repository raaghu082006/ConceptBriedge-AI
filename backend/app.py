"""Main Streamlit entrypoint and navigation for ConceptBridge AI."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from database.db import ensure_database_initialized
from pages.adaptive_explanation import render_adaptive_explanation_page
from pages.concept_analysis import render_concept_analysis_page
from pages.dashboard import render_dashboard_page
from pages.learning_analytics import render_learning_analytics_page
from pages.learning_assistant import render_learning_assistant_page
from pages.learning_dashboard import render_learning_dashboard_page
from pages.practice_zone import render_practice_zone_page
from pages.quiz_generator import render_quiz_generator_page
from pages.quiz_results import render_quiz_results_page
from pages.study_planner import render_study_planner_page
from pages.take_quiz import render_take_quiz_page
from pages.upload_material import render_upload_material_page
from utils.session import init_common_session_state


def main() -> None:
    """Configure multipage navigation across all ConceptBridge AI workflows."""
    st.set_page_config(
        page_title="ConceptBridge AI",
        page_icon="📘",
        layout="wide",
    )
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()

    st.sidebar.markdown("## ConceptBridge AI")
    st.sidebar.caption("Bridging the gap between learning and understanding.")

    dashboard_home_page = st.Page(
        render_dashboard_page,
        title="Dashboard",
        icon="🏠",
        url_path="dashboard",
        default=True,
    )
    analytics_page = st.Page(
        render_learning_analytics_page,
        title="Learning Analytics",
        icon="📉",
        url_path="learning_analytics",
    )
    upload_page = st.Page(
        render_upload_material_page,
        title="Upload Material",
        icon="📄",
        url_path="upload_material",
    )
    concept_page = st.Page(
        render_concept_analysis_page,
        title="Concept Analysis",
        icon="🧠",
        url_path="concept_analysis",
    )
    quiz_gen_page = st.Page(
        render_quiz_generator_page,
        title="Quiz Generator",
        icon="📝",
        url_path="quiz_generator",
    )
    take_quiz_page = st.Page(
        render_take_quiz_page,
        title="Take Quiz",
        icon="✍️",
        url_path="take_quiz",
    )
    quiz_results_page = st.Page(
        render_quiz_results_page,
        title="Quiz Results",
        icon="📊",
        url_path="quiz_results",
    )
    dashboard_page = st.Page(
        render_learning_dashboard_page,
        title="Learning Dashboard",
        icon="📈",
        url_path="learning_dashboard",
    )
    practice_page = st.Page(
        render_practice_zone_page,
        title="Practice Zone",
        icon="🎯",
        url_path="practice_zone",
    )
    explanation_page = st.Page(
        render_adaptive_explanation_page,
        title="Adaptive Explanation",
        icon="💡",
        url_path="adaptive_explanation",
    )
    study_planner_page = st.Page(
        render_study_planner_page,
        title="Study Planner",
        icon="🗓️",
        url_path="study_planner",
    )
    learning_assistant_page = st.Page(
        render_learning_assistant_page,
        title="Learning Assistant",
        icon="💬",
        url_path="learning_assistant",
    )

    st.session_state["nav_pages"] = {
        "dashboard": dashboard_home_page,
        "learning_analytics": analytics_page,
        "learning_dashboard": dashboard_page,
        "upload_material": upload_page,
        "concept_analysis": concept_page,
        "quiz_generator": quiz_gen_page,
        "take_quiz": take_quiz_page,
        "quiz_results": quiz_results_page,
        "practice_zone": practice_page,
        "adaptive_explanation": explanation_page,
        "study_planner": study_planner_page,
        "learning_assistant": learning_assistant_page,
    }

    navigation = st.navigation(
        {
            "Overview": [
                dashboard_home_page,
                analytics_page,
                dashboard_page,
            ],
            "Materials & Concepts": [
                upload_page,
                concept_page,
            ],
            "Assessment & Practice": [
                quiz_gen_page,
                take_quiz_page,
                quiz_results_page,
                practice_page,
            ],
            "AI Tutoring & Planning": [
                explanation_page,
                study_planner_page,
                learning_assistant_page,
            ],
        }
    )
    navigation.run()


if __name__ == "__main__":
    main()
