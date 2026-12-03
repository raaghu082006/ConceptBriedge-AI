"""Unified local, zero-LLM extraction for PDF, PPT/PPTX, Images (PNG/JPG), and Text notes.

All reading, OCR, cleaning, slide/page segmentation, and error reporting runs
100% locally on Python libraries without Gemini, OpenAI, or any external LLM.
"""

from __future__ import annotations

import io
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal, Optional

from pydantic import BaseModel, Field

from modules.pdf_processor import (
    PDFProcessingError,
    PDFValidationError,
    PageContent,
    _detect_repeated_edge_lines,
    _find_tesseract_cmd,
    clean_extracted_text,
    is_tesseract_available,
    process_pdf,
)


class UnsupportedFormatError(Exception):
    """Raised when an uploaded file has an unsupported extension or invalid magic bytes."""


class MissingDependencyExtractionError(Exception):
    """Raised when a format (such as legacy .ppt without LibreOffice) lacks a required local tool."""


def find_libreoffice_cmd() -> Optional[str]:
    """Locate local LibreOffice (`soffice` / `libreoffice`) binary if installed."""
    for name in ("soffice", "libreoffice"):
        found = shutil.which(name)
        if found:
            return found
    for candidate in (
        Path(r"C:\Program Files\LibreOffice\program\soffice.exe"),
        Path(r"C:\Program Files (x86)\LibreOffice\program\soffice.exe"),
        Path("/usr/bin/soffice"),
        Path("/usr/local/bin/soffice"),
    ):
        if candidate.is_file():
            return str(candidate)
    return None


def is_libreoffice_available() -> bool:
    return find_libreoffice_cmd() is not None


class MultiFormatExtractionResult(BaseModel):
    """Standardized local extraction output across PDF, PPT/PPTX, Image, and Text."""

    source_format: Literal["pdf", "pptx", "ppt", "image", "text"]
    unit_label: Literal["page", "slide"] = "page"
    filename: str
    mime_type: str
    status: Literal["completed", "requires_ocr", "failed"] = "completed"
    page_count: int = 1
    cleaned_text: str = ""
    pages: list[PageContent] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error_detail: Optional[str] = None
    ocr_available: bool = False
    libreoffice_available: bool = False


def _validate_image_bytes(raw_bytes: bytes, ext: str) -> None:
    if ext == ".png" and not raw_bytes.startswith(b"\x89PNG\r\n\x1a\n"):
        raise UnsupportedFormatError("Invalid PNG image signature. Please upload a valid .png file.")
    if ext in {".jpg", ".jpeg"} and not raw_bytes.startswith(b"\xff\xd8\xff"):
        raise UnsupportedFormatError("Invalid JPEG image signature. Please upload a valid .jpg/.jpeg file.")


