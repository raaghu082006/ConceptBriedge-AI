"""Real PDF text extraction and document statistics using PyMuPDF (pymupdf).

This extraction engine runs entirely on the local machine using only
Python standard-library routines plus PyMuPDF. No LLM and no external
API calls are used during the core extraction process. Tesseract OCR is
referenced only as an optional scanned-document fallback and is never
invoked unless explicitly wired in by the host application.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import List

import pymupdf

# ---------------------------------------------------------------------------
# Extraction limits & configuration
# ---------------------------------------------------------------------------

MAX_FILE_SIZE_MB = 25
MAX_FILE_SIZE_BYTES = MAX_FILE_SIZE_MB * 1024 * 1024

# A page with fewer than this many words is treated as (near) empty.
EMPTY_PAGE_MIN_WORDS = 5

# Headings are short lines (up to this many words) that look like titles.
HEADING_MAX_WORDS = 12
_HEADING_PATTERNS = [
    re.compile(r"^\s*\d+(\.\d+)*\s+[A-Z]"),          # "1. Introduction" / "2.3.1 Overview"
    re.compile(r"^\s*[A-Z][A-Za-z0-9 ,:'-]{2,}$"),    # Title Case line
    re.compile(r"^\s*[A-Z][A-Za-z0-9 ,:'-]{2,}\s*$"), # same, trailing spaces tolerated
    re.compile(r"^\s*CHAPTER\s+\d+", re.IGNORECASE),   # "CHAPTER 1"
    re.compile(r"^\s*(UNIT|MODULE|SECTION|LECTURE)\s+[A-Z0-9]", re.IGNORECASE),
]


@dataclass
class PageContent:
    """Extracted text and metadata for a single PDF page."""

    page_number: int
    text: str
    word_count: int
    empty: bool = False
    headings: List[dict] = field(default_factory=list)
    preview: str = ""


@dataclass
class ExtractedDocument:
    """Structured representation of an uploaded study PDF.

    All fields are populated by :func:`extract_pdf_document` using only
    local PyMuPDF processing - no LLM is involved.
    """

    filename: str
    page_count: int
    word_count: int
    sentence_count: int
    reading_minutes: int
    full_text: str
    pages: List[PageContent]

    # Pages that contain no (or negligible) selectable text.
    empty_pages: List[int] = field(default_factory=list)
    # Detected heading candidates across the document: {"page": int, "text": str, "level": int}
    headings: List[dict] = field(default_factory=list)
    # True when pages contain images but no extractable text (scanned PDF).
    is_scanned: bool = False
    # Human-readable extraction status: "ok", "empty", "scanned", "error".
    extraction_status: str = "ok"
    # Lightweight per-page preview for the UI: {"page", "word_count", "preview", "empty"}.
    preview_pages: List[dict] = field(default_factory=list)


def validate_file_size(file_bytes: bytes, max_bytes: int = MAX_FILE_SIZE_BYTES) -> tuple[bool, str | None]:
    """Validate that an uploaded file is within the allowed size limit."""
    if not file_bytes:
        return False, "The uploaded file is empty."
    if len(file_bytes) > max_bytes:
        return False, (
            f"File is too large ({len(file_bytes) / (1024 * 1024):.1f} MB). "
            f"Please upload a PDF smaller than {max_bytes / (1024 * 1024):.0f} MB."
        )
    return True, None


def _page_has_meaningful_text(text: str, min_words: int = EMPTY_PAGE_MIN_WORDS) -> bool:
    """Return True when a page contains enough words to be considered non-empty."""
    return len(re.findall(r"\b\w+\b", text)) >= min_words


def detect_headings(text: str) -> List[dict]:
    """Detect heading candidates in a page's text using deterministic rules.

    Returns a list of {"text": str, "level": int} dicts. Level 1 is used for
    numbered chapters/units; level 2 for other title-case headings.
    """
    headings: List[dict] = []
    for line in text.split("\n"):
        stripped = line.strip()
        if not stripped or len(stripped.split()) > HEADING_MAX_WORDS:
            continue
        if len(stripped) < 3:
            continue
        # Skip lines that look like body sentences (end with punctuation common in prose)
        if stripped[-1] in {".", ",", ";", ":"} and len(stripped.split()) > 6:
            continue
        level = 1
        for pattern in _HEADING_PATTERNS:
            if pattern.match(stripped):
                break
        else:
            # Title-case line without numbering: treat as level 2 sub-heading
            level = 2
        headings.append({"text": stripped, "level": level})
    return headings


def _clean_text(raw_text: str) -> str:
    """Normalize PDF whitespace while keeping sentence boundaries intact."""
    text = raw_text.replace("\r\n", "\n").replace("\r", "\n")
    text = re.sub(r"-\n([a-zA-Z])", r"\1", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def split_sentences_with_pages(pages: List[PageContent]) -> List[dict]:
    """Split each page's text into clean sentences with their source page numbers."""
    results: List[dict] = []
    for page in pages:
        normalized = re.sub(r"\s+", " ", page.text).strip()
        if not normalized:
            continue
        raw_sentences = re.split(r"(?<=[.!?])\s+(?=[A-Z0-9])", normalized)
        for sent in raw_sentences:
            cleaned = sent.strip()
            words = cleaned.split()
            if len(words) >= 6:
                results.append(
                    {
                        "text": cleaned,
                        "page": page.page_number,
                        "word_count": len(words),
                    }
                )
    return results


