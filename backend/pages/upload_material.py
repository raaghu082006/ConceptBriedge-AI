"""Streamlit page for PDF upload, validation, extraction preview, and document management."""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Any, Optional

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
    delete_document,
    get_student_documents,
)
from modules.document_embeddings import (
    EmbeddingError,
    generate_and_store_chunk_embeddings,
    get_embedding_coverage,
)
from modules.pdf_processor import (
    PDFProcessingError,
    PDFValidationError,
    get_document_content,
    save_processed_document,
    validate_pdf,
)
from utils.logger import log_event, log_unexpected_exception
from utils.session import init_common_session_state


def _format_bytes(num_bytes: int) -> str:
    if num_bytes < 1024:
        return f"{num_bytes} B"
    if num_bytes < 1024 * 1024:
        return f"{num_bytes / 1024:.1f} KB"
    return f"{num_bytes / (1024 * 1024):.2f} MB"


def _init_session_state() -> None:
    init_common_session_state()


def _render_student_selector() -> Optional[int]:
    return render_student_sidebar()


def _render_status_badge(status: str) -> None:
    if status == "completed":
        st.success("Status: **completed** — Text extracted and chunked successfully.")
    elif status == "requires_ocr":
        st.warning(
            "Status: **requires_ocr** — Insufficient extractable text detected. "
            "This PDF appears scanned/image-only and requires local Tesseract OCR (or a text-based PDF)."
        )
    elif status == "failed":
        st.error("Status: **failed** — Document processing failed.")
    else:
        st.info(f"Status: **{status}**")


def _render_document_details(doc_id: int) -> None:
    """Render metadata, processing metrics, text previews, chunks, and safe delete controls."""
    content = get_document_content(doc_id, include_chunks=True)
    if content is None:
        st.warning("Selected document could not be found in the database.")
        return

    st.subheader(f"Document Inspection: {content['filename']}")
    _render_status_badge(content["extraction_status"])

    for warn in content.get("warnings", []):
        st.warning(warn)

    col1, col2, col3, col4, col5 = st.columns(5)
    col1.metric("File Size", _format_bytes(content["file_size"]))
    col2.metric("Total Pages", content["page_count"])
    col3.metric("Processed Pages", content.get("processed_page_count", 0))
    col4.metric("Empty Pages", content.get("empty_page_count", 0))
    col5.metric("Chunks", content["chunk_count"])

    extracted_chars = len(content.get("extracted_text") or "")
    st.caption(
        f"Extracted Characters: **{extracted_chars:,}** | "
        f"Uploaded At: `{content.get('created_at')}` | "
        f"Stored Path: `{content.get('file_path') or 'N/A'}`"
    )

    meta = content.get("metadata", {})
    with st.expander("PDF Metadata", expanded=True):
        m_col1, m_col2, m_col3 = st.columns(3)
        m_col1.write(f"**Original Filename:** {meta.get('original_filename') or 'N/A'}")
        m_col1.write(f"**Title:** {meta.get('pdf_title') or 'Not specified'}")
        m_col2.write(f"**Author:** {meta.get('pdf_author') or 'Not specified'}")
        m_col2.write(f"**Creation Date:** {meta.get('creation_date') or 'Not specified'}")
        m_col3.write(f"**Extracted At (UTC):** {meta.get('extracted_at') or 'N/A'}")
        m_col3.write(f"**Processing Status:** `{meta.get('status')}`")

    tab_clean, tab_pages, tab_chunks, tab_raw = st.tabs(
        ["Cleaned Text Preview", "Page-wise Extraction", "Generated Chunks", "Original Raw Text"]
    )

    with tab_clean:
        cleaned_text = content.get("extracted_text") or ""
        if cleaned_text.strip():
            st.text_area(
                "Normalized Extracted Text",
                value=cleaned_text,
                height=320,
                disabled=True,
                key=f"clean_text_{doc_id}",
            )
        else:
            st.info("No extractable normalized text is available for this document.")

    with tab_pages:
        pages = content.get("pages") or []
        if pages:
            page_numbers = [p["page_number"] for p in pages]
            selected_page_num = st.selectbox(
                "Select Page",
                options=page_numbers,
                format_func=lambda n: f"Page {n}",
                key=f"page_select_{doc_id}",
            )
            page_obj = next((p for p in pages if p["page_number"] == selected_page_num), None)
            if page_obj:
                p_col1, p_col2 = st.columns(2)
                p_col1.write(f"**Page Number:** {page_obj['page_number']} / {len(pages)}")
                p_col2.write(
                    f"**Characters:** {page_obj['char_count']} | "
                    f"**Empty:** {'Yes' if page_obj['is_empty'] else 'No'}"
                )
                if page_obj["is_empty"]:
                    st.warning(f"Page {selected_page_num} contains no extractable text.")
                else:
                    st.text_area(
                        f"Page {selected_page_num} Text",
                        value=page_obj["text"],
                        height=280,
                        disabled=True,
                        key=f"page_text_{doc_id}_{selected_page_num}",
                    )
        else:
            st.info("No page-wise extraction records stored for this document.")

    with tab_chunks:
        chunks = content.get("chunks") or []
        if chunks:
            chunk_df = pd.DataFrame(
                [
                    {
                        "Chunk ID": c["chunk_id"],
                        "Index": c["chunk_index"],
                        "Start Page": c["start_page"],
                        "End Page": c["end_page"],
                        "Characters": c["char_count"],
                    }
                    for c in chunks
                ]
            )
            st.dataframe(chunk_df, width="stretch", hide_index=True)
            chunk_idx = st.selectbox(
                "Inspect Chunk Content",
                options=list(range(len(chunks))),
                format_func=lambda i: (
                    f"{chunks[i]['chunk_id']} (Pages {chunks[i]['start_page']}-{chunks[i]['end_page']}, "
                    f"{chunks[i]['char_count']} chars)"
                ),
                key=f"chunk_select_{doc_id}",
            )
            st.text_area(
                "Chunk Text",
                value=chunks[chunk_idx]["text_content"],
                height=220,
                disabled=True,
                key=f"chunk_body_{doc_id}_{chunk_idx}",
            )
        else:
            st.info("No chunks generated for this document.")

    with tab_raw:
        raw_text = content.get("raw_text") or ""
        if raw_text.strip():
            st.text_area(
                "Original Raw PyMuPDF Text",
                value=raw_text,
                height=300,
                disabled=True,
                key=f"raw_text_{doc_id}",
            )
        else:
            st.info("No raw extracted text available.")

    # Safe deletion with confirmation
    st.divider()
    with st.expander("Danger Zone — Delete Document"):
        st.caption(
            "Documents referenced by extracted concepts or quizzes are protected and cannot be deleted."
        )
        if st.session_state.confirm_delete_doc_id != doc_id:
            if st.button(
                "Delete This Document",
                type="secondary",
                key=f"req_del_{doc_id}",
            ):
                st.session_state.confirm_delete_doc_id = doc_id
                st.rerun()
        else:
            st.warning(
                f"Are you sure you want to permanently delete **{content['filename']}**?"
            )
            c_yes, c_no = st.columns(2)
            if c_yes.button("Confirm Delete", type="primary", key=f"confirm_del_{doc_id}"):
                try:
                    delete_document(doc_id, remove_file=True)
                    st.session_state.confirm_delete_doc_id = None
                    st.session_state.selected_document_id = None
                    log_event(f"Deleted document id={doc_id} via UI.", logger_name="ui")
                    st.success("Document deleted safely.")
                    st.rerun()
                except DatabaseIntegrityError as exc:
                    st.session_state.confirm_delete_doc_id = None
                    st.error(f"Deletion blocked for data integrity: {exc}")
                except DatabaseError as exc:
                    st.session_state.confirm_delete_doc_id = None
                    st.error(f"Failed to delete document: {exc}")
            if c_no.button("Cancel", key=f"cancel_del_{doc_id}"):
                st.session_state.confirm_delete_doc_id = None
                st.rerun()


