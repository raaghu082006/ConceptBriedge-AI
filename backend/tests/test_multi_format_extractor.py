"""Offline zero-LLM tests for PDF, PPTX, PPT, Image (PNG/JPEG), and language helpers."""

from __future__ import annotations

import base64
import io
from pathlib import Path

from PIL import Image
from pptx import Presentation
import pytest

from modules.ai_engine import GeminiAIEngine
from modules.multi_format_extractor import (
    MissingDependencyExtractionError,
    UnsupportedFormatError,
    extract_material_locally,
)
from utils.language_helper import get_language_instruction, resolve_language


def _block_llm(monkeypatch: pytest.MonkeyPatch) -> None:
    def _boom(*args, **kwargs):
        raise AssertionError("Gemini/LLM must NEVER be invoked during file extraction!")

    monkeypatch.setattr(GeminiAIEngine, "generate_text", _boom)
    monkeypatch.setattr(GeminiAIEngine, "embed_texts", _boom)
    monkeypatch.setattr(GeminiAIEngine, "_get_client", _boom)


def _make_pptx_bytes() -> bytes:
    prs = Presentation()
    s1 = prs.slides.add_slide(prs.slide_layouts[1])
    s1.shapes.title.text = "Thermodynamics Laws"
    tf1 = s1.placeholders[1].text_frame
    tf1.text = "Entropy is defined as a measure of molecular disorder within an isolated system."
    p2 = tf1.add_paragraph()
    p2.text = "Energy is conserved across all thermodynamic cycles."
    p2.level = 1

    s2 = prs.slides.add_slide(prs.slide_layouts[1])
    s2.shapes.title.text = "Enthalpy & Heat Transfer"
    tf2 = s2.placeholders[1].text_frame
    tf2.text = "Enthalpy refers to total thermodynamic heat content at constant pressure."
    s2.notes_slide.notes_text_frame.text = "For example, exothermic reactions release heat into surroundings."

    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def _make_png_bytes() -> bytes:
    img = Image.new("RGB", (320, 120), color=(255, 255, 255))
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_pptx_extraction_runs_locally_preserving_slides_and_notes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    _block_llm(monkeypatch)
    raw = _make_pptx_bytes()
    res = extract_material_locally(
        file_name="thermo_deck.pptx",
        mime_type="application/vnd.openxmlformats-officedocument.presentationml.presentation",
        raw_bytes=raw,
    )
    assert res.status == "completed"
    assert res.source_format == "pptx"
    assert res.unit_label == "slide"
    assert res.page_count == 2
    assert "Entropy is defined as" in res.cleaned_text
    assert "Enthalpy refers to" in res.cleaned_text
    assert "exothermic reactions" in res.cleaned_text
    assert res.pages[0].page_number == 1
    assert res.pages[1].page_number == 2


def test_legacy_ppt_without_libreoffice_reports_clear_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    import modules.multi_format_extractor as mf

    _block_llm(monkeypatch)
    monkeypatch.setattr(mf, "find_libreoffice_cmd", lambda: None)

    with pytest.raises(MissingDependencyExtractionError, match="LibreOffice"):
        extract_material_locally(
            file_name="legacy_slides.ppt",
            mime_type="application/vnd.ms-powerpoint",
            raw_bytes=b"D0CF11E0A1B11AE1_stub",
        )


def test_image_ocr_uses_tesseract_when_available_and_fails_cleanly_when_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    import pytesseract
    import modules.multi_format_extractor as mf

    _block_llm(monkeypatch)
    png_bytes = _make_png_bytes()

    # 1. Missing Tesseract -> explicit requires_ocr status without fabricating text
    monkeypatch.setattr(mf, "_find_tesseract_cmd", lambda: None)
    missing_res = extract_material_locally(
        file_name="board_notes.png",
        mime_type="image/png",
        raw_bytes=png_bytes,
    )
    assert missing_res.status == "requires_ocr"
    assert missing_res.source_format == "image"
    assert missing_res.ocr_available is False
    assert "Tesseract OCR is not installed" in (missing_res.error_detail or "")

    # 2. Available Tesseract -> extracts OCR text cleanly
    fake_tess = tmp_path / "tesseract.exe"
    fake_tess.write_text("stub", encoding="utf-8")
    monkeypatch.setattr(mf, "_find_tesseract_cmd", lambda: str(fake_tess))
    monkeypatch.setattr(
        pytesseract,
        "image_to_string",
        lambda img: "Osmosis is defined as the movement of water molecules across a semipermeable membrane.",
    )
    ok_res = extract_material_locally(
        file_name="board_notes.png",
        mime_type="image/png",
        raw_bytes=png_bytes,
    )
    assert ok_res.status == "completed"
    assert "Osmosis is defined as" in ok_res.cleaned_text
    assert ok_res.ocr_available is True


def test_invalid_file_extension_or_magic_bytes_rejected() -> None:
    with pytest.raises(UnsupportedFormatError, match="Unsupported file type"):
        extract_material_locally(
            file_name="archive.zip",
            mime_type="application/zip",
            raw_bytes=b"PK\x03\x04",
        )

    with pytest.raises(UnsupportedFormatError, match="Invalid PNG"):
        extract_material_locally(
            file_name="fake.png",
            mime_type="image/png",
            raw_bytes=b"not-a-real-png-header",
        )


def test_language_helper_enforces_explicit_multilingual_directives() -> None:
    assert resolve_language(None, {"preferred_language": "hindi"}) == "hindi"
    assert resolve_language("kannada", {"preferred_language": "english"}) == "kannada"
    assert "Devanagari" in get_language_instruction("hindi")
    assert "Kannada" in get_language_instruction("kannada")