def extract_pdf_document(file_bytes: bytes, filename: str) -> ExtractedDocument:
    """Extract real text and metrics from uploaded PDF bytes using PyMuPDF.

    The extraction runs fully offline. Raises :class:`ValueError` with a
    clear, user-facing message when the PDF cannot be processed
    (empty, too large, password-protected, corrupt, or scanned without
    selectable text).
    """
    ok, size_error = validate_file_size(file_bytes)
    if not ok:
        raise ValueError(size_error or "The uploaded file is empty.")

    try:
        doc = pymupdf.open(stream=file_bytes, filetype="pdf")
    except Exception as exc:
        raise ValueError(f"Could not open '{filename}' as a valid PDF: {exc}") from exc

    try:
        if doc.needs_pass:
            raise ValueError(
                f"'{filename}' is password-protected. Please upload an unlocked PDF."
            )

        pages: List[PageContent] = []
        all_text_parts: List[str] = []
        preview_pages: List[dict] = []
        headings: List[dict] = []
        empty_pages: List[int] = []
        total_words = 0
        scanned_suspect = False

        for idx, page in enumerate(doc, start=1):
            cleaned = _clean_text(page.get_text("text"))
            words = re.findall(r"\b\w+\b", cleaned)
            word_count = len(words)
            is_empty = not _page_has_meaningful_text(cleaned)
            page_headings = detect_headings(cleaned) if not is_empty else []
            preview = " ".join(cleaned.split())[:220]

            if is_empty:
                empty_pages.append(idx)
                # A page that has images but no text suggests a scanned document.
                try:
                    if page.get_images():
                        scanned_suspect = True
                except Exception:
                    pass
            else:
                total_words += word_count
                all_text_parts.append(cleaned)
                headings.extend(
                    {"page": idx, "text": h["text"], "level": h["level"]}
                    for h in page_headings
                )

            pages.append(
                PageContent(
                    page_number=idx,
                    text=cleaned,
                    word_count=word_count,
                    empty=is_empty,
                    headings=page_headings,
                    preview=preview,
                )
            )
            preview_pages.append(
                {
                    "page": idx,
                    "word_count": word_count,
                    "preview": preview or "(no selectable text on this page)",
                    "empty": is_empty,
                }
            )

        full_text = "\n\n".join(all_text_parts).strip()

        # Decide extraction status.
        if not full_text:
            if scanned_suspect:
                raise ValueError(
                    f"No selectable text was found in '{filename}'. "
                    "This appears to be a scanned or image-based PDF. "
                    "Upload a text-based PDF, or enable OCR to process scanned documents."
                )
            raise ValueError(
                f"No selectable text was found in '{filename}'. "
                "The PDF appears to be empty or contains only images. "
                "Please upload a text-based study PDF."
            )

        sentences = split_sentences_with_pages(pages)
        reading_minutes = max(1, math.ceil(total_words / 200))

        return ExtractedDocument(
            filename=filename,
            page_count=len(doc),
            word_count=total_words,
            sentence_count=len(sentences),
            reading_minutes=reading_minutes,
            full_text=full_text,
            pages=pages,
            empty_pages=empty_pages,
            headings=headings,
            is_scanned=scanned_suspect,
            extraction_status="ok",
            preview_pages=preview_pages,
        )
    finally:
        doc.close()
