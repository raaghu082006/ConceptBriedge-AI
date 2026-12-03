"""Pydantic schemas and JSON parsing helpers for AI quiz generation."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator, model_validator

QuizDifficulty = Literal["Beginner", "Intermediate", "Advanced"]
QuizRequestDifficulty = Literal["Beginner", "Intermediate", "Advanced", "Mixed"]

_DIFFICULTY_MAP: dict[str, QuizDifficulty] = {
    "beginner": "Beginner",
    "easy": "Beginner",
    "basic": "Beginner",
    "intermediate": "Intermediate",
    "medium": "Intermediate",
    "moderate": "Intermediate",
    "advanced": "Advanced",
    "hard": "Advanced",
    "expert": "Advanced",
}

_REQUEST_DIFFICULTY_MAP: dict[str, QuizRequestDifficulty] = {
    **_DIFFICULTY_MAP,
    "mixed": "Mixed",
}

_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


class QuizSchemaError(ValueError):
    """Raised when Gemini quiz output is malformed JSON or invalid against schema."""


def _clean_text(value: Any, field_name: str) -> str:
    if not isinstance(value, str):
        raise ValueError(f"{field_name} must be a string.")
    cleaned = " ".join(value.strip().split())
    if not cleaned:
        raise ValueError(f"{field_name} must not be empty.")
    return cleaned


def _clean_str_list(value: Any, *, max_items: int = 10, max_len: int = 400) -> list[str]:
    if value is None:
        return []
    if isinstance(value, str):
        items = [value]
    elif isinstance(value, list):
        items = value
    else:
        raise ValueError("Expected a list of strings.")

    cleaned: list[str] = []
    seen: set[str] = set()
    for item in items:
        if not isinstance(item, str):
            continue
        text = " ".join(item.strip().split())[:max_len]
        if not text:
            continue
        key = text.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(text)
        if len(cleaned) >= max_items:
            break
    return cleaned


class QuizQuestion(BaseModel):
    """Validated schema for a single multiple-choice quiz question."""

    question_text: str = Field(min_length=10, max_length=1000)
    question_type: Literal["mcq"] = "mcq"
    options: list[str] = Field(min_length=4, max_length=4)
    correct_answer: str = Field(min_length=1, max_length=400)
    explanation: str = Field(min_length=10, max_length=1500)
    difficulty: QuizDifficulty = "Intermediate"
    concept_id: int = Field(ge=1)
    concept_name: str = Field(min_length=2, max_length=160)
    source_evidence: list[str] = Field(min_length=1, max_length=10)
    source_pages: list[int] = Field(min_length=1)
    confidence: float = Field(ge=0.0, le=1.0)

    @field_validator("question_text", "correct_answer", "explanation", "concept_name", mode="before")
    @classmethod
    def normalize_strings(cls, value: Any, info: Any) -> str:
        return _clean_text(value, info.field_name)

    @field_validator("difficulty", mode="before")
    @classmethod
    def normalize_difficulty(cls, value: Any) -> QuizDifficulty:
        if not isinstance(value, str):
            raise ValueError("difficulty must be a string.")
        mapped = _DIFFICULTY_MAP.get(value.strip().lower())
        if mapped is None:
            raise ValueError(
                f"Invalid difficulty '{value}'. Must be Beginner, Intermediate, or Advanced."
            )
        return mapped

    @field_validator("options", mode="before")
    @classmethod
    def validate_four_distinct_options(cls, value: Any) -> list[str]:
        if not isinstance(value, list) or len(value) != 4:
            raise ValueError("options must contain exactly four choices.")
        cleaned: list[str] = []
        seen: set[str] = set()
        for opt in value:
            if not isinstance(opt, str):
                raise ValueError("Each option must be a string.")
            text = " ".join(opt.strip().split())
            if not text:
                raise ValueError("Options must not contain empty strings.")
            key = text.lower()
            if key in seen:
                raise ValueError("All four options must be distinct.")
            seen.add(key)
            cleaned.append(text[:400])
        return cleaned

    @field_validator("source_pages", mode="before")
    @classmethod
    def validate_source_pages(cls, value: Any) -> list[int]:
        if isinstance(value, int) and not isinstance(value, bool):
            value = [value]
        if not isinstance(value, list) or not value:
            raise ValueError("source_pages must be a non-empty list of positive integers.")
        pages: list[int] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or item < 1:
                raise ValueError(f"Invalid page number {item!r} in source_pages.")
            if item not in pages:
                pages.append(item)
        return sorted(pages)

    @field_validator("source_evidence", mode="before")
    @classmethod
    def validate_source_evidence(cls, value: Any) -> list[str]:
        cleaned = _clean_str_list(value, max_items=10, max_len=400)
        valid = [item for item in cleaned if len(item) >= 5]
        if not valid:
            raise ValueError(
                "source_evidence must contain at least one supporting excerpt (>= 5 chars)."
            )
        return valid

    @field_validator("confidence")
    @classmethod
    def round_confidence(cls, value: float) -> float:
        return round(float(value), 4)

    @model_validator(mode="after")
    def verify_correct_answer_matches_single_option(self) -> "QuizQuestion":
        exact_matches = [opt for opt in self.options if opt == self.correct_answer]
        if len(exact_matches) == 1:
            return self

        ci_matches = [
            opt for opt in self.options if opt.lower() == self.correct_answer.lower()
        ]
        if len(ci_matches) == 1:
            self.correct_answer = ci_matches[0]
            return self

        raise ValueError(
            "correct_answer must match exactly one of the four options."
        )


class QuizGenerationRequest(BaseModel):
    """Input configuration for generating a diagnostic quiz from extracted concepts."""

    document_id: int = Field(ge=1)
    difficulty: QuizRequestDifficulty = "Intermediate"
    question_count: int = Field(default=5, ge=1, le=20)
    selected_concept_ids: Optional[list[int]] = None
    title: Optional[str] = Field(default=None, max_length=200)

    @field_validator("difficulty", mode="before")
    @classmethod
    def normalize_request_difficulty(cls, value: Any) -> QuizRequestDifficulty:
        if not isinstance(value, str):
            raise ValueError("difficulty must be a string.")
        mapped = _REQUEST_DIFFICULTY_MAP.get(value.strip().lower())
        if mapped is None:
            raise ValueError(
                f"Invalid difficulty '{value}'. Must be Beginner, Intermediate, Advanced, or Mixed."
            )
        return mapped

    @field_validator("selected_concept_ids", mode="before")
    @classmethod
    def validate_selected_ids(cls, value: Any) -> Optional[list[int]]:
        if value is None:
            return None
        if not isinstance(value, list):
            raise ValueError("selected_concept_ids must be a list of positive integers.")
        deduped: list[int] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or item < 1:
                raise ValueError(f"Invalid concept ID: {item!r}")
            if item not in deduped:
                deduped.append(item)
        return deduped or None


class RejectedQuizQuestionRecord(BaseModel):
    """Audit record for a generated question rejected during validation."""

    question_text: str
    reason: str
    concept_id: Optional[int] = None
    raw_data: dict[str, Any] = Field(default_factory=dict)


class QuizGenerationReport(BaseModel):
    """Structured report produced by Gemini quiz generation."""

    quiz_id: Optional[int] = None
    document_id: int
    title: str
    difficulty: str
    status: Literal["completed", "partial", "failed", "no_concepts"]
    requested_count: int
    generated_count: int
    rejected_count: int = 0
    duplicates_removed_count: int = 0
    questions: list[dict[str, Any]] = Field(default_factory=list)
    rejected_questions: list[RejectedQuizQuestionRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model_used: Optional[str] = None
    error: Optional[str] = None


def strip_markdown_json_fences(raw_text: str) -> str:
    """Remove outer markdown ```json fences if present."""
    stripped = raw_text.strip()
    match = _FENCE_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def parse_quiz_batch_response(
    raw_text: str,
) -> tuple[list[QuizQuestion], list[RejectedQuizQuestionRecord]]:
    """Parse Gemini quiz JSON output and validate each MCQ entry."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise QuizSchemaError("Gemini returned empty output instead of quiz JSON.")

    cleaned = strip_markdown_json_fences(raw_text)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise QuizSchemaError(f"Malformed quiz JSON from Gemini: {exc}") from exc

    if isinstance(payload, list):
        raw_questions = payload
    elif isinstance(payload, dict) and isinstance(payload.get("questions"), list):
        raw_questions = payload["questions"]
    else:
        raise QuizSchemaError(
            "JSON response must be an object containing a 'questions' array."
        )

    valid_questions: list[QuizQuestion] = []
    rejected_questions: list[RejectedQuizQuestionRecord] = []

    for idx, entry in enumerate(raw_questions):
        if not isinstance(entry, dict):
            rejected_questions.append(
                RejectedQuizQuestionRecord(
                    question_text=f"Question #{idx + 1}",
                    reason="Schema error: question entry must be a JSON object.",
                    raw_data={"value": str(entry)[:200]},
                )
            )
            continue

        try:
            validated = QuizQuestion.model_validate(entry)
            valid_questions.append(validated)
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": str(exc)}
            loc = ".".join(str(p) for p in first_err.get("loc", ()))
            reason = f"Schema validation failed ({loc or 'question'}): {first_err.get('msg')}"
            raw_cid = entry.get("concept_id")
            cid = raw_cid if isinstance(raw_cid, int) and not isinstance(raw_cid, bool) else None
            rejected_questions.append(
                RejectedQuizQuestionRecord(
                    question_text=str(entry.get("question_text") or f"Question #{idx + 1}")[:200],
                    reason=reason,
                    concept_id=cid,
                    raw_data=entry,
                )
            )

    if raw_questions and not valid_questions:
        reasons = "; ".join(r.reason for r in rejected_questions[:3])
        raise QuizSchemaError(
            f"All generated quiz questions failed schema validation: {reasons}"
        )

    return valid_questions, rejected_questions
