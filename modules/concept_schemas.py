"""Pydantic schemas and JSON parsing helpers for extracted educational concepts."""

from __future__ import annotations

import json
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

DifficultyLevel = Literal["Beginner", "Intermediate", "Advanced"]

_DIFFICULTY_MAP: dict[str, DifficultyLevel] = {
    "beginner": "Beginner",
    "easy": "Beginner",
    "basic": "Beginner",
    "introductory": "Beginner",
    "intermediate": "Intermediate",
    "medium": "Intermediate",
    "moderate": "Intermediate",
    "advanced": "Advanced",
    "hard": "Advanced",
    "expert": "Advanced",
}

_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


class ConceptSchemaError(ValueError):
    """Raised when Gemini output is not valid JSON or violates the concept schema."""


def _clean_str_list(value: Any, *, max_items: int, max_len: int = 300) -> list[str]:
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
        text = " ".join(item.strip().split())
        if not text:
            continue
        truncated = text[:max_len]
        key = truncated.lower()
        if key not in seen:
            seen.add(key)
            cleaned.append(truncated)
        if len(cleaned) >= max_items:
            break
    return cleaned


class ExtractedConceptSchema(BaseModel):
    """Validated schema for a single extracted educational concept."""

    name: str = Field(min_length=2, max_length=160)
    definition: str = Field(min_length=10, max_length=1000)
    explanation: str = Field(min_length=10, max_length=3000)
    importance: str = Field(
        default="Foundational concept identified in the study material.",
        min_length=5,
        max_length=600,
    )
    difficulty: DifficultyLevel = Field(default="Intermediate")
    key_points: list[str] = Field(default_factory=list, max_length=15)
    examples: list[str] = Field(default_factory=list, max_length=10)
    keywords: list[str] = Field(default_factory=list, max_length=20)
    source_pages: list[int] = Field(min_length=1)
    related_concepts: list[str] = Field(default_factory=list, max_length=15)
    confidence: float = Field(ge=0.0, le=1.0)
    source_evidence: list[str] = Field(min_length=1, max_length=10)

    @field_validator("name", "definition", "explanation", "importance", mode="before")
    @classmethod
    def clean_required_text(cls, value: Any, info: Any) -> str:
        if value is None and info.field_name == "importance":
            return "Foundational concept identified in the study material."
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a string.")
        cleaned = " ".join(value.strip().split())
        if not cleaned and info.field_name == "importance":
            return "Foundational concept identified in the study material."
        return cleaned

    @field_validator("difficulty", mode="before")
    @classmethod
    def normalize_difficulty(cls, value: Any) -> DifficultyLevel:
        if not isinstance(value, str):
            raise ValueError("difficulty must be a string.")
        normalized = _DIFFICULTY_MAP.get(value.strip().lower())
        if normalized is None:
            raise ValueError(
                f"Invalid difficulty '{value}'. Must be Beginner, Intermediate, or Advanced."
            )
        return normalized

    @field_validator("key_points", mode="before")
    @classmethod
    def clean_key_points(cls, value: Any) -> list[str]:
        return _clean_str_list(value, max_items=15, max_len=300)

    @field_validator("examples", mode="before")
    @classmethod
    def clean_examples(cls, value: Any) -> list[str]:
        return _clean_str_list(value, max_items=10, max_len=400)

    @field_validator("keywords", mode="before")
    @classmethod
    def clean_keywords(cls, value: Any) -> list[str]:
        return _clean_str_list(value, max_items=20, max_len=80)

    @field_validator("related_concepts", mode="before")
    @classmethod
    def clean_related_concepts(cls, value: Any) -> list[str]:
        return _clean_str_list(value, max_items=15, max_len=120)

    @field_validator("source_pages", mode="before")
    @classmethod
    def validate_source_pages(cls, value: Any) -> list[int]:
        if isinstance(value, int) and not isinstance(value, bool):
            value = [value]
        if not isinstance(value, list) or not value:
            raise ValueError("source_pages must be a non-empty list of positive page integers.")
        pages: list[int] = []
        for item in value:
            if isinstance(item, bool) or not isinstance(item, int) or item < 1:
                raise ValueError(f"Invalid page reference '{item}' in source_pages.")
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
                "source_evidence must contain at least one supporting excerpt (>= 5 characters)."
            )
        return valid

    @field_validator("confidence")
    @classmethod
    def round_confidence(cls, value: float) -> float:
        return round(float(value), 4)


