"""Streamlit page for Gemini AI concept extraction and concept inspection."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any

import streamlit as st

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from components.header import apply_app_styles
from components.sidebar import render_student_sidebar
from config.settings import get_settings
from database.db import DatabaseError, DatabaseIntegrityError, ensure_database_initialized
from database.operations import (
    delete_document_concepts,
    get_document_concepts,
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
from modules.concept_extractor import ConceptExtractionError, extract_concepts_from_document
from utils.logger import log_event, log_unexpected_exception, redact_sensitive_data
from utils.session import init_common_session_state


def _render_ai_status_banner() -> None:
    """Show safe Gemini configuration status without ever revealing credentials."""
    settings = get_settings()
    if settings.is_llm_configured:
        st.caption(
            f"AI Engine: **Gemini** (`{settings.llm_model}`) — API key configured"
        )
    else:
        st.warning(
            "Gemini API credentials are not fully configured in `.env`. "
            "Set `LLM_PROVIDER`, `LLM_API_KEY`, and `LLM_MODEL` before running extraction."
        )


def _matches_filter(
    concept: dict[str, Any],
    difficulty_filter: str,
    search_query: str,
) -> bool:
    if difficulty_filter != "All":
        if concept.get("difficulty_label", "Intermediate") != difficulty_filter:
            return False

    query = search_query.strip().lower()
    if not query:
        return True

    name_hit = query in str(concept.get("concept_name") or "").lower()
    keyword_hit = any(query in str(k).lower() for k in (concept.get("keywords") or []))
    return name_hit or keyword_hit


def _render_concept_card(concept: dict[str, Any], index: int) -> None:
    """Render an individual concept card with grounding evidence and page citations."""
    name = concept.get("concept_name", "Unnamed Concept")
    diff_label = concept.get("difficulty_label", "Intermediate")
    confidence = float(concept.get("confidence", 1.0))
    source_pages = concept.get("source_pages") or []
    pages_str = ", ".join(f"p. {p}" for p in source_pages) if source_pages else "N/A"

    with st.container(border=True):
        top_left, top_right = st.columns([3, 1])
        with top_left:
            st.markdown(f"### {index}. {name}")
        with top_right:
            st.markdown(
                f"**{diff_label}** | Confidence: **{confidence * 100:.0f}%**"
            )

        st.markdown(f"**Definition:** {concept.get('definition') or 'Not provided'}")

        if concept.get("explanation"):
            st.markdown(f"**Explanation:** {concept['explanation']}")

        if concept.get("importance"):
            st.markdown(f"**Importance:** {concept['importance']}")

        meta_col1, meta_col2 = st.columns(2)
        with meta_col1:
            st.markdown(f"**Source Pages:** {pages_str}")
            keywords = concept.get("keywords") or []
            if keywords:
                st.markdown("**Keywords:** " + ", ".join(f"`{k}`" for k in keywords))
        with meta_col2:
            related = concept.get("related_concepts") or []
            if related:
                st.markdown("**Related Concepts:** " + ", ".join(related))
            st.caption(
                f"Extraction Source: `{concept.get('extraction_source', 'gemini')}`"
            )

        key_points = concept.get("key_points") or []
        examples = concept.get("examples") or []
        evidence = concept.get("source_evidence") or []

        if key_points or examples or evidence:
            with st.expander("Key Points, Examples & Supporting Evidence"):
                if key_points:
                    st.markdown("**Key Points:**")
                    for pt in key_points:
                        st.markdown(f"- {pt}")
                if examples:
                    st.markdown("**Examples:**")
                    for ex in examples:
                        st.markdown(f"- {ex}")
                if evidence:
                    st.markdown("**Supporting PDF Evidence:**")
                    for snippet in evidence:
                        st.info(f'"{snippet}"')


def _render_latest_run_diagnostics(doc_id: int) -> None:
    """Display validation warnings and rejected concepts from the latest extraction run."""
    reports = st.session_state.get("concept_extraction_reports", {})
    report = reports.get(doc_id)
    if not report:
        return

    warnings = report.get("warnings") or []
    rejected = report.get("rejected_concepts") or []

    if warnings:
        with st.expander(f"Validation Warnings ({len(warnings)})", expanded=False):
            for warn in warnings:
                st.warning(warn)

    if rejected:
        with st.expander(
            f"Rejected Candidate Concepts ({len(rejected)})", expanded=False
        ):
            st.caption(
                "Candidate concepts lacking valid document page citations, grounded evidence, "
                "or schema compliance are excluded and logged here."
            )
            for item in rejected:
                pages = item.get("source_pages") or []
                page_note = f" (pages: {pages})" if pages else ""
                st.markdown(
                    f"- **{item.get('name', 'Unknown')}**{page_note}: {item.get('reason')}"
                )


def render_concept_analysis_page() -> None:
    """Render the Concept Analysis & Gemini Concept Extraction page."""
    ensure_database_initialized()
    init_common_session_state()
    apply_app_styles()

    st.title("Concept Analysis")
    st.caption(
        "ConceptBridge AI — Extract, validate, and inspect structured educational concepts "
        "from your processed PDF study materials using Gemini AI."
    )
    _render_ai_status_banner()

    student_id = render_student_sidebar()
    if student_id is None:
        st.info("Create or select a student profile in the sidebar to inspect concepts.")
        return

    documents = get_student_documents(student_id)
    if not documents:
        st.info(
            "No uploaded documents found for this student. "
            "Go to **Upload Material** first to upload and process a PDF."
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
        "Select Study Material Document",
        options=doc_ids,
        index=default_idx,
        format_func=lambda did: (
            f"#{did} — {doc_by_id[did]['filename']} "
            f"(PDF: {doc_by_id[did]['extraction_status']}, "
            f"Concepts: {doc_by_id[did].get('concept_extraction_status', 'not_extracted')})"
        ),
        key="concept_analysis_doc_select",
    )
    st.session_state.selected_document_id = selected_doc_id
    selected_doc = doc_by_id[selected_doc_id]

    pdf_status = str(selected_doc.get("extraction_status") or "pending")
    concept_status = str(selected_doc.get("concept_extraction_status") or "not_extracted")

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Document Pages", selected_doc.get("page_count", 0))
    c2.metric("Processed Pages", selected_doc.get("processed_page_count", 0))
    c3.metric("PDF Status", pdf_status)
    c4.metric("Concept Status", concept_status)

    st.markdown("---")
    st.subheader("Gemini AI Concept Extraction")

    if pdf_status == "requires_ocr":
        st.warning(
            "This document requires OCR because it contains insufficient extractable text. "
            "Gemini concept extraction is unavailable until readable text is extracted; "
            "OCR is not supported in this phase."
        )
    elif pdf_status == "failed":
        st.error(
            "PDF processing failed for this document. Please re-upload a valid text-based PDF."
        )
    elif pdf_status != "completed":
        st.info(
            f"Document PDF processing status is `{pdf_status}`. Complete PDF text extraction first."
        )
    else:
        if concept_status == "failed" and selected_doc.get("concept_extraction_error"):
            st.error(
                f"Previous extraction attempt failed: {redact_sensitive_data(selected_doc['concept_extraction_error'])}"
            )

        action_col1, action_col2 = st.columns([2, 3])
        with action_col1:
            run_clicked = st.button(
                "Extract Concepts with Gemini",
                type="primary",
                key=f"extract_concepts_btn_{selected_doc_id}",
            )
        with action_col2:
            st.caption(
                "Extraction runs only when triggered manually and uses chunked, page-grounded Gemini prompts."
            )

        if run_clicked:
            progress_bar = st.progress(0, text="Preparing document chunks...")

            def _on_progress(current: int, total: int, message: str) -> None:
                pct = int((current / max(1, total)) * 90)
                progress_bar.progress(pct, text=message)

            try:
                with st.spinner("Running Gemini concept extraction and grounding validation..."):
                    report = extract_concepts_from_document(
                        selected_doc_id,
                        progress_callback=_on_progress,
                    )
                progress_bar.progress(100, text="Extraction complete.")
                st.session_state.concept_extraction_reports[selected_doc_id] = (
                    report.model_dump()
                )

                if report.status == "completed":
                    st.success(
                        f"Gemini extracted **{report.accepted_count}** validated concept(s) "
                        f"from **{report.chunks_processed}** chunk(s) "
                        f"({report.duplicates_merged_count} duplicate(s) merged, "
                        f"{report.rejected_count} candidate(s) rejected)."
                    )
                elif report.status == "requires_ocr":
                    st.warning(report.warnings[0] if report.warnings else "Document requires OCR.")
                elif report.status == "no_concepts_found":
                    st.warning(
                        "Gemini returned no validated concepts matching document evidence. "
                        "Inspect validation warnings and rejected candidates below."
                    )
                log_event(
                    f"User triggered concept extraction for document_id={selected_doc_id}: status={report.status}",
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
            except (AIEngineError, ConceptExtractionError, DatabaseError) as exc:
                progress_bar.empty()
                st.error(f"Concept Extraction Failed: {redact_sensitive_data(str(exc))}")
            except Exception as exc:
                progress_bar.empty()
                log_unexpected_exception("concept_analysis_page", exc)
                st.error(f"Unexpected error during concept extraction: {redact_sensitive_data(str(exc))}")

    _render_latest_run_diagnostics(selected_doc_id)

    st.markdown("---")
    concepts = get_document_concepts(selected_doc_id)
    st.subheader(f"Extracted Concepts ({len(concepts)})")

    if not concepts:
        st.info(
            "No concepts have been extracted for this document yet. "
            "Click **Extract Concepts with Gemini** above when ready."
        )
        return

    beginner_count = sum(1 for c in concepts if c.get("difficulty_label") == "Beginner")
    intermediate_count = sum(
        1 for c in concepts if c.get("difficulty_label") == "Intermediate"
    )
    advanced_count = sum(1 for c in concepts if c.get("difficulty_label") == "Advanced")
    avg_conf = sum(float(c.get("confidence", 1.0)) for c in concepts) / len(concepts)

    m1, m2, m3, m4, m5 = st.columns(5)
    m1.metric("Total Concepts", len(concepts))
    m2.metric("Beginner", beginner_count)
    m3.metric("Intermediate", intermediate_count)
    m4.metric("Advanced", advanced_count)
    m5.metric("Avg Confidence", f"{avg_conf * 100:.0f}%")

    f_col1, f_col2 = st.columns([2, 1])
    with f_col1:
        search_query = st.text_input(
            "Search concepts by name or keyword",
            placeholder="e.g., Binary Search, recursion, O(log n)",
            key=f"concept_search_{selected_doc_id}",
        )
    with f_col2:
        difficulty_filter = st.selectbox(
            "Filter by Difficulty",
            options=["All", "Beginner", "Intermediate", "Advanced"],
            key=f"concept_diff_filter_{selected_doc_id}",
        )

    filtered = [
        c for c in concepts if _matches_filter(c, difficulty_filter, search_query)
    ]

    if not filtered:
        st.info("No concepts match your current search or difficulty filter.")
    else:
        st.caption(f"Showing {len(filtered)} of {len(concepts)} concept(s)")
        for idx, concept in enumerate(filtered, start=1):
            _render_concept_card(concept, idx)

    with st.expander("Manage Extracted Concepts"):
        st.caption(
            "Clear stored concepts for this document (blocked if referenced by quizzes or learning records)."
        )
        if st.session_state.confirm_delete_concepts_doc_id != selected_doc_id:
            if st.button(
                "Clear Extracted Concepts",
                key=f"req_clear_concepts_{selected_doc_id}",
            ):
                st.session_state.confirm_delete_concepts_doc_id = selected_doc_id
                st.rerun()
        else:
            st.warning("Confirm clearing all extracted concepts for this document?")
            cy, cn = st.columns(2)
            if cy.button("Confirm Clear", type="primary", key=f"confirm_clear_{selected_doc_id}"):
                try:
                    removed = delete_document_concepts(selected_doc_id)
                    st.session_state.confirm_delete_concepts_doc_id = None
                    st.success(f"Cleared {removed} extracted concept(s).")
                    st.rerun()
                except DatabaseIntegrityError as exc:
                    st.session_state.confirm_delete_concepts_doc_id = None
                    st.error(f"Cannot clear concepts: {exc}")
            if cn.button("Cancel", key=f"cancel_clear_{selected_doc_id}"):
                st.session_state.confirm_delete_concepts_doc_id = None
                st.rerun()


if __name__ == "__main__":
    st.set_page_config(
        page_title="Concept Analysis | ConceptBridge AI",
        page_icon="🧠",
        layout="wide",
    )
    render_concept_analysis_page()
