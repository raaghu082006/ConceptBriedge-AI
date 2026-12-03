"""Dashboard and Advanced Learning Analytics API schemas."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel, Field

from modules.learning_analytics import (
    ConceptMasteryDetail,
    DailyActivityPoint,
    LearningAnalyticsOverview,
    LearningInsightsSummary,
    StudyPlanEffectiveness,
    TrendPoint,
)


class DashboardOverviewResponse(BaseModel):
    student_id: int
    student_name: str
    document_count: int
    concept_count: int
    embedded_chunks_count: int
    total_chunks_count: int
    active_conversations_count: int
    total_quizzes_attempted: int
    diagnostic_quiz_accuracy: Optional[float] = None
    total_practice_sessions: int
    practice_accuracy: Optional[float] = None
    study_plan_completion_pct: Optional[float] = None
    strong_concepts_count: int
    weak_concepts_count: int
    knowledge_gaps: list[ConceptMasteryDetail] = Field(default_factory=list)
    recent_recommendations: list[dict] = Field(default_factory=list)


class AnalyticsOverviewResponse(BaseModel):
    date_range: str
    overview: LearningAnalyticsOverview
    insights: LearningInsightsSummary


class AnalyticsTrendsResponse(BaseModel):
    date_range: str
    quiz_accuracy_trend: list[TrendPoint] = Field(default_factory=list)
    practice_accuracy_trend: list[TrendPoint] = Field(default_factory=list)
    learning_activity_trend: list[DailyActivityPoint] = Field(default_factory=list)
    study_plan_completion_trend: list[TrendPoint] = Field(default_factory=list)


class AnalyticsConceptsResponse(BaseModel):
    date_range: str
    concepts: list[ConceptMasteryDetail] = Field(default_factory=list)


class AnalyticsStudyPlansResponse(BaseModel):
    date_range: str
    effectiveness: StudyPlanEffectiveness
