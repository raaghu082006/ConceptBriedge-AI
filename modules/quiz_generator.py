"""Gemini-powered diagnostic MCQ quiz generator grounded in validated concepts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Callable, Optional

from config.settings import PROJECT_ROOT, Settings, get_settings
from database.db import RecordNotFoundError
from database.operations import (
    get_document,
    get_document_concepts,
    save_generated_quiz_atomic,
)
from modules.ai_engine import AIEngineError, GeminiAIEngine
from modules.concept_validator import is_evidence_grounded
from modules.quiz_schemas import (
    QuizGenerationReport,
    QuizGenerationRequest,
    QuizQuestion,
    QuizSchemaError,
    RejectedQuizQuestionRecord,
    parse_quiz_batch_response,
)
from utils.logger import log_event

PROMPTS_DIR = PROJECT_ROOT / "prompts"
QUIZ_PROMPT_FILE = PROMPTS_DIR / "quiz_generation.txt"
QUIZ_REFINEMENT_FILE = PROMPTS_DIR / "quiz_refinement.txt"

_TOKEN_RE = re.compile(r"[a-z0-9]+")


class QuizGenerationError(Exception):
    """Raised when quiz generation cannot proceed."""


def _load_prompt(path: Path) -> str:
    if not path.is_file():
        raise QuizGenerationError(f"Quiz prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def _normalize_question_key(question_text: str) -> str:
    return " ".join(_TOKEN_RE.findall(question_text.lower()))


def _is_near_duplicate_question(
    candidate_text: str,
    existing_keys: list[str],
    *,
    jaccard_threshold: float = 0.82,
) -> bool:
    cand_key = _normalize_question_key(candidate_text)
    if not cand_key:
        return True
    if cand_key in existing_keys:
        return True

    cand_tokens = set(cand_key.split())
    if not cand_tokens:
        return True
    for prev_key in existing_keys:
        prev_tokens = set(prev_key.split())
        if not prev_tokens:
            continue
        union = cand_tokens | prev_tokens
        if union and (len(cand_tokens & prev_tokens) / len(union)) >= jaccard_threshold:
            return True
    return False


def _build_concept_corpus(concept: dict[str, Any]) -> str:
    """Combine all validated fields of a concept for evidence grounding checks."""
    parts = [
        str(concept.get("concept_name") or ""),
        str(concept.get("definition") or concept.get("description") or ""),
        str(concept.get("explanation") or concept.get("detailed_explanation") or ""),
        str(concept.get("importance") or ""),
        " ".join(str(x) for x in (concept.get("key_points") or [])),
        " ".join(str(x) for x in (concept.get("examples") or [])),
        " ".join(str(x) for x in (concept.get("source_evidence") or [])),
    ]
    return " ".join(p for p in parts if p).strip()


def _split_concept_batches(
    concepts: list[dict[str, Any]],
    *,
    total_questions: int,
    max_concepts_per_batch: int = 4,
) -> list[tuple[list[dict[str, Any]], int]]:
    """Split concepts into manageable batches and distribute requested question counts."""
    if not concepts:
        return []

    batches: list[list[dict[str, Any]]] = [
        concepts[i : i + max_concepts_per_batch]
        for i in range(0, len(concepts), max_concepts_per_batch)
    ]

    # Avoid tiny 1-question allocations over more batches than questions requested
    if len(batches) > total_questions:
        merged_batches: list[list[dict[str, Any]]] = [[] for _ in range(total_questions)]
        for idx, concept in enumerate(concepts):
            merged_batches[idx % total_questions].append(concept)
        batches = [b for b in merged_batches if b]

    num_batches = len(batches)
    base_q, remainder = divmod(total_questions, num_batches)
    allocated: list[tuple[list[dict[str, Any]], int]] = []
    for idx, batch in enumerate(batches):
        q_count = base_q + (1 if idx < remainder else 0)
        if q_count > 0:
            allocated.append((batch, q_count))
    return allocated


def _format_concepts_for_prompt(concepts: list[dict[str, Any]]) -> str:
    formatted = []
    for c in concepts:
        formatted.append(
            {
                "concept_id": c["id"],
                "concept_name": c["concept_name"],
                "difficulty": c.get("difficulty_label", "Intermediate"),
                "definition": c.get("definition") or c.get("description") or "",
                "explanation": c.get("explanation") or c.get("detailed_explanation") or "",
                "key_points": c.get("key_points") or [],
                "examples": c.get("examples") or [],
                "source_pages": c.get("source_pages") or [1],
                "source_evidence": c.get("source_evidence") or [],
            }
        )
    return json.dumps(formatted, indent=2)


def _generate_batch_with_repair(
    engine: GeminiAIEngine,
    *,
    quiz_template: str,
    refinement_template: str,
    document_name: str,
    target_difficulty: str,
    concept_batch: list[dict[str, Any]],
    batch_question_count: int,
    max_malformed_retries: int,
) -> tuple[list[QuizQuestion], list[RejectedQuizQuestionRecord], list[str]]:
    concepts_block = _format_concepts_for_prompt(concept_batch)
    prompt = (
        quiz_template.replace("{document_name}", str(document_name))
        .replace("{target_difficulty}", str(target_difficulty))
        .replace("{batch_question_count}", str(batch_question_count))
        .replace("{concepts_block}", concepts_block)
    )

    warnings: list[str] = []
    gen_result = engine.generate_text(
        prompt,
        temperature=0.2,
        response_mime_type="application/json",
    )
    raw_output = gen_result.text

    last_schema_error: Optional[QuizSchemaError] = None
    for attempt in range(max_malformed_retries + 1):
        try:
            valid_items, rejected_items = parse_quiz_batch_response(raw_output)
            return valid_items, rejected_items, warnings
        except QuizSchemaError as exc:
            last_schema_error = exc
            if attempt >= max_malformed_retries:
                break

            warnings.append(
                f"Repaired malformed quiz JSON from Gemini (retry {attempt + 1}/{max_malformed_retries})."
            )
            repair_prompt = refinement_template.replace(
                "{validation_error}", str(exc)
            ).replace("{malformed_output}", raw_output[:6000])
            repair_result = engine.generate_text(
                repair_prompt,
                temperature=0.0,
                response_mime_type="application/json",
            )
            raw_output = repair_result.text

    assert last_schema_error is not None
    raise QuizGenerationError(
        f"Gemini returned malformed quiz JSON after {max_malformed_retries} repair attempt(s): "
        f"{last_schema_error}"
    ) from last_schema_error


def _validate_question_grounding(
    questions: list[QuizQuestion],
    *,
    concept_by_id: dict[int, dict[str, Any]],
    valid_doc_pages: set[int],
) -> tuple[list[QuizQuestion], list[RejectedQuizQuestionRecord], int]:
    """Validate concept references, page numbers, evidence grounding, and duplicates."""
    accepted: list[QuizQuestion] = []
    rejected: list[RejectedQuizQuestionRecord] = []
    accepted_keys: list[str] = []
    duplicates_removed = 0

    for q in questions:
        concept = concept_by_id.get(q.concept_id)
        if concept is None:
            rejected.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason=f"Invalid concept_id={q.concept_id}: not among the selected document concepts.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        invalid_pages = [p for p in q.source_pages if p not in valid_doc_pages]
        if invalid_pages:
            rejected.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason=f"Invalid source_pages {invalid_pages} outside document pages {sorted(valid_doc_pages)}.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        concept_corpus = _build_concept_corpus(concept)
        # Check evidence grounding against the concept's stored text
        grounded = is_evidence_grounded(
            q.source_evidence,
            [1],
            {1: concept_corpus},
            min_token_overlap=0.45,
        )
        if not grounded:
            rejected.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason="Question source_evidence could not be grounded in the referenced concept.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        if _is_near_duplicate_question(q.question_text, accepted_keys):
            duplicates_removed += 1
            rejected.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason="Duplicate or near-duplicate question.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        # Normalize concept_name to canonical stored concept_name
        q.concept_name = str(concept["concept_name"])
        accepted.append(q)
        accepted_keys.append(_normalize_question_key(q.question_text))

    return accepted, rejected, duplicates_removed


def generate_quiz_for_document(
    request: QuizGenerationRequest | dict[str, Any],
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
    settings: Optional[Settings] = None,
    max_malformed_retries: Optional[int] = None,
    progress_callback: Optional[Callable[[int, int, str], None]] = None,
    db_path: Optional[Path | str] = None,
) -> QuizGenerationReport:
    """Generate and persist a validated MCQ quiz from a document's extracted concepts."""
    req = (
        request
        if isinstance(request, QuizGenerationRequest)
        else QuizGenerationRequest.model_validate(request)
    )
    active_settings = settings or get_settings()
    resolved_retries = (
        max_malformed_retries
        if max_malformed_retries is not None
        else active_settings.concept_max_malformed_retries
    )

    doc = get_document(req.document_id, db_path=db_path)
    if doc is None:
        raise RecordNotFoundError(f"Document with id={req.document_id} does not exist.")

    all_concepts = get_document_concepts(req.document_id, db_path=db_path)
    if not all_concepts:
        raise QuizGenerationError(
            f"Document '{doc['filename']}' has no validated extracted concepts. "
            "Run Concept Analysis first before generating a quiz."
        )

    if req.selected_concept_ids:
        concept_map_all = {int(c["id"]): c for c in all_concepts}
        missing = [cid for cid in req.selected_concept_ids if cid not in concept_map_all]
        if missing:
            raise QuizGenerationError(
                f"Selected concept ID(s) {missing} do not belong to document id={req.document_id}."
            )
        target_concepts = [concept_map_all[cid] for cid in req.selected_concept_ids]
    else:
        target_concepts = all_concepts

    concept_by_id = {int(c["id"]): c for c in target_concepts}
    doc_page_count = max(1, int(doc.get("page_count") or 1))
    valid_doc_pages = set(range(1, doc_page_count + 1))

    batches = _split_concept_batches(
        target_concepts,
        total_questions=req.question_count,
    )
    quiz_template = _load_prompt(QUIZ_PROMPT_FILE)
    refinement_template = _load_prompt(QUIZ_REFINEMENT_FILE)
    engine = ai_engine or GeminiAIEngine(settings=active_settings)

    raw_valid_questions: list[QuizQuestion] = []
    schema_rejections: list[RejectedQuizQuestionRecord] = []
    all_warnings: list[str] = []

    for idx, (concept_batch, batch_q_count) in enumerate(batches, start=1):
        if progress_callback is not None:
            progress_callback(
                idx,
                len(batches),
                f"Generating questions for concept batch {idx}/{len(batches)}...",
            )
        valid_items, rejected_items, batch_warnings = _generate_batch_with_repair(
            engine,
            quiz_template=quiz_template,
            refinement_template=refinement_template,
            document_name=str(doc["filename"]),
            target_difficulty=req.difficulty,
            concept_batch=concept_batch,
            batch_question_count=batch_q_count,
            max_malformed_retries=resolved_retries,
        )
        raw_valid_questions.extend(valid_items)
        schema_rejections.extend(rejected_items)
        all_warnings.extend(batch_warnings)

    accepted, grounding_rejections, duplicates_removed = _validate_question_grounding(
        raw_valid_questions,
        concept_by_id=concept_by_id,
        valid_doc_pages=valid_doc_pages,
    )

    combined_rejections = [*schema_rejections, *grounding_rejections]

    if len(accepted) > req.question_count:
        accepted = accepted[: req.question_count]

    quiz_title = req.title or f"{doc['filename']} — {req.difficulty} Diagnostic Quiz"
    model_used = engine.model_name or active_settings.llm_model

    if not accepted:
        warn = (
            "No generated questions passed schema and concept-grounding validation."
        )
        all_warnings.append(warn)
        return QuizGenerationReport(
            quiz_id=None,
            document_id=req.document_id,
            title=quiz_title,
            difficulty=req.difficulty,
            status="failed",
            requested_count=req.question_count,
            generated_count=0,
            rejected_count=len(combined_rejections),
            duplicates_removed_count=duplicates_removed,
            questions=[],
            rejected_questions=combined_rejections,
            warnings=all_warnings,
            model_used=model_used,
            error=warn,
        )

    if len(accepted) < req.question_count:
        status = "partial"
        all_warnings.append(
            f"Generated {len(accepted)} of {req.question_count} requested question(s) "
            f"({len(combined_rejections)} rejected, {duplicates_removed} duplicate(s) removed)."
        )
        db_quiz_status = "partial"
    else:
        status = "completed"
        db_quiz_status = "ready"

    question_dicts = [
        {
            "concept_id": q.concept_id,
            "concept_name": q.concept_name,
            "question_text": q.question_text,
            "question_type": q.question_type,
            "options": q.options,
            "correct_answer": q.correct_answer,
            "explanation": q.explanation,
            "difficulty": q.difficulty.lower(),
            "source_reference": ", ".join(f"Page {p}" for p in q.source_pages),
            "source_evidence": q.source_evidence,
            "source_pages": q.source_pages,
            "confidence": q.confidence,
        }
        for q in accepted
    ]

    saved_quiz = save_generated_quiz_atomic(
        int(doc["student_id"]),
        quiz_title,
        question_dicts,
        document_id=req.document_id,
        difficulty=req.difficulty.lower(),
        status=db_quiz_status,
        generation_source="gemini",
        model_used=model_used,
        warnings=all_warnings,
        db_path=db_path,
    )

    log_event(
        f"Generated quiz id={saved_quiz['id']} for document_id={req.document_id}: "
        f"requested={req.question_count}, generated={len(saved_quiz['questions'])}, "
        f"rejected={len(combined_rejections)}",
        logger_name="quiz_generator",
    )

    return QuizGenerationReport(
        quiz_id=int(saved_quiz["id"]),
        document_id=req.document_id,
        title=saved_quiz["title"],
        difficulty=saved_quiz["difficulty_label"],
        status=status,
        requested_count=req.question_count,
        generated_count=len(saved_quiz["questions"]),
        rejected_count=len(combined_rejections),
        duplicates_removed_count=duplicates_removed,
        questions=saved_quiz["questions"],
        rejected_questions=combined_rejections,
        warnings=all_warnings,
        model_used=model_used,
    )
