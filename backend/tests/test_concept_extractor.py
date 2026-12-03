"""Automated and end-to-end mocked tests for Phase 4 concept extraction & UI."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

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
from modules.ai_engine import AIAuthenticationError, AIConfigurationError, GeminiAIEngine
from modules.concept_extractor import ConceptExtractionError, extract_concepts_from_document
from modules.pdf_processor import save_processed_document


class _SequentialFakeClient:
    def __init__(self, responses: list[str | Exception]) -> None:
        self._responses = list(responses)
        self.prompts: list[str] = []
        self.models = self

    def generate_content(self, **kwargs):
        self.prompts.append(str(kwargs.get("contents", "")))
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item)


def _make_settings(tmp_path: Path, *, api_key: str | None = "AIzaMockKey123456") -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "phase4_test.db",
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


def test_end_to_end_mocked_pdf_to_concepts_pipeline(tmp_path: Path) -> None:
    """Full flow: PDF upload -> extraction -> chunks -> mocked Gemini -> validation -> dedup -> SQLite -> retrieval."""
    settings = _make_settings(tmp_path)
    init_db(settings.database_path)
    student = create_student("Phase4 Learner", "p4@biet.edu", db_path=settings.database_path)

    pdf_bytes = _build_pdf_bytes(
        [
            "Binary Search is a divide-and-conquer search algorithm that operates on sorted arrays by halving the search interval in O(log n) time.",
            "Binary Search requires sorted input. Dynamic Programming solves optimization problems with overlapping subproblems using memoization or tabulation.",
        ]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="algorithms_lecture.pdf",
        upload_dir=settings.upload_dir,
        chunk_size=180,
        chunk_overlap=30,
        db_path=settings.database_path,
    )
    assert pdf_report.status == "completed"
    assert pdf_report.chunk_count >= 2

    batch1_json = json.dumps(
        {
            "concepts": [
                {
                    "name": "Binary Search",
                    "definition": "A divide-and-conquer search algorithm for sorted arrays.",
                    "explanation": "Halves the search interval at each comparison step.",
                    "importance": "Achieves logarithmic O(log n) lookup time.",
                    "difficulty": "Beginner",
                    "key_points": ["Requires sorted array", "O(log n) complexity"],
                    "examples": ["Finding a target in a sorted ID list"],
                    "keywords": ["binary search", "O(log n)", "sorted"],
                    "source_pages": [1],
                    "related_concepts": ["Divide and Conquer"],
                    "confidence": 0.91,
                    "source_evidence": [
                        "divide-and-conquer search algorithm that operates on sorted arrays"
                    ],
                },
                {
                    "name": "Hallucinated Page Concept",
                    "definition": "Invented concept citing a nonexistent page.",
                    "explanation": "Should be rejected because page 99 does not exist.",
                    "difficulty": "Intermediate",
                    "source_pages": [99],
                    "confidence": 0.95,
                    "source_evidence": ["nonexistent page"],
                },
            ]
        }
    )
    batch2_json = json.dumps(
        {
            "concepts": [
                {
                    "name": "binary search",
                    "definition": "Efficient sorted-array search dividing the interval in half.",
                    "explanation": "Operates exclusively on sorted inputs and halves the interval each step.",
                    "difficulty": "Beginner",
                    "keywords": ["halving"],
                    "source_pages": [2],
                    "confidence": 0.95,
                    "source_evidence": ["Binary Search requires sorted input"],
                },
                {
                    "name": "Dynamic Programming",
                    "definition": "Optimization method reusing solutions to overlapping subproblems.",
                    "explanation": "Uses memoization or tabulation to avoid recomputing subproblems.",
                    "importance": "Reduces exponential recursion to polynomial time.",
                    "difficulty": "Advanced",
                    "key_points": ["Overlapping subproblems", "Memoization", "Tabulation"],
                    "keywords": ["dynamic programming", "memoization", "tabulation"],
                    "source_pages": [2],
                    "related_concepts": ["Recursion"],
                    "confidence": 0.93,
                    "source_evidence": [
                        "overlapping subproblems using memoization or tabulation"
                    ],
                },
            ]
        }
    )

    fake_client = _SequentialFakeClient([batch1_json, batch2_json])
    engine = GeminiAIEngine(settings=settings, client=fake_client)

    report = extract_concepts_from_document(
        pdf_report.document_id,
        ai_engine=engine,
        settings=settings,
        batch_size=1,
        db_path=settings.database_path,
    )

    assert report.status == "completed"
    assert report.batches_processed == 2
    assert report.accepted_count == 2
    assert report.rejected_count == 1
    assert report.duplicates_merged_count == 1
    assert report.rejected_concepts[0].name == "Hallucinated Page Concept"

    stored = get_document_concepts(pdf_report.document_id, db_path=settings.database_path)
    assert len(stored) == 2
    by_name = {c["concept_name"].lower(): c for c in stored}
    assert by_name["binary search"]["source_pages"] == [1, 2]
    assert "sorted" in by_name["binary search"]["keywords"]
    assert by_name["dynamic programming"]["difficulty_label"] == "Advanced"

    single = get_concept(stored[0]["id"], db_path=settings.database_path)
    assert single is not None
    assert single["concept_name"] == stored[0]["concept_name"]

    doc_row = get_document(pdf_report.document_id, db_path=settings.database_path)
    assert doc_row["concept_extraction_status"] == "completed"
    assert verify_schema(settings.database_path)["is_valid"] is True


def test_malformed_json_retries_and_repairs_successfully(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.database_path)
    student = create_student("Repair User", db_path=settings.database_path)
    pdf_bytes = _build_pdf_bytes(
        ["Stacks follow Last-In-First-Out (LIFO) ordering with push and pop operations."]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="stacks.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    repaired_json = json.dumps(
        {
            "concepts": [
                {
                    "name": "Stack (LIFO)",
                    "definition": "A linear data structure following Last-In-First-Out ordering.",
                    "explanation": "Supports push to insert at the top and pop to remove the latest item.",
                    "difficulty": "Beginner",
                    "source_pages": [1],
                    "confidence": 0.9,
                    "source_evidence": ["Last-In-First-Out (LIFO) ordering with push and pop"],
                }
            ]
        }
    )
    fake_client = _SequentialFakeClient(["not-valid-json{{{", repaired_json])
    engine = GeminiAIEngine(settings=settings, client=fake_client)

    report = extract_concepts_from_document(
        pdf_report.document_id,
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert report.accepted_count == 1
    assert any("Repaired malformed" in w for w in report.warnings)


def test_malformed_json_exhausting_retries_raises_error(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.database_path)
    student = create_student("Bad JSON User", db_path=settings.database_path)
    pdf_bytes = _build_pdf_bytes(
        [
            "Queues follow First-In-First-Out (FIFO) ordering where elements are enqueued at the rear and dequeued from the front in O(1) time."
        ]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="queues.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    fake_client = _SequentialFakeClient(["broken{", "still-broken{"])
    engine = GeminiAIEngine(settings=settings, client=fake_client)

    with pytest.raises(ConceptExtractionError, match="malformed concept JSON"):
        extract_concepts_from_document(
            pdf_report.document_id,
            ai_engine=engine,
            settings=settings,
            db_path=settings.database_path,
        )

    doc = get_document(pdf_report.document_id, db_path=settings.database_path)
    assert doc["concept_extraction_status"] == "failed"


def test_requires_ocr_document_skips_gemini_and_explains_clearly(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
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

    fake_client = _SequentialFakeClient([])
    engine = GeminiAIEngine(settings=settings, client=fake_client)

    report = extract_concepts_from_document(
        pdf_report.document_id,
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert report.status == "requires_ocr"
    assert report.accepted_count == 0
    assert len(fake_client.prompts) == 0
    assert any("OCR is not supported" in w for w in report.warnings)


def test_repeated_extraction_avoids_duplicates_and_respects_fk_references(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    init_db(settings.database_path)
    student = create_student("Repeat User", db_path=settings.database_path)
    pdf_bytes = _build_pdf_bytes(
        ["Hashing maps keys to fixed-size buckets in a hash table for O(1) average lookup."]
    )
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="hashing.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    payload = json.dumps(
        {
            "concepts": [
                {
                    "name": "Hash Table",
                    "definition": "Data structure mapping keys to buckets using a hash function.",
                    "explanation": "Provides O(1) average-case lookup via hashing.",
                    "difficulty": "Intermediate",
                    "source_pages": [1],
                    "confidence": 0.9,
                    "source_evidence": ["maps keys to fixed-size buckets in a hash table"],
                }
            ]
        }
    )

    engine1 = GeminiAIEngine(settings=settings, client=_SequentialFakeClient([payload]))
    rep1 = extract_concepts_from_document(
        pdf_report.document_id, ai_engine=engine1, settings=settings, db_path=settings.database_path
    )
    assert rep1.accepted_count == 1

    # Re-run extraction -> still 1 concept, no duplicate rows
    engine2 = GeminiAIEngine(settings=settings, client=_SequentialFakeClient([payload]))
    rep2 = extract_concepts_from_document(
        pdf_report.document_id, ai_engine=engine2, settings=settings, db_path=settings.database_path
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


def test_missing_api_key_in_extractor_raises_without_heuristic_fallback(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, api_key=None)
    init_db(settings.database_path)
    student = create_student("NoKey User", db_path=settings.database_path)
    pdf_bytes = _build_pdf_bytes(["Polymorphism allows objects of different types to share an interface."])
    pdf_report = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="oop.pdf",
        upload_dir=settings.upload_dir,
        db_path=settings.database_path,
    )

    with pytest.raises(AIConfigurationError):
        extract_concepts_from_document(
            pdf_report.document_id, settings=settings, db_path=settings.database_path
        )
    assert get_document_concepts(pdf_report.document_id, db_path=settings.database_path) == []


def test_concept_analysis_streamlit_page_renders_without_calling_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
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
        assert len(at.button) >= 1
    finally:
        get_settings.cache_clear()
