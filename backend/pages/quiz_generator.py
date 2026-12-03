"""Streamlit page for configuring and generating diagnostic quizzes via Gemini AI."""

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
from config.settings import get_settings
from database.db import DatabaseError, DatabaseIntegrityError, ensure_database_initialized
from database.operations import (
    delete_quiz,
    get_document_concepts,
    get_quizzes_by_document,
    get_student_documents,
)
from modules.ai_engine import (
    AIAuthenticationError,
    AIConfigurationError,
    AIEngineError,
    AIModelError,
    AINetworkError,
    AIRateLimitError,
)
from modules.quiz_generator import QuizGenerationError, generate_quiz_for_document
from modules.quiz_schemas import QuizGenerationRequest
from utils.logger import log_event, log_unexpected_exception, redact_sensitive_data
from utils.session import init_common_session_state


def render_quiz_generator_page() -> None:
    """Render the Gemini AI Diagnostic Quiz Configuration & Generation page."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()
    settings = get_settings()

    st.title("Quiz Generator")
    st.caption(
        "ConceptBridge AI — Generate concept-grounded multiple-choice diagnostic quizzes "
        "from your validated concepts using Gemini AI."
    )

    if settings.is_llm_configured:
        st.caption(
            f"AI Engine: **Gemini** (`{settings.llm_model}`) — API key configured"
        )
    else:
        st.warning(
            "Gemini API credentials are not configured in `.env`. "
            "Set `LLM_PROVIDER`, `LLM_API_KEY`, and `LLM_MODEL` before generating quizzes."
        )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to generate quizzes.")
        return

    documents = get_student_documents(student_id)
    if not documents:
        st.info(
            "No uploaded documents found for this student. "
            "Upload a PDF in **Upload Material** and extract concepts in **Concept Analysis** first."
        )
        return

    doc_ids = [d["id"] for d in documents]
    doc_by_id = {d["id"]: d for d in documents}
    default_idx = (
        doc_ids.index(st.session_state.selected_document_id)
        if st.session_state.selected_document_id in doc_ids
        else 0
    )

    selected_doc_id = st.selectbox(
        "1. Select Source Document",
        options=doc_ids,
        index=default_idx,
        format_func=lambda did: (
            f"#{did} — {doc_by_id[did]['filename']} "
            f"(PDF: {doc_by_id[did]['extraction_status']})"
        ),
        key="quiz_gen_doc_select",
    )
    st.session_state.selected_document_id = selected_doc_id

    concepts = get_document_concepts(selected_doc_id)
    st.info(
        f"Available validated concepts for this document: **{len(concepts)}**. "
        "Quiz generation uses Gemini AI and runs only when you click **Generate Quiz**."
    )

    if not concepts:
        st.warning(
            "This document does not have validated extracted concepts yet. "
            "Open **Concept Analysis** and extract concepts before generating a quiz."
        )
        return

    st.subheader("2. Configure Diagnostic Quiz")

    col1, col2 = st.columns(2)
    with col1:
        difficulty = st.selectbox(
            "Difficulty Level",
            options=["Beginner", "Intermediate", "Advanced", "Mixed"],
            index=1,
            key=f"quiz_diff_{selected_doc_id}",
        )
    with col2:
        question_count = st.selectbox(
            "Number of Questions",
            options=[5, 10, 15, 20],
            index=0,
            key=f"quiz_count_{selected_doc_id}",
        )

    concept_options = {c["id"]: f"{c['concept_name']} ({c.get('difficulty_label', 'Intermediate')})" for c in concepts}
    selected_concept_ids = st.multiselect(
        "Optional: Focus on Specific Concepts (leave empty to cover all concepts)",
        options=list(concept_options.keys()),
        format_func=lambda cid: concept_options[cid],
        key=f"quiz_concepts_{selected_doc_id}",
    )

    custom_title = st.text_input(
        "Optional Quiz Title",
        placeholder=f"{doc_by_id[selected_doc_id]['filename']} — {difficulty} Diagnostic Quiz",
        key=f"quiz_title_{selected_doc_id}",
    )

    generate_clicked = st.button(
        "Generate Quiz",
        type="primary",
        key=f"generate_quiz_btn_{selected_doc_id}",
    )

    if generate_clicked:
        progress_bar = st.progress(0, text="Preparing validated concepts for Gemini...")

        def _on_progress(current: int, total: int, message: str) -> None:
            pct = int((current / max(1, total)) * 90)
            progress_bar.progress(pct, text=message)

        try:
            req = QuizGenerationRequest(
                document_id=selected_doc_id,
                difficulty=difficulty,
                question_count=int(question_count),
                selected_concept_ids=selected_concept_ids or None,
                title=custom_title.strip() or None,
            )
            with st.spinner("Generating and validating MCQ questions with Gemini..."):
                report = generate_quiz_for_document(
                    req,
                    progress_callback=_on_progress,
                )
            progress_bar.progress(100, text="Quiz generation complete.")
            st.session_state.quiz_generation_reports[selected_doc_id] = report.model_dump()

            if report.status == "completed":
                st.session_state.active_quiz_id = report.quiz_id
                st.success(
                    f"Generated quiz **#{report.quiz_id}: {report.title}** "
                    f"with **{report.generated_count}** validated MCQ question(s). "
                    "Open **Take Quiz** in the sidebar to begin."
                )
            elif report.status == "partial":
                st.session_state.active_quiz_id = report.quiz_id
                st.warning(
                    f"Generated **{report.generated_count}** of **{report.requested_count}** requested "
                    f"question(s) for quiz **#{report.quiz_id}** ({report.rejected_count} rejected). "
                    "You can still take this quiz under **Take Quiz**."
                )
            else:
                st.error(
                    report.error
                    or "No generated questions passed validation. Check details below."
                )

            log_event(
                f"User triggered quiz generation for document_id={selected_doc_id}: "
                f"status={report.status}, quiz_id={report.quiz_id}",
                logger_name="ui",
            )
        except AIConfigurationError as exc:
            progress_bar.empty()
            st.error(f"Configuration Error: {exc}")
        except AIAuthenticationError as exc:
            progress_bar.empty()
            st.error(f"Authentication Error: {exc}")
        except AIRateLimitError as exc:
            progress_bar.empty()
            st.error(f"Rate Limit / Quota Error: {exc}")
        except AINetworkError as exc:
            progress_bar.empty()
            st.error(f"Network Error: {exc}")
        except AIModelError as exc:
            progress_bar.empty()
            st.error(f"Model Error: {exc}")
        except (AIEngineError, QuizGenerationError, DatabaseError) as exc:
            progress_bar.empty()
            st.error(f"Quiz Generation Failed: {redact_sensitive_data(str(exc))}")
        except Exception as exc:
            progress_bar.empty()
            log_unexpected_exception("quiz_generator_page", exc)
            st.error(f"Unexpected error generating quiz: {redact_sensitive_data(str(exc))}")

    latest_report = st.session_state.get("quiz_generation_reports", {}).get(selected_doc_id)
    if latest_report:
        warnings = latest_report.get("warnings") or []
        rejected = latest_report.get("rejected_questions") or []
        if warnings:
            with st.expander(f"Generation Warnings ({len(warnings)})", expanded=False):
                for w in warnings:
                    st.warning(w)
        if rejected:
            with st.expander(
                f"Rejected Generated Questions ({len(rejected)})", expanded=False
            ):
                for item in rejected:
                    st.markdown(
                        f"- **{item.get('question_text', 'Question')[:100]}**: {item.get('reason')}"
                    )

    st.markdown("---")
    st.subheader("3. Generated Quizzes for This Document")
    quizzes = get_quizzes_by_document(selected_doc_id, student_id=student_id)
    if not quizzes:
        st.info("No quizzes generated for this document yet.")
        return

    quiz_df = pd.DataFrame(
        [
            {
                "Quiz ID": q["id"],
                "Title": q["title"],
                "Difficulty": q.get("difficulty_label", q["difficulty"]),
                "Questions": q["total_questions"],
                "Status": q.get("status", "ready"),
                "Created At": q["created_at"],
            }
            for q in quizzes
        ]
    )
    st.dataframe(quiz_df, width="stretch", hide_index=True)

    quiz_ids = [q["id"] for q in quizzes]
    quiz_labels = {
        q["id"]: f"#{q['id']} — {q['title']} ({q['total_questions']} Qs)" for q in quizzes
    }
    selected_manage_id = st.selectbox(
        "Select quiz to set active or manage",
        options=quiz_ids,
        format_func=lambda qid: quiz_labels[qid],
        key=f"manage_quiz_select_{selected_doc_id}",
    )

    m_col1, m_col2 = st.columns(2)
    with m_col1:
        if st.button("Set as Active Quiz for Taking", key=f"activate_quiz_{selected_manage_id}"):
            st.session_state.active_quiz_id = selected_manage_id
            st.success(
                f"Quiz #{selected_manage_id} selected. Open **Take Quiz** in the sidebar."
            )
    with m_col2:
        if st.session_state.confirm_delete_quiz_id != selected_manage_id:
            if st.button("Delete Quiz", key=f"req_del_quiz_{selected_manage_id}"):
                st.session_state.confirm_delete_quiz_id = selected_manage_id
                st.rerun()
        else:
            st.warning(f"Confirm deleting quiz #{selected_manage_id}?")
            dy, dn = st.columns(2)
            if dy.button("Confirm Delete", type="primary", key=f"conf_del_quiz_{selected_manage_id}"):
                try:
                    delete_quiz(selected_manage_id)
                    st.session_state.confirm_delete_quiz_id = None
                    if st.session_state.active_quiz_id == selected_manage_id:
                        st.session_state.active_quiz_id = None
                    st.success("Quiz deleted safely.")
                    st.rerun()
                except DatabaseIntegrityError as exc:
                    st.session_state.confirm_delete_quiz_id = None
                    st.error(f"Deletion blocked: {exc}")
            if dn.button("Cancel", key=f"cancel_del_quiz_{selected_manage_id}"):
                st.session_state.confirm_delete_quiz_id = None
                st.rerun()


if __name__ == "__main__":
    st.set_page_config(
        page_title="Quiz Generator | ConceptBridge AI",
        page_icon="📝",
        layout="wide",
    )
    render_quiz_generator_page()