def _extract_pptx_bytes(
    raw_bytes: bytes,
    *,
    filename: str,
    mime_type: str,
    source_format: Literal["pptx", "ppt"] = "pptx",
    extra_warnings: Optional[list[str]] = None,
) -> MultiFormatExtractionResult:
    try:
        from pptx import Presentation
    except ImportError as exc:
        raise MissingDependencyExtractionError(
            "python-pptx is not installed in the backend environment; install python-pptx to extract PowerPoint slides."
        ) from exc

    try:
        prs = Presentation(io.BytesIO(raw_bytes))
    except Exception as exc:
        raise PDFProcessingError(f'Unable to parse PowerPoint file "{filename}": {exc}') from exc

    raw_slides: list[str] = []
    for slide in prs.slides:
        lines: list[str] = []
        seen_title: Optional[str] = None
        if getattr(slide.shapes, "title", None) is not None and slide.shapes.title.has_text_frame:
            title_txt = " ".join(slide.shapes.title.text_frame.text.split()).strip()
            if title_txt:
                seen_title = title_txt
                lines.append(title_txt)

        for shape in slide.shapes:
            if getattr(shape, "has_text_frame", False) and shape.text_frame is not None:
                for para in shape.text_frame.paragraphs:
                    para_txt = " ".join(para.text.split()).strip()
                    if not para_txt:
                        continue
                    if seen_title and para_txt == seen_title:
                        seen_title = None
                        continue
                    level = getattr(para, "level", 0) or 0
                    if level > 0 and not para_txt.startswith(("-", "*", "•")):
                        lines.append(f"- {para_txt}")
                    else:
                        lines.append(para_txt)
            if getattr(shape, "has_table", False) and shape.table is not None:
                for row in shape.table.rows:
                    row_vals = [" ".join(c.text.split()).strip() for c in row.cells if c.text.strip()]
                    if row_vals:
                        lines.append(" — ".join(row_vals))

        # Speaker notes
        if getattr(slide, "has_notes_slide", False) and slide.notes_slide is not None:
            notes_tf = slide.notes_slide.notes_text_frame
            if notes_tf is not None and notes_tf.text.strip():
                notes_clean = " ".join(notes_tf.text.split()).strip()
                if len(notes_clean) >= 8:
                    lines.append(notes_clean)

        raw_slides.append("\n".join(lines).strip())

    repeated_headers, repeated_footers = _detect_repeated_edge_lines(raw_slides)
    pages: list[PageContent] = []
    for idx, raw_txt in enumerate(raw_slides, start=1):
        cleaned = clean_extracted_text(
            raw_txt,
            repeated_headers=repeated_headers,
            repeated_footers=repeated_footers,
        )
        pages.append(
            PageContent(
                page_number=idx,
                raw_text=raw_txt,
                text=cleaned,
                char_count=len(cleaned),
                is_empty=not bool(cleaned.strip()),
            )
        )

    non_empty = [p for p in pages if not p.is_empty and p.text.strip()]
    if not non_empty:
        return MultiFormatExtractionResult(
            source_format=source_format,
            unit_label="slide",
            filename=filename,
            mime_type=mime_type,
            status="requires_ocr",
            page_count=max(1, len(pages)),
            cleaned_text="",
            pages=pages,
            warnings=[
                *(extra_warnings or []),
                f'Presentation "{filename}" contains {len(pages)} slide(s) with no readable text (slides may contain embedded images only).',
            ],
            error_detail=(
                f'No readable text found across {len(pages)} slide(s) of "{filename}". '
                "If slides contain only screenshots/images, export to PDF or upload high-contrast text slides."
            ),
            ocr_available=is_tesseract_available(),
            libreoffice_available=is_libreoffice_available(),
        )

    combined = "\n\n".join(f"--- Slide {p.page_number} ---\n{p.text}" for p in non_empty)
    return MultiFormatExtractionResult(
        source_format=source_format,
        unit_label="slide",
        filename=filename,
        mime_type=mime_type,
        status="completed",
        page_count=len(pages),
        cleaned_text=combined,
        pages=pages,
        warnings=list(extra_warnings or []),
        ocr_available=is_tesseract_available(),
        libreoffice_available=is_libreoffice_available(),
    )


def _extract_legacy_ppt_bytes(
    raw_bytes: bytes,
    *,
    filename: str,
    mime_type: str,
) -> MultiFormatExtractionResult:
    """Convert legacy .ppt to .pptx locally via LibreOffice if available; otherwise explain setup clearly."""
    soffice_cmd = find_libreoffice_cmd()
    if soffice_cmd is None:
        raise MissingDependencyExtractionError(
            f'Legacy PowerPoint ".ppt" file "{filename}" requires LibreOffice (`soffice`) to convert locally for text extraction. '
            "LibreOffice is not installed on this system; please install LibreOffice or re-save the deck as `.pptx` or `.pdf`."
        )

    with tempfile.TemporaryDirectory() as tmpdir:
        tmp_path = Path(tmpdir)
        src_file = tmp_path / "input.ppt"
        src_file.write_bytes(raw_bytes)
        try:
            proc = subprocess.run(
                [soffice_cmd, "--headless", "--convert-to", "pptx", "--outdir", str(tmp_path), str(src_file)],
                capture_output=True,
                text=True,
                timeout=45,
                check=False,
            )
        except Exception as exc:
            raise MissingDependencyExtractionError(
                f'LibreOffice failed to convert legacy .ppt "{filename}": {exc}'
            ) from exc

        out_pptx = tmp_path / "input.pptx"
        if proc.returncode != 0 or not out_pptx.is_file():
            raise MissingDependencyExtractionError(
                f'LibreOffice could not convert legacy .ppt "{filename}" cleanly. Please save as `.pptx` or `.pdf`.'
            )
        converted_bytes = out_pptx.read_bytes()

    return _extract_pptx_bytes(
        converted_bytes,
        filename=filename,
        mime_type=mime_type,
        source_format="ppt",
        extra_warnings=[f'Converted legacy .ppt "{filename}" locally via LibreOffice.'],
    )


