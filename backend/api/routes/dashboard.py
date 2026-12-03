"""Dashboard overview route."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends

from api.dependencies import (
    AuthenticatedContext,
    get_current_auth_context,
    get_db_path,
)
from api.schemas.analytics import DashboardOverviewResponse
from database.operations import get_student_concepts, get_student_documents
from database.subject_ops import get_student_dashboard_metrics
from modules.chat_memory import list_conversations
from modules.document_embeddings import get_embedding_coverage
from modules.learning_analytics import build_student_learning_analytics
from modules.learning_recommender import get_recommendations_for_student

router = APIRouter(prefix="/api/dashboard", tags=["Dashboard"])


@router.get(
    "/overview",
    response_model=DashboardOverviewResponse,
    summary="Get authenticated student's learning overview",
)
def get_dashboard_overview(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> DashboardOverviewResponse:
    """Return document, concept, quiz, practice, study-plan, and gap summaries for the caller."""
    sid = ctx.student_id
    docs = get_student_documents(sid, db_path=db_path)
    concepts = get_student_concepts(sid, db_path=db_path)
    emb_cov = get_embedding_coverage(
        sid, embedding_model=ctx.settings.embedding_model, db_path=db_path
    )
    conversations = list_conversations(sid, include_archived=False, db_path=db_path)
    analytics = build_student_learning_analytics(sid, date_range="all", db_path=db_path)
    recs = get_recommendations_for_student(sid, db_path=db_path)
    ov = analytics.overview

    return DashboardOverviewResponse(
        student_id=sid,
        student_name=ov.student_name,
        document_count=len(docs),
        concept_count=len(concepts),
        embedded_chunks_count=emb_cov["embedded_chunks"],
        total_chunks_count=emb_cov["total_chunks"],
        active_conversations_count=len(conversations),
        total_quizzes_attempted=ov.total_quizzes_attempted,
        diagnostic_quiz_accuracy=ov.diagnostic_quiz_accuracy,
        total_practice_sessions=ov.total_practice_sessions,
        practice_accuracy=ov.practice_accuracy,
        study_plan_completion_pct=ov.study_plan_completion_pct,
        strong_concepts_count=ov.strong_concepts_count,
        weak_concepts_count=ov.needs_revision_count + ov.critical_gaps_count,
        knowledge_gaps=analytics.concept_mastery,
        recent_recommendations=[r.model_dump() for r in recs[:5]],
    )


@router.get(
    "/metrics",
    summary="Get real streak, learning time, weekly activity, recent events, and revision history",
)
def get_dashboard_metrics(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict:
    """Return real DB-computed study streak, learning time, weekly counts, activity feed, and revision history."""
    return get_student_dashboard_metrics(ctx.student_id, db_path=db_path)
