"""Automated end-to-end tests for local rule-based concept extraction & UI."""

from __future__ import annotations

from pathlib import Path

import pymupdf as fitz
import pytest
from PIL import Image
from streamlit.testing.v1 import AppTest

from config.settings import PROJECT_ROOT, Settings, get_settings, reload_settings
from database.db import DatabaseIntegrityError, init_db, verify_schema
from database.operations import (
    create_quiz,
    create_student,
    delete_document_concepts,
    get_concept,
    get_document,
    get_document_concepts,
    save_quiz_questions,
)
from modules.ai_engine import GeminiAIEngine
from modules.concept_extractor import extract_concepts_from_document
from modules.pdf_processor import save_processed_document


def _make_settings(tmp_path: Path, *, api_key: str | None = "") -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "local_extract_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key=api_key,
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
        concept_batch_size=1,
        concept_max_malformed_retries=1,
    )


def _build_pdf_bytes(pages_text: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_textbox(fitz.Rect(50, 50, 540, 780), text, fontsize=11)
    data = doc.tobytes()
    doc.close()
    return data


def _build_scanned_pdf_bytes(tmp_path: Path) -> bytes:
    img_path = tmp_path / "scan.png"
    Image.new("RGB", (300, 200), color=(235, 235, 235)).save(img_path)
    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(fitz.Rect(40, 40, 340, 240), filename=str(img_path))
    data = doc.tobytes()
    doc.close()
    return data


def _block_all_llm_calls(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fail(*args, **kwargs):
        raise AssertionError("Gemini/LLM API must NEVER be called during PDF reading or concept extraction!")

    monkeypatch.setattr(GeminiAIEngine, "generate_text", _fail)
    monkeypatch.setattr(GeminiAIEngine, "embed_texts", _fail)
    monkeypatch.setattr(GeminiAIEngine, "_get_client", _fail)


def test_end_to_end_local_rule_based_pdf_to_concepts_without_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Full local flow: multi-page PDF -> cleaning -> rule extraction -> grounding -> SQLite (0 LLM calls)."""
    _block_all_llm_calls(monkeypatch)
    settings = _make_settings(tmp_path, api_key="")
    init_db(settings.database_path)
    student = create_student("Local Learner", "local@biet.edu", db_path=settings.database_path)

    pdf_bytes = _build_pdf_bytes(
        [
            (
                "1. SEARCHING ALGORITHMS\n"
                "Binary Search is defined as a divide-and-conquer search algorithm that operates on sorted arrays by halving the search interval in O(log n) time.\n"
                "- Requires a sorted input array.\n"
                "- For example, looking up an ID in a sorted student directory.\n"
                "Linear Search refers to sequentially checking every element of a collection until a match is found."
            ),
            (
                "2. OPTIMIZATION TECHNIQUES\n"
                "Dynamic Programming is an algorithmic optimization method that stores subproblem results using memoization or tabulation.\n"
                "Binary Search can also locate insertion bounds cleanly when solving Dynamic Programming longest subsequence problems."
            ),
        ]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="algorithms_lecture.pdf",
        upload_dir=settings.upload_dir,
        chunk_size=220,
        chunk_overlap=30,
        db_path=settings.database_path,
    )
    assert pdf_report.status == "completed"
    assert pdf_report.chunk_count >= 2

    report = extract_concepts_from_document(
        pdf_report.document_id,
        settings=settings,
        db_path=settings.database_path,
    )

    assert report.status == "completed"
    assert report.extraction_source == "local_rule_engine"
    assert report.model_used == "local-rule-based-nlp"
    assert report.accepted_count >= 3

    stored = get_document_concepts(pdf_report.document_id, db_path=settings.database_path)
    assert len(stored) >= 3
    by_name = {c["concept_name"].lower(): c for c in stored}
    assert "binary search" in by_name
    assert "linear search" in by_name
    assert "dynamic programming" in by_name

    bs = by_name["binary search"]
    assert bs["extraction_source"] == "local_rule_engine"
    assert 1 in bs["source_pages"]
    assert 2 in bs["source_pages"]
    assert len(bs["keywords"]) >= 2
    assert len(bs["source_evidence"]) >= 1
    assert "Importance" in (bs["importance"] or "")
    assert 0.25 <= bs["confidence"] <= 0.99

    single = get_concept(stored[0]["id"], db_path=settings.database_path)
    assert single is not None
    assert single["concept_name"] == stored[0]["concept_name"]

    doc_row = get_document(pdf_report.document_id, db_path=settings.database_path)
    assert doc_row["concept_extraction_status"] == "completed"
    assert verify_schema(settings.database_path)["is_valid"] is True


def test_colon_and_bullet_definitions_associate_sections_and_pages(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_all_llm_calls(monkeypatch)
    settings = _make_settings(tmp_path, api_key=None)
    init_db(settings.database_path)
    student = create_student("Structured User", db_path=settings.database_path)

    pdf_bytes = _build_pdf_bytes(
        [
            (
                "Core Data Structures\n"
                "Stack: A linear data structure following Last-In-First-Out ordering with push and pop operations.\n"
                "- Supports O(1) push and pop at the top.\n"
                "Queue refers to a linear FIFO structure where insertions occur at the rear and removals at the front."
            )
        ]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="structures.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    report = extract_concepts_from_document(
        pdf_report.document_id,
        settings=settings,
        db_path=settings.database_path,
    )
    assert report.status == "completed"
    stored = get_document_concepts(pdf_report.document_id, db_path=settings.database_path)
    names = {c["concept_name"].lower() for c in stored}
    assert "stack" in names
    assert "queue" in names
    for c in stored:
        assert c["source_pages"]
        assert c["source_evidence"]


def test_requires_ocr_scanned_document_reports_clearly_without_llm(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import modules.pdf_processor as pdf_mod

    _block_all_llm_calls(monkeypatch)
    monkeypatch.setattr(pdf_mod, "_find_tesseract_cmd", lambda: None)
    settings = _make_settings(tmp_path, api_key="")
    init_db(settings.database_path)
    student = create_student("OCR User", db_path=settings.database_path)
    scanned_bytes = _build_scanned_pdf_bytes(tmp_path)
    pdf_report = save_processed_document(
        student["id"],
        scanned_bytes,
        filename="scanned_notes.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )
    assert pdf_report.status == "requires_ocr"

    report = extract_concepts_from_document(
        pdf_report.document_id,
        settings=settings,
        db_path=settings.database_path,
    )
    assert report.status == "requires_ocr"
    assert report.accepted_count == 0
    assert any("OCR" in w for w in report.warnings)


def test_repeated_local_extraction_avoids_duplicates_and_respects_fk_references(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_all_llm_calls(monkeypatch)
    settings = _make_settings(tmp_path, api_key="")
    init_db(settings.database_path)
    student = create_student("Repeat User", db_path=settings.database_path)
    pdf_bytes = _build_pdf_bytes(
        ["Hash Table is defined as a data structure mapping keys to fixed-size buckets for O(1) average lookup."]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="hashing.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    rep1 = extract_concepts_from_document(
        pdf_report.document_id, settings=settings, db_path=settings.database_path
    )
    assert rep1.accepted_count == 1

    # Re-run local extraction -> still 1 concept, no duplicate rows
    rep2 = extract_concepts_from_document(
        pdf_report.document_id, settings=settings, db_path=settings.database_path
    )
    assert rep2.accepted_count == 1
    concepts = get_document_concepts(pdf_report.document_id, db_path=settings.database_path)
    assert len(concepts) == 1

    # Link concept to a quiz question -> delete_document_concepts must block deletion cleanly
    quiz = create_quiz(
        student["id"], "Hash Quiz", document_id=pdf_report.document_id, db_path=settings.database_path
    )
    save_quiz_questions(
        quiz["id"],
        [
            {
                "concept_id": concepts[0]["id"],
                "question_text": "What is average hash table lookup complexity?",
                "options": ["O(1)", "O(n)"],
                "correct_answer": "O(1)",
            }
        ],
        db_path=settings.database_path,
    )
    with pytest.raises(DatabaseIntegrityError):
        delete_document_concepts(pdf_report.document_id, db_path=settings.database_path)


def test_local_extraction_succeeds_even_with_missing_api_key(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_all_llm_calls(monkeypatch)
    settings = _make_settings(tmp_path, api_key=None)
    init_db(settings.database_path)
    student = create_student("Offline User", db_path=settings.database_path)
    pdf_bytes = _build_pdf_bytes(
        ["Polymorphism refers to the ability of objects of different types to respond to a shared interface."]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="oop.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    report = extract_concepts_from_document(
        pdf_report.document_id, settings=settings, db_path=settings.database_path
    )
    assert report.status == "completed"
    assert report.accepted_count == 1
    assert get_document_concepts(pdf_report.document_id, db_path=settings.database_path)[0]["concept_name"] == "Polymorphism"


def test_concept_analysis_streamlit_page_renders_local_status_without_calling_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _block_all_llm_calls(monkeypatch)
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "ui_concepts.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LLM_API_KEY", "")
    reload_settings()

    try:
        init_db()
        student = create_student("UI Concept Student", "ui@biet.edu")
        pdf_bytes = _build_pdf_bytes(
            ["Trees are hierarchical data structures consisting of nodes connected by edges."]
        )
        save_processed_document(student["id"], pdf_bytes, filename="trees.pdf")

        at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "concept_analysis.py"))
        at.run(timeout=30)
        assert len(at.exception) == 0
        assert [t.value for t in at.title] == ["Concept Analysis"]
        captions = " ".join(c.value for c in at.caption)
        assert "Local PDF Extraction Active" in captions
        assert len(at.button) >= 1
    finally:
        get_settings.cache_clear()
