"""Streamlit Conversational AI Learning Assistant grounded in student documents."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from components.sidebar import render_student_sidebar
from config.settings import get_settings
from database.db import ensure_database_initialized
from database.operations import get_document_chunks, get_student_documents
from modules.chat_memory import (
    ChatMemoryError,
    clear_conversation,
    list_conversations,
    load_conversation,
    rename_conversation,
    start_conversation,
)
from modules.document_embeddings import (
    EmbeddingError,
    generate_and_store_chunk_embeddings,
    get_embedding_coverage,
)
from modules.learning_assistant import (
    ASSISTANT_EXPLANATION_STYLES,
    AssistantRequest,
    LearningAssistantError,
    ask_learning_assistant,
    get_suggested_questions_for_student,
)
from utils.logger import log_unexpected_exception, redact_sensitive_data
from utils.session import init_common_session_state


def _navigate_to(page_key: str, fallback_label: str) -> None:
    nav_pages = st.session_state.get("nav_pages")
    if isinstance(nav_pages, dict) and page_key in nav_pages:
        st.switch_page(nav_pages[page_key])
    else:
        st.info(f"Open **{fallback_label}** from the sidebar navigation to continue.")


def _submit_question(
    *,
    student_id: int,
    question: str,
    conversation_id: Optional[int],
    document_id: Optional[int],
    explanation_style: str,
) -> Optional[int]:
    """Invoke grounded assistant on explicit user submission and return conversation_id."""
    st.session_state.assistant_last_error = None
    try:
        req = AssistantRequest(
            student_id=student_id,
            question=question,
            conversation_id=conversation_id,
            document_id=document_id,
            explanation_style=explanation_style,  # type: ignore[arg-type]
        )
        with st.spinner("Searching your materials and preparing an answer..."):
            reply = ask_learning_assistant(req)
        st.session_state.active_chat_conversation_id = reply.conversation_id
        return reply.conversation_id
    except LearningAssistantError as exc:
        st.session_state.assistant_last_error = redact_sensitive_data(str(exc))
    except ValueError as exc:
        st.session_state.assistant_last_error = redact_sensitive_data(str(exc))
    except Exception as exc:
        log_unexpected_exception("render_learning_assistant_page.ask", exc)
        st.session_state.assistant_last_error = (
            "An unexpected error occurred while generating an answer. Please try again."
        )
    return conversation_id


def _render_source_references(refs: list[dict[str, Any]], insufficient: bool) -> None:
    if refs:
        with st.expander(f"Source References ({len(refs)})", expanded=False):
            for idx, ref in enumerate(refs, start=1):
                doc_name = ref.get("document_name", "Document")
                page_label = ref.get("page_label", "Page ?")
                excerpt = ref.get("excerpt", "")
                st.markdown(f"**{idx}. {doc_name}** — `{page_label}`")
                if excerpt:
                    st.caption(f'"{excerpt}"')
    elif insufficient:
        st.caption(
            "No matching excerpts found in uploaded materials for this answer."
        )


def render_learning_assistant_page() -> None:
    """Render the Phase 8 Conversational AI Learning Assistant page."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()
    settings = get_settings()

    st.title("Learning Assistant")
    st.caption(
        "ConceptBridge AI — Document-grounded conversational tutor tailored to your uploaded notes, "
        "knowledge gaps, and preferred explanation style."
    )

    if settings.is_llm_configured:
        st.caption(f"AI Tutor Engine: **Gemini** (`{settings.llm_model}`) — Ready")
    else:
        st.warning(
            "Gemini API credentials are not configured in `.env`. "
            "Configure `LLM_API_KEY` before submitting new questions. Existing conversations remain viewable."
        )

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to start chatting.")
        return

    documents = get_student_documents(student_id)
    if not documents:
        st.info(
            "No uploaded study materials found for this student yet. "
            "Upload a PDF in **Upload Material** so your Learning Assistant can ground answers in your notes."
        )
        if st.button("Go to Upload Material", key="assistant_empty_upload_btn"):
            _navigate_to("upload_material", "Upload Material")
        return

    total_chunks = sum(len(get_document_chunks(int(doc["id"]))) for doc in documents)
    if total_chunks == 0:
        st.info(
            f"Found **{len(documents)}** uploaded document(s), but none have processed text chunks yet. "
            "Process a text-based PDF in **Upload Material** before chatting."
        )
        if st.button("Go to Upload Material", key="assistant_empty_chunks_btn"):
            _navigate_to("upload_material", "Upload Material")
        return

    emb_cov = get_embedding_coverage(student_id)
    idx_c1, idx_c2 = st.columns([3, 1])
    with idx_c1:
        st.caption(
            f"Retrieval Mode: **Hybrid Semantic + Keyword** (`{emb_cov['embedded_chunks']}/{emb_cov['total_chunks']}` chunks semantically indexed; automatic keyword fallback active)."
        )
    with idx_c2:
        if emb_cov["missing_chunks"] > 0 and settings.is_llm_configured:
            if st.button("Index Missing Chunks", key="assistant_index_embeddings_btn", width="stretch"):
                with st.spinner("Indexing document chunks for semantic retrieval..."):
                    try:
                        b_rep = generate_and_store_chunk_embeddings(student_id)
                        st.success(f"Indexed {b_rep.newly_embedded} chunk(s)!")
                        st.rerun()
                    except EmbeddingError as exc:
                        st.error(str(exc))

    # C & D. Conversation & Explanation Controls
    conversations = list_conversations(student_id, include_archived=False)
    active_conv_id = st.session_state.get("active_chat_conversation_id")
    valid_conv_ids = [int(c["id"]) for c in conversations]
    if active_conv_id not in valid_conv_ids:
        active_conv_id = valid_conv_ids[0] if valid_conv_ids else None
        st.session_state.active_chat_conversation_id = active_conv_id

    ctrl_c1, ctrl_c2, ctrl_c3, ctrl_c4 = st.columns([2, 2, 2, 1])
    with ctrl_c1:
        doc_options: list[Optional[int]] = [None] + [int(d["id"]) for d in documents]
        doc_names = {int(d["id"]): str(d["filename"]) for d in documents}
        selected_doc_id = st.selectbox(
            "Document Scope",
            options=doc_options,
            format_func=lambda did: "All Uploaded Documents" if did is None else doc_names.get(did, f"Doc #{did}"),
            key="assistant_doc_scope",
        )

    with ctrl_c2:
        selected_style = st.selectbox(
            "Explanation Preference",
            options=list(ASSISTANT_EXPLANATION_STYLES),
            index=3,
            key="assistant_explanation_style",
        )

    with ctrl_c3:
        if conversations:
            conv_titles = {
                int(c["id"]): f"{c['title']} ({c.get('message_count', 0)} msgs)"
                for c in conversations
            }
            conv_idx = valid_conv_ids.index(active_conv_id) if active_conv_id in valid_conv_ids else 0
            chosen_conv_id = st.selectbox(
                "Conversation",
                options=valid_conv_ids,
                index=conv_idx,
                format_func=lambda cid: conv_titles.get(cid, f"Conversation #{cid}"),
                key="assistant_conv_select",
            )
            if chosen_conv_id != active_conv_id:
                st.session_state.active_chat_conversation_id = chosen_conv_id
                st.session_state.confirm_clear_chat_conv_id = None
                st.session_state.confirm_delete_chat_conv_id = None
                active_conv_id = chosen_conv_id
        else:
            st.caption("No conversations yet — ask a question below or click **New Chat**.")

    with ctrl_c4:
        st.markdown("&nbsp;", unsafe_allow_html=True)
        if st.button("New Chat", key="assistant_new_chat_btn", width="stretch"):
            new_conv = start_conversation(
                student_id,
                title="New Conversation",
                document_id=selected_doc_id,
            )
            st.session_state.active_chat_conversation_id = new_conv.id
            st.session_state.assistant_last_error = None
            st.session_state.confirm_clear_chat_conv_id = None
            st.session_state.confirm_delete_chat_conv_id = None
            st.rerun()

    # Conversation management actions (Rename / Clear / Delete with confirmation)
    loaded_conv = None
    if active_conv_id is not None:
        try:
            loaded_conv = load_conversation(active_conv_id, student_id)
        except ChatMemoryError:
            st.session_state.active_chat_conversation_id = None
            loaded_conv = None

    if loaded_conv is not None:
        with st.expander("Conversation Controls (Rename / Clear / Delete)", expanded=False):
            m_c1, m_c2, m_c3 = st.columns([3, 1, 1])
            with m_c1:
                rename_val = st.text_input(
                    "Conversation Title",
                    value=loaded_conv.title,
                    key=f"rename_input_{loaded_conv.id}",
                )
            with m_c2:
                st.markdown("&nbsp;", unsafe_allow_html=True)
                if st.button("Rename", key=f"rename_btn_{loaded_conv.id}", width="stretch"):
                    try:
                        rename_conversation(loaded_conv.id, student_id, rename_val)
                        st.rerun()
                    except ChatMemoryError as exc:
                        st.error(str(exc))
            with m_c3:
                st.markdown("&nbsp;", unsafe_allow_html=True)
                if st.button("Clear Messages", key=f"clear_btn_{loaded_conv.id}", width="stretch"):
                    st.session_state.confirm_clear_chat_conv_id = loaded_conv.id

            if st.session_state.get("confirm_clear_chat_conv_id") == loaded_conv.id:
                st.warning("Clear all messages in this conversation? This cannot be undone.")
                cc1, cc2, cc3 = st.columns(3)
                if cc1.button("Confirm Clear Messages", type="primary", key=f"confirm_clear_yes_{loaded_conv.id}"):
                    clear_conversation(loaded_conv.id, student_id, delete_conversation=False)
                    st.session_state.confirm_clear_chat_conv_id = None
                    st.rerun()
                if cc2.button("Delete Entire Conversation", key=f"confirm_delete_yes_{loaded_conv.id}"):
                    clear_conversation(loaded_conv.id, student_id, delete_conversation=True)
                    st.session_state.confirm_clear_chat_conv_id = None
                    st.session_state.active_chat_conversation_id = None
                    st.rerun()
                if cc3.button("Cancel", key=f"confirm_clear_no_{loaded_conv.id}"):
                    st.session_state.confirm_clear_chat_conv_id = None
                    st.rerun()

    # E. Suggested Questions (grounded strictly in real extracted concepts)
    suggestions = get_suggested_questions_for_student(
        student_id, document_id=selected_doc_id
    )
    if suggestions:
        with st.expander("Suggested Questions from Your Extracted Concepts", expanded=(loaded_conv is None or len(loaded_conv.messages) == 0)):
            s_cols = st.columns(2)
            for idx, q_text in enumerate(suggestions):
                with s_cols[idx % 2]:
                    if st.button(q_text, key=f"suggested_q_{idx}", width="stretch"):
                        _submit_question(
                            student_id=student_id,
                            question=q_text,
                            conversation_id=active_conv_id,
                            document_id=selected_doc_id,
                            explanation_style=selected_style,
                        )
                        st.rerun()

    # Error banner if previous submission failed safely
    if st.session_state.get("assistant_last_error"):
        st.error(str(st.session_state.assistant_last_error))

    # A & B. Conversation History & Grounded Citations
    st.markdown("---")
    if loaded_conv is None or not loaded_conv.messages:
        st.info(
            "Ask a question below to get a personalized explanation grounded directly in your uploaded documents."
        )
    else:
        for msg in loaded_conv.messages:
            with st.chat_message(msg.role):
                st.markdown(msg.content)
                if msg.role == "assistant":
                    refs_dicts = [r.model_dump() for r in msg.source_references]
                    insuff = bool(msg.metadata.get("insufficient_evidence", False))
                    _render_source_references(refs_dicts, insuff)

    # Chat Input (explicit user submit only)
    prompt_text = st.chat_input(
        "Ask a question about your uploaded materials...",
        key="assistant_chat_input",
    )
    if prompt_text:
        _submit_question(
            student_id=student_id,
            question=prompt_text,
            conversation_id=active_conv_id,
            document_id=selected_doc_id,
            explanation_style=selected_style,
        )
        st.rerun()


if __name__ == "__main__":
    render_learning_assistant_page()
