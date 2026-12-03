"""Advanced learning analytics and CSV export routes."""

from __future__ import annotations

from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from api.dependencies import (
    AuthenticatedContext,
    get_current_auth_context,
    get_db_path,
)
from api.schemas.analytics import (
    AnalyticsConceptsResponse,
    AnalyticsOverviewResponse,
    AnalyticsStudyPlansResponse,
    AnalyticsTrendsResponse,
)
from modules.learning_analytics import (
    DateRangeOption,
    build_student_learning_analytics,
    export_student_analytics_csv,
)

router = APIRouter(prefix="/api/analytics", tags=["Analytics"])


@router.get(
    "/overview",
    response_model=AnalyticsOverviewResponse,
    summary="Get student analytics overview and deterministic insights",
)
def get_analytics_overview(
    date_range: Literal["7d", "30d", "90d", "all"] = Query("all"),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> AnalyticsOverviewResponse:
    """Return strictly separated diagnostic quiz vs. practice overview metrics and insights."""
    rep = build_student_learning_analytics(
        ctx.student_id,
        date_range=date_range,  # type: ignore[arg-type]
        db_path=db_path,
    )
    return AnalyticsOverviewResponse(
        date_range=rep.date_range,
        overview=rep.overview,
        insights=rep.insights,
    )


@router.get(
    "/trends",
    response_model=AnalyticsTrendsResponse,
    summary="Get time-filtered quiz, practice, activity, and study-plan trends",
)
def get_analytics_trends(
    date_range: Literal["7d", "30d", "90d", "all"] = Query("all"),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> AnalyticsTrendsResponse:
    """Return chronological trends filtered to 7d/30d/90d/all without fabricated points."""
    rep = build_student_learning_analytics(
        ctx.student_id,
        date_range=date_range,  # type: ignore[arg-type]
        db_path=db_path,
    )
    return AnalyticsTrendsResponse(
        date_range=rep.trends.date_range,
        quiz_accuracy_trend=rep.trends.quiz_accuracy_trend,
        practice_accuracy_trend=rep.trends.practice_accuracy_trend,
        learning_activity_trend=rep.trends.learning_activity_trend,
        study_plan_completion_trend=rep.trends.study_plan_completion_trend,
    )


@router.get(
    "/concepts",
    response_model=AnalyticsConceptsResponse,
    summary="Get concept-level mastery analytics",
)
def get_analytics_concepts(
    date_range: Literal["7d", "30d", "90d", "all"] = Query("all"),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> AnalyticsConceptsResponse:
    """Return concept accuracy, trend, classification, attempts, and confidence."""
    rep = build_student_learning_analytics(
        ctx.student_id,
        date_range=date_range,  # type: ignore[arg-type]
        db_path=db_path,
    )
    return AnalyticsConceptsResponse(
        date_range=rep.date_range,
        concepts=rep.concept_mastery,
    )


@router.get(
    "/study-plans",
    response_model=AnalyticsStudyPlansResponse,
    summary="Get study-plan completion and time effectiveness metrics",
)
def get_analytics_study_plans(
    date_range: Literal["7d", "30d", "90d", "all"] = Query("all"),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> AnalyticsStudyPlansResponse:
    """Return completed/pending/delayed activity metrics from stored study plans."""
    rep = build_student_learning_analytics(
        ctx.student_id,
        date_range=date_range,  # type: ignore[arg-type]
        db_path=db_path,
    )
    return AnalyticsStudyPlansResponse(
        date_range=rep.date_range,
        effectiveness=rep.study_plan_effectiveness,
    )


@router.get(
    "/export",
    summary="Export student learning analytics as downloadable CSV",
)
def export_analytics_csv(
    date_range: Literal["7d", "30d", "90d", "all"] = Query("all"),
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> Response:
    """Return UTF-8 CSV analytics report strictly scoped to the authenticated student."""
    rep = build_student_learning_analytics(
        ctx.student_id,
        date_range=date_range,  # type: ignore[arg-type]
        db_path=db_path,
    )
    csv_text = export_student_analytics_csv(rep)
    filename = f"conceptbridge_analytics_student_{ctx.student_id}_{date_range}.csv"
    return Response(
        content=csv_text,
        media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )
