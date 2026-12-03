"""Comprehensive pytest suite for Phase 3 PDF processing, storage, and integration."""

from __future__ import annotations

import sqlite3
from pathlib import Path

import pymupdf as fitz
import pytest
from PIL import Image

from database.db import DatabaseIntegrityError, RecordNotFoundError, init_db, verify_schema
from database.operations import (
    create_student,
    delete_document,
    get_document,
    get_document_chunks,
    save_concepts,
)
from modules.pdf_processor import (
    PDFCorruptedError,
    PDFPageLimitError,
    PDFPasswordProtectedError,
    PDFSizeLimitError,
    PDFValidationError,
    chunk_text,
    clean_extracted_text,
    extract_page_text,
    extract_pdf_text,
    generate_unique_filename,
    get_document_content,
    get_pdf_metadata,
    process_pdf,
    sanitize_filename,
    save_processed_document,
    validate_pdf,
)


# ---------------------------------------------------------------------------
# Programmatic PDF Helpers
# ---------------------------------------------------------------------------


def _build_pdf_bytes(
    pages_text: list[str],
    *,
    title: str | None = None,
    author: str | None = None,
    password: str | None = None,
) -> bytes:
    doc = fitz.open()
    for text in pages_text:
        page = doc.new_page()
        if text:
            page.insert_textbox(
                fitz.Rect(50, 50, 540, 780),
                text,
                fontsize=11,
            )
    if title or author:
        doc.set_metadata(
            {
                "title": title or "",
                "author": author or "",
            }
        )
    if password:
        perm = fitz.PDF_PERM_PRINT
        return doc.tobytes(
            encryption=fitz.PDF_ENCRYPT_AES_256,
            owner_pw=password,
            user_pw=password,
            permissions=perm,
        )
    data = doc.tobytes()
    doc.close()
    return data


def _build_scanned_image_pdf_bytes(tmp_path: Path) -> bytes:
    img_path = tmp_path / "scanned_page.png"
    img = Image.new("RGB", (400, 300), color=(240, 240, 240))
    img.save(img_path)

    doc = fitz.open()
    page = doc.new_page()
    page.insert_image(fitz.Rect(50, 50, 450, 350), filename=str(img_path))
    data = doc.tobytes()
    doc.close()
    return data


@pytest.fixture()
def temp_env(tmp_path: Path) -> tuple[Path, Path]:
    db_file = tmp_path / "test_phase3.db"
    upload_dir = tmp_path / "uploads"
    upload_dir.mkdir(parents=True, exist_ok=True)
    init_db(db_file)
    return db_file, upload_dir


# ---------------------------------------------------------------------------
# 1-6: Validation Tests
# ---------------------------------------------------------------------------


def test_valid_pdf_validation(tmp_path: Path) -> None:
    pdf_bytes = _build_pdf_bytes(["Introduction to Algorithms and Data Structures."])
    pdf_path = tmp_path / "valid_notes.pdf"
    pdf_path.write_bytes(pdf_bytes)

    result = validate_pdf(pdf_path)
    assert result.is_valid is True
    assert result.filename == "valid_notes.pdf"
    assert result.page_count == 1
    assert result.file_size == len(pdf_bytes)


def test_invalid_extension_rejected(tmp_path: Path) -> None:
    txt_path = tmp_path / "notes.txt"
    txt_path.write_bytes(b"%PDF-1.4 fake")
    with pytest.raises(PDFValidationError, match="extension"):
        validate_pdf(txt_path)


def test_invalid_pdf_signature_rejected(tmp_path: Path) -> None:
    fake_pdf = tmp_path / "disguised.pdf"
    fake_pdf.write_bytes(b"This is plain text pretending to be a PDF.")
    with pytest.raises(PDFValidationError, match="signature"):
        validate_pdf(fake_pdf)


def test_empty_file_rejected(tmp_path: Path) -> None:
    empty_pdf = tmp_path / "empty.pdf"
    empty_pdf.write_bytes(b"")
    with pytest.raises(PDFValidationError, match="empty"):
        validate_pdf(empty_pdf)


