"""Automated tests for modules/document_retriever.py."""

from __future__ import annotations

from pathlib import Path
import pytest
import pymupdf as fitz

from database.db import init_db
from database.operations import create_student
from modules.document_retriever import (
    DocumentRetrievalError,
    KeywordDocumentRetriever,
    retrieve_relevant_chunks,
)
from modules.pdf_processor import save_processed_document


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 540, 780), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def test_relevant_chunk_retrieval_phrase_ranking_and_page_references(tmp_path: Path) -> None:
    db_file = tmp_path / "retriever.db"
    init_db(db_file)
    student = create_student("Alice", db_path=db_file)

    rep1 = save_processed_document(
        student["id"],
        _make_pdf_bytes(
            [
                "Page one introduces arrays and sequential search algorithms.",
                "Page two explains Binary Search in detail: Binary Search halves a sorted array "
                "at every step to achieve O(log n) worst-case runtime complexity.",
            ]
        ),
        filename="searching_notes.pdf",
        upload_dir=tmp_path / "uploads",
        db_path=db_file,
    )
    rep2 = save_processed_document(
        student["id"],
        _make_pdf_bytes(
            [
                "Hash Tables store key-value entries using buckets and hash functions for O(1) lookup.",
            ]
        ),
        filename="hashing_notes.pdf",
        upload_dir=tmp_path / "uploads",
        db_path=db_file,
    )

    hits = retrieve_relevant_chunks(
        student["id"],
        "How does Binary Search achieve O(log n) complexity?",
        db_path=db_file,
    )
    assert hits
    assert hits[0].document_id == rep1.document_id
    assert hits[0].document_name == "searching_notes.pdf"
    assert hits[0].start_page == 2 or hits[0].end_page == 2
    assert "Binary Search" in hits[0].text
    assert hits[0].relevance_score > 0.5
    assert hits[0].chunk_id

    # Document filtering restricts strictly to rep2
    filtered = retrieve_relevant_chunks(
        student["id"],
        "Binary Search",
        document_id=rep2.document_id,
        db_path=db_file,
    )
    assert filtered == []

    # Unmatched query returns empty list gracefully
    empty = retrieve_relevant_chunks(
        student["id"],
        "chocolate souffle baking temperature",
        db_path=db_file,
    )
    assert empty == []


def test_student_isolation_and_missing_document_errors(tmp_path: Path) -> None:
    db_file = tmp_path / "isolation.db"
    init_db(db_file)
    s1 = create_student("Student One", db_path=db_file)
    s2 = create_student("Student Two", db_path=db_file)

    doc_s1 = save_processed_document(
        s1["id"],
        _make_pdf_bytes(["Quantum entanglement occurs when particles remain correlated."]),
        filename="quantum.pdf",
        upload_dir=tmp_path / "uploads",
        db_path=db_file,
    )

    # Student 2 searching across their docs must not receive Student 1's chunks
    s2_hits = retrieve_relevant_chunks(
        s2["id"],
        "quantum entanglement",
        retriever=KeywordDocumentRetriever(),
        db_path=db_file,
    )
    assert s2_hits == []

    # Student 2 explicitly requesting Student 1's document_id is blocked
    with pytest.raises(DocumentRetrievalError, match="does not belong"):
        retrieve_relevant_chunks(
            s2["id"],
            "quantum",
            document_id=doc_s1.document_id,
            db_path=db_file,
        )

    # Non-existent document raises cleanly
    with pytest.raises(DocumentRetrievalError, match="was not found"):
        retrieve_relevant_chunks(
            s1["id"],
            "quantum",
            document_id=99999,
            db_path=db_file,
        )
