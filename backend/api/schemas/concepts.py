"""Concept retrieval and adaptive explanation API schemas."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class ConceptSummary(BaseModel):
    id: int
    document_id: int
    student_id: int
    concept_name: str
    definition: str = ""
    explanation: str = ""
    importance: str = ""
    difficulty_label: str = "Intermediate"
    key_points: list[str] = Field(default_factory=list)
    examples: list[str] = Field(default_factory=list)
    keywords: list[str] = Field(default_factory=list)
    source_pages: list[int] = Field(default_factory=list)
    related_concepts: list[str] = Field(default_factory=list)
    source_evidence: list[str] = Field(default_factory=list)
    confidence: float = 1.0


class ConceptExplainRequest(BaseModel):
    style: str = Field(default="Simple Explanation", min_length=2, max_length=80)
    target_difficulty: Optional[Literal["Beginner", "Intermediate", "Advanced"]] = None
    language: Optional[str] = None


class ConceptExplainResponse(BaseModel):
    concept_id: int
    concept_name: str
    style: str
    target_difficulty: str
    summary: str
    explanation: str
    step_by_step_points: list[str] = Field(default_factory=list)
    example_or_analogy: str = ""
    key_takeaways: list[str] = Field(default_factory=list)
    source_pages: list[int] = Field(default_factory=list)
    grounded_evidence: list[str] = Field(default_factory=list)
    model_used: str
    warnings: list[str] = Field(default_factory=list)
