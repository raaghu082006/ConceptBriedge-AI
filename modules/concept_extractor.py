"""End-to-end chunk-batched Gemini concept extraction pipeline."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable, Optional

from config.settings import PROJECT_ROOT, Settings, get_settings
from database.db import RecordNotFoundError
from database.operations import (
    replace_document_concepts,
    update_document_concept_status,
)
from modules.ai_engine import AIEngineError, GeminiAIEngine
from modules.concept_schemas import (
    ConceptExtractionReport,
    ConceptSchemaError,
    ExtractedConceptSchema,
    RejectedConceptRecord,
    parse_concept_batch_response,
)
from modules.concept_validator import validate_and_deduplicate_concepts
from modules.pdf_processor import PageContent, chunk_text, get_document_content
from utils.logger import log_event, redact_sensitive_data

PROMPTS_DIR = PROJECT_ROOT / "prompts"
EXTRACTION_PROMPT_FILE = PROMPTS_DIR / "concept_extraction.txt"
REFINEMENT_PROMPT_FILE = PROMPTS_DIR / "concept_refinement.txt"

MAX_BATCH_CHARS = 8500


class ConceptExtractionError(Exception):
    """Raised when document concept extraction fails."""


def load_prompt_template(path: Path) -> str:
    """Load a prompt template from the prompts directory."""
    if not path.is_file():
        raise ConceptExtractionError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def _build_chunk_batches(
    chunks: list[dict[str, Any]],
    *,
    batch_size: int,
    max_batch_chars: int = MAX_BATCH_CHARS,
) -> list[list[dict[str, Any]]]:
    """Group chunks into bounded batches respecting both count and character limits."""
    batches: list[list[dict[str, Any]]] = []
    current_batch: list[dict[str, Any]] = []
    current_chars = 0

    for chunk in chunks:
        text = str(chunk.get("text_content") or "")
        if not text.strip():
            continue
        chunk_len = len(text)
        if current_batch and (
            len(current_batch) >= batch_size or current_chars + chunk_len > max_batch_chars
        ):
            batches.append(current_batch)
            current_batch = []
            current_chars = 0

        current_batch.append(chunk)
        current_chars += chunk_len

    if current_batch:
        batches.append(current_batch)
    return batches


def _format_chunks_for_prompt(batch: list[dict[str, Any]]) -> str:
    """Format a batch of chunks with explicit source page markers."""
    parts: list[str] = []
    for chunk in batch:
        start_page = int(chunk.get("start_page", 1))
        end_page = int(chunk.get("end_page", start_page))
        page_label = (
            f"[Page {start_page}]"
            if start_page == end_page
            else f"[Pages {start_page}-{end_page}]"
        )
        parts.append(f"--- {page_label} ---\n{chunk['text_content'].strip()}")
    return "\n\n".join(parts)


def _prepare_pages_and_chunks(
    content: dict[str, Any],
) -> tuple[dict[int, str], set[int], list[dict[str, Any]]]:
    """Build page lookup maps and fallback chunking when chunks weren't stored yet."""
    page_count = max(1, int(content.get("page_count") or 1))
    pages_list = content.get("pages") or []
    pages_text_by_number: dict[int, str] = {}

    if pages_list:
        for p in pages_list:
            p_num = int(p.get("page_number", 1))
            pages_text_by_number[p_num] = str(p.get("text") or p.get("raw_text") or "")
        valid_page_numbers = set(range(1, max(page_count, max(pages_text_by_number.keys())) + 1))
    else:
        raw_or_cleaned = str(content.get("extracted_text") or content.get("raw_text") or "")
        pages_text_by_number = {1: raw_or_cleaned}
        valid_page_numbers = set(range(1, page_count + 1))

    chunks = list(content.get("chunks") or [])
    if not chunks:
        if pages_list:
            page_models = [
                PageContent(
                    page_number=int(p["page_number"]),
                    raw_text=str(p.get("raw_text") or p.get("text") or ""),
                    text=str(p.get("text") or ""),
                    char_count=len(str(p.get("text") or "")),
                    is_empty=not bool(str(p.get("text") or "").strip()),
                )
                for p in pages_list
            ]
            generated = chunk_text(page_models, document_id=int(content["document_id"]))
        else:
            generated = chunk_text(
                str(content.get("extracted_text") or ""),
                document_id=int(content["document_id"]),
            )
        chunks = [c.model_dump() for c in generated]

    return pages_text_by_number, valid_page_numbers, chunks