def _extract_image_ocr_bytes(
    raw_bytes: bytes,
    *,
    filename: str,
    mime_type: str,
    ext: str,
) -> MultiFormatExtractionResult:
    _validate_image_bytes(raw_bytes, ext)
    try:
        from PIL import Image
    except ImportError as exc:
        raise MissingDependencyExtractionError(
            "Pillow is required to open uploaded images."
        ) from exc

    try:
        with Image.open(io.BytesIO(raw_bytes)) as img:
            img.verify()
        with Image.open(io.BytesIO(raw_bytes)) as readable_img:
            rgb_img = readable_img.convert("RGB")
    except Exception as exc:
        raise UnsupportedFormatError(f'Uploaded image "{filename}" could not be decoded: {exc}') from exc

    cmd = _find_tesseract_cmd()
    if cmd is None:
        return MultiFormatExtractionResult(
            source_format="image",
            unit_label="page",
            filename=filename,
            mime_type=mime_type,
            status="requires_ocr",
            page_count=1,
            cleaned_text="",
            pages=[],
            warnings=[
                f'Image "{filename}" requires local Tesseract OCR, which is not installed on this system.'
            ],
            error_detail=(
                f'Uploaded image "{filename}" requires local Tesseract OCR to extract study text. '
                "Tesseract OCR is not installed (`tesseract` binary missing); install Tesseract OCR "
                "(for example `C:\\Program Files\\Tesseract-OCR\\tesseract.exe` on Windows) or upload a text-based PDF/PPTX."
            ),
            ocr_available=False,
            libreoffice_available=is_libreoffice_available(),
        )

    try:
        import pytesseract
    except ImportError as exc:
        raise MissingDependencyExtractionError(
            "pytesseract is required for local image OCR."
        ) from exc

    pytesseract.pytesseract.tesseract_cmd = cmd
    try:
        raw_ocr = pytesseract.image_to_string(rgb_img) or ""
    except Exception as exc:
        raise PDFProcessingError(f'Tesseract OCR failed on image "{filename}": {exc}') from exc

    cleaned = clean_extracted_text(raw_ocr)
    if len(cleaned.strip()) < 20:
        return MultiFormatExtractionResult(
            source_format="image",
            unit_label="page",
            filename=filename,
            mime_type=mime_type,
            status="requires_ocr",
            page_count=1,
            cleaned_text=cleaned,
            pages=[
                PageContent(
                    page_number=1,
                    raw_text=raw_ocr,
                    text=cleaned,
                    char_count=len(cleaned),
                    is_empty=not bool(cleaned.strip()),
                )
            ],
            warnings=[
                f'Local Tesseract OCR found insufficient readable text ({len(cleaned.strip())} chars) in "{filename}".'
            ],
            error_detail=(
                f'Local Tesseract OCR ran on "{filename}", but recovered only {len(cleaned.strip())} character(s). '
                "Please upload a clearer high-resolution study image or a text-based PDF/PPTX."
            ),
            ocr_available=True,
            libreoffice_available=is_libreoffice_available(),
        )

    page = PageContent(
        page_number=1,
        raw_text=raw_ocr,
        text=cleaned,
        char_count=len(cleaned),
        is_empty=False,
    )
    return MultiFormatExtractionResult(
        source_format="image",
        unit_label="page",
        filename=filename,
        mime_type=mime_type,
        status="completed",
        page_count=1,
        cleaned_text=cleaned,
        pages=[page],
        warnings=[f'Text extracted locally from image "{filename}" using Tesseract OCR.'],
        ocr_available=True,
        libreoffice_available=is_libreoffice_available(),
    )


