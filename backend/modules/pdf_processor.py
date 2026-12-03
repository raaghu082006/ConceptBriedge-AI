"""Production-quality PDF validation, metadata, extraction, cleaning, and chunking engine."""

from __future__ import annotations

import io
import os
import re
import shutil
import uuid
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, BinaryIO, Literal, Optional, Union

import pymupdf as fitz
from pydantic import BaseModel, Field

from config.settings import get_settings
from database.operations import (
    get_document,
    get_document_chunks,
    save_document,
    save_document_chunks,
)
from utils.logger import log_event, log_unexpected_exception

PDFSource = Union[Path, str, bytes, bytearray, BinaryIO]

PDF_SIGNATURE = b"%PDF-"
_CONTROL_CHAR_RE = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
_MULTI_SPACE_RE = re.compile(r"[ \t]{2,}")
_MULTI_NEWLINE_RE = re.compile(r"\n{3,}")
_UNSAFE_FILENAME_RE = re.compile(r"[^A-Za-z0-9._-]+")


# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------


class PDFProcessingError(Exception):
    """Base exception for PDF processing errors."""


class PDFValidationError(PDFProcessingError):
    """Raised when an uploaded or supplied PDF fails validation."""


class PDFPasswordProtectedError(PDFValidationError):
    """Raised when a PDF is encrypted and requires a password."""


class PDFCorruptedError(PDFValidationError):
    """Raised when a PDF cannot be parsed or has invalid structure."""


class PDFSizeLimitError(PDFValidationError):
    """Raised when a PDF exceeds the configured maximum upload size."""


class PDFPageLimitError(PDFValidationError):
    """Raised when a PDF exceeds the configured maximum page count."""


# ---------------------------------------------------------------------------
# Structured Data Models
# ---------------------------------------------------------------------------


class PDFValidationResult(BaseModel):
    is_valid: bool
    filename: str
    safe_filename: str
    file_size: int
    page_count: int = 0
    is_encrypted: bool = False
    warnings: list[str] = Field(default_factory=list)
    error: Optional[str] = None


class PDFMetadata(BaseModel):
    original_filename: str
    pdf_title: Optional[str] = None
    pdf_author: Optional[str] = None
    page_count: int
    file_size: int
    creation_date: Optional[str] = None
    extracted_at: str
    status: str = "uploaded"


class PageContent(BaseModel):
    page_number: int
    raw_text: str
    text: str
    char_count: int
    is_empty: bool


class PDFTextExtraction(BaseModel):
    document: str
    total_pages: int
    processed_pages: int
    empty_pages: int
    pages: list[PageContent]
    raw_text: str
    cleaned_text: str


class TextChunk(BaseModel):
    chunk_id: str
    document_id: int = 0
    chunk_index: int
    text_content: str
    start_page: int
    end_page: int
    char_count: int


class DocumentProcessingReport(BaseModel):
    document_id: Optional[int] = None
    original_filename: str
    safe_filename: str
    file_path: Optional[str] = None
    file_size: int
    page_count: int
    processed_page_count: int
    empty_page_count: int
    extracted_char_count: int
    chunk_count: int
    status: str
    warnings: list[str] = Field(default_factory=list)
    metadata: PDFMetadata


class ProcessedDocumentResult(BaseModel):
    metadata: PDFMetadata
    extraction: PDFTextExtraction
    chunks: list[TextChunk]
    report: DocumentProcessingReport


class TextStructureBlock(BaseModel):
    kind: Literal["heading", "subheading", "bullet_list", "numbered_list", "paragraph"]
    text: str
    section_title: Optional[str] = None
    page_number: int = 1


# ---------------------------------------------------------------------------
# Filename & Input Helpers
# ---------------------------------------------------------------------------


def sanitize_filename(filename: str) -> str:
    """Sanitize a user-supplied filename and strip any directory traversal segments."""
    if not isinstance(filename, str) or not filename.strip():
        return "document.pdf"

    # Split on both POSIX and Windows separators to neutralize path traversal.
    leaf = filename.replace("\\", "/").split("/")[-1].strip()
    leaf = _CONTROL_CHAR_RE.sub("", leaf).replace("..", ".")
    cleaned = _UNSAFE_FILENAME_RE.sub("_", leaf).strip("._-")
    if not cleaned:
        return "document.pdf"

    if cleaned.lower().endswith(".pdf"):
        stem = cleaned[:-4].strip("._-") or "document"
        return f"{stem[:120]}.pdf"
    return f"{cleaned[:120]}.pdf"


def generate_unique_filename(filename: str, upload_dir: Path | str) -> str:
    """Generate a collision-free safe PDF filename inside ``upload_dir``."""
    target_dir = Path(upload_dir)
    target_dir.mkdir(parents=True, exist_ok=True)
    safe_name = sanitize_filename(filename)
    stem = safe_name[:-4] if safe_name.lower().endswith(".pdf") else safe_name
    timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")

    while True:
        suffix = uuid.uuid4().hex[:8]
        candidate = f"{stem}_{timestamp}_{suffix}.pdf"
        if not (target_dir / candidate).exists():
            return candidate