def render_upload_material_page() -> None:
    """Render the complete PDF Upload & Study Material Processing page."""
    ensure_database_initialized()
    _init_session_state()
    apply_app_styles()
    settings = get_settings()

    st.title("Upload Study Material")
    st.caption(
        "ConceptBridge AI — Upload lecture notes or textbook PDFs for validation, "
        "metadata extraction, text normalization, and intelligent chunking."
    )

    student_id = _render_student_selector()
    if student_id is None:
        st.info("Create a student profile in the left sidebar to begin uploading study materials.")
        return

    st.markdown("---")
    st.subheader("1. Upload PDF Document")
    st.info(
        f"Accepted format: **PDF only** (`.pdf`) | "
        f"Max file size: **{settings.max_upload_size_mb} MB** | "
        f"Max pages: **{settings.max_pdf_pages} pages**"
    )

    uploaded_file = st.file_uploader(
        "Choose a PDF file",
        type=["pdf"],
        accept_multiple_files=False,
        help="Password-protected or scanned image-only PDFs cannot be extracted in this phase.",
        key="pdf_uploader_widget",
    )

    if uploaded_file is not None:
        file_bytes = uploaded_file.getvalue()
        precheck = validate_pdf(
            file_bytes,
            filename=uploaded_file.name,
            raise_on_error=False,
        )
        if precheck.is_valid:
            st.write(
                f"**Ready to process:** `{precheck.filename}` — "
                f"{_format_bytes(precheck.file_size)}, **{precheck.page_count}** page(s)"
            )
            if st.button("Process & Save PDF", type="primary", key="process_pdf_btn"):
                with st.spinner("Validating, extracting page-wise text, and generating chunks..."):
                    try:
                        report = save_processed_document(
                            student_id,
                            file_bytes,
                            filename=uploaded_file.name,
                        )
                        st.session_state.selected_document_id = report.document_id
                        st.session_state.confirm_delete_doc_id = None

                        if report.status == "completed":
                            st.success(
                                f"Processed **{report.original_filename}** successfully "
                                f"({report.page_count} pages, {report.chunk_count} chunks)."
                            )
                        elif report.status == "requires_ocr":
                            st.warning(
                                f"Saved **{report.original_filename}**, but insufficient extractable "
                                "text was found (status: `requires_ocr`). Local Tesseract OCR could not extract text or is not installed."
                            )
                    except PDFValidationError as exc:
                        st.error(f"PDF validation failed: {exc}")
                    except (PDFProcessingError, DatabaseError) as exc:
                        st.error(f"Processing failed: {exc}")
                    except Exception as exc:
                        log_unexpected_exception("upload_material_page", exc)
                        st.error(f"Unexpected error while processing PDF: {exc}")
        else:
            st.error(f"Invalid PDF: {precheck.error}")

    st.markdown("---")
    st.subheader("2. Previously Uploaded Documents")

    documents = get_student_documents(student_id)
    if not documents:
        st.info("No documents uploaded for this student yet.")
        return

    doc_table = pd.DataFrame(
        [
            {
                "ID": d["id"],
                "Filename": d["filename"],
                "Pages": d["page_count"],
                "Size": _format_bytes(d["file_size"]),
                "Status": d["extraction_status"],
                "Uploaded At": d["created_at"],
            }
            for d in documents
        ]
    )
    st.dataframe(doc_table, width="stretch", hide_index=True)

    # Explicit Semantic Search Embedding Backfill (never runs automatically on page load)
    cov = get_embedding_coverage(student_id)
    with st.expander(
        f"Semantic Search Indexing ({cov['embedded_chunks']} / {cov['total_chunks']} chunks indexed)",
        expanded=False,
    ):
        st.caption(
            f"Embedding Model: `{settings.embedding_model}` — Hybrid retrieval combines keyword matching with semantic vectors."
        )
        if cov["total_chunks"] == 0:
            st.info("No processed text chunks available to index yet.")
        elif cov["missing_chunks"] == 0:
            st.success(f"[READY] All {cov['total_chunks']} chunk(s) are indexed for semantic search.")
        else:
            st.info(f"{cov['missing_chunks']} chunk(s) are not yet indexed for semantic search.")

        if cov["total_chunks"] > 0:
            if not settings.is_llm_configured:
                st.warning("Configure `LLM_API_KEY` in `.env` to generate semantic embeddings.")
            elif st.button("Index Semantic Embeddings", key="backfill_embeddings_btn"):
                progress_bar = st.progress(0.0, text="Preparing chunk embeddings...")

                def _on_progress(done: int, total: int) -> None:
                    ratio = (done / total) if total > 0 else 1.0
                    progress_bar.progress(min(1.0, ratio), text=f"Indexed {done}/{total} pending chunks...")

                try:
                    rep = generate_and_store_chunk_embeddings(
                        student_id, progress_callback=_on_progress
                    )
                    if rep.failed_chunks > 0:
                        st.warning(
                            f"Indexed {rep.newly_embedded} chunk(s), skipped {rep.skipped_existing}, "
                            f"failed {rep.failed_chunks}: {rep.errors[0] if rep.errors else 'Unknown error'}"
                        )
                    else:
                        st.success(
                            f"Embedding backfill complete: {rep.newly_embedded} newly indexed, "
                            f"{rep.skipped_existing} unchanged skipped."
                        )
                        st.rerun()
                except EmbeddingError as exc:
                    st.error(f"Embedding indexing failed: {exc}")

    doc_ids = [d["id"] for d in documents]
    doc_labels = {
        d["id"]: f"#{d['id']} — {d['filename']} ({d['extraction_status']}, {d['page_count']} pages)"
        for d in documents
    }
    default_doc_idx = (
        doc_ids.index(st.session_state.selected_document_id)
        if st.session_state.selected_document_id in doc_ids
        else 0
    )
    selected_doc_id = st.selectbox(
        "Select a document to inspect",
        options=doc_ids,
        index=default_doc_idx,
        format_func=lambda did: doc_labels[did],
        key="inspect_doc_select",
    )
    st.session_state.selected_document_id = selected_doc_id

    if selected_doc_id is not None:
        st.markdown("---")
        _render_document_details(selected_doc_id)


if __name__ == "__main__":
    st.set_page_config(
        page_title="Upload Study Material | ConceptBridge AI",
        page_icon="📘",
        layout="wide",
    )
    render_upload_material_page()
