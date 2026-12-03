"""Shared Streamlit session state initialization helpers."""

from __future__ import annotations

from typing import Any

import streamlit as st


def init_common_session_state() -> None:
    """Initialize shared session keys across ConceptBridge AI pages."""
    defaults: dict[str, Any] = {
        "active_student_id": None,
        "selected_document_id": None,
        "last_processing_warnings": [],
        "confirm_delete_doc_id": None,
        "confirm_delete_concepts_doc_id": None,
        "concept_extraction_reports": {},
        "active_quiz_id": None,
        "last_submitted_attempt_id": None,
        "quiz_answers": {},
        "quiz_question_index": {},
        "confirm_submit_attempt_id": None,
        "confirm_delete_quiz_id": None,
        "quiz_generation_reports": {},
        "practice_active_bundle": None,
        "practice_answers": {},
        "practice_last_result": None,
        "adaptive_explanations_cache": {},
        "confirm_archive_study_plan_id": None,
        "confirm_regenerate_study_plan": False,
        "study_plan_ai_notice": None,
        "active_chat_conversation_id": None,
        "confirm_clear_chat_conv_id": None,
        "confirm_delete_chat_conv_id": None,
        "assistant_last_error": None,
    }
    for key, val in defaults.items():
        if key not in st.session_state:
            st.session_state[key] = val
