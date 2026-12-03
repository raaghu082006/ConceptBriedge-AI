"""Conversation persistence, ownership enforcement, and context-window management."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field

from database.db import DatabaseError, RecordNotFoundError
from database.operations import (
    add_chat_message,
    archive_chat_conversation,
    clear_chat_conversation,
    create_chat_conversation,
    get_chat_conversation,
    get_chat_messages,
    list_student_chat_conversations,
    rename_chat_conversation,
    save_chat_turn_atomic,
)
from utils.logger import log_event, redact_sensitive_data


class ChatMemoryError(Exception):
    """Raised when chat conversation or message operations fail."""


class SourceReference(BaseModel):
    """Validated source citation attached to an assistant message."""

    document_id: int = Field(gt=0)
    document_name: str = Field(min_length=1)
    chunk_id: Optional[str] = None
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    page_label: str = Field(min_length=1)
    excerpt: str = Field(min_length=1, max_length=600)


class ChatMessageRecord(BaseModel):
    """Persisted conversation turn with source citations and metadata."""

    id: int
    conversation_id: int
    role: Literal["user", "assistant", "system"]
    content: str
    source_references: list[SourceReference] = Field(default_factory=list)
    metadata: dict[str, Any] = Field(default_factory=dict)
    created_at: str


class ChatConversationRecord(BaseModel):
    """Persisted conversation header and its loaded messages."""

    id: int
    student_id: int
    document_id: Optional[int] = None
    title: str
    status: Literal["active", "archived"]
    created_at: str
    updated_at: str
    messages: list[ChatMessageRecord] = Field(default_factory=list)


def derive_conversation_title(question: str, *, max_length: int = 60) -> str:
    """Create a clean conversation title from an initial user question."""
    cleaned = " ".join((question or "").strip().split())
    if not cleaned:
        return "New Conversation"
    if len(cleaned) <= max_length:
        return cleaned
    return cleaned[: max_length - 3].rstrip() + "..."


def _to_conversation_record(raw: dict[str, Any]) -> ChatConversationRecord:
    parsed_msgs = []
    for msg in raw.get("messages", []):
        refs = []
        for r in msg.get("source_references", []):
            try:
                refs.append(SourceReference.model_validate(r))
            except Exception:
                continue
        parsed_msgs.append(
            ChatMessageRecord(
                id=int(msg["id"]),
                conversation_id=int(msg["conversation_id"]),
                role=msg["role"],
                content=str(msg["content"]),
                source_references=refs,
                metadata=dict(msg.get("metadata") or {}),
                created_at=str(msg["created_at"]),
            )
        )
    return ChatConversationRecord(
        id=int(raw["id"]),
        student_id=int(raw["student_id"]),
        document_id=raw.get("document_id"),
        title=str(raw["title"]),
        status=raw["status"],
        created_at=str(raw["created_at"]),
        updated_at=str(raw["updated_at"]),
        messages=parsed_msgs,
    )


def start_conversation(
    student_id: int,
    *,
    title: str = "New Conversation",
    document_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> ChatConversationRecord:
    """Create and return a new chat conversation owned by ``student_id``."""
    try:
        created = create_chat_conversation(
            student_id,
            title=title,
            document_id=document_id,
            db_path=db_path,
        )
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc

    log_event(
        f"Created chat_conversation id={created['id']} for student_id={student_id}.",
        logger_name="chat_memory",
    )
    return _to_conversation_record(created)


def load_conversation(
    conversation_id: int,
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> ChatConversationRecord:
    """Load a conversation and verify student ownership."""
    try:
        conv = get_chat_conversation(
            conversation_id,
            student_id=student_id,
            include_messages=True,
            db_path=db_path,
        )
    except DatabaseError as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc

    if conv is None:
        raise ChatMemoryError(
            f"Conversation {conversation_id} was not found for student {student_id}."
        )
    return _to_conversation_record(conv)


def list_conversations(
    student_id: int,
    *,
    include_archived: bool = False,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """List conversations belonging to ``student_id``."""
    try:
        return list_student_chat_conversations(
            student_id, include_archived=include_archived, db_path=db_path
        )
    except DatabaseError as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc


def rename_conversation(
    conversation_id: int,
    student_id: int,
    new_title: str,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Rename a student's conversation cleanly."""
    try:
        updated = rename_chat_conversation(
            conversation_id, student_id, new_title, db_path=db_path
        )
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc
    log_event(
        f"Renamed chat_conversation id={conversation_id} for student_id={student_id}.",
        logger_name="chat_memory",
    )
    return updated


