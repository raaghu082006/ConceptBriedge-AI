"""Streamlit Practice Zone page for targeted remedial MCQ practice on weak concepts."""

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
from database.db import DatabaseError, ensure_database_initialized
from database.operations import get_student_concepts, get_student_practice_sessions
from modules.ai_engine import (
    AIAuthenticationError,
    AIConfigurationError,
    AIEngineError,
    AIModelError,
    AINetworkError,
    AIRateLimitError,
)
from modules.knowledge_gap_detector import detect_student_knowledge_gaps
from modules.practice_generator import (
    PracticeGenerationError,
    PracticeGenerationRequest,
    generate_practice_questions,
    submit_practice_session,
)
from utils.logger import log_event, log_unexpected_exception, redact_sensitive_data
from utils.session import init_common_session_state


def render_practice_zone_page() -> None:
    """Render the targeted Practice Zone for reinforcing weak concepts."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()
    settings = get_settings()

    st.title("Practice Zone")
    st.caption(
        "ConceptBridge AI — Generate targeted remedial practice drills on weak concepts "
        "and track mastery improvements."
    )

    if settings.is_llm_configured:
        st.caption(f"AI Engine: **Gemini** (`{settings.llm_model}`) — API key configured")
    else:
        st.warning(
            "Gemini API credentials are not configured in `.env`. "
            "Configure `LLM_API_KEY` before generating practice questions."
        )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to start practicing.")
        return

    all_concepts = get_student_concepts(student_id)
    if not all_concepts:
        st.info(
            "No extracted concepts found yet. Upload a PDF and run **Concept Analysis** first."
        )
        return

    gaps = detect_student_knowledge_gaps(student_id)
    gap_by_cid = {g.concept_id: g for g in gaps}
    weak_gaps = [g for g in gaps if g.status in ("Critical Gap", "Needs Revision")]

    st.subheader("1. Select Concept & Practice Settings")

    if weak_gaps:
        st.warning(
            f"Detected **{len(weak_gaps)}** weak concept(s) needing attention: "
            + ", ".join(f"**{g.concept_name}** ({g.status}, {g.accuracy:.0f}%)" for g in weak_gaps)
        )
        candidate_concepts = [
            next(c for c in all_concepts if c["id"] == g.concept_id)
            for g in weak_gaps
            if any(c["id"] == g.concept_id for c in all_concepts)
        ]
        show_all = st.checkbox(
            "Include all extracted concepts (not only weak concepts)",
            value=False,
            key="practice_show_all_concepts",
        )
        if show_all:
            candidate_concepts = all_concepts
    else:
        st.info(
            "No concepts are currently flagged as Needs Revision or Critical Gap. "
            "You can practice any extracted concept below."
        )
        candidate_concepts = all_concepts

    concept_map = {c["id"]: c for c in candidate_concepts}
    concept_ids = list(concept_map.keys())

    def _format_concept_option(cid: int) -> str:
        c = concept_map[cid]
        g = gap_by_cid.get(cid)
        if g:
            return f"{c['concept_name']} — {g.status} ({g.accuracy:.0f}%, {g.attempt_count} Qs)"
        return f"{c['concept_name']} ({c.get('difficulty_label', 'Intermediate')})"

    p_col1, p_col2, p_col3 = st.columns([2, 1, 1])
    with p_col1:
        selected_cid = st.selectbox(
            "Target Concept",
            options=concept_ids,
            format_func=_format_concept_option,
            key="practice_concept_select",
        )
    with p_col2:
        q_count = st.selectbox(
            "Question Count",
            options=[3, 5, 10],
            index=1,
            key="practice_q_count",
        )
    with p_col3:
        diff_choice = st.selectbox(
            "Target Difficulty",
            options=["Auto", "Beginner", "Intermediate", "Advanced"],
            index=0,
            key="practice_diff_choice",
        )

    if st.button("Generate Practice", type="primary", key="generate_practice_btn"):
        try:
            req = PracticeGenerationRequest(
                student_id=student_id,
                concept_id=selected_cid,
                question_count=int(q_count),
                target_difficulty=None if diff_choice == "Auto" else diff_choice,  # type: ignore[arg-type]
            )
            with st.spinner("Generating targeted practice questions with Gemini..."):
                report = generate_practice_questions(req)

            if report.status in ("completed", "partial") and report.questions:
                st.session_state.practice_active_bundle = report.model_dump()
                st.session_state.practice_answers = {}
                st.session_state.practice_last_result = None
                if report.status == "completed":
                    st.success(
                        f"Generated **{report.generated_count}** targeted practice questions for **{report.concept_name}**."
                    )
                else:
                    st.warning(
                        f"Generated **{report.generated_count}** of **{report.requested_count}** requested questions "
                        f"({report.rejected_count} rejected)."
                    )
            else:
                st.error(report.error or "No valid practice questions could be generated.")
            log_event(
                f"Generated practice drill for student_id={student_id}, concept_id={selected_cid}, status={report.status}.",
                logger_name="ui",
            )
        except (
            AIConfigurationError,
            AIAuthenticationError,
            AIRateLimitError,
            AINetworkError,
            AIModelError,
            AIEngineError,
            PracticeGenerationError,
            DatabaseError,
        ) as exc:
            st.error(f"Practice generation failed: {redact_sensitive_data(str(exc))}")
        except Exception as exc:
            log_unexpected_exception("practice_zone_page", exc)
            st.error(f"Unexpected error generating practice: {redact_sensitive_data(str(exc))}")

    bundle = st.session_state.get("practice_active_bundle")
    if bundle and bundle.get("student_id") == student_id and bundle.get("questions"):
        st.markdown("---")
        questions = bundle["questions"]
        st.subheader(
            f"2. Practice Session: {bundle['concept_name']} ({len(questions)} Questions)"
        )

        answers: dict[int, str] = st.session_state.get("practice_answers", {})
        for idx, q in enumerate(questions):
            options = list(q.get("options") or [])
            saved = answers.get(idx)
            radio_idx = options.index(saved) if saved in options else None
            with st.container(border=True):
                st.markdown(f"**Q{idx + 1}. {q['question_text']}**")
                choice = st.radio(
                    "Choose an option:",
                    options=options,
                    index=radio_idx,
                    key=f"practice_q_{bundle['concept_id']}_{idx}",
                )
                if choice is not None:
                    answers[idx] = choice
                    st.session_state.practice_answers = answers

        if st.button("Submit Practice Answers", type="primary", key="submit_practice_btn"):
            try:
                result = submit_practice_session(
                    student_id,
                    int(bundle["concept_id"]),
                    questions,
                    answers,
                )
                st.session_state.practice_last_result = result.model_dump()
                st.session_state.practice_active_bundle = None
                st.session_state.practice_answers = {}
                st.rerun()
            except Exception as exc:
                st.error(f"Could not submit practice session: {exc}")

    last_res = st.session_state.get("practice_last_result")
    if last_res and last_res.get("student_id") == student_id:
        st.markdown("---")
        st.subheader(f"Practice Feedback: {last_res['concept_name']}")
        r1, r2, r3 = st.columns(3)
        r1.metric("Practice Score", f"{last_res['accuracy']:.1f}%")
        r2.metric("Correct", f"{last_res['correct_answers']} / {last_res['total_questions']}")
        r3.metric("Incorrect", last_res["incorrect_answers"])

        for fb in last_res.get("feedback", []):
            icon = "✅ Correct" if fb["is_correct"] else "❌ Incorrect"
            with st.container(border=True):
                st.markdown(f"**Q{fb['question_index'] + 1}. {fb['question_text']}** — {icon}")
                st.markdown(
                    f"**Your Answer:** `{fb['selected_answer'] or 'Unanswered'}` | "
                    f"**Correct Answer:** `{fb['correct_answer']}`"
                )
                st.markdown(f"**Explanation:** {fb['explanation']}")
                if fb.get("source_evidence"):
                    st.caption("Evidence: " + " | ".join(fb["source_evidence"]))

    st.markdown("---")
    st.subheader("3. Practice Performance History")
    history = get_student_practice_sessions(student_id)
    if not history:
        st.info("No completed practice sessions yet.")
    else:
        hist_df = pd.DataFrame(
            [
                {
                    "Session ID": h["id"],
                    "Concept": h["concept_name"],
                    "Score": f"{h['correct_answers']}/{h['total_questions']}",
                    "Accuracy (%)": h["accuracy"],
                    "Completed At": h["created_at"],
                }
                for h in history
            ]
        )
        st.dataframe(hist_df, width="stretch", hide_index=True)


if __name__ == "__main__":
    st.set_page_config(
        page_title="Practice Zone | ConceptBridge AI",
        page_icon="🎯",
        layout="wide",
    )
    render_practice_zone_page()
