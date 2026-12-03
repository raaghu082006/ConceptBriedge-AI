"""Diagnostic quiz generation, retrieval, deterministic submission, and results routes."""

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
    require_owned_document,
    require_owned_quiz,
)
from api.schemas.quizzes import (
    ConceptPerformanceSummaryResponse,
    QuestionFeedbackResponse,
    QuizDetailPublic,
    QuizGenerateRequest,
    QuizQuestionPublic,
    QuizResultsResponse,
    QuizSubmitRequest,
    QuizSummary,
)
from database.db import DuplicateRecordError
from database.operations import (
    create_quiz_attempt,
    get_quiz_attempt,
    get_quiz_with_questions,
    get_student_attempts,
    get_student_quizzes,
)
from modules.ai_engine import GeminiAIEngine
from modules.quiz_evaluator import get_attempt_evaluation_results, submit_quiz_and_evaluate
from modules.quiz_generator import QuizGenerationError, generate_quiz_for_document
from modules.quiz_schemas import QuizGenerationRequest

router = APIRouter(prefix="/api/quizzes", tags=["Quizzes"])


def _to_public_questions(questions: list[dict]) -> list[QuizQuestionPublic]:
    """Strip answer keys and explanations strictly before quiz submission."""
    return [
        QuizQuestionPublic(
            id=int(q["id"]),
            concept_id=q.get("concept_id"),
            concept_name=q.get("concept_name"),
            question_text=str(q["question_text"]),
            question_type=str(q.get("question_type") or "mcq"),
            options=list(q.get("options") or []),
            difficulty=str(q.get("difficulty_label") or q.get("difficulty") or "Intermediate"),
            source_pages=list(q.get("source_pages") or []),
        )
        for q in questions
    ]


def _evaluation_to_response(res) -> QuizResultsResponse:
    return QuizResultsResponse(
        attempt_id=int(res.attempt_id or 0),
        quiz_id=int(res.quiz_id or 0),
        quiz_title=res.quiz_title,
        difficulty=res.difficulty,
        total_questions=res.total_questions,
        correct_answers=res.correct_answers,
        incorrect_answers=res.incorrect_answers,
        score_percentage=res.score_percentage,
        submitted_at=res.submitted_at,
        question_feedback=[QuestionFeedbackResponse(**qf.model_dump()) for qf in res.question_feedback],
        concept_performance=[
            ConceptPerformanceSummaryResponse(**cp.model_dump()) for cp in res.concept_performance
        ],
        areas_requiring_revision=[
            ConceptPerformanceSummaryResponse(**ar.model_dump()) for ar in res.areas_requiring_revision
        ],
    )