def record_message(
    conversation_id: int,
    student_id: int,
    role: Literal["user", "assistant", "system"],
    content: str,
    *,
    source_references: Optional[list[SourceReference | dict[str, Any]]] = None,
    metadata: Optional[dict[str, Any]] = None,
    db_path: Optional[Path | str] = None,
) -> ChatMessageRecord:
    """Persist a single chat message with optional validated citations."""
    serialized_refs: list[dict[str, Any]] = []
    for ref in source_references or []:
        if isinstance(ref, SourceReference):
            serialized_refs.append(ref.model_dump())
        else:
            serialized_refs.append(SourceReference.model_validate(ref).model_dump())

    try:
        saved = add_chat_message(
            conversation_id,
            student_id,
            role,
            content,
            source_references=serialized_refs,
            metadata=metadata,
            db_path=db_path,
        )
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc

    log_event(
        f"Persisted role={role} message id={saved['id']} in conversation_id={conversation_id}.",
        logger_name="chat_memory",
    )
    return ChatMessageRecord(
        id=int(saved["id"]),
        conversation_id=int(saved["conversation_id"]),
        role=saved["role"],
        content=str(saved["content"]),
        source_references=[SourceReference.model_validate(r) for r in saved["source_references"]],
        metadata=dict(saved.get("metadata") or {}),
        created_at=str(saved["created_at"]),
    )


def record_chat_exchange(
    conversation_id: int,
    student_id: int,
    question: str,
    answer: str,
    *,
    source_references: Optional[list[SourceReference | dict[str, Any]]] = None,
    assistant_metadata: Optional[dict[str, Any]] = None,
    user_metadata: Optional[dict[str, Any]] = None,
    auto_title: Optional[str] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[ChatMessageRecord, ChatMessageRecord]:
    """Atomically persist both user question and assistant response."""
    serialized_refs: list[dict[str, Any]] = []
    for ref in source_references or []:
        if isinstance(ref, SourceReference):
            serialized_refs.append(ref.model_dump())
        else:
            serialized_refs.append(SourceReference.model_validate(ref).model_dump())

    try:
        u_saved, a_saved = save_chat_turn_atomic(
            conversation_id,
            student_id,
            question,
            answer,
            assistant_source_references=serialized_refs,
            assistant_metadata=assistant_metadata,
            user_metadata=user_metadata,
            auto_title=auto_title,
            db_path=db_path,
        )
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc

    log_event(
        f"Saved chat turn (msg_ids={u_saved['id']},{a_saved['id']}) for conversation_id={conversation_id}.",
        logger_name="chat_memory",
    )
    u_rec = ChatMessageRecord(
        id=int(u_saved["id"]),
        conversation_id=int(u_saved["conversation_id"]),
        role="user",
        content=str(u_saved["content"]),
        source_references=[],
        metadata=dict(u_saved.get("metadata") or {}),
        created_at=str(u_saved["created_at"]),
    )
    a_rec = ChatMessageRecord(
        id=int(a_saved["id"]),
        conversation_id=int(a_saved["conversation_id"]),
        role="assistant",
        content=str(a_saved["content"]),
        source_references=[SourceReference.model_validate(r) for r in a_saved["source_references"]],
        metadata=dict(a_saved.get("metadata") or {}),
        created_at=str(a_saved["created_at"]),
    )
    return u_rec, a_rec


def clear_conversation(
    conversation_id: int,
    student_id: int,
    *,
    delete_conversation: bool = False,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Clear conversation messages or delete the conversation consistently."""
    try:
        res = clear_chat_conversation(
            conversation_id,
            student_id,
            delete_conversation=delete_conversation,
            db_path=db_path,
        )
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc
    log_event(
        f"Cleared conversation_id={conversation_id} (deleted={delete_conversation}) for student_id={student_id}.",
        logger_name="chat_memory",
    )
    return res


def archive_conversation(
    conversation_id: int,
    student_id: int,
    *,
    db_path: Optional[Path | str] = None,
) -> dict[str, Any]:
    """Archive a conversation non-destructively."""
    try:
        return archive_chat_conversation(conversation_id, student_id, db_path=db_path)
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc


def get_bounded_conversation_history(
    conversation_id: int,
    student_id: int,
    *,
    max_messages: int = 8,
    max_chars: int = 3200,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Return bounded chronological recent conversation turns for Gemini context injection."""
    if max_messages <= 0 or max_chars <= 0:
        raise ChatMemoryError("max_messages and max_chars must be positive integers.")

    try:
        raw_messages = get_chat_messages(
            conversation_id,
            student_id=student_id,
            limit=max_messages * 2,
            db_path=db_path,
        )
    except (DatabaseError, RecordNotFoundError) as exc:
        raise ChatMemoryError(redact_sensitive_data(str(exc))) from exc

    selected_reversed: list[dict[str, Any]] = []
    total_chars = 0
    for msg in reversed(raw_messages):
        if len(selected_reversed) >= max_messages:
            break
        text = str(msg["content"])
        if len(text) > 900:
            text = text[:897].rstrip() + "..."
        refs_summary = [
            {
                "document_name": r.get("document_name"),
                "page_label": r.get("page_label"),
            }
            for r in (msg.get("source_references") or [])
            if isinstance(r, dict)
        ]
        projected = total_chars + len(text)
        if selected_reversed and projected > max_chars:
            break
        total_chars = projected
        selected_reversed.append(
            {
                "role": msg["role"],
                "content": text,
                "cited_sources": refs_summary,
            }
        )

    return list(reversed(selected_reversed))