def _read_pdf_source(
    file_source: PDFSource,
    filename: Optional[str] = None,
) -> tuple[bytes, str]:
    """Read raw bytes and determine filename from path, bytes, or file-like stream."""
    if isinstance(file_source, (str, Path)):
        path = Path(file_source)
        if not path.is_file():
            raise PDFValidationError(f"PDF file not found: {path}")
        resolved_name = filename or path.name
        return path.read_bytes(), resolved_name

    if isinstance(file_source, (bytes, bytearray)):
        return bytes(file_source), filename or "uploaded_document.pdf"

    if hasattr(file_source, "read"):
        if hasattr(file_source, "seek"):
            try:
                file_source.seek(0)
            except Exception:
                pass
        raw = file_source.read()
        if hasattr(file_source, "seek"):
            try:
                file_source.seek(0)
            except Exception:
                pass
        if not isinstance(raw, (bytes, bytearray)):
            raise PDFValidationError("Uploaded file stream did not return bytes.")
        detected_name = filename or getattr(file_source, "name", None) or "uploaded_document.pdf"
        return bytes(raw), str(detected_name)

    raise PDFValidationError(f"Unsupported PDF source type: {type(file_source).__name__}")


def _open_fitz_document(data: bytes) -> fitz.Document:
    """Open PDF bytes with PyMuPDF and translate structural/encryption errors."""
    try:
        doc = fitz.open(stream=data, filetype="pdf")
    except Exception as exc:
        raise PDFCorruptedError(f"Unable to parse PDF file: {exc}") from exc

    if doc.needs_pass:
        doc.close()
        raise PDFPasswordProtectedError(
            "Password-protected PDFs are not supported. Please unlock the PDF before uploading."
        )

    if doc.page_count <= 0:
        doc.close()
        raise PDFCorruptedError("PDF contains zero pages.")

    return doc


# ---------------------------------------------------------------------------
# 1. Validation
# ---------------------------------------------------------------------------


def validate_pdf(
    file_source: PDFSource,
    *,
    filename: Optional[str] = None,
    max_size_bytes: Optional[int] = None,
    max_pages: Optional[int] = None,
    raise_on_error: bool = True,
) -> PDFValidationResult:
    """Strictly validate PDF extension, signature, size, encryption, and page limits."""
    settings = get_settings()
    resolved_max_size = (
        max_size_bytes if max_size_bytes is not None else settings.max_upload_size_bytes
    )
    resolved_max_pages = max_pages if max_pages is not None else settings.max_pdf_pages

    resolved_name = filename or "uploaded_document.pdf"
    safe_name = sanitize_filename(resolved_name)

    try:
        data, detected_name = _read_pdf_source(file_source, filename=filename)
        resolved_name = detected_name
        safe_name = sanitize_filename(resolved_name)

        # Check extension before trusting content
        leaf_name = resolved_name.replace("\\", "/").split("/")[-1].strip()
        if not leaf_name.lower().endswith(".pdf"):
            raise PDFValidationError(
                f"Unsupported file extension for '{leaf_name}'. Only .pdf files are accepted."
            )

        file_size = len(data)
        if file_size == 0:
            raise PDFValidationError("The uploaded PDF file is empty (0 bytes).")

        if file_size > resolved_max_size:
            max_mb = round(resolved_max_size / (1024 * 1024), 2)
            raise PDFSizeLimitError(
                f"File size ({file_size} bytes) exceeds maximum allowed limit of {max_mb} MB."
            )

        # Verify magic PDF signature within first 1024 bytes
        if PDF_SIGNATURE not in data[:1024]:
            raise PDFValidationError(
                "Invalid PDF signature: file content does not begin with a valid %PDF- header."
            )

        doc = _open_fitz_document(data)
        try:
            page_count = doc.page_count
            is_encrypted = bool(doc.is_encrypted)
            if page_count > resolved_max_pages:
                raise PDFPageLimitError(
                    f"PDF has {page_count} pages, exceeding the maximum allowed limit of {resolved_max_pages} pages."
                )
        finally:
            doc.close()

        return PDFValidationResult(
            is_valid=True,
            filename=leaf_name,
            safe_filename=safe_name,
            file_size=file_size,
            page_count=page_count,
            is_encrypted=is_encrypted,
        )

    except PDFValidationError as exc:
        if raise_on_error:
            raise
        return PDFValidationResult(
            is_valid=False,
            filename=resolved_name,
            safe_filename=safe_name,
            file_size=0,
            error=str(exc),
        )


# ---------------------------------------------------------------------------
# 2. Metadata Extraction
# ---------------------------------------------------------------------------