def extract_material_locally(
    *,
    file_name: str,
    mime_type: str,
    raw_bytes: Optional[bytes] = None,
    text_content: Optional[str] = None,
    max_size_bytes: int = 25 * 1024 * 1024,
    max_pdf_pages: int = 200,
) -> MultiFormatExtractionResult:
    """Route uploaded PDF, PPT/PPTX, PNG/JPG/JPEG, or text notes to the local extractor."""
    clean_name = (file_name or "study_notes.txt").strip() or "study_notes.txt"
    ext = os.path.splitext(clean_name)[1].lower()
    low_mime = (mime_type or "").strip().lower()
    ocr_ok = is_tesseract_available()
    lo_ok = is_libreoffice_available()

    is_pdf = ext == ".pdf" or low_mime == "application/pdf"
    is_pptx = ext == ".pptx" or "presentationml.presentation" in low_mime
    is_ppt = ext == ".ppt" or low_mime == "application/vnd.ms-powerpoint"
    is_image = ext in {".png", ".jpg", ".jpeg"} or low_mime.startswith("image/")
    is_text = ext in {".txt", ".md", ""} and not (is_pdf or is_pptx or is_ppt or is_image)

    if not (is_pdf or is_pptx or is_ppt or is_image or is_text):
        raise UnsupportedFormatError(
            f'Unsupported file type "{ext or clean_name}". Supported formats: .pdf, .pptx, .ppt, .png, .jpg, .jpeg, .txt, .md.'
        )

    if (is_pdf or is_pptx or is_ppt or is_image):
        if raw_bytes is None or len(raw_bytes) == 0:
            raise UnsupportedFormatError(f'File "{clean_name}" payload is empty.')
        if len(raw_bytes) > max_size_bytes:
            mb = max_size_bytes // (1024 * 1024)
            raise UnsupportedFormatError(f'File "{clean_name}" exceeds maximum allowed size ({mb} MB).')

    if is_pdf:
        assert raw_bytes is not None
        pdf_res = process_pdf(
            raw_bytes,
            filename=clean_name,
            max_size_bytes=max_size_bytes,
            max_pages=max_pdf_pages,
        )
        if pdf_res.metadata.status == "requires_ocr":
            cnt = pdf_res.metadata.page_count
            chars = len(pdf_res.extraction.cleaned_text)
            detail = (
                f'Uploaded PDF "{pdf_res.metadata.original_filename}" ({cnt} page{"s" if cnt != 1 else ""}) '
                f"appears scanned or image-only ({chars} selectable characters found). "
                + (
                    "Local Tesseract OCR ran but did not recover enough readable text."
                    if ocr_ok
                    else "Local Tesseract OCR is not installed on this system; install Tesseract OCR or upload a text-based PDF."
                )
            )
            return MultiFormatExtractionResult(
                source_format="pdf",
                unit_label="page",
                filename=clean_name,
                mime_type="application/pdf",
                status="requires_ocr",
                page_count=cnt,
                cleaned_text=pdf_res.extraction.cleaned_text,
                pages=pdf_res.extraction.pages,
                warnings=list(pdf_res.report.warnings),
                error_detail=detail,
                ocr_available=ocr_ok,
                libreoffice_available=lo_ok,
            )

        return MultiFormatExtractionResult(
            source_format="pdf",
            unit_label="page",
            filename=clean_name,
            mime_type="application/pdf",
            status="completed",
            page_count=pdf_res.metadata.page_count,
            cleaned_text=pdf_res.extraction.cleaned_text,
            pages=pdf_res.extraction.pages,
            warnings=list(pdf_res.report.warnings),
            ocr_available=ocr_ok,
            libreoffice_available=lo_ok,
        )

    if is_pptx:
        assert raw_bytes is not None
        return _extract_pptx_bytes(
            raw_bytes,
            filename=clean_name,
            mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
            source_format="pptx",
        )

    if is_ppt:
        assert raw_bytes is not None
        return _extract_legacy_ppt_bytes(
            raw_bytes,
            filename=clean_name,
            mime_type="application/vnd.ms-powerpoint",
        )

    if is_image:
        assert raw_bytes is not None
        resolved_img_mime = (
            "image/png" if ext == ".png" else "image/jpeg"
        )
        return _extract_image_ocr_bytes(
            raw_bytes,
            filename=clean_name,
            mime_type=resolved_img_mime,
            ext=ext or (".png" if "png" in low_mime else ".jpg"),
        )

    # Plain text / Markdown notes
    raw_txt = (text_content or "").strip()
    if not raw_txt and raw_bytes is not None:
        raw_txt = raw_bytes.decode("utf-8", errors="replace").strip()
    if len(raw_txt) < 20:
        raise UnsupportedFormatError("Please provide at least 20 characters of readable study notes.")
    cleaned = clean_extracted_text(raw_txt)
    est_pages = max(1, (len(cleaned) // 2500) + 1)
    return MultiFormatExtractionResult(
        source_format="text",
        unit_label="page",
        filename=clean_name,
        mime_type=low_mime or "text/plain",
        status="completed",
        page_count=est_pages,
        cleaned_text=cleaned,
        pages=[
            PageContent(
                page_number=1,
                raw_text=raw_txt,
                text=cleaned,
                char_count=len(cleaned),
                is_empty=False,
            )
        ],
        ocr_available=ocr_ok,
        libreoffice_available=lo_ok,
    )
