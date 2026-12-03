"""Adaptive Gemini explanation engine grounded in validated concepts."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from config.settings import PROJECT_ROOT, Settings, get_settings
from database.db import RecordNotFoundError
from database.operations import get_concept
from modules.ai_engine import GeminiAIEngine
from modules.concept_validator import is_evidence_grounded
from utils.logger import log_event

PROMPTS_DIR = PROJECT_ROOT / "prompts"
EXPLANATION_PROMPT_FILE = PROMPTS_DIR / "adaptive_explanation.txt"

ExplanationStyle = Literal[
    "Explain Like I'm a Beginner",
    "Simple Explanation",
    "Step-by-Step Explanation",
    "Real-World Example",
    "Analogy-Based Explanation",
]

EXPLANATION_STYLES: tuple[ExplanationStyle, ...] = (
    "Explain Like I'm a Beginner",
    "Simple Explanation",
    "Step-by-Step Explanation",
    "Real-World Example",
    "Analogy-Based Explanation",
)

DifficultyTarget = Literal["Beginner", "Intermediate", "Advanced"]
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)


class AdaptiveExplanationError(Exception):
    """Raised when adaptive explanation generation or validation fails."""


class AdaptiveExplanationContent(BaseModel):
    """Validated structured response from Gemini adaptive explanation."""

    summary: str = Field(min_length=10, max_length=600)
    explanation: str = Field(min_length=20, max_length=4000)
    step_by_step_points: list[str] = Field(default_factory=list, max_length=12)
    example_or_analogy: str = Field(default="", max_length=1500)
    key_takeaways: list[str] = Field(min_length=1, max_length=10)
    source_pages: list[int] = Field(min_length=1)
    grounded_evidence: list[str] = Field(min_length=1, max_length=8)

    @field_validator("summary", "explanation", "example_or_analogy", mode="before")
    @classmethod
    def clean_str(cls, value: Any, info: Any) -> str:
        if value is None and info.field_name == "example_or_analogy":
            return ""
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a string.")
        return " ".join(value.strip().split())

    @field_validator("step_by_step_points", "key_takeaways", "grounded_evidence", mode="before")
    @classmethod
    def clean_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            raise ValueError("Expected a list of strings.")
        cleaned: list[str] = []
        for item in value:
            if isinstance(item, str) and item.strip():
                cleaned.append(" ".join(item.strip().split())[:400])
        return cleaned

    @field_validator("source_pages", mode="before")
    @classmethod
    def clean_pages(cls, value: Any) -> list[int]:
        if isinstance(value, int) and not isinstance(value, bool):
            value = [value]
        if not isinstance(value, list) or not value:
            raise ValueError("source_pages must be a non-empty list of positive integers.")
        pages: list[int] = []
        for p in value:
            if isinstance(p, bool) or not isinstance(p, int) or p < 1:
                raise ValueError(f"Invalid page reference {p!r}.")
            if p not in pages:
                pages.append(p)
        return sorted(pages)


class AdaptiveExplanationResult(BaseModel):
    """Complete verified explanation payload returned to caller/UI."""

    concept_id: int
    concept_name: str
    style: ExplanationStyle
    target_difficulty: DifficultyTarget
    content: AdaptiveExplanationContent
    model_used: str
    warnings: list[str] = Field(default_factory=list)


def _load_prompt_template(path: Path) -> str:
    if not path.is_file():
        raise AdaptiveExplanationError(f"Prompt template not found: {path}")
    return path.read_text(encoding="utf-8")


def _strip_fences(raw_text: str) -> str:
    stripped = raw_text.strip()
    m = _FENCE_RE.match(stripped)
    return m.group(1).strip() if m else stripped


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


def parse_adaptive_explanation_json(raw_text: str) -> AdaptiveExplanationContent:
    """Parse and validate Gemini explanation JSON."""
    if not isinstance(raw_text, str) or not raw_text.strip():
        raise AdaptiveExplanationError("Gemini returned empty output for explanation.")
    try:
        payload = json.loads(_strip_fences(raw_text))
    except json.JSONDecodeError as exc:
        raise AdaptiveExplanationError(f"Malformed explanation JSON from Gemini: {exc}") from exc

    if not isinstance(payload, dict):
        raise AdaptiveExplanationError("Explanation JSON must be a JSON object.")

    try:
        return AdaptiveExplanationContent.model_validate(payload)
    except ValidationError as exc:
        raise AdaptiveExplanationError(f"Explanation schema validation failed: {exc}") from exc


def generate_adaptive_explanation(
    concept_id: int,
    style: ExplanationStyle,
    *,
    target_difficulty: Optional[DifficultyTarget] = None,
    language_instruction: Optional[str] = None,
    ai_engine: Optional[GeminiAIEngine] = None,
    settings: Optional[Settings] = None,
    max_malformed_retries: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> AdaptiveExplanationResult:
    """Generate a grounded adaptive explanation for a validated concept via Gemini."""
    if style not in EXPLANATION_STYLES:
        raise ValueError(
            f"Unsupported explanation style '{style}'. Allowed: {EXPLANATION_STYLES}"
        )

    concept = get_concept(concept_id, db_path=db_path)
    if concept is None:
        raise RecordNotFoundError(f"Concept with id={concept_id} does not exist.")

    active_settings = settings or get_settings()
    resolved_retries = (
        max_malformed_retries
        if max_malformed_retries is not None
        else active_settings.concept_max_malformed_retries
    )
    resolved_difficulty: DifficultyTarget = target_difficulty or (
        "Beginner"
        if style == "Explain Like I'm a Beginner"
        else concept.get("difficulty_label", "Intermediate")  # type: ignore[assignment]
    )

    concept_payload = {
        "concept_id": concept["id"],
        "concept_name": concept["concept_name"],
        "difficulty": concept.get("difficulty_label", "Intermediate"),
        "definition": concept.get("definition") or concept.get("description") or "",
        "explanation": concept.get("explanation") or concept.get("detailed_explanation") or "",
        "importance": concept.get("importance") or "",
        "key_points": concept.get("key_points") or [],
        "examples": concept.get("examples") or [],
        "source_pages": concept.get("source_pages") or [1],
        "source_evidence": concept.get("source_evidence") or [],
    }
    template = _load_prompt_template(EXPLANATION_PROMPT_FILE)
    prompt = (
        template.replace("{explanation_style}", style)
        .replace("{target_difficulty}", resolved_difficulty)
        .replace("{concept_json}", json.dumps(concept_payload, indent=2))
    )
    if language_instruction:
        prompt = (
            f"{prompt}\n\nLANGUAGE REQUIREMENT:\n{language_instruction} "
            "(Keep all JSON field keys and numeric `source_pages` exact; keep `grounded_evidence` verbatim from concept source)."
        )

    engine = ai_engine or GeminiAIEngine(settings=active_settings)
    gen_result = engine.generate_text(
        prompt,
        temperature=0.25,
        response_mime_type="application/json",
    )
    raw_output = gen_result.text
    warnings: list[str] = []

    parsed: Optional[AdaptiveExplanationContent] = None
    last_err: Optional[AdaptiveExplanationError] = None

    for attempt in range(resolved_retries + 1):
        try:
            parsed = parse_adaptive_explanation_json(raw_output)
            break
        except AdaptiveExplanationError as exc:
            last_err = exc
            if attempt >= resolved_retries:
                break
            warnings.append(
                f"Repaired malformed adaptive explanation JSON (retry {attempt + 1}/{resolved_retries})."
            )
            repair_prompt = (
                "Repair this JSON so it strictly matches keys: summary, explanation, "
                "step_by_step_points, example_or_analogy, key_takeaways, source_pages, grounded_evidence.\n"
                f"Validation error: {exc}\nMalformed output:\n{raw_output[:4000]}"
            )
            raw_output = engine.generate_text(
                repair_prompt,
                temperature=0.0,
                response_mime_type="application/json",
            ).text

    if parsed is None:
        assert last_err is not None
        raise last_err

    # Validate page references and evidence grounding against the stored concept
    valid_pages = set(int(p) for p in (concept.get("source_pages") or [1]))
    invalid_pages = [p for p in parsed.source_pages if p not in valid_pages]
    if invalid_pages:
        raise AdaptiveExplanationError(
            f"Explanation cited invalid page(s) {invalid_pages}; valid concept pages are {sorted(valid_pages)}."
        )

    corpus = _build_concept_corpus(concept)
    if not is_evidence_grounded(parsed.grounded_evidence, [1], {1: corpus}, min_token_overlap=0.45):
        raise AdaptiveExplanationError(
            "Explanation grounded_evidence could not be verified against the stored concept."
        )

    log_event(
        f"Generated adaptive explanation for concept_id={concept_id}, style='{style}'.",
        logger_name="adaptive_explainer",
    )

    return AdaptiveExplanationResult(
        concept_id=int(concept["id"]),
        concept_name=str(concept["concept_name"]),
        style=style,
        target_difficulty=resolved_difficulty,
        content=parsed,
        model_used=gen_result.model,
        warnings=warnings,
    )