def _clean_metadata_value(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    cleaned = _CONTROL_CHAR_RE.sub("", value).strip()
    return cleaned if cleaned else None


def get_pdf_metadata(
    file_source: PDFSource,
    *,
    filename: Optional[str] = None,
    status: str = "uploaded",
) -> PDFMetadata:
    """Extract structured metadata from a validated PDF."""
    data, detected_name = _read_pdf_source(file_source, filename=filename)
    validation = validate_pdf(data, filename=detected_name)

    doc = _open_fitz_document(data)
    try:
        raw_meta = doc.metadata or {}
        return PDFMetadata(
            original_filename=validation.filename,
            pdf_title=_clean_metadata_value(raw_meta.get("title")),
            pdf_author=_clean_metadata_value(raw_meta.get("author")),
            page_count=doc.page_count,
            file_size=validation.file_size,
            creation_date=_clean_metadata_value(
                raw_meta.get("creationDate") or raw_meta.get("modDate")
            ),
            extracted_at=datetime.now(timezone.utc).isoformat(),
            status=status,
        )
    finally:
        doc.close()


# ---------------------------------------------------------------------------
# 3-5. Page-wise Extraction & Text Cleaning
# ---------------------------------------------------------------------------


def clean_extracted_text(
    text: str,
    *,
    repeated_headers: Optional[set[str]] = None,
    repeated_footers: Optional[set[str]] = None,
) -> str:
    """Normalize extracted PDF text while preserving structure, math, code, and lists."""
    if not isinstance(text, str) or not text:
        return ""

    normalized = _CONTROL_CHAR_RE.sub("", text)
    normalized = normalized.replace("\r\n", "\n").replace("\r", "\n")

    raw_lines = normalized.split("\n")

    # Optionally strip detected repeated top header / bottom footer lines
    if repeated_headers:
        for idx, line in enumerate(raw_lines):
            if line.strip():
                if line.strip() in repeated_headers:
                    raw_lines[idx] = ""
                break

    if repeated_footers:
        for idx in range(len(raw_lines) - 1, -1, -1):
            if raw_lines[idx].strip():
                if raw_lines[idx].strip() in repeated_footers:
                    raw_lines[idx] = ""
                break

    cleaned_lines: list[str] = []
    for line in raw_lines:
        stripped_right = line.rstrip()
        if not stripped_right.strip():
            cleaned_lines.append("")
            continue
        leading_len = len(stripped_right) - len(stripped_right.lstrip(" "))
        leading_spaces = stripped_right[: min(leading_len, 8)]
        body = _MULTI_SPACE_RE.sub(" ", stripped_right.lstrip(" \t"))
        cleaned_lines.append(f"{leading_spaces}{body}")

    # Merge soft-wrapped prose lines while keeping headings, lists, code, and paragraphs intact
    merged_lines: list[str] = []
    for line in cleaned_lines:
        if (
            merged_lines
            and line
            and merged_lines[-1]
            and not line.startswith(" ")
            and not merged_lines[-1].endswith((".", "!", "?", ":", ";", "{", "}", ","))
            and not re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", line)
            and line[0].islower()
            and len(merged_lines[-1].strip()) >= 35
        ):
            merged_lines[-1] = f"{merged_lines[-1]} {line.strip()}"
        else:
            merged_lines.append(line)

    result = "\n".join(merged_lines)
    result = _MULTI_NEWLINE_RE.sub("\n\n", result)
    return result.strip()


def _extract_raw_text_from_page(page: fitz.Page) -> str:
    """Extract reading-order text from a PyMuPDF page preserving paragraph blocks."""
    blocks = page.get_text("blocks")
    text_blocks = [
        b for b in blocks if len(b) >= 7 and b[6] == 0 and isinstance(b[4], str) and b[4].strip()
    ]
    if text_blocks:
        text_blocks.sort(key=lambda b: (round(b[1], 1), round(b[0], 1)))
        return "\n\n".join(b[4].strip() for b in text_blocks)
    return page.get_text("text", sort=True) or ""


def extract_page_text(
    source: Union[fitz.Page, fitz.Document, PDFSource],
    page_number: int,
    *,
    clean: bool = True,
) -> PageContent:
    """Extract text from a single 1-indexed page of a PDF."""
    if isinstance(page_number, bool) or not isinstance(page_number, int) or page_number < 1:
        raise PDFValidationError("page_number must be a positive 1-indexed integer.")

    if isinstance(source, fitz.Page):
        raw_text = _extract_raw_text_from_page(source)
    elif isinstance(source, fitz.Document):
        if page_number > source.page_count:
            raise PDFValidationError(
                f"Requested page {page_number} exceeds total pages ({source.page_count})."
            )
        raw_text = _extract_raw_text_from_page(source[page_number - 1])
    else:
        data, detected_name = _read_pdf_source(source)
        validate_pdf(data, filename=detected_name)
        doc = _open_fitz_document(data)
        try:
            if page_number > doc.page_count:
                raise PDFValidationError(
                    f"Requested page {page_number} exceeds total pages ({doc.page_count})."
                )
            raw_text = _extract_raw_text_from_page(doc[page_number - 1])
        finally:
            doc.close()

    processed_text = clean_extracted_text(raw_text) if clean else raw_text.strip()
    is_empty = len(processed_text.strip()) == 0
    return PageContent(
        page_number=page_number,
        raw_text=raw_text,
        text=processed_text,
        char_count=len(processed_text),
        is_empty=is_empty,
    )


def _detect_repeated_edge_lines(raw_pages: list[str]) -> tuple[set[str], set[str]]:
    """Detect short header/footer lines repeated across pages of a multi-page PDF."""
    if len(raw_pages) < 2:
        return set(), set()

    first_lines: list[str] = []
    last_lines: list[str] = []
    for raw in raw_pages:
        lines = [ln.strip() for ln in raw.splitlines() if ln.strip()]
        if not lines:
            continue
        if len(lines[0]) <= 100:
            first_lines.append(lines[0])
        if len(lines) > 1 and len(lines[-1]) <= 100:
            last_lines.append(lines[-1])

    threshold = 2 if len(raw_pages) == 2 else max(3, int(len(raw_pages) * 0.6))
    headers = {line for line, count in Counter(first_lines).items() if count >= threshold}
    footers = {line for line, count in Counter(last_lines).items() if count >= threshold}
    return headers, footers


_ABBREV_RE = re.compile(
    r"\b(?:e\.g|i\.e|vs|etc|Dr|Prof|Fig|Eq|Sec|Ch|No|Vol|approx)\.",
    re.IGNORECASE,
)
_SENTENCE_SPLIT_RE = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(\"\'])")
_BULLET_LINE_RE = re.compile(r"^\s*(?:[-*•▪◦‣])\s+(.+)$")
_NUMBERED_ITEM_RE = re.compile(r"^\s*(?:\d+[.)]|\([a-zA-Z0-9]+\))\s+(.+)$")
_EXPLICIT_HEADING_RE = re.compile(
    r"^(?:#{1,6}\s+.+|(?:chapter|unit|module|section|part)\s+\d+(?:\.\d+)*[:.\- ]+.+|\d+(?:\.\d+)*\s+[A-Z][A-Za-z0-9 ,:&/\-]{2,80})$",
    re.IGNORECASE,
)


def split_paragraphs(text: str) -> list[str]:
    """Split cleaned text into non-empty paragraphs."""
    if not text or not text.strip():
        return []
    return [p.strip() for p in re.split(r"\n{2,}", text.strip()) if p.strip()]


def split_sentences(text: str) -> list[str]:
    """Split paragraph text into clean sentences safely without external downloads."""
    cleaned = " ".join((text or "").strip().split())
    if not cleaned:
        return []

    # Protect common abbreviations before splitting
    placeholders: dict[str, str] = {}

    def _protect(match: re.Match[str]) -> str:
        token = f"__ABBR_{len(placeholders)}__"
        placeholders[token] = match.group(0)
        return token

    protected = _ABBREV_RE.sub(_protect, cleaned)
    # Protect decimal numbers like 3.14
    protected = re.sub(r"(?<=\d)\.(?=\d)", "__DOT__", protected)
    raw_sents = _SENTENCE_SPLIT_RE.split(protected)

    sentences: list[str] = []
    for s in raw_sents:
        restored = s.replace("__DOT__", ".")
        for k, v in placeholders.items():
            restored = restored.replace(k, v)
        restored = restored.strip()
        if restored:
            sentences.append(restored)
    return sentences


def _classify_line_heading(line: str) -> Optional[Literal["heading", "subheading"]]:
    stripped = line.strip()
    if not stripped or len(stripped) > 100:
        return None
    if stripped.endswith((".", "!", "?", ";", ",")):
        return None
    if _BULLET_LINE_RE.match(stripped) or _NUMBERED_ITEM_RE.match(stripped):
        return None
    if re.match(r"^#{1,2}\s+", stripped) or re.match(r"^(?:chapter|unit|module|part)\s+\d+", stripped, re.I):
        return "heading"
    if re.match(r"^#{3,6}\s+", stripped) or re.match(r"^(?:section|\d+\.\d+)\s+", stripped, re.I):
        return "subheading"
    if _EXPLICIT_HEADING_RE.match(stripped):
        return "heading"
    words = stripped.split()
    if 1 <= len(words) <= 9:
        if stripped.isupper() and any(ch.isalpha() for ch in stripped):
            return "heading"
        alpha_words = [w for w in words if any(ch.isalpha() for ch in w)]
        if alpha_words and sum(1 for w in alpha_words if w[0].isupper()) >= max(1, len(alpha_words) - 1):
            # Avoid classifying short definition lines containing ' is ' / ' refers to ' as headings
            low = f" {stripped.lower()} "
            if not any(verb in low for verb in (" is ", " are ", " refers to ", " means ", " defined as ")):
                return "subheading"
    return None


def parse_structured_blocks(
    source: Union[list[PageContent], str],
) -> list[TextStructureBlock]:
    """Identify headings, subheadings, bullet/numbered lists, and paragraphs with page metadata."""
    page_items: list[tuple[int, str]]
    if isinstance(source, str):
        page_items = [(1, source)]
    else:
        page_items = [(int(p.page_number), str(p.text or "")) for p in source if str(p.text or "").strip()]

    blocks: list[TextStructureBlock] = []
    current_section: Optional[str] = None

    for page_num, page_text in page_items:
        for para in split_paragraphs(page_text):
            lines = [ln.rstrip() for ln in para.splitlines() if ln.strip()]
            if not lines:
                continue

            # Single-line or multi-line heading check at paragraph start
            first_heading = _classify_line_heading(lines[0])
            if first_heading is not None and len(lines) == 1:
                clean_title = re.sub(r"^#{1,6}\s+", "", lines[0]).strip().rstrip(":")
                current_section = clean_title
                blocks.append(
                    TextStructureBlock(
                        kind=first_heading,
                        text=clean_title,
                        section_title=clean_title,
                        page_number=page_num,
                    )
                )
                continue

            if first_heading is not None and len(lines) > 1:
                clean_title = re.sub(r"^#{1,6}\s+", "", lines[0]).strip().rstrip(":")
                current_section = clean_title
                blocks.append(
                    TextStructureBlock(
                        kind=first_heading,
                        text=clean_title,
                        section_title=clean_title,
                        page_number=page_num,
                    )
                )
                lines = lines[1:]

            # Group remaining lines into contiguous bullet runs, numbered runs, or prose paragraphs
            groups: list[tuple[Literal["bullet_list", "numbered_list", "paragraph"], list[str]]] = []
            for ln in lines:
                b_match = _BULLET_LINE_RE.match(ln)
                n_match = _NUMBERED_ITEM_RE.match(ln)
                if b_match:
                    g_kind: Literal["bullet_list", "numbered_list", "paragraph"] = "bullet_list"
                    g_text = b_match.group(1).strip()
                elif n_match:
                    g_kind = "numbered_list"
                    g_text = n_match.group(1).strip()
                else:
                    g_kind = "paragraph"
                    g_text = ln.strip()
                if not g_text:
                    continue
                if groups and groups[-1][0] == g_kind:
                    groups[-1][1].append(g_text)
                else:
                    groups.append((g_kind, [g_text]))

            for g_kind, items in groups:
                if g_kind == "bullet_list":
                    text_out = "\n".join(f"- {item}" for item in items)
                elif g_kind == "numbered_list":
                    text_out = "\n".join(f"{i}. {item}" for i, item in enumerate(items, 1))
                else:
                    text_out = " ".join(items).strip()
                if text_out:
                    blocks.append(
                        TextStructureBlock(
                            kind=g_kind,
                            text=text_out,
                            section_title=current_section,
                            page_number=page_num,
                        )
                    )

    return blocks


def _find_tesseract_cmd() -> Optional[str]:
    """Locate a local Tesseract OCR binary if installed on the machine."""
    which_cmd = shutil.which("tesseract")
    if which_cmd:
        return which_cmd
    for candidate in (
        Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe"),
        Path(r"C:\Program Files (x86)\Tesseract-OCR\tesseract.exe"),
        Path("/usr/bin/tesseract"),
        Path("/usr/local/bin/tesseract"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def is_tesseract_available() -> bool:
    """Return True when both pytesseract and a system Tesseract binary are available."""
    try:
        import pytesseract  # noqa: F401
        from PIL import Image  # noqa: F401
    except ImportError:
        return False
    return _find_tesseract_cmd() is not None


def run_ocr_on_pdf_pages(
    data: bytes,
    *,
    filename: str,
    clean: bool = True,
) -> Optional[PDFTextExtraction]:
    """Attempt local Tesseract OCR across rendered PDF pages if Tesseract is installed."""
    cmd = _find_tesseract_cmd()
    if cmd is None:
        return None
    try:
        import pytesseract
        from PIL import Image
    except ImportError:
        return None

    pytesseract.pytesseract.tesseract_cmd = cmd
    doc = _open_fitz_document(data)
    raw_pages: list[str] = []
    try:
        for i in range(doc.page_count):
            pix = doc[i].get_pixmap(dpi=220)
            img = Image.open(io.BytesIO(pix.tobytes("png")))
            txt = pytesseract.image_to_string(img) or ""
            raw_pages.append(txt)
    finally:
        doc.close()

    repeated_headers, repeated_footers = (
        _detect_repeated_edge_lines(raw_pages) if clean else (set(), set())
    )
    pages: list[PageContent] = []
    for idx, raw_text in enumerate(raw_pages, start=1):
        cleaned = (
            clean_extracted_text(
                raw_text,
                repeated_headers=repeated_headers,
                repeated_footers=repeated_footers,
            )
            if clean
            else raw_text.strip()
        )
        is_empty = len(cleaned.strip()) == 0
        pages.append(
            PageContent(
                page_number=idx,
                raw_text=raw_text,
                text=cleaned,
                char_count=len(cleaned),
                is_empty=is_empty,
            )
        )
    non_empty_pages = [p for p in pages if not p.is_empty]
    return PDFTextExtraction(
        document=filename,
        total_pages=len(pages),
        processed_pages=len(non_empty_pages),
        empty_pages=len(pages) - len(non_empty_pages),
        pages=pages,
        raw_text="\n\n".join(p.raw_text.strip() for p in pages if p.raw_text.strip()),
        cleaned_text="\n\n".join(p.text for p in non_empty_pages),
    )


def extract_pdf_text(
    file_source: PDFSource,
    *,
    filename: Optional[str] = None,
    clean: bool = True,
) -> PDFTextExtraction:
    """Extract page-wise raw and normalized text from every page of a PDF."""
    data, detected_name = _read_pdf_source(file_source, filename=filename)
    validation = validate_pdf(data, filename=detected_name)

    doc = _open_fitz_document(data)
    try:
        raw_pages = [_extract_raw_text_from_page(doc[i]) for i in range(doc.page_count)]
    finally:
        doc.close()

    repeated_headers, repeated_footers = (
        _detect_repeated_edge_lines(raw_pages) if clean else (set(), set())
    )

    pages: list[PageContent] = []
    for idx, raw_text in enumerate(raw_pages, start=1):
        cleaned = (
            clean_extracted_text(
                raw_text,
                repeated_headers=repeated_headers,
                repeated_footers=repeated_footers,
            )
            if clean
            else raw_text.strip()
        )
        is_empty = len(cleaned.strip()) == 0
        pages.append(
            PageContent(
                page_number=idx,
                raw_text=raw_text,
                text=cleaned,
                char_count=len(cleaned),
                is_empty=is_empty,
            )
        )

    non_empty_pages = [p for p in pages if not p.is_empty]
    empty_count = len(pages) - len(non_empty_pages)
    combined_raw = "\n\n".join(p.raw_text.strip() for p in pages if p.raw_text.strip())
    combined_cleaned = "\n\n".join(p.text for p in non_empty_pages)

    return PDFTextExtraction(
        document=validation.filename,
        total_pages=len(pages),
        processed_pages=len(non_empty_pages),
        empty_pages=empty_count,
        pages=pages,
        raw_text=combined_raw,
        cleaned_text=combined_cleaned,
    )


# ---------------------------------------------------------------------------
# 6. Intelligent Text Chunking
# ---------------------------------------------------------------------------


def _find_clean_split_end(text: str, start: int, max_end: int) -> int:
    """Prefer paragraph, sentence, or word boundaries when slicing a chunk."""
    if max_end >= len(text):
        return len(text)

    min_break = start + max(1, (max_end - start) // 2)
    window = text[min_break:max_end]

    para_idx = window.rfind("\n\n")
    if para_idx != -1:
        return min_break + para_idx

    for marker in (". ", "? ", "! ", ".\n", "?\n", "!\n"):
        sent_idx = window.rfind(marker)
        if sent_idx != -1:
            return min_break + sent_idx + 1

    nl_idx = window.rfind("\n")
    if nl_idx != -1:
        return min_break + nl_idx

    ws_idx = window.rfind(" ")
    if ws_idx != -1:
        return min_break + ws_idx

    return max_end


def _advance_to_clean_start(text: str, candidate_start: int, upper_bound: int) -> int:
    """Snap overlap start forward to a word boundary to avoid starting mid-word."""
    if candidate_start <= 0:
        return 0
    if candidate_start >= upper_bound:
        return upper_bound

    if text[candidate_start - 1].isspace():
        while candidate_start < upper_bound and text[candidate_start].isspace():
            candidate_start += 1
        return candidate_start

    # Move forward to the next whitespace boundary if reasonably close
    next_ws = text.find(" ", candidate_start, upper_bound)
    if next_ws != -1 and (next_ws - candidate_start) <= 40:
        pos = next_ws + 1
        while pos < upper_bound and text[pos].isspace():
            pos += 1
        return pos
    return candidate_start


def chunk_text(
    content: Union[PDFTextExtraction, list[PageContent], str],
    *,
    document_id: int = 0,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
) -> list[TextChunk]:
    """Split extracted document text into sentence-aware, page-grounded chunks."""
    settings = get_settings()
    resolved_size = chunk_size if chunk_size is not None else settings.default_chunk_size
    resolved_overlap = (
        chunk_overlap if chunk_overlap is not None else settings.default_chunk_overlap
    )

    if resolved_size <= 0:
        raise PDFValidationError("chunk_size must be a positive integer.")
    if resolved_overlap < 0 or resolved_overlap >= resolved_size:
        raise PDFValidationError(
            "chunk_overlap must be >= 0 and strictly less than chunk_size."
        )

    if isinstance(content, str):
        pages = [
            PageContent(
                page_number=1,
                raw_text=content,
                text=content.strip(),
                char_count=len(content.strip()),
                is_empty=not bool(content.strip()),
            )
        ]
    elif isinstance(content, PDFTextExtraction):
        pages = content.pages
    elif isinstance(content, list):
        pages = content
    else:
        raise PDFValidationError("Unsupported content type for chunk_text.")

    non_empty = [p for p in pages if p.text.strip()]
    if not non_empty:
        return []

    segments: list[str] = []
    page_spans: list[tuple[int, int, int]] = []
    cursor = 0
    for idx, page in enumerate(non_empty):
        if idx > 0:
            segments.append("\n\n")
            cursor += 2
        segment_text = page.text.strip()
        start_pos = cursor
        segments.append(segment_text)
        cursor += len(segment_text)
        page_spans.append((start_pos, cursor, page.page_number))

    full_text = "".join(segments)
    total_len = len(full_text)
    if total_len == 0:
        return []

    chunks: list[TextChunk] = []
    start = 0
    chunk_index = 0

    while start < total_len:
        while start < total_len and full_text[start].isspace():
            start += 1
        if start >= total_len:
            break

        max_end = min(start + resolved_size, total_len)
        end = _find_clean_split_end(full_text, start, max_end)
        if end <= start:
            end = max_end

        slice_text = full_text[start:end].strip()
        if slice_text:
            covered_pages = [
                pg
                for span_start, span_end, pg in page_spans
                if span_end > start and span_start < end
            ]
            start_page = covered_pages[0] if covered_pages else page_spans[-1][2]
            end_page = covered_pages[-1] if covered_pages else page_spans[-1][2]
            chunks.append(
                TextChunk(
                    chunk_id=f"doc{document_id}_chunk{chunk_index}",
                    document_id=document_id,
                    chunk_index=chunk_index,
                    text_content=slice_text,
                    start_page=start_page,
                    end_page=end_page,
                    char_count=len(slice_text),
                )
            )
            chunk_index += 1

        if end >= total_len:
            break

        if resolved_overlap == 0:
            start = end
        else:
            raw_next = max(start + 1, end - resolved_overlap)
            next_start = _advance_to_clean_start(full_text, raw_next, end)
            start = next_start if next_start > start else end

    return chunks


# ---------------------------------------------------------------------------
# 7. End-to-End Processing & Database Integration
# ---------------------------------------------------------------------------


def _count_pdf_images(data: bytes) -> int:
    doc = _open_fitz_document(data)
    try:
        return sum(len(doc[i].get_images()) for i in range(doc.page_count))
    finally:
        doc.close()


def process_pdf(
    file_source: PDFSource,
    *,
    filename: Optional[str] = None,
    document_id: int = 0,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    max_size_bytes: Optional[int] = None,
    max_pages: Optional[int] = None,
    enable_ocr: bool = True,
) -> ProcessedDocumentResult:
    """Validate, extract metadata and text (with optional local Tesseract OCR), and chunk content."""
    settings = get_settings()
    data, detected_name = _read_pdf_source(file_source, filename=filename)
    validation = validate_pdf(
        data,
        filename=detected_name,
        max_size_bytes=max_size_bytes,
        max_pages=max_pages,
    )
    metadata = get_pdf_metadata(data, filename=validation.filename, status="processing")
    extraction = extract_pdf_text(data, filename=validation.filename, clean=True)

    non_ws_chars = len("".join(extraction.cleaned_text.split()))
    warnings: list[str] = []

    if non_ws_chars < settings.min_extractable_chars or extraction.processed_pages == 0:
        if enable_ocr and is_tesseract_available():
            ocr_extraction = run_ocr_on_pdf_pages(
                data, filename=validation.filename, clean=True
            )
            if (
                ocr_extraction is not None
                and len("".join(ocr_extraction.cleaned_text.split())) >= settings.min_extractable_chars
            ):
                extraction = ocr_extraction
                non_ws_chars = len("".join(extraction.cleaned_text.split()))
                warnings.append("Extracted readable text locally using Tesseract OCR.")

    if non_ws_chars < settings.min_extractable_chars or extraction.processed_pages == 0:
        image_count = _count_pdf_images(data)
        status = "requires_ocr"
        if image_count > 0:
            warnings.append(
                "This PDF appears to be scanned or image-only (detected embedded images with "
                "insufficient extractable text). Local Tesseract OCR is unavailable or could not "
                "read text (OCR is not supported without Tesseract installed)."
            )
        else:
            warnings.append(
                "Insufficient extractable text found in this PDF. If this is a scanned "
                "document, OCR is not supported without local Tesseract installed."
            )
        chunks: list[TextChunk] = []
    else:
        status = "completed"
        if extraction.empty_pages > 0:
            warnings.append(
                f"{extraction.empty_pages} of {extraction.total_pages} page(s) contained no extractable text."
            )
        chunks = chunk_text(
            extraction,
            document_id=document_id,
            chunk_size=chunk_size,
            chunk_overlap=chunk_overlap,
        )

    metadata.status = status
    report = DocumentProcessingReport(
        document_id=document_id or None,
        original_filename=validation.filename,
        safe_filename=validation.safe_filename,
        file_path=str(file_source) if isinstance(file_source, (str, Path)) else None,
        file_size=validation.file_size,
        page_count=extraction.total_pages,
        processed_page_count=extraction.processed_pages,
        empty_page_count=extraction.empty_pages,
        extracted_char_count=len(extraction.cleaned_text),
        chunk_count=len(chunks),
        status=status,
        warnings=warnings,
        metadata=metadata,
    )

    log_event(
        f"Processed PDF '{validation.filename}': status={status}, "
        f"pages={extraction.total_pages}, chunks={len(chunks)}",
        logger_name="pdf_processor",
    )
    return ProcessedDocumentResult(
        metadata=metadata,
        extraction=extraction,
        chunks=chunks,
        report=report,
    )


def save_processed_document(
    student_id: int,
    file_source: PDFSource,
    *,
    filename: Optional[str] = None,
    upload_dir: Optional[Path | str] = None,
    chunk_size: Optional[int] = None,
    chunk_overlap: Optional[int] = None,
    max_size_bytes: Optional[int] = None,
    max_pages: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> DocumentProcessingReport:
    """Validate, process, save PDF file safely on disk, and persist metadata/text/chunks in SQLite.

    Guarantees atomic cleanup: if any validation, processing, or database write fails,
    no orphaned uploaded file or inconsistent database record is left behind.
    """
    settings = get_settings()
    resolved_upload_dir = (
        Path(upload_dir).resolve() if upload_dir is not None else settings.upload_dir
    )
    resolved_upload_dir.mkdir(parents=True, exist_ok=True)

    data, detected_name = _read_pdf_source(file_source, filename=filename)
    processed = process_pdf(
        data,
        filename=detected_name,
        document_id=0,
        chunk_size=chunk_size,
        chunk_overlap=chunk_overlap,
        max_size_bytes=max_size_bytes,
        max_pages=max_pages,
    )

    unique_name = generate_unique_filename(processed.report.original_filename, resolved_upload_dir)
    destination_path = (resolved_upload_dir / unique_name).resolve()
    if destination_path.parent != resolved_upload_dir:
        raise PDFValidationError("Resolved upload path escaped target upload directory.")

    try:
        destination_path.write_bytes(data)

        doc_record = save_document(
            student_id,
            processed.report.original_filename,
            file_path=str(destination_path),
            file_size=processed.report.file_size,
            page_count=processed.report.page_count,
            extracted_text=processed.extraction.cleaned_text,
            raw_text=processed.extraction.raw_text,
            pages=[p.model_dump() for p in processed.extraction.pages],
            pdf_title=processed.metadata.pdf_title,
            pdf_author=processed.metadata.pdf_author,
            pdf_creation_date=processed.metadata.creation_date,
            processed_page_count=processed.report.processed_page_count,
            empty_page_count=processed.report.empty_page_count,
            warnings=processed.report.warnings,
            extraction_status=processed.report.status,
            extracted_at=processed.metadata.extracted_at,
            db_path=db_path,
        )

        doc_id = int(doc_record["id"])
        if processed.chunks:
            chunk_dicts = []
            for chunk in processed.chunks:
                chunk.document_id = doc_id
                chunk.chunk_id = f"doc{doc_id}_chunk{chunk.chunk_index}"
                chunk_dicts.append(chunk.model_dump())
            save_document_chunks(doc_id, chunk_dicts, db_path=db_path)

        processed.report.document_id = doc_id
        processed.report.safe_filename = unique_name
        processed.report.file_path = str(destination_path)
        return processed.report

    except Exception as exc:
        if destination_path.exists():
            try:
                destination_path.unlink()
            except OSError:
                pass
        log_unexpected_exception(
            "save_processed_document",
            exc,
            extra={"filename": processed.report.original_filename, "student_id": student_id},
        )
        raise


def get_document_content(
    document_id: int,
    *,
    include_chunks: bool = True,
    db_path: Optional[Path | str] = None,
) -> Optional[dict[str, Any]]:
    """Retrieve stored document metadata, page-wise text, cleaned text, and chunks."""
    doc = get_document(document_id, db_path=db_path)
    if doc is None:
        return None

    chunks = get_document_chunks(document_id, db_path=db_path) if include_chunks else []
    return {
        "document_id": doc["id"],
        "student_id": doc["student_id"],
        "filename": doc["filename"],
        "file_path": doc["file_path"],
        "file_size": doc["file_size"],
        "page_count": doc["page_count"],
        "processed_page_count": doc.get("processed_page_count", 0),
        "empty_page_count": doc.get("empty_page_count", 0),
        "extraction_status": doc["extraction_status"],
        "extracted_text": doc.get("extracted_text") or "",
        "raw_text": doc.get("raw_text") or "",
        "pages": doc.get("pages", []),
        "chunks": chunks,
        "chunk_count": len(chunks),
        "warnings": doc.get("warnings", []),
        "metadata": {
            "original_filename": doc["filename"],
            "pdf_title": doc.get("pdf_title"),
            "pdf_author": doc.get("pdf_author"),
            "page_count": doc["page_count"],
            "file_size": doc["file_size"],
            "creation_date": doc.get("pdf_creation_date"),
            "extracted_at": doc.get("extracted_at"),
            "status": doc["extraction_status"],
        },
        "created_at": doc["created_at"],
    }
