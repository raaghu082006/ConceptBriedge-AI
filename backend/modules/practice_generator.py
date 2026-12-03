"""Targeted remedial practice generator & evaluator for weak concepts."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, field_validator

from config.settings import PROJECT_ROOT, Settings, get_settings
from database.db import RecordNotFoundError
from database.operations import (
    create_pending_practice_session,
    finalize_pending_practice_session_atomic,
    get_concept,
    get_practice_session,
    get_student,
    get_student_question_history,
    save_practice_session_atomic,
)
from modules.ai_engine import GeminiAIEngine
from modules.concept_validator import is_evidence_grounded
from modules.knowledge_gap_detector import detect_student_knowledge_gaps
from modules.quiz_generator import _is_near_duplicate_question, _normalize_question_key
from modules.quiz_schemas import (
    QuizDifficulty,
    QuizQuestion,
    QuizSchemaError,
    RejectedQuizQuestionRecord,
    parse_quiz_batch_response,
)
from utils.logger import log_event

PROMPTS_DIR = PROJECT_ROOT / "prompts"
PRACTICE_PROMPT_FILE = PROMPTS_DIR / "practice_generation.txt"
QUIZ_REFINEMENT_FILE = PROMPTS_DIR / "quiz_refinement.txt"

ALLOWED_PRACTICE_COUNTS = frozenset({3, 5, 10})


class PracticeGenerationError(Exception):
    """Raised when targeted practice generation fails."""


class PracticeGenerationRequest(BaseModel):
    student_id: int = Field(ge=1)
    concept_id: int = Field(ge=1)
    question_count: Literal[3, 5, 10] = 5
    target_difficulty: Optional[QuizDifficulty] = None

    @field_validator("question_count", mode="before")
    @classmethod
    def validate_count(cls, value: Any) -> int:
        if isinstance(value, bool) or not isinstance(value, int) or value not in ALLOWED_PRACTICE_COUNTS:
            raise ValueError("Practice question_count must be 3, 5, or 10.")
        return value


class PracticeGenerationReport(BaseModel):
    student_id: int
    concept_id: int
    concept_name: str
    gap_status: str
    target_difficulty: QuizDifficulty
    status: Literal["completed", "partial", "failed"]
    requested_count: int
    generated_count: int
    rejected_count: int = 0
    duplicates_removed_count: int = 0
    questions: list[dict[str, Any]] = Field(default_factory=list)
    rejected_questions: list[RejectedQuizQuestionRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model_used: Optional[str] = None
    error: Optional[str] = None


class PracticeQuestionFeedback(BaseModel):
    question_index: int
    question_text: str
    selected_answer: str
    correct_answer: str
    is_correct: bool
    explanation: str
    source_pages: list[int] = Field(default_factory=list)
    source_evidence: list[str] = Field(default_factory=list)


class PracticeSessionResult(BaseModel):
    session_id: Optional[int] = None
    student_id: int
    concept_id: int
    concept_name: str
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    accuracy: float
    feedback: list[PracticeQuestionFeedback] = Field(default_factory=list)


def _load_template(path: Path) -> str:
    if not path.is_file():
        raise PracticeGenerationError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def _build_concept_corpus(concept: dict[str, Any]) -> str:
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


def generate_practice_questions(
    request: PracticeGenerationRequest | dict[str, Any],
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
    settings: Optional[Settings] = None,
    max_malformed_retries: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> PracticeGenerationReport:
    """Generate targeted practice MCQs for a concept, avoiding previously attempted questions."""
    req = (
        request
        if isinstance(request, PracticeGenerationRequest)
        else PracticeGenerationRequest.model_validate(request)
    )
    active_settings = settings or get_settings()
    resolved_retries = (
        max_malformed_retries
        if max_malformed_retries is not None
        else active_settings.concept_max_malformed_retries
    )

    student = get_student(req.student_id, db_path=db_path)
    if student is None:
        raise RecordNotFoundError(f"Student with id={req.student_id} does not exist.")

    concept = get_concept(req.concept_id, db_path=db_path)
    if concept is None:
        raise RecordNotFoundError(f"Concept with id={req.concept_id} does not exist.")

    gaps = detect_student_knowledge_gaps(req.student_id, db_path=db_path)
    gap_match = next((g for g in gaps if g.concept_id == req.concept_id), None)
    gap_status = gap_match.status if gap_match else "Needs Revision"

    resolved_difficulty: QuizDifficulty = req.target_difficulty or (
        "Beginner" if gap_status == "Critical Gap" else "Intermediate"
    )

    prior_history = get_student_question_history(
        req.student_id, concept_id=req.concept_id, db_path=db_path
    )
    prior_question_texts = [
        str(h["question_text"]).strip()
        for h in prior_history
        if str(h.get("question_text") or "").strip()
    ]
    avoid_block = (
        "\n".join(f"- {q}" for q in prior_question_texts[-15:])
        if prior_question_texts
        else "None"
    )

    concept_payload = {
        "concept_id": concept["id"],
        "concept_name": concept["concept_name"],
        "difficulty": concept.get("difficulty_label", "Intermediate"),
        "definition": concept.get("definition") or concept.get("description") or "",
        "explanation": concept.get("explanation") or concept.get("detailed_explanation") or "",
        "key_points": concept.get("key_points") or [],
        "examples": concept.get("examples") or [],
        "source_pages": concept.get("source_pages") or [1],
        "source_evidence": concept.get("source_evidence") or [],
    }

    template = _load_template(PRACTICE_PROMPT_FILE)
    refinement_template = _load_template(QUIZ_REFINEMENT_FILE)
    prompt = (
        template.replace("{concept_id}", str(concept["id"]))
        .replace("{concept_name}", str(concept["concept_name"]))
        .replace("{gap_status}", gap_status)
        .replace("{target_difficulty}", resolved_difficulty)
        .replace("{question_count}", str(req.question_count))
        .replace("{avoid_questions_block}", avoid_block)
        .replace("{concept_json}", json.dumps(concept_payload, indent=2))
    )

    engine = ai_engine or GeminiAIEngine(settings=active_settings)
    gen_result = engine.generate_text(
        prompt,
        temperature=0.25,
        response_mime_type="application/json",
    )
    raw_output = gen_result.text
    warnings: list[str] = []

    valid_items: list[QuizQuestion] = []
    schema_rejections: list[RejectedQuizQuestionRecord] = []
    last_err: Optional[QuizSchemaError] = None

    for attempt in range(resolved_retries + 1):
        try:
            valid_items, schema_rejections = parse_quiz_batch_response(raw_output)
            last_err = None
            break
        except QuizSchemaError as exc:
            last_err = exc
            if attempt >= resolved_retries:
                break
            warnings.append(
                f"Repaired malformed practice JSON from Gemini (retry {attempt + 1}/{resolved_retries})."
            )
            repair_prompt = refinement_template.replace(
                "{validation_error}", str(exc)
            ).replace("{malformed_output}", raw_output[:6000])
            raw_output = engine.generate_text(
                repair_prompt,
                temperature=0.0,
                response_mime_type="application/json",
            ).text

    if last_err is not None:
        raise PracticeGenerationError(
            f"Gemini returned malformed practice JSON after {resolved_retries} repair attempt(s): {last_err}"
        ) from last_err

    # Validate concept reference, pages, evidence grounding, and deduplicate against prior attempts
    valid_pages = set(int(p) for p in (concept.get("source_pages") or [1]))
    corpus = _build_concept_corpus(concept)
    seen_keys = [_normalize_question_key(q) for q in prior_question_texts]

    accepted: list[dict[str, Any]] = []
    grounding_rejections: list[RejectedQuizQuestionRecord] = []
    duplicates_removed = 0

    for q in valid_items:
        if q.concept_id != req.concept_id:
            grounding_rejections.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason=f"Practice question referenced concept_id={q.concept_id} instead of target {req.concept_id}.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        invalid_pages = [p for p in q.source_pages if p not in valid_pages]
        if invalid_pages:
            grounding_rejections.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason=f"Invalid source_pages {invalid_pages} outside concept pages {sorted(valid_pages)}.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        if not is_evidence_grounded(q.source_evidence, [1], {1: corpus}, min_token_overlap=0.45):
            grounding_rejections.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason="Practice question evidence could not be grounded in the target concept.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        if _is_near_duplicate_question(q.question_text, seen_keys):
            duplicates_removed += 1
            grounding_rejections.append(
                RejectedQuizQuestionRecord(
                    question_text=q.question_text,
                    reason="Duplicate or previously attempted question.",
                    concept_id=q.concept_id,
                    raw_data=q.model_dump(),
                )
            )
            continue

        seen_keys.append(_normalize_question_key(q.question_text))
        q_dict = q.model_dump()
        q_dict["concept_name"] = str(concept["concept_name"])
        accepted.append(q_dict)

    if len(accepted) > req.question_count:
        accepted = accepted[: req.question_count]

    all_rejections = [*schema_rejections, *grounding_rejections]

    if not accepted:
        err_msg = "No generated practice questions passed grounding and duplicate validation."
        warnings.append(err_msg)
        return PracticeGenerationReport(
            student_id=req.student_id,
            concept_id=req.concept_id,
            concept_name=str(concept["concept_name"]),
            gap_status=gap_status,
            target_difficulty=resolved_difficulty,
            status="failed",
            requested_count=req.question_count,
            generated_count=0,
            rejected_count=len(all_rejections),
            duplicates_removed_count=duplicates_removed,
            questions=[],
            rejected_questions=all_rejections,
            warnings=warnings,
            model_used=gen_result.model,
            error=err_msg,
        )

    status: Literal["completed", "partial"] = (
        "completed" if len(accepted) == req.question_count else "partial"
    )
    if status == "partial":
        warnings.append(
            f"Generated {len(accepted)} of {req.question_count} requested practice questions "
            f"({len(all_rejections)} rejected, {duplicates_removed} duplicate(s) skipped)."
        )

    log_event(
        f"Generated {len(accepted)} practice questions for student_id={req.student_id}, "
        f"concept_id={req.concept_id}.",
        logger_name="practice_generator",
    )

    return PracticeGenerationReport(
        student_id=req.student_id,
        concept_id=req.concept_id,
        concept_name=str(concept["concept_name"]),
        gap_status=gap_status,
        target_difficulty=resolved_difficulty,
        status=status,
        requested_count=req.question_count,
        generated_count=len(accepted),
        rejected_count=len(all_rejections),
        duplicates_removed_count=duplicates_removed,
        questions=accepted,
        rejected_questions=all_rejections,
        warnings=warnings,
        model_used=gen_result.model,
    )


def _evaluate_practice_questions(
    questions: list[dict[str, Any]],
    selected_answers: dict[int, str],
) -> tuple[list[PracticeQuestionFeedback], int, float]:
    feedback: list[PracticeQuestionFeedback] = []
    correct_count = 0

    for idx, q in enumerate(questions):
        selected = str(selected_answers.get(idx, "")).strip()
        correct_ans = str(q["correct_answer"]).strip()
        is_correct = bool(selected) and selected == correct_ans
        if is_correct:
            correct_count += 1
        feedback.append(
            PracticeQuestionFeedback(
                question_index=idx,
                question_text=str(q["question_text"]),
                selected_answer=selected,
                correct_answer=correct_ans,
                is_correct=is_correct,
                explanation=str(q.get("explanation") or ""),
                source_pages=list(q.get("source_pages") or []),
                source_evidence=list(q.get("source_evidence") or []),
            )
        )

    total_q = len(questions)
    accuracy = round((correct_count / total_q) * 100.0, 2) if total_q > 0 else 0.0
    return feedback, correct_count, accuracy


def generate_and_create_practice_session(
    request: PracticeGenerationRequest | dict[str, Any],
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[PracticeGenerationReport, Optional[int]]:
    """Generate targeted practice questions and persist an in-progress session for REST/stateful flows."""
    report = generate_practice_questions(
        request, ai_engine=ai_engine, settings=settings, db_path=db_path
    )
    if not report.questions:
        return report, None
    pending = create_pending_practice_session(
        report.student_id,
        report.concept_id,
        difficulty=report.target_difficulty,
        questions=report.questions,
        db_path=db_path,
    )
    return report, int(pending["id"])


def submit_practice_session_by_id(
    session_id: int,
    student_id: int,
    selected_answers: dict[int, str],
    *,
    update_performance: bool = True,
    db_path: Optional[Path | str] = None,
) -> PracticeSessionResult:
    """Evaluate a persisted pending practice session against server-stored answer keys."""
    session = get_practice_session(session_id, student_id=student_id, db_path=db_path)
    if session is None:
        raise RecordNotFoundError(
            f"Practice session id={session_id} for student_id={student_id} does not exist."
        )
    questions = list(session.get("questions") or [])
    if not questions:
        raise ValueError(f"Practice session id={session_id} contains no stored questions.")

    feedback, correct_count, accuracy = _evaluate_practice_questions(
        questions, selected_answers
    )
    total_q = len(questions)
    saved = finalize_pending_practice_session_atomic(
        session_id,
        student_id,
        total_questions=total_q,
        correct_answers=correct_count,
        accuracy=accuracy,
        feedback=[fb.model_dump() for fb in feedback],
        update_performance=update_performance,
        db_path=db_path,
    )
    log_event(
        f"Submitted pending practice session id={saved['id']} for student_id={student_id}: "
        f"{correct_count}/{total_q} ({accuracy}%).",
        logger_name="practice_generator",
    )
    return PracticeSessionResult(
        session_id=int(saved["id"]),
        student_id=student_id,
        concept_id=int(saved["concept_id"]),
        concept_name=str(saved.get("concept_name") or f"Concept #{saved['concept_id']}"),
        total_questions=total_q,
        correct_answers=correct_count,
        incorrect_answers=total_q - correct_count,
        accuracy=accuracy,
        feedback=feedback,
    )


def submit_practice_session(
    student_id: int,
    concept_id: int,
    questions: list[dict[str, Any]],
    selected_answers: dict[int, str],
    *,
    update_performance: bool = True,
    db_path: Optional[Path | str] = None,
) -> PracticeSessionResult:
    """Deterministically evaluate a practice drill and persist session + performance atomically."""
    if not questions:
        raise ValueError("Cannot submit an empty practice session.")

    concept = get_concept(concept_id, db_path=db_path)
    if concept is None:
        raise RecordNotFoundError(f"Concept with id={concept_id} does not exist.")

    feedback, correct_count, accuracy = _evaluate_practice_questions(
        questions, selected_answers
    )
    total_q = len(questions)

    saved_session = save_practice_session_atomic(
        student_id,
        concept_id,
        total_questions=total_q,
        correct_answers=correct_count,
        accuracy=accuracy,
        update_performance=update_performance,
        db_path=db_path,
    )

    log_event(
        f"Completed practice session id={saved_session['id']} for student_id={student_id}, "
        f"concept_id={concept_id}: {correct_count}/{total_q} ({accuracy}%).",
        logger_name="practice_generator",
    )

    return PracticeSessionResult(
        session_id=int(saved_session["id"]),
        student_id=student_id,
        concept_id=concept_id,
        concept_name=str(concept["concept_name"]),
        total_questions=total_q,
        correct_answers=correct_count,
        incorrect_answers=total_q - correct_count,
        accuracy=accuracy,
        feedback=feedback,
    )
