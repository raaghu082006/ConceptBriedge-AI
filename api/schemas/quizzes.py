"""Quiz and targeted practice API schemas (answer keys strictly omitted before submission)."""

from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, Field


class QuizGenerateRequest(BaseModel):
    document_id: int = Field(gt=0)
    question_count: Literal[5, 10, 15] = 5
    difficulty: Literal["Beginner", "Intermediate", "Advanced", "Mixed"] = "Mixed"
    title: Optional[str] = Field(default=None, max_length=160)


class QuizQuestionPublic(BaseModel):
    """Public quiz question sent to frontend BEFORE submission (never exposes correct_answer)."""

    id: int
    concept_id: Optional[int] = None
    concept_name: Optional[str] = None
    question_text: str
    question_type: str = "mcq"
    options: list[str]
    difficulty: str
    source_pages: list[int] = Field(default_factory=list)


class QuizSummary(BaseModel):
    id: int
    student_id: int
    document_id: Optional[int] = None
    title: str
    difficulty: str
    total_questions: int
    status: str
    created_at: str


class QuizDetailPublic(QuizSummary):
    questions: list[QuizQuestionPublic] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)


class QuizSubmitRequest(BaseModel):
    answers: dict[int, str]
    attempt_id: Optional[int] = Field(default=None, gt=0)
    allow_retake: bool = False


class QuestionFeedbackResponse(BaseModel):
    question_id: int
    question_text: str
    options: list[str]
    selected_answer: str
    correct_answer: str
    is_correct: bool
    explanation: str
    difficulty: str
    concept_id: Optional[int] = None
    concept_name: str
    source_pages: list[int] = Field(default_factory=list)
    source_evidence: list[str] = Field(default_factory=list)


class ConceptPerformanceSummaryResponse(BaseModel):
    concept_id: Optional[int] = None
    concept_name: str
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    accuracy: float
    needs_revision: bool


class QuizResultsResponse(BaseModel):
    attempt_id: int
    quiz_id: int
    quiz_title: str
    difficulty: str
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    score_percentage: float
    submitted_at: Optional[str] = None
    question_feedback: list[QuestionFeedbackResponse] = Field(default_factory=list)
    concept_performance: list[ConceptPerformanceSummaryResponse] = Field(default_factory=list)
    areas_requiring_revision: list[ConceptPerformanceSummaryResponse] = Field(default_factory=list)


class PracticeGenerateRequest(BaseModel):
    concept_id: int = Field(gt=0)
    question_count: Literal[3, 5, 10] = 5
    target_difficulty: Optional[Literal["Beginner", "Intermediate", "Advanced", "Mixed"]] = None


class PracticeQuestionPublic(BaseModel):
    """Public practice question sent to frontend BEFORE submission (answer keys omitted)."""

    question_index: int
    concept_id: Optional[int] = None
    concept_name: str
    question_text: str
    options: list[str]
    difficulty: str
    source_pages: list[int] = Field(default_factory=list)


class PracticeGenerateResponse(BaseModel):
    session_id: int
    concept_id: int
    concept_name: str
    gap_status: str
    target_difficulty: str
    status: str
    requested_count: int
    generated_count: int
    questions: list[PracticeQuestionPublic] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model_used: Optional[str] = None


class PracticeSubmitRequest(BaseModel):
    answers: dict[int, str]
    update_performance: bool = True


class PracticeQuestionFeedbackResponse(BaseModel):
    question_index: int
    question_text: str
    selected_answer: str
    correct_answer: str
    is_correct: bool
    explanation: str
    source_pages: list[int] = Field(default_factory=list)
    source_evidence: list[str] = Field(default_factory=list)


class PracticeResultResponse(BaseModel):
    session_id: int
    student_id: int
    concept_id: int
    concept_name: str
    total_questions: int
    correct_answers: int
    incorrect_answers: int
    accuracy: float
    feedback: list[PracticeQuestionFeedbackResponse] = Field(default_factory=list)


class PracticeHistoryItem(BaseModel):
    id: int
    student_id: int
    concept_id: int
    concept_name: str
    total_questions: int
    correct_answers: int
    accuracy: float
    status: str
    difficulty: str
    created_at: str
    submitted_at: Optional[str] = None
