"""Extracted concept retrieval and adaptive explanation routes."""

from __future__ import annotations

from pathlib import Path
from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    AuthenticatedContext,
    get_ai_engine,
    get_current_auth_context,
    get_db_path,
    require_active_subscription,
    require_owned_concept,
    require_owned_document,
)
from api.schemas.concepts import (
    ConceptExplainRequest,
    ConceptExplainResponse,
    ConceptSummary,
)
from database.operations import get_document_concepts, get_student_concepts
from modules.adaptive_explainer import (
    EXPLANATION_STYLES,
    ExplanationStyle,
    generate_adaptive_explanation,
)
from modules.ai_engine import GeminiAIEngine
from utils.language_helper import get_language_instruction, resolve_language

router = APIRouter(prefix="/api/concepts", tags=["Concepts"])

_STYLE_ALIASES: dict[str, ExplanationStyle] = {
    "explain like i'm a beginner": "Explain Like I'm a Beginner",
    "beginner": "Explain Like I'm a Beginner",
    "simple explanation": "Simple Explanation",
    "simple": "Simple Explanation",
    "step-by-step explanation": "Step-by-Step Explanation",
    "step-by-step": "Step-by-Step Explanation",
    "detailed": "Step-by-Step Explanation",
    "real-world example": "Real-World Example",
    "analogy-based explanation": "Analogy-Based Explanation",
    "analogy": "Analogy-Based Explanation",
}


def _resolve_explanation_style(raw: str) -> ExplanationStyle:
    cleaned = " ".join(raw.strip().split())
    if cleaned in EXPLANATION_STYLES:
        return cleaned  # type: ignore[return-value]
    mapped = _STYLE_ALIASES.get(cleaned.lower())
    if mapped is not None:
        return mapped
    raise HTTPException(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        detail=f"Unsupported explanation style '{raw}'. Allowed: {list(EXPLANATION_STYLES)}",
    )


@router.get(
    "",
    response_model=list[ConceptSummary],
    summary="List extracted concepts owned by the authenticated student",
)
def list_concepts(
    document_id: Optional[int] = None,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> list[ConceptSummary]:
    """List concepts belonging to the authenticated student, optionally scoped by document_id."""
    if document_id is not None:
        require_owned_document(document_id, ctx.student_id, db_path=db_path)
        items = get_document_concepts(document_id, db_path=db_path)
    else:
        items = get_student_concepts(ctx.student_id, db_path=db_path)
    return [ConceptSummary(**c) for c in items]


@router.get(
    "/{concept_id}",
    response_model=ConceptSummary,
    summary="Get a single owned concept",
)
def get_concept_detail(
    concept_id: int,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> ConceptSummary:
    """Return details for a concept strictly owned by the authenticated student."""
    concept = require_owned_concept(concept_id, ctx.student_id, db_path=db_path)
    return ConceptSummary(**concept)


@router.post(
    "/{concept_id}/explain",
    response_model=ConceptExplainResponse,
    summary="Generate an adaptive grounded explanation for an owned concept",
)
def explain_concept(
    concept_id: int,
    payload: ConceptExplainRequest,
    ctx: AuthenticatedContext = Depends(require_active_subscription),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> ConceptExplainResponse:
    """Generate a style-tailored, source-grounded explanation via Gemini."""
    require_owned_concept(concept_id, ctx.student_id, db_path=db_path)
    resolved_style = _resolve_explanation_style(payload.style)
    target_lang = resolve_language(payload.language, ctx.student)
    lang_directive = get_language_instruction(target_lang) if target_lang != "english" else None
    res = generate_adaptive_explanation(
        concept_id,
        resolved_style,
        target_difficulty=payload.target_difficulty,
        language_instruction=lang_directive,
        ai_engine=ai_engine,
        settings=ctx.settings,
        db_path=db_path,
    )
    return ConceptExplainResponse(
        concept_id=res.concept_id,
        concept_name=res.concept_name,
        style=res.style,
        target_difficulty=res.target_difficulty,
        summary=res.content.summary,
        explanation=res.content.explanation,
        step_by_step_points=res.content.step_by_step_points,
        example_or_analogy=res.content.example_or_analogy,
        key_takeaways=res.content.key_takeaways,
        source_pages=res.content.source_pages,
        grounded_evidence=res.content.grounded_evidence,
        model_used=res.model_used,
        warnings=res.warnings,
    )
