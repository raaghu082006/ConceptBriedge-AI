"""Streamlit page for reviewing deterministic quiz evaluation results and revision areas."""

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
from database.operations import get_quiz, get_student_attempts
from modules.quiz_evaluator import get_attempt_evaluation_results
from utils.session import init_common_session_state


def render_quiz_results_page() -> None:
    """Render detailed post-submission quiz feedback and concept performance."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()

    st.title("Quiz Results")
    st.caption(
        "ConceptBridge AI — Review deterministic scoring, explanations, source references, "
        "and concepts requiring revision."
    )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to view quiz results.")
        return

    attempts = [
        a for a in get_student_attempts(student_id) if a.get("status") == "submitted"
    ]
    if not attempts:
        st.info(
            "No submitted quiz attempts found yet. Complete a quiz in **Take Quiz** first."
        )
        return

    attempt_ids = [a["id"] for a in attempts]
    quiz_titles: dict[int, str] = {}
    for a in attempts:
        qid = int(a["quiz_id"])
        if qid not in quiz_titles:
            q = get_quiz(qid)
            quiz_titles[qid] = q["title"] if q else f"Quiz #{qid}"

    attempt_labels = {
        a["id"]: (
            f"Attempt #{a['id']} — {quiz_titles[int(a['quiz_id'])]} "
            f"({a['score']}/{a['total_questions']}, {a['accuracy']:.1f}%)"
        )
        for a in attempts
    }

    default_idx = (
        attempt_ids.index(st.session_state.last_submitted_attempt_id)
        if st.session_state.last_submitted_attempt_id in attempt_ids
        else 0
    )

    selected_attempt_id = st.selectbox(
        "Select Submitted Attempt",
        options=attempt_ids,
        index=default_idx,
        format_func=lambda aid: attempt_labels[aid],
        key="quiz_results_attempt_select",
    )
    st.session_state.last_submitted_attempt_id = selected_attempt_id

    result = get_attempt_evaluation_results(selected_attempt_id)
    if result is None:
        st.error("Unable to load evaluation results for this attempt.")
        return

    st.subheader(result.quiz_title)
    st.caption(
        f"Difficulty: **{result.difficulty}** | Submitted At: `{result.submitted_at or 'N/A'}`"
    )

    m1, m2, m3, m4 = st.columns(4)
    m1.metric("Final Score", f"{result.score_percentage:.1f}%")
    m2.metric("Correct", f"{result.correct_answers} / {result.total_questions}")
    m3.metric("Incorrect", result.incorrect_answers)
    m4.metric("Revision Areas", len(result.areas_requiring_revision))

    st.markdown("---")
    st.subheader("Concept-wise Performance")
    perf_df = pd.DataFrame(
        [
            {
                "Concept": c.concept_name,
                "Correct": c.correct_answers,
                "Incorrect": c.incorrect_answers,
                "Total": c.total_questions,
                "Accuracy (%)": c.accuracy,
                "Status": "Needs Revision" if c.needs_revision else "On Track",
            }
            for c in result.concept_performance
        ]
    )
    st.dataframe(perf_df, width="stretch", hide_index=True)

    if result.areas_requiring_revision:
        st.warning("Areas Requiring Revision (< 70% accuracy):")
        for area in result.areas_requiring_revision:
            st.markdown(
                f"- **{area.concept_name}**: {area.correct_answers}/{area.total_questions} "
                f"correct ({area.accuracy:.1f}%)"
            )
    else:
        st.success("Great work! All tested concepts scored 70% or higher.")

    st.markdown("---")
    st.subheader("Question-by-Question Feedback")

    for idx, fb in enumerate(result.question_feedback, start=1):
        status_icon = "✅ Correct" if fb.is_correct else "❌ Incorrect"
        pages_str = (
            ", ".join(f"Page {p}" for p in fb.source_pages)
            if fb.source_pages
            else (fb.source_reference or "N/A")
        )
        with st.container(border=True):
            c_left, c_right = st.columns([3, 1])
            with c_left:
                st.markdown(f"#### Q{idx}. {fb.question_text}")
            with c_right:
                st.markdown(f"**{status_icon}**")

            st.caption(
                f"Concept: **{fb.concept_name}** | Difficulty: **{fb.difficulty}** | Source: {pages_str}"
            )

            st.markdown(
                f"**Your Answer:** `{fb.selected_answer or 'Unanswered'}`  \n"
                f"**Correct Answer:** `{fb.correct_answer}`"
            )
            st.markdown(f"**Explanation:** {fb.explanation}")

            if fb.source_evidence:
                with st.expander("Supporting Source Evidence"):
                    for excerpt in fb.source_evidence:
                        st.info(f'"{excerpt}"')


if __name__ == "__main__":
    st.set_page_config(
        page_title="Quiz Results | ConceptBridge AI",
        page_icon="📊",
        layout="wide",
    )
    render_quiz_results_page()
