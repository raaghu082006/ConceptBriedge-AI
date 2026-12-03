"""Targeted practice generation, submission, and history routes."""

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
)
from api.schemas.quizzes import (
    PracticeGenerateRequest,
    PracticeGenerateResponse,
    PracticeHistoryItem,
    PracticeQuestionFeedbackResponse,
    PracticeQuestionPublic,
    PracticeResultResponse,
    PracticeSubmitRequest,
)
from database.db import DuplicateRecordError, RecordNotFoundError
from database.operations import get_practice_session, get_student_practice_sessions
from modules.ai_engine import GeminiAIEngine
from modules.practice_generator import (
    PracticeGenerationError,
    PracticeGenerationRequest,
    generate_and_create_practice_session,
    submit_practice_session_by_id,
)

router = APIRouter(prefix="/api/practice", tags=["Practice"])


@router.post(
    "/generate",
    response_model=PracticeGenerateResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate targeted remedial practice MCQs for an owned concept",
)
def generate_practice(
    payload: PracticeGenerateRequest,
    ctx: AuthenticatedContext = Depends(require_active_subscription),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> PracticeGenerateResponse:
    """Generate and persist a pending practice session (answer keys omitted before submission)."""
    require_owned_concept(payload.concept_id, ctx.student_id, db_path=db_path)
    req = PracticeGenerationRequest(
        student_id=ctx.student_id,
        concept_id=payload.concept_id,
        question_count=payload.question_count,
        target_difficulty=payload.target_difficulty,
    )
    report, session_id = generate_and_create_practice_session(
        req,
        ai_engine=ai_engine,
        settings=ctx.settings,
        db_path=db_path,
    )
    if session_id is None or not report.questions:
        raise PracticeGenerationError(
            report.error or "Failed to generate practice questions."
        )

    public_qs = [
        PracticeQuestionPublic(
            question_index=idx,
            concept_id=q.get("concept_id"),
            concept_name=str(q.get("concept_name") or report.concept_name),
            question_text=str(q["question_text"]),
            options=list(q.get("options") or []),
            difficulty=str(q.get("difficulty") or report.target_difficulty),
            source_pages=list(q.get("source_pages") or []),
        )
        for idx, q in enumerate(report.questions)
    ]

    return PracticeGenerateResponse(
        session_id=session_id,
        concept_id=report.concept_id,
        concept_name=report.concept_name,
        gap_status=report.gap_status,
        target_difficulty=report.target_difficulty,
        status=report.status,
        requested_count=report.requested_count,
        generated_count=report.generated_count,
        questions=public_qs,
        warnings=report.warnings,
        model_used=report.model_used,
    )


@router.post(
    "/{session_id}/submit",
    response_model=PracticeResultResponse,
    summary="Submit answers for a generated practice session",
)
def submit_practice(
    session_id: int,
    payload: PracticeSubmitRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> PracticeResultResponse:
    """Evaluate a pending practice session strictly against server-stored answer keys."""
    existing_any = get_practice_session(session_id, db_path=db_path)
    if existing_any is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Practice session {session_id} was not found.",
        )
    if int(existing_any["student_id"]) != ctx.student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own this practice session.",
        )

    try:
        res = submit_practice_session_by_id(
            session_id,
            ctx.student_id,
            payload.answers,
            update_performance=payload.update_performance,
            db_path=db_path,
        )
    except DuplicateRecordError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc

    return PracticeResultResponse(
        session_id=int(res.session_id or session_id),
        student_id=res.student_id,
        concept_id=res.concept_id,
        concept_name=res.concept_name,
        total_questions=res.total_questions,
        correct_answers=res.correct_answers,
        incorrect_answers=res.incorrect_answers,
        accuracy=res.accuracy,
        feedback=[
            PracticeQuestionFeedbackResponse(**fb.model_dump()) for fb in res.feedback
        ],
    )


@router.get(
    "/history",
    response_model=list[PracticeHistoryItem],
    summary="List completed practice sessions for the authenticated student",
)
def get_practice_history(
    concept_id: Optional[int] = None,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> list[PracticeHistoryItem]:
    """List submitted practice sessions strictly owned by the caller."""
    if concept_id is not None:
        require_owned_concept(concept_id, ctx.student_id, db_path=db_path)
    sessions = get_student_practice_sessions(
        ctx.student_id,
        concept_id=concept_id,
        include_pending=False,
        db_path=db_path,
    )
    return [
        PracticeHistoryItem(
            id=int(s["id"]),
            student_id=int(s["student_id"]),
            concept_id=int(s["concept_id"]),
            concept_name=str(s.get("concept_name") or ""),
            total_questions=int(s["total_questions"]),
            correct_answers=int(s["correct_answers"]),
            accuracy=float(s["accuracy"]),
            status=str(s.get("status") or "submitted"),
            difficulty=str(s.get("difficulty") or "intermediate"),
            created_at=str(s["created_at"]),
            submitted_at=s.get("submitted_at"),
        )
        for s in sessions
    ]
