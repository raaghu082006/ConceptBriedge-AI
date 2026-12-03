"""Shared sidebar components for ConceptBridge AI."""

from __future__ import annotations

from typing import Optional

import streamlit as st

from database.db import DatabaseError
from database.operations import create_student, get_all_students
from utils.logger import log_event


def render_student_sidebar() -> Optional[int]:
    """Render learner selection and profile creation in the Streamlit sidebar."""
    st.sidebar.header("Learner Profile")
    students = get_all_students()

    if students:
        options = {
            s["id"]: f"{s['name']} ({s['email']})" if s.get("email") else f"{s['name']} (#{s['id']})"
            for s in students
        }
        student_ids = list(options.keys())
        default_idx = 0
        if st.session_state.active_student_id in student_ids:
            default_idx = student_ids.index(st.session_state.active_student_id)

        selected_id = st.sidebar.selectbox(
            "Active Student",
            options=student_ids,
            index=default_idx,
            format_func=lambda sid: options[sid],
            key="student_selectbox",
        )
        st.session_state.active_student_id = selected_id
    else:
        st.sidebar.info("No learner profiles found yet. Create one below to get started.")
        st.session_state.active_student_id = None

    with st.sidebar.expander("Create New Student Profile", expanded=not bool(students)):
        with st.form("create_student_form", clear_on_submit=True):
            new_name = st.text_input("Full Name *", placeholder="Enter student name")
            new_email = st.text_input("Email (optional)", placeholder="student@example.com")
            submitted = st.form_submit_button("Create Profile", width="stretch")
            if submitted:
                try:
                    created = create_student(new_name, new_email or None)
                    st.session_state.active_student_id = created["id"]
                    st.session_state.selected_document_id = None
                    log_event(
                        f"Created student profile id={created['id']} via sidebar.",
                        logger_name="ui",
                    )
                    st.success(f"Profile created for {created['name']}.")
                    st.rerun()
                except DatabaseError as exc:
                    st.error(f"Could not create student profile: {exc}")

    return st.session_state.active_student_id
