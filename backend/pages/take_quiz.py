"""Streamlit page for taking diagnostic MCQ quizzes safely without answer leaks."""

from __future__ import annotations

import sys
from pathlib import Path

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from components.sidebar import render_student_sidebar
from database.db import (
    DatabaseError,
    DuplicateRecordError,
    ensure_database_initialized,
)
from database.operations import (
    create_quiz_attempt,
    get_quiz_with_questions,
    get_student_attempts,
    get_student_quizzes,
)
from modules.quiz_evaluator import submit_quiz_and_evaluate
from utils.logger import log_event, log_unexpected_exception
from utils.session import init_common_session_state


def _get_or_create_active_attempt(student_id: int, quiz_id: int) -> dict:
    """Reuse an existing in_progress attempt or create one without duplicating attempts."""
    attempts = get_student_attempts(student_id, quiz_id=quiz_id)
    in_progress = next((a for a in attempts if a.get("status") == "in_progress"), None)
    if in_progress is not None:
        return in_progress
    return create_quiz_attempt(student_id, quiz_id)


def render_take_quiz_page() -> None:
    """Render the one-question-at-a-time quiz-taking workflow."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()

    st.title("Take Quiz")
    st.caption(
        "ConceptBridge AI — Complete your diagnostic quiz. Correct answers and explanations "
        "remain hidden until final submission."
    )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to take a quiz.")
        return

    quizzes = [q for q in get_student_quizzes(student_id) if q.get("total_questions", 0) > 0]
    if not quizzes:
        st.info(
            "No quizzes available yet for this student. "
            "Generate a quiz in **Quiz Generator** first."
        )
        return

    quiz_ids = [q["id"] for q in quizzes]
    quiz_by_id = {q["id"]: q for q in quizzes}
    default_idx = (
        quiz_ids.index(st.session_state.active_quiz_id)
        if st.session_state.active_quiz_id in quiz_ids
        else 0
    )

    selected_quiz_id = st.selectbox(
        "Select Quiz",
        options=quiz_ids,
        index=default_idx,
        format_func=lambda qid: (
            f"#{qid} — {quiz_by_id[qid]['title']} "
            f"({quiz_by_id[qid].get('difficulty_label', 'Intermediate')}, "
            f"{quiz_by_id[qid]['total_questions']} questions)"
        ),
        key="take_quiz_selector",
    )
    st.session_state.active_quiz_id = selected_quiz_id

    # Fetch quiz WITHOUT correct answers or explanations
    quiz_data = get_quiz_with_questions(selected_quiz_id, include_answers=False)
    if quiz_data is None or not quiz_data.get("questions"):
        st.warning("This quiz contains no questions.")
        return

    questions = quiz_data["questions"]
    total_questions = len(questions)

    # Check if student just submitted this quiz in this session or wants to start/resume an attempt
    past_attempts = get_student_attempts(student_id, quiz_id=selected_quiz_id)
    submitted_attempts = [a for a in past_attempts if a.get("status") == "submitted"]
    in_progress_attempt = next(
        (a for a in past_attempts if a.get("status") == "in_progress"), None
    )

    if in_progress_attempt is None:
        if submitted_attempts:
            latest_sub = submitted_attempts[0]
            st.success(
                f"Latest completed attempt (#{latest_sub['id']}): "
                f"**{latest_sub['score']} / {latest_sub['total_questions']}** "
                f"({latest_sub['accuracy']:.1f}%). View full feedback in **Quiz Results**."
            )
            if st.button("Start New Attempt", type="primary", key=f"start_new_attempt_{selected_quiz_id}"):
                attempt = _get_or_create_active_attempt(student_id, selected_quiz_id)
                st.session_state.quiz_answers[attempt["id"]] = {}
                st.session_state.quiz_question_index[attempt["id"]] = 0
                st.session_state.confirm_submit_attempt_id = None
                st.rerun()
            return
        attempt = _get_or_create_active_attempt(student_id, selected_quiz_id)
    else:
        attempt = in_progress_attempt

    attempt_id = int(attempt["id"])
    if attempt_id not in st.session_state.quiz_answers:
        st.session_state.quiz_answers[attempt_id] = {}
    if attempt_id not in st.session_state.quiz_question_index:
        st.session_state.quiz_question_index[attempt_id] = 0

    current_idx = min(
        max(0, int(st.session_state.quiz_question_index[attempt_id])),
        total_questions - 1,
    )
    st.session_state.quiz_question_index[attempt_id] = current_idx

    answers_map: dict[int, str] = st.session_state.quiz_answers[attempt_id]
    answered_count = sum(1 for q in questions if answers_map.get(int(q["id"])))

    st.progress(
        (current_idx + 1) / total_questions,
        text=f"Question {current_idx + 1} of {total_questions} | Answered: {answered_count}/{total_questions}",
    )

    current_q = questions[current_idx]
    qid = int(current_q["id"])
    options = list(current_q.get("options") or [])
    saved_choice = answers_map.get(qid)
    radio_index = options.index(saved_choice) if saved_choice in options else None

    with st.container(border=True):
        meta_c1, meta_c2 = st.columns([3, 1])
        with meta_c1:
            st.caption(
                f"Concept: **{current_q.get('concept_name') or 'General'}**"
            )
        with meta_c2:
            st.caption(
                f"Difficulty: **{current_q.get('difficulty_label', 'Intermediate')}**"
            )

        st.markdown(f"### Q{current_idx + 1}. {current_q['question_text']}")

        chosen = st.radio(
            "Select your answer:",
            options=options,
            index=radio_index,
            key=f"quiz_radio_{attempt_id}_{qid}",
        )
        if chosen is not None:
            answers_map[qid] = chosen
            st.session_state.quiz_answers[attempt_id] = answers_map

    answered_count = sum(1 for q in questions if answers_map.get(int(q["id"])))

    nav_col1, nav_col2, nav_col3 = st.columns([1, 1, 2])
    with nav_col1:
        if st.button(
            "← Previous",
            disabled=(current_idx == 0),
            width="stretch",
            key=f"prev_btn_{attempt_id}",
        ):
            st.session_state.quiz_question_index[attempt_id] = current_idx - 1
            st.session_state.confirm_submit_attempt_id = None
            st.rerun()
    with nav_col2:
        if st.button(
            "Next →",
            disabled=(current_idx >= total_questions - 1),
            width="stretch",
            key=f"next_btn_{attempt_id}",
        ):
            st.session_state.quiz_question_index[attempt_id] = current_idx + 1
            st.session_state.confirm_submit_attempt_id = None
            st.rerun()
    with nav_col3:
        if st.session_state.confirm_submit_attempt_id != attempt_id:
            if st.button(
                "Submit Quiz",
                type="primary",
                width="stretch",
                key=f"submit_req_btn_{attempt_id}",
            ):
                st.session_state.confirm_submit_attempt_id = attempt_id
                st.rerun()

    if st.session_state.confirm_submit_attempt_id == attempt_id:
        st.markdown("---")
        unanswered = total_questions - answered_count
        if unanswered > 0:
            st.warning(
                f"You have answered **{answered_count} of {total_questions}** questions "
                f"({unanswered} unanswered). Unanswered questions will be marked incorrect. "
                "Confirm final submission?"
            )
        else:
            st.info(
                f"All **{total_questions}** questions answered. Ready for final evaluation?"
            )

        conf_c1, conf_c2 = st.columns(2)
        with conf_c1:
            if st.button(
                "Confirm Final Submission",
                type="primary",
                width="stretch",
                key=f"confirm_submit_btn_{attempt_id}",
            ):
                try:
                    evaluation = submit_quiz_and_evaluate(attempt_id, answers_map)
                    st.session_state.last_submitted_attempt_id = attempt_id
                    st.session_state.confirm_submit_attempt_id = None
                    st.session_state.quiz_answers.pop(attempt_id, None)
                    st.session_state.quiz_question_index.pop(attempt_id, None)
                    log_event(
                        f"Student id={student_id} submitted attempt_id={attempt_id} for quiz_id={selected_quiz_id}.",
                        logger_name="ui",
                    )
                    st.success(
                        f"Quiz submitted! Score: **{evaluation.correct_answers}/{evaluation.total_questions}** "
                        f"({evaluation.score_percentage:.1f}%). Open **Quiz Results** in the sidebar for full feedback."
                    )
                except DuplicateRecordError:
                    st.session_state.confirm_submit_attempt_id = None
                    st.session_state.last_submitted_attempt_id = attempt_id
                    st.warning("This quiz attempt was already submitted.")
                except DatabaseError as exc:
                    st.error(f"Could not submit quiz attempt: {exc}")
                except Exception as exc:
                    log_unexpected_exception("take_quiz_page", exc)
                    st.error(f"Unexpected error during submission: {exc}")
        with conf_c2:
            if st.button(
                "Review Answers",
                width="stretch",
                key=f"cancel_submit_btn_{attempt_id}",
            ):
                st.session_state.confirm_submit_attempt_id = None
                st.rerun()


if __name__ == "__main__":
    st.set_page_config(
        page_title="Take Quiz | ConceptBridge AI",
        page_icon="✍️",
        layout="wide",
    )
    render_take_quiz_page()