class ConceptExtractionBatchResponse(BaseModel):
    """Top-level JSON envelope expected from Gemini concept extraction."""

    concepts: list[ExtractedConceptSchema]


class RejectedConceptRecord(BaseModel):
    """Audit record for a candidate concept rejected by schema or grounding validation."""

    name: str
    reason: str
    source_pages: list[int] = Field(default_factory=list)
    raw_data: dict[str, Any] = Field(default_factory=dict)


class ConceptExtractionReport(BaseModel):
    """Structured summary of a full document concept extraction run."""

    document_id: int
    filename: str
    status: Literal["completed", "requires_ocr", "failed", "no_concepts_found"]
    extraction_source: str = "gemini"
    model_used: Optional[str] = None
    batches_processed: int = 0
    chunks_processed: int = 0
    raw_candidate_count: int = 0
    accepted_count: int = 0
    rejected_count: int = 0
    duplicates_merged_count: int = 0
    concepts: list[dict[str, Any]] = Field(default_factory=list)
    rejected_concepts: list[RejectedConceptRecord] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    error: Optional[str] = None


def strip_markdown_json_fences(raw_text: str) -> str:
    """Remove outer markdown ```json fences if present."""
    stripped = raw_text.strip()
    match = _FENCE_RE.match(stripped)
    if match:
        return match.group(1).strip()
    return stripped


def parse_concept_batch_response(
    raw_text: str,
) -> tuple[list[ExtractedConceptSchema], list[RejectedConceptRecord]]:
    """Parse Gemini JSON response and validate each concept entry.

    Raises ConceptSchemaError if the payload is not valid JSON or lacks a
    'concepts' list. Individual malformed concept items are returned in
    ``rejected_items`` when other items in the batch succeed, or raise
    ConceptSchemaError if the entire non-empty batch fails schema validation.
    """
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise ConceptSchemaError("Gemini returned empty output instead of JSON.")

    cleaned = strip_markdown_json_fences(raw_text)
    try:
        payload = json.loads(cleaned)
    except json.JSONDecodeError as exc:
        raise ConceptSchemaError(f"Malformed JSON from Gemini: {exc}") from exc

    if isinstance(payload, list):
        raw_concepts = payload
    elif isinstance(payload, dict) and isinstance(payload.get("concepts"), list):
        raw_concepts = payload["concepts"]
    else:
        raise ConceptSchemaError(
            "JSON response must be an object with a 'concepts' array."
        )

    valid_items: list[ExtractedConceptSchema] = []
    rejected_items: list[RejectedConceptRecord] = []

    for idx, entry in enumerate(raw_concepts):
        if not isinstance(entry, dict):
            rejected_items.append(
                RejectedConceptRecord(
                    name=f"Item #{idx + 1}",
                    reason="Schema error: concept entry must be a JSON object.",
                    raw_data={"value": str(entry)[:200]},
                )
            )
            continue

        try:
            validated = ExtractedConceptSchema.model_validate(entry)
            valid_items.append(validated)
        except ValidationError as exc:
            first_err = exc.errors()[0] if exc.errors() else {"msg": str(exc)}
            loc = ".".join(str(p) for p in first_err.get("loc", ()))
            reason = f"Schema validation failed ({loc or 'concept'}): {first_err.get('msg')}"
            raw_pages = entry.get("source_pages") if isinstance(entry.get("source_pages"), list) else []
            int_pages = [p for p in raw_pages if isinstance(p, int) and not isinstance(p, bool)]
            rejected_items.append(
                RejectedConceptRecord(
                    name=str(entry.get("name") or f"Item #{idx + 1}")[:120],
                    reason=reason,
                    source_pages=int_pages,
                    raw_data=entry,
                )
            )

    if raw_concepts and not valid_items:
        reasons = "; ".join(r.reason for r in rejected_items[:3])
        raise ConceptSchemaError(f"All concept entries failed schema validation: {reasons}")

    return valid_items, rejected_items