@router.post(
    "/generate",
    response_model=QuizDetailPublic,
    status_code=status.HTTP_201_CREATED,
    summary="Generate a diagnostic MCQ quiz from an owned document",
)
def generate_quiz(
    payload: QuizGenerateRequest,
    ctx: AuthenticatedContext = Depends(require_active_subscription),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> QuizDetailPublic:
    """Generate and persist a diagnostic quiz (correct answers omitted from response)."""
    require_owned_document(payload.document_id, ctx.student_id, db_path=db_path)
    req = QuizGenerationRequest(
        document_id=payload.document_id,
        student_id=ctx.student_id,
        question_count=payload.question_count,
        difficulty=payload.difficulty,
        title=payload.title,
    )
    report = generate_quiz_for_document(
        req,
        ai_engine=ai_engine,
        settings=ctx.settings,
        db_path=db_path,
    )
    if report.quiz_id is None:
        raise QuizGenerationError(report.error or "Quiz generation failed to produce questions.")

    stored = get_quiz_with_questions(report.quiz_id, db_path=db_path)
    assert stored is not None
    return QuizDetailPublic(
        id=int(stored["id"]),
        student_id=int(stored["student_id"]),
        document_id=stored.get("document_id"),
        title=str(stored["title"]),
        difficulty=str(stored.get("difficulty_label") or stored.get("difficulty") or "Mixed"),
        total_questions=int(stored["total_questions"]),
        status=str(stored.get("status") or "ready"),
        created_at=str(stored["created_at"]),
        questions=_to_public_questions(stored.get("questions") or []),
        warnings=report.warnings,
    )


@router.get(
    "",
    response_model=list[QuizSummary],
    summary="List diagnostic quizzes owned by the authenticated student",
)
def list_quizzes(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> list[QuizSummary]:
    """List quizzes belonging exclusively to the caller."""
    quizzes = get_student_quizzes(ctx.student_id, db_path=db_path)
    return [
        QuizSummary(
            id=int(q["id"]),
            student_id=int(q["student_id"]),
            document_id=q.get("document_id"),
            title=str(q["title"]),
            difficulty=str(q.get("difficulty_label") or q.get("difficulty") or "Mixed"),
            total_questions=int(q.get("total_questions") or 0),
            status=str(q.get("status") or "ready"),
            created_at=str(q["created_at"]),
        )
        for q in quizzes
    ]


@router.get(
    "/{quiz_id}",
    response_model=QuizDetailPublic,
    summary="Get quiz questions without revealing answers",
)
def get_quiz_detail(
    quiz_id: int,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> QuizDetailPublic:
    """Return an owned quiz with options only (never reveals correct_answer or explanation)."""
    require_owned_quiz(quiz_id, ctx.student_id, db_path=db_path)
    stored = get_quiz_with_questions(quiz_id, db_path=db_path)
    if stored is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Quiz not found.")

    return QuizDetailPublic(
        id=int(stored["id"]),
        student_id=int(stored["student_id"]),
        document_id=stored.get("document_id"),
        title=str(stored["title"]),
        difficulty=str(stored.get("difficulty_label") or stored.get("difficulty") or "Mixed"),
        total_questions=int(stored.get("total_questions") or 0),
        status=str(stored.get("status") or "ready"),
        created_at=str(stored["created_at"]),
        questions=_to_public_questions(stored.get("questions") or []),
        warnings=list(stored.get("warnings") or []),
    )


@router.post(
    "/{quiz_id}/submit",
    response_model=QuizResultsResponse,
    summary="Submit quiz answers for deterministic grading",
)
def submit_quiz(
    quiz_id: int,
    payload: QuizSubmitRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> QuizResultsResponse:
    """Evaluate submitted quiz answers atomically while guarding against duplicate submissions."""
    require_owned_quiz(quiz_id, ctx.student_id, db_path=db_path)

    if payload.attempt_id is not None:
        att = get_quiz_attempt(payload.attempt_id, db_path=db_path)
        if att is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Quiz attempt {payload.attempt_id} was not found.",
            )
        if int(att["student_id"]) != ctx.student_id or int(att["quiz_id"]) != quiz_id:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Access denied: attempt does not belong to this student and quiz.",
            )
        target_attempt_id = int(att["id"])
    else:
        existing_attempts = get_student_attempts(
            ctx.student_id, quiz_id=quiz_id, db_path=db_path
        )
        in_progress = next(
            (a for a in existing_attempts if a.get("status") == "in_progress"), None
        )
        if in_progress is not None:
            target_attempt_id = int(in_progress["id"])
        else:
            already_submitted = any(
                a.get("status") == "submitted" for a in existing_attempts
            )
            if already_submitted and not payload.allow_retake:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Quiz has already been submitted. Duplicate submissions are not allowed without allow_retake=true.",
                )
            created_att = create_quiz_attempt(ctx.student_id, quiz_id, db_path=db_path)
            target_attempt_id = int(created_att["id"])

    try:
        eval_res = submit_quiz_and_evaluate(
            target_attempt_id,
            payload.answers,
            db_path=db_path,
        )
    except DuplicateRecordError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail=str(exc),
        ) from exc

    return _evaluation_to_response(eval_res)


@router.get(
    "/{quiz_id}/results",
    response_model=QuizResultsResponse,
    summary="Retrieve graded results for an owned quiz",
)
def get_quiz_results(
    quiz_id: int,
    attempt_id: Optional[int] = None,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> QuizResultsResponse:
    """Return evaluation breakdown and concept performance for a submitted attempt."""
    require_owned_quiz(quiz_id, ctx.student_id, db_path=db_path)
    attempts = [
        a
        for a in get_student_attempts(ctx.student_id, quiz_id=quiz_id, db_path=db_path)
        if a.get("status") == "submitted"
    ]
    if not attempts:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No submitted attempt found for this quiz.",
        )

    if attempt_id is not None:
        match = next((a for a in attempts if int(a["id"]) == attempt_id), None)
        if match is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Submitted attempt {attempt_id} was not found for this quiz.",
            )
        target_id = int(match["id"])
    else:
        # get_student_attempts returns newest first
        target_id = int(attempts[0]["id"])

    eval_res = get_attempt_evaluation_results(target_id, db_path=db_path)
    return _evaluation_to_response(eval_res)
