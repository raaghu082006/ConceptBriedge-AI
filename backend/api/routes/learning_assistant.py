"""Conversational Learning Assistant routes with strict student ownership and citations."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    AuthenticatedContext,
    get_ai_engine,
    get_current_auth_context,
    get_db_path,
    require_active_subscription,
    require_owned_document,
)
from api.schemas.chat import (
    AssistantTurnResponse,
    ChatMessagePublic,
    ConversationCreateRequest,
    ConversationDetailResponse,
    ConversationMessageRequest,
    ConversationRenameRequest,
    ConversationSummary,
)
from api.schemas.common import APIMessageResponse
from database.db import get_db_connection
from modules.ai_engine import GeminiAIEngine
from modules.chat_memory import (
    ChatMemoryError,
    clear_conversation,
    list_conversations,
    load_conversation,
    rename_conversation,
    start_conversation,
)
from modules.learning_assistant import (
    AssistantRequest,
    ask_learning_assistant,
)

router = APIRouter(prefix="/api/chat", tags=["Learning Assistant"])


def _check_conversation_access_or_403(
    conversation_id: int, student_id: int, db_path: Path
) -> None:
    """Differentiate missing (404) vs cross-student forbidden (403) conversation IDOR attempts."""
    with get_db_connection(db_path) as conn:
        row = conn.execute(
            "SELECT student_id FROM chat_conversations WHERE id = ?;", (conversation_id,)
        ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Conversation {conversation_id} was not found.",
        )
    if int(row["student_id"]) != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own this conversation.",
        )


@router.post(
    "/conversations",
    response_model=ConversationDetailResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a new Learning Assistant conversation",
)
def create_conversation(
    payload: ConversationCreateRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> ConversationDetailResponse:
    """Start a conversation owned by the authenticated student."""
    if payload.document_id is not None:
        require_owned_document(payload.document_id, ctx.student_id, db_path=db_path)
    conv = start_conversation(
        ctx.student_id,
        title=payload.title,
        document_id=payload.document_id,
        db_path=db_path,
    )
    return ConversationDetailResponse(**conv.model_dump())


@router.get(
    "/conversations",
    response_model=list[ConversationSummary],
    summary="List Learning Assistant conversations for the authenticated student",
)
def get_conversations_list(
    include_archived: bool = False,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> list[ConversationSummary]:
    """List conversations belonging strictly to the caller."""
    items = list_conversations(
        ctx.student_id, include_archived=include_archived, db_path=db_path
    )
    return [ConversationSummary(**c) for c in items]


@router.get(
    "/conversations/{conversation_id}",
    response_model=ConversationDetailResponse,
    summary="Retrieve conversation messages and source references",
)
def get_conversation_detail(
    conversation_id: int,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> ConversationDetailResponse:
    """Return a conversation with messages strictly verified against student ownership."""
    _check_conversation_access_or_403(conversation_id, ctx.student_id, db_path)
    conv = load_conversation(conversation_id, ctx.student_id, db_path=db_path)
    return ConversationDetailResponse(
        id=conv.id,
        student_id=conv.student_id,
        document_id=conv.document_id,
        title=conv.title,
        status=conv.status,
        created_at=conv.created_at,
        updated_at=conv.updated_at,
        messages=[ChatMessagePublic(**m.model_dump()) for m in conv.messages],
    )


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AssistantTurnResponse,
    summary="Ask a question inside an owned conversation",
)
def send_chat_message(
    conversation_id: int,
    payload: ConversationMessageRequest,
    ctx: AuthenticatedContext = Depends(require_active_subscription),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> AssistantTurnResponse:
    """Answer a question using hybrid document retrieval, verified citations, and personalized style."""
    _check_conversation_access_or_403(conversation_id, ctx.student_id, db_path)
    if payload.document_id is not None:
        require_owned_document(payload.document_id, ctx.student_id, db_path=db_path)

    req = AssistantRequest(
        student_id=ctx.student_id,
        question=payload.question,
        conversation_id=conversation_id,
        document_id=payload.document_id,
        explanation_style=payload.explanation_style,
        top_k=payload.top_k,
    )
    reply = ask_learning_assistant(
        req,
        ai_engine=ai_engine,
        db_path=db_path,
    )
    return AssistantTurnResponse(**reply.model_dump())


@router.patch(
    "/conversations/{conversation_id}",
    response_model=ConversationSummary,
    summary="Rename an owned conversation",
)
def rename_owned_conversation(
    conversation_id: int,
    payload: ConversationRenameRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> ConversationSummary:
    """Rename a conversation strictly owned by the authenticated student."""
    _check_conversation_access_or_403(conversation_id, ctx.student_id, db_path)
    updated = rename_conversation(
        conversation_id, ctx.student_id, payload.title, db_path=db_path
    )
    return ConversationSummary(**updated)


@router.delete(
    "/conversations/{conversation_id}",
    response_model=APIMessageResponse,
    summary="Clear messages or delete an owned conversation",
)
def delete_owned_conversation(
    conversation_id: int,
    clear_only: bool = False,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> APIMessageResponse:
    """Delete a conversation (cascading messages) or clear messages only."""
    _check_conversation_access_or_403(conversation_id, ctx.student_id, db_path)
    clear_conversation(
        conversation_id,
        ctx.student_id,
        delete_conversation=not clear_only,
        db_path=db_path,
    )
    msg = (
        f"Cleared messages in conversation {conversation_id}."
        if clear_only
        else f"Deleted conversation {conversation_id}."
    )
    return APIMessageResponse(message=msg)
