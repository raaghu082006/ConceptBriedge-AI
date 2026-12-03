"""Conversational Learning Assistant API schemas."""

from __future__ import annotations

from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from modules.chat_memory import SourceReference


class ConversationCreateRequest(BaseModel):
    title: str = Field(default="New Conversation", min_length=1, max_length=160)
    document_id: Optional[int] = Field(default=None, gt=0)


class ConversationRenameRequest(BaseModel):
    title: str = Field(min_length=1, max_length=160)


class ConversationMessageRequest(BaseModel):
    question: str = Field(min_length=1, max_length=2000)
    document_id: Optional[int] = Field(default=None, gt=0)
    explanation_style: Literal[
        "Beginner",
        "Simple",
        "Detailed",
        "Step-by-Step",
        "Real-World Example",
    ] = "Step-by-Step"
    top_k: int = Field(default=5, ge=1, le=10)


class ConversationSummary(BaseModel):
    id: int
    student_id: int
    document_id: Optional[int] = None
    title: str
    status: str
    message_count: int = 0
    created_at: str
    updated_at: str


class ChatMessagePublic(BaseModel):
    id: int
    conversation_id: int
    role: str
    content: str
    source_references: list[SourceReference] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ConversationDetailResponse(BaseModel):
    id: int
    student_id: int
    document_id: Optional[int] = None
    title: str
    status: str
    created_at: str
    updated_at: str
    messages: list[ChatMessagePublic] = Field(default_factory=list)


class AssistantTurnResponse(BaseModel):
    conversation_id: int
    user_message_id: int
    assistant_message_id: int
    question: str
    answer: str
    explanation_style: str
    insufficient_evidence: bool
    source_references: list[SourceReference] = Field(default_factory=list)
    follow_up_suggestions: list[str] = Field(default_factory=list)
    matched_concepts: list[str] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
    model_used: str
