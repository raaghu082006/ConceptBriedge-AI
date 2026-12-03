"""Study Planner generation, retrieval, activity update, and deletion routes."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    AuthenticatedContext,
    get_ai_engine,
    get_current_auth_context,
    get_db_path,
    require_active_subscription,
    require_owned_study_plan,
)
from api.schemas.common import APIMessageResponse
from api.schemas.study_plans import (
    StudyPlanActivityResponse,
    StudyPlanActivityUpdateRequest,
    StudyPlanDetailResponse,
    StudyPlanGenerateRequest,
    StudyPlanGeneratedResponse,
)
from database.operations import (
    delete_study_plan,
    get_student_study_plans,
    get_study_plan,
    update_activity_status,
)
from modules.ai_engine import GeminiAIEngine
from modules.study_planner import (
    NoConceptsForPlanError,
    StudyPlanRequest,
    generate_and_save_study_plan,
)

router = APIRouter(prefix="/api/study-plans", tags=["Study Planner"])


def _plan_dict_to_schema(plan: dict) -> StudyPlanDetailResponse:
    return StudyPlanDetailResponse(
        id=int(plan["id"]),
        student_id=int(plan["student_id"]),
        title=str(plan["title"]),
        description=plan.get("description"),
        status=str(plan.get("status") or "active"),
        daily_minutes=int(plan.get("daily_minutes") or 30),
        duration_days=int(plan.get("duration_days") or 7),
        intensity=str(plan.get("intensity") or "Balanced"),
        preferred_days=list(plan.get("preferred_days") or []),
        start_date=plan.get("start_date"),
        end_date=plan.get("end_date"),
        is_starter_plan=bool(plan.get("is_starter_plan", False)),
        ai_guidance=plan.get("ai_guidance"),
        total_activities=int(plan.get("total_activities") or 0),
        completed_activities=int(plan.get("completed_activities") or 0),
        pending_activities=int(plan.get("pending_activities") or 0),
        completion_percentage=float(plan.get("completion_percentage") or 0.0),
        total_minutes=int(plan.get("total_minutes") or 0),
        completed_minutes=int(plan.get("completed_minutes") or 0),
        created_at=str(plan["created_at"]),
        updated_at=str(plan["updated_at"]),
        activities=[StudyPlanActivityResponse(**a) for a in plan.get("activities") or []],
    )


@router.post(
    "/generate",
    response_model=StudyPlanGeneratedResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Generate and persist a personalized study plan for the authenticated student",
)
def generate_study_plan_endpoint(
    payload: StudyPlanGenerateRequest,
    ctx: AuthenticatedContext = Depends(require_active_subscription),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> StudyPlanGeneratedResponse:
    """Build deterministic prioritized study plan (with optional safe Gemini wording polish)."""
    req = StudyPlanRequest(
        student_id=ctx.student_id,
        daily_minutes=payload.daily_minutes,
        duration_days=payload.duration_days,
        intensity=payload.intensity,
        preferred_days=payload.preferred_days,
        start_date=payload.start_date,
        use_ai_personalization=payload.use_ai_personalization,
        title=payload.title,
    )
    try:
        generated = generate_and_save_study_plan(
            req,
            archive_previous_active=True,
            db_path=db_path,
            ai_engine=ai_engine if payload.use_ai_personalization else None,
        )
    except NoConceptsForPlanError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

    assert generated.plan_id is not None
    stored = get_study_plan(study_plan_id=generated.plan_id, db_path=db_path)
    assert stored is not None
    return StudyPlanGeneratedResponse(
        plan=_plan_dict_to_schema(stored),
        ai_personalized=generated.ai_personalized,
        ai_fallback_note=generated.ai_fallback_note,
        concept_priorities=[p.model_dump() for p in generated.concept_priorities],
    )


@router.get(
    "",
    response_model=list[StudyPlanDetailResponse],
    summary="List study plans owned by the authenticated student",
)
def list_study_plans(
    include_archived: bool = True,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> list[StudyPlanDetailResponse]:
    """List active and archived study plans owned strictly by the caller."""
    plans = get_student_study_plans(
        ctx.student_id, include_archived=include_archived, db_path=db_path
    )
    return [_plan_dict_to_schema(p) for p in plans]


@router.get(
    "/{plan_id}",
    response_model=StudyPlanDetailResponse,
    summary="Get a specific owned study plan",
)
def get_study_plan_detail(
    plan_id: int,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> StudyPlanDetailResponse:
    """Retrieve a study plan strictly verified against student ownership."""
    plan = require_owned_study_plan(plan_id, ctx.student_id, db_path=db_path)
    return _plan_dict_to_schema(plan)


@router.patch(
    "/{plan_id}/activities/{activity_id}",
    response_model=StudyPlanDetailResponse,
    summary="Update completion status for an activity inside an owned study plan",
)
def update_study_plan_activity(
    plan_id: int,
    activity_id: int,
    payload: StudyPlanActivityUpdateRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> StudyPlanDetailResponse:
    """Mark an activity pending/in_progress/completed/skipped and return updated plan metrics."""
    plan = require_owned_study_plan(plan_id, ctx.student_id, db_path=db_path)
    belongs = any(int(a["id"]) == activity_id for a in plan.get("activities") or [])
    if not belongs:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Activity {activity_id} was not found in study plan {plan_id}.",
        )
    update_activity_status(activity_id, payload.completion_status, db_path=db_path)
    updated_plan = get_study_plan(study_plan_id=plan_id, db_path=db_path)
    assert updated_plan is not None
    return _plan_dict_to_schema(updated_plan)


@router.delete(
    "/{plan_id}",
    response_model=APIMessageResponse,
    summary="Delete an owned study plan",
)
def delete_owned_study_plan(
    plan_id: int,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> APIMessageResponse:
    """Delete a study plan strictly owned by the authenticated student."""
    require_owned_study_plan(plan_id, ctx.student_id, db_path=db_path)
    delete_study_plan(plan_id, ctx.student_id, db_path=db_path)
    return APIMessageResponse(message=f"Study plan {plan_id} deleted successfully.")