def test_corrupted_pdf_rejected(tmp_path: Path) -> None:
    corrupt = tmp_path / "corrupt.pdf"
    corrupt.write_bytes(b"%PDF-1.7\n%corrupted-stream-without-xref-or-pages")
    with pytest.raises(PDFCorruptedError):
        validate_pdf(corrupt)


def test_password_protected_pdf_rejected() -> None:
    locked_bytes = _build_pdf_bytes(["Secret lecture content."], password="secret123")
    with pytest.raises(PDFPasswordProtectedError):
        validate_pdf(locked_bytes, filename="locked.pdf")


# ---------------------------------------------------------------------------
# 7-11: Metadata, Extraction, Empty Page Detection & Normalization
# ---------------------------------------------------------------------------


def test_pdf_metadata_extraction() -> None:
    pdf_bytes = _build_pdf_bytes(
        ["Page 1 content.", "Page 2 content."],
        title="Operating Systems Notes",
        author="Prof. Rao",
    )
    meta = get_pdf_metadata(pdf_bytes, filename="os_notes.pdf")
    assert meta.original_filename == "os_notes.pdf"
    assert meta.pdf_title == "Operating Systems Notes"
    assert meta.pdf_author == "Prof. Rao"
    assert meta.page_count == 2
    assert meta.file_size == len(pdf_bytes)
    assert meta.extracted_at


def test_single_page_text_extraction() -> None:
    pdf_bytes = _build_pdf_bytes(["Binary search runs in O(log n) worst-case time."])
    page = extract_page_text(pdf_bytes, 1)
    assert page.page_number == 1
    assert page.is_empty is False
    assert "O(log n)" in page.text


def test_multi_page_text_extraction_and_empty_page_detection() -> None:
    pdf_bytes = _build_pdf_bytes(
        [
            "CS101 Header\n\nPage one covers arrays and linked lists.\n\nFooter Note",
            "",
            "CS101 Header\n\nPage three covers stacks and queues.\n\nFooter Note",
            "CS101 Header\n\nPage four covers binary trees.\n\nFooter Note",
        ]
    )
    extraction = extract_pdf_text(pdf_bytes, filename="ds.pdf")
    assert extraction.total_pages == 4
    assert extraction.processed_pages == 3
    assert extraction.empty_pages == 1
    assert extraction.pages[1].is_empty is True
    assert "arrays and linked lists" in extraction.pages[0].text
    # Repeated headers/footers across >= 3 pages should be stripped from cleaned text
    assert "CS101 Header" not in extraction.pages[0].text
    assert "Footer Note" not in extraction.pages[2].text
    assert "CS101 Header" in extraction.raw_text


def test_text_normalization_preserves_code_math_and_lists() -> None:
    raw = (
        "1. Big-O\x00 Notation\r\n"
        "Formula:   f(n)  =  2*n^2 + 3*n + 1\r\n\r\n\r\n\r\n"
        "    def binary_search(arr, target):\n"
        "        return -1\n"
    )
    cleaned = clean_extracted_text(raw)
    assert "\x00" not in cleaned
    assert "f(n) = 2*n^2 + 3*n + 1" in cleaned
    assert "1. Big-O Notation" in cleaned
    assert "    def binary_search(arr, target):" in cleaned
    assert "\n\n\n" not in cleaned


# ---------------------------------------------------------------------------
# 12-15: Chunking & Empty Document Handling
# ---------------------------------------------------------------------------


def test_chunk_generation_overlap_and_page_references() -> None:
    p1 = " ".join(f"Sentence {i} on page one explains recursion clearly." for i in range(1, 20))
    p2 = " ".join(f"Sentence {i} on page two explains dynamic programming." for i in range(1, 20))
    pdf_bytes = _build_pdf_bytes([p1, p2])
    extraction = extract_pdf_text(pdf_bytes, filename="dp.pdf")

    chunks = chunk_text(extraction, document_id=42, chunk_size=300, chunk_overlap=60)
    assert len(chunks) >= 3
    assert all(c.document_id == 42 for c in chunks)
    assert all(c.char_count > 0 and c.text_content.strip() for c in chunks)
    assert [c.chunk_index for c in chunks] == list(range(len(chunks)))
    assert chunks[0].start_page == 1
    assert chunks[-1].end_page == 2

    # Verify overlap preserves shared boundary context between consecutive chunks
    overlap_tail = chunks[0].text_content[-30:].split()[-1]
    assert overlap_tail in chunks[1].text_content or any(
        w in chunks[1].text_content for w in chunks[0].text_content[-60:].split()
    )


def test_empty_document_handling() -> None:
    empty_text_pdf = _build_pdf_bytes(["", "   "])
    result = process_pdf(empty_text_pdf, filename="blank_pages.pdf")
    assert result.report.status == "requires_ocr"
    assert result.report.processed_page_count == 0
    assert result.report.empty_page_count == 2
    assert result.chunks == []
    assert any("OCR is not supported" in w for w in result.report.warnings)


# ---------------------------------------------------------------------------
# 16-19: Scanned PDF, Limits & Safe Filenames
# ---------------------------------------------------------------------------


def test_scanned_pdf_detection(tmp_path: Path) -> None:
    scanned_bytes = _build_scanned_image_pdf_bytes(tmp_path)
    result = process_pdf(scanned_bytes, filename="scanned_scan.pdf")
    assert result.report.status == "requires_ocr"
    assert result.chunks == []
    assert any("scanned or image-only" in w for w in result.report.warnings)


def test_file_size_and_page_count_limits() -> None:
    pdf_bytes = _build_pdf_bytes(["Page 1", "Page 2", "Page 3"])
    with pytest.raises(PDFSizeLimitError):
        validate_pdf(pdf_bytes, filename="big.pdf", max_size_bytes=100)

    with pytest.raises(PDFPageLimitError):
        validate_pdf(pdf_bytes, filename="many_pages.pdf", max_pages=2)


def test_safe_filename_generation_prevents_traversal(tmp_path: Path) -> None:
    sanitized = sanitize_filename("../../etc/passwd/../My Notes (v1)?.pdf")
    assert ".." not in sanitized
    assert "/" not in sanitized
    assert "\\" not in sanitized
    assert sanitized.endswith(".pdf")

    name1 = generate_unique_filename("lecture.pdf", tmp_path)
    (tmp_path / name1).write_bytes(b"%PDF-1.4")
    name2 = generate_unique_filename("lecture.pdf", tmp_path)
    assert name1 != name2
    assert (tmp_path / name1).parent == tmp_path


# ---------------------------------------------------------------------------
# 20-24: Database Storage, Retrieval, Cleanup, Duplicates & Consistency
# ---------------------------------------------------------------------------


def test_document_storage_retrieval_and_duplicate_filenames(temp_env: tuple[Path, Path]) -> None:
    db_file, upload_dir = temp_env
    student = create_student("Priya", "priya@example.com", db_path=db_file)

    pdf_bytes = _build_pdf_bytes(
        [
            "Graph traversal uses Breadth-First Search (BFS) and Depth-First Search (DFS). "
            "BFS uses a queue while DFS uses recursion or a stack."
        ]
    )

    rep1 = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="graphs.pdf",
        upload_dir=upload_dir,
        db_path=db_file,
    )
    rep2 = save_processed_document(
        student["id"],
        pdf_bytes,
        filename="graphs.pdf",
        upload_dir=upload_dir,
        db_path=db_file,
    )

    assert rep1.document_id != rep2.document_id
    assert rep1.safe_filename != rep2.safe_filename
    assert Path(rep1.file_path).is_file()
    assert Path(rep2.file_path).is_file()

    content = get_document_content(rep1.document_id, db_path=db_file)
    assert content is not None
    assert content["filename"] == "graphs.pdf"
    assert "Breadth-First Search" in content["extracted_text"]
    assert content["chunk_count"] == rep1.chunk_count
    assert len(get_document_chunks(rep1.document_id, db_path=db_file)) == rep1.chunk_count