def _extract_batch_with_repair(
    engine: GeminiAIEngine,
    *,
    extraction_template: str,
    refinement_template: str,
    document_name: str,
    total_pages: int,
    batch: list[dict[str, Any]],
    max_malformed_retries: int,
) -> tuple[list[ExtractedConceptSchema], list[RejectedConceptRecord], list[str]]:
    """Send one chunk batch to Gemini and retry malformed JSON up to max_malformed_retries."""
    chunks_block = _format_chunks_for_prompt(batch)
    prompt = (
        extraction_template.replace("{document_name}", str(document_name))
        .replace("{total_pages}", str(total_pages))
        .replace("{chunks_block}", chunks_block)
    )

    warnings: list[str] = []
    gen_result = engine.generate_text(
        prompt,
        temperature=0.15,
        response_mime_type="application/json",
    )
    raw_output = gen_result.text

    last_schema_error: Optional[ConceptSchemaError] = None
    for attempt in range(max_malformed_retries + 1):
        try:
            valid_items, item_rejections = parse_concept_batch_response(raw_output)
            return valid_items, item_rejections, warnings
        except ConceptSchemaError as exc:
            last_schema_error = exc
            if attempt >= max_malformed_retries:
                break

            warnings.append(
                f"Repaired malformed structured JSON from Gemini (retry {attempt + 1}/{max_malformed_retries})."
            )
            repair_prompt = (
                refinement_template.replace("{validation_error}", str(exc))
                .replace("{malformed_output}", raw_output[:6000])
            )
            repair_result = engine.generate_text(
                repair_prompt,
                temperature=0.0,
                response_mime_type="application/json",
            )
            raw_output = repair_result.text

    assert last_schema_error is not None
    raise ConceptExtractionError(
        f"Gemini returned malformed concept JSON after {max_malformed_retries} repair attempt(s): "
        f"{last_schema_error}"
    ) from last_schema_error


