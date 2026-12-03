"""Study Planner API schemas."""

from __future__ import annotations

from datetime import date
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field


class StudyPlanGenerateRequest(BaseModel):
    daily_minutes: int = Field(default=30, ge=10, le=240)
    duration_days: int = Field(default=7, ge=1, le=60)
    intensity: Literal["Light", "Balanced", "Intensive"] = "Balanced"
    preferred_days: list[str] = Field(default_factory=list)
    start_date: Optional[date] = None
    use_ai_personalization: bool = False
    title: Optional[str] = Field(default=None, max_length=160)


class StudyPlanActivityUpdateRequest(BaseModel):
    completion_status: Literal["pending", "in_progress", "completed", "skipped"]


class StudyPlanActivityResponse(BaseModel):
    id: int
    study_plan_id: int
    concept_id: Optional[int] = None
    concept_name: Optional[str] = None
    activity_title: str
    activity_type: str
    description: Optional[str] = None
    priority: str
    estimated_minutes: int
    scheduled_date: Optional[str] = None
    day_index: Optional[int] = None
    sort_order: int = 0
    recommended_resource: Optional[str] = None
    recommendation_reason: Optional[str] = None
    completion_status: str
    created_at: str
    completed_at: Optional[str] = None


class StudyPlanDetailResponse(BaseModel):
    id: int
    student_id: int
    title: str
    description: Optional[str] = None
    status: str
    daily_minutes: int
    duration_days: int
    intensity: str
    preferred_days: list[str] = Field(default_factory=list)
    start_date: Optional[str] = None
    end_date: Optional[str] = None
    is_starter_plan: bool = False
    ai_guidance: Optional[str] = None
    total_activities: int = 0
    completed_activities: int = 0
    pending_activities: int = 0
    completion_percentage: float = 0.0
    total_minutes: int = 0
    completed_minutes: int = 0
    created_at: str
    updated_at: str
    activities: list[StudyPlanActivityResponse] = Field(default_factory=list)


class StudyPlanGeneratedResponse(BaseModel):
    plan: StudyPlanDetailResponse
    ai_personalized: bool = False
    ai_fallback_note: Optional[str] = None
    concept_priorities: list[dict[str, Any]] = Field(default_factory=list)