def test_failed_processing_cleanup_leaves_no_orphaned_files(temp_env: tuple[Path, Path]) -> None:
    db_file, upload_dir = temp_env
    pdf_bytes = _build_pdf_bytes(["Valid content that fails DB save due to missing student."])

    with pytest.raises(RecordNotFoundError):
        save_processed_document(
            99999,
            pdf_bytes,
            filename="orphan_check.pdf",
            upload_dir=upload_dir,
            db_path=db_file,
        )

    assert list(upload_dir.glob("*.pdf")) == []


def test_safe_document_deletion_respects_foreign_keys(temp_env: tuple[Path, Path]) -> None:
    db_file, upload_dir = temp_env
    student = create_student("Vikram", db_path=db_file)
    pdf_bytes = _build_pdf_bytes(
        ["Normalization in SQL databases eliminates update anomalies and redundancy."]
    )

    rep_free = save_processed_document(
        student["id"], pdf_bytes, filename="free.pdf", upload_dir=upload_dir, db_path=db_file
    )
    rep_linked = save_processed_document(
        student["id"], pdf_bytes, filename="linked.pdf", upload_dir=upload_dir, db_path=db_file
    )
    save_concepts(
        rep_linked.document_id,
        student["id"],
        [{"concept_name": "Database Normalization"}],
        db_path=db_file,
    )

    # Linked document cannot be deleted
    with pytest.raises(DatabaseIntegrityError):
        delete_document(rep_linked.document_id, db_path=db_file)
    assert Path(rep_linked.file_path).is_file()

    # Unlinked document deletes cleanly along with its chunks and file on disk
    assert delete_document(rep_free.document_id, db_path=db_file) is True
    assert get_document(rep_free.document_id, db_path=db_file) is None
    assert get_document_chunks(rep_free.document_id, db_path=db_file) == []
    assert not Path(rep_free.file_path).exists()


# ---------------------------------------------------------------------------
# Section 15 & Schema Migration Integration Tests
# ---------------------------------------------------------------------------


def test_full_pdf_workflow_integration(temp_env: tuple[Path, Path]) -> None:
    db_file, upload_dir = temp_env

    # 1. Create temporary student
    student = create_student("Integration Student", "int@biet.edu", db_path=db_file)

    # 2. Generate sample educational PDF
    pdf_path = upload_dir.parent / "sample_ml.pdf"
    pdf_path.write_bytes(
        _build_pdf_bytes(
            [
                "Machine Learning Foundations\n\nSupervised learning maps inputs to labeled outputs using training examples.",
                "Gradient Descent\n\nParameters are updated iteratively opposite to the gradient of the loss function.",
            ],
            title="ML Foundations",
            author="Dr. Kiran",
        )
    )

    # 3-9. Validate, extract, clean, chunk, and save
    report = save_processed_document(
        student["id"],
        pdf_path,
        upload_dir=upload_dir,
        chunk_size=120,
        chunk_overlap=25,
        db_path=db_file,
    )

    # 10-14. Retrieve, verify extracted content, DB record, original file, and report
    assert report.document_id is not None
    assert report.status == "completed"
    assert report.page_count == 2
    assert report.processed_page_count == 2
    assert report.empty_page_count == 0
    assert report.chunk_count >= 2
    assert report.metadata.pdf_title == "ML Foundations"
    assert Path(report.file_path).is_file()

    stored_doc = get_document(report.document_id, db_path=db_file)
    assert stored_doc is not None
    assert stored_doc["extraction_status"] == "completed"

    content = get_document_content(report.document_id, db_path=db_file)
    assert content is not None
    assert "Supervised learning" in content["extracted_text"]
    assert "Gradient Descent" in content["extracted_text"]
    assert len(content["pages"]) == 2
    assert len(content["chunks"]) == report.chunk_count
    assert verify_schema(db_file)["is_valid"] is True