def extract_concepts_from_document(
    document_id: int,
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
    settings: Optional[Settings] = None,
    batch_size: Optional[int] = None,
    max_malformed_retries: Optional[int] = None,
    min_confidence: float = 0.25,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    db_path: Optional[Path | str] = None,
) -> ConceptExtractionReport:
    """Run Gemini concept extraction, validation, deduplication, and SQLite persistence."""
    active_settings = settings or get_settings()
    resolved_batch_size = (
        batch_size if batch_size is not None else active_settings.concept_batch_size
    )
    resolved_malformed_retries = (
        max_malformed_retries
        if max_malformed_retries is not None
        else active_settings.concept_max_malformed_retries
    )

    content = get_document_content(document_id, include_chunks=True, db_path=db_path)
    if content is None:
        raise RecordNotFoundError(f"Document with id={document_id} does not exist.")

    filename = str(content["filename"])
    student_id = int(content["student_id"])
    extraction_status = str(content["extraction_status"])
    extracted_text = str(content.get("extracted_text") or "")

    # Respect OCR-required / empty documents without fabricating or calling Gemini
    if extraction_status == "requires_ocr" or not extracted_text.strip():
        msg = (
            "Document requires OCR or contains no extractable text. "
            "Concept extraction cannot run until readable text is available; OCR is not supported in this phase."
        )
        update_document_concept_status(
            document_id, "requires_ocr", error_message=msg, db_path=db_path
        )
        return ConceptExtractionReport(
            document_id=document_id,
            filename=filename,
            status="requires_ocr",
            warnings=[msg],
        )

    pages_text_by_number, valid_page_numbers, chunks = _prepare_pages_and_chunks(content)
    batches = _build_chunk_batches(chunks, batch_size=resolved_batch_size)
    if not batches:
        msg = "No non-empty text chunks are available for concept extraction."
        update_document_concept_status(
            document_id, "requires_ocr", error_message=msg, db_path=db_path
        )
        return ConceptExtractionReport(
            document_id=document_id,
            filename=filename,
            status="requires_ocr",
            warnings=[msg],
        )

    extraction_template = load_prompt_template(EXTRACTION_PROMPT_FILE)
    refinement_template = load_prompt_template(REFINEMENT_PROMPT_FILE)
    engine = ai_engine or GeminiAIEngine(settings=active_settings)

    update_document_concept_status(document_id, "processing", error_message=None, db_path=db_path)

    all_candidates: list[ExtractedConceptSchema] = []
    schema_rejections: list[RejectedConceptRecord] = []
    all_warnings: list[str] = []
    total_pages = max(valid_page_numbers) if valid_page_numbers else 1

    try:
        for batch_idx, batch in enumerate(batches, start=1):
            if progress_callback is not None:
                progress_callback(
                    batch_idx,
                    len(batches),
                    f"Extracting concepts from chunk batch {batch_idx}/{len(batches)}...",
                )
            valid_items, item_rejections, batch_warnings = _extract_batch_with_repair(
                engine,
                extraction_template=extraction_template,
                refinement_template=refinement_template,
                document_name=filename,
                total_pages=total_pages,
                batch=batch,
                max_malformed_retries=resolved_malformed_retries,
            )
            all_candidates.extend(valid_items)
            schema_rejections.extend(item_rejections)
            all_warnings.extend(batch_warnings)
    except (AIEngineError, ConceptExtractionError) as exc:
        safe_err = redact_sensitive_data(str(exc))
        update_document_concept_status(
            document_id, "failed", error_message=safe_err[:500], db_path=db_path
        )
        raise

    validation = validate_and_deduplicate_concepts(
        all_candidates,
        pages_text_by_number=pages_text_by_number,
        valid_page_numbers=valid_page_numbers,
        min_confidence=min_confidence,
    )

    combined_rejections = [*schema_rejections, *validation.rejected_concepts]
    all_warnings.extend(validation.warnings)

    persisted: list[dict[str, Any]] = []
    if validation.accepted_concepts:
        concept_dicts = [
            {
                "concept_name": c.name,
                "description": c.definition,
                "detailed_explanation": c.explanation,
                "importance": c.importance,
                "key_points": c.key_points,
                "examples": c.examples,
                "keywords": c.keywords,
                "difficulty": c.difficulty.lower(),
                "source_pages": c.source_pages,
                "related_concepts": c.related_concepts,
                "confidence": c.confidence,
                "source_evidence": c.source_evidence,
                "extraction_source": "gemini",
            }
            for c in validation.accepted_concepts
        ]
        persisted = replace_document_concepts(
            document_id,
            student_id,
            concept_dicts,
            extraction_source="gemini",
            db_path=db_path,
        )
        final_status = "completed"
        update_document_concept_status(
            document_id, "completed", error_message=None, db_path=db_path
        )
    else:
        final_status = "no_concepts_found"
        warn_msg = "No validated concepts could be extracted from the document."
        all_warnings.append(warn_msg)
        update_document_concept_status(
            document_id, "completed", error_message=warn_msg, db_path=db_path
        )

    log_event(
        f"Concept extraction finished for document_id={document_id}: "
        f"status={final_status}, accepted={len(persisted)}, rejected={len(combined_rejections)}",
        logger_name="concept_extractor",
    )

    return ConceptExtractionReport(
        document_id=document_id,
        filename=filename,
        status=final_status,
        extraction_source="gemini",
        model_used=engine.model_name or active_settings.llm_model,
        batches_processed=len(batches),
        chunks_processed=sum(len(b) for b in batches),
        raw_candidate_count=len(all_candidates) + len(schema_rejections),
        accepted_count=len(persisted),
        rejected_count=len(combined_rejections),
        duplicates_merged_count=validation.duplicates_merged_count,
        concepts=persisted,
        rejected_concepts=combined_rejections,
        warnings=all_warnings,
    )