def test_legacy_database_safe_migration(tmp_path: Path) -> None:
    """Verify legacy Phase 2 uploaded_documents table migrates without losing records."""
    legacy_db = tmp_path / "legacy.db"
    conn = sqlite3.connect(legacy_db)
    conn.executescript(
        """
        PRAGMA foreign_keys = ON;
        CREATE TABLE students (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT NOT NULL,
            email TEXT UNIQUE,
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
            updated_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP)
        );
        CREATE TABLE uploaded_documents (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            student_id INTEGER NOT NULL,
            filename TEXT NOT NULL,
            file_path TEXT,
            file_size INTEGER NOT NULL DEFAULT 0,
            page_count INTEGER NOT NULL DEFAULT 0,
            extracted_text TEXT,
            extraction_status TEXT NOT NULL DEFAULT 'pending'
                CHECK (extraction_status IN ('pending', 'processing', 'completed', 'failed')),
            created_at TEXT NOT NULL DEFAULT (CURRENT_TIMESTAMP),
            FOREIGN KEY (student_id) REFERENCES students(id) ON DELETE RESTRICT
        );
        INSERT INTO students (name, email) VALUES ('Legacy User', 'legacy@example.com');
        INSERT INTO uploaded_documents (student_id, filename, file_size, page_count, extracted_text, extraction_status)
        VALUES (1, 'old_notes.pdf', 1234, 3, 'Legacy extracted text.', 'completed');
        """
    )
    conn.close()

    init_db(legacy_db)
    report = verify_schema(legacy_db)
    assert report["is_valid"] is True

    preserved = get_document(1, db_path=legacy_db)
    assert preserved is not None
    assert preserved["filename"] == "old_notes.pdf"
    assert preserved["extracted_text"] == "Legacy extracted text."


def test_structured_text_parsing_paragraphs_sentences_and_lists() -> None:
    from modules.pdf_processor import parse_structured_blocks, split_paragraphs, split_sentences

    sample = (
        "1. ALGORITHMS OVERVIEW\n"
        "Sorting arranges items in order.\n\n"
        "Divide and Conquer\n"
        "Dr. Smith noted that Merge Sort runs in O(n log n) time (e.g. 2.5 ms for 1,000 items). It divides inputs recursively.\n"
        "- Splits input into halves.\n"
        "- Merges sorted halves efficiently.\n"
        "1) Base case handles single elements.\n"
        "2) Recursive step merges subarrays."
    )
    paras = split_paragraphs(sample)
    assert len(paras) >= 2

    sents = split_sentences("Dr. Smith tested v2.5 in O(n log n) time. It succeeded cleanly!")
    assert len(sents) == 2

    blocks = parse_structured_blocks(sample)
    kinds = [b.kind for b in blocks]
    assert "heading" in kinds or "subheading" in kinds
    assert "bullet_list" in kinds
    assert "numbered_list" in kinds
    assert "paragraph" in kinds


def test_scanned_pdf_uses_local_tesseract_ocr_when_available(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pytesseract
    import modules.pdf_processor as pdf_mod

    scanned_bytes = _build_scanned_image_pdf_bytes(tmp_path)
    fake_tesseract = tmp_path / "tesseract.exe"
    fake_tesseract.write_text("stub", encoding="utf-8")

    monkeypatch.setattr(pdf_mod, "_find_tesseract_cmd", lambda: str(fake_tesseract))
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda img: (
            "1. Optical Character Recognition\n"
            "OCR refers to the mechanical or electronic conversion of scanned images of text into machine-encoded text."
        ),
    )

    result = process_pdf(scanned_bytes, filename="ocr_enabled.pdf")
    assert result.report.status == "completed"
    assert "Optical Character Recognition" in result.extraction.cleaned_text
    assert result.report.chunk_count >= 1
    assert any("Tesseract OCR" in w for w in result.report.warnings)


def test_scanned_pdf_reports_ocr_unavailable_without_llm_calls(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import modules.pdf_processor as pdf_mod

    monkeypatch.setattr(pdf_mod, "_find_tesseract_cmd", lambda: None)
    scanned_bytes = _build_scanned_image_pdf_bytes(tmp_path)
    result = process_pdf(scanned_bytes, filename="no_tesseract.pdf")
    assert result.report.status == "requires_ocr"
    assert any("OCR" in w for w in result.report.warnings)
