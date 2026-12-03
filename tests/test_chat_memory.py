"""Automated tests for modules/chat_memory.py and persistent SQLite chat tables."""

from __future__ import annotations

from pathlib import Path
import pytest

from database.db import DatabaseValidationError, init_db
from database.operations import create_student, save_chat_turn_atomic
from modules.chat_memory import (
    ChatMemoryError,
    SourceReference,
    clear_conversation,
    get_bounded_conversation_history,
    list_conversations,
    load_conversation,
    record_chat_exchange,
    record_message,
    rename_conversation,
    start_conversation,
)
from utils.logger import setup_logging


def test_conversation_lifecycle_persistence_and_clearing(tmp_path: Path) -> None:
    db_file = tmp_path / "chat_mem.db"
    init_db(db_file)
    student = create_student("Bob", db_path=db_file)

    conv = start_conversation(student["id"], title="New Conversation", db_path=db_file)
    assert conv.title == "New Conversation"
    assert conv.status == "active"

    ref = SourceReference(
        document_id=1,
        document_name="notes.pdf",
        chunk_id="doc1_c0",
        start_page=2,
        end_page=2,
        page_label="Page 2",
        excerpt="Binary Search runs in O(log n) steps.",
    )
    u_msg, a_msg = record_chat_exchange(
        conv.id,
        student["id"],
        "Explain Binary Search",
        "Binary Search halves a sorted list each step.",
        source_references=[ref],
        assistant_metadata={"explanation_style": "Step-by-Step"},
        auto_title="Explain Binary Search",
        db_path=db_file,
    )
    assert u_msg.role == "user"
    assert a_msg.role == "assistant"
    assert len(a_msg.source_references) == 1
    assert a_msg.source_references[0].page_label == "Page 2"

    loaded = load_conversation(conv.id, student["id"], db_path=db_file)
    assert loaded.title == "Explain Binary Search"
    assert len(loaded.messages) == 2

    renamed = rename_conversation(conv.id, student["id"], "Algorithms Chat", db_path=db_file)
    assert renamed["title"] == "Algorithms Chat"

    listed = list_conversations(student["id"], db_path=db_file)
    assert len(listed) == 1
    assert listed[0]["message_count"] == 2

    # Clear messages but keep conversation header
    clear_conversation(conv.id, student["id"], delete_conversation=False, db_path=db_file)
    after_clear = load_conversation(conv.id, student["id"], db_path=db_file)
    assert after_clear.messages == []

    # Re-add message then delete conversation with cascade
    record_message(conv.id, student["id"], "user", "Follow up", db_path=db_file)
    clear_conversation(conv.id, student["id"], delete_conversation=True, db_path=db_file)
    with pytest.raises(ChatMemoryError):
        load_conversation(conv.id, student["id"], db_path=db_file)


def test_bounded_history_and_cross_student_isolation(tmp_path: Path) -> None:
    db_file = tmp_path / "chat_bounds.db"
    init_db(db_file)
    s1 = create_student("Student A", db_path=db_file)
    s2 = create_student("Student B", db_path=db_file)

    conv = start_conversation(s1["id"], title="Bounded Study", db_path=db_file)
    for i in range(6):
        record_chat_exchange(
            conv.id,
            s1["id"],
            f"Question {i}: " + ("detail " * 20),
            f"Answer {i}: " + ("explanation " * 25),
            db_path=db_file,
        )

    bounded = get_bounded_conversation_history(
        conv.id, s1["id"], max_messages=4, max_chars=1500, db_path=db_file
    )
    assert 1 <= len(bounded) <= 4
    # Must preserve chronological order ending at Answer 5
    assert "Answer 5" in bounded[-1]["content"]

    # Cross-student isolation: Student B cannot load, rename, append, or clear Student A's chat
    with pytest.raises(ChatMemoryError):
        load_conversation(conv.id, s2["id"], db_path=db_file)
    with pytest.raises(ChatMemoryError):
        rename_conversation(conv.id, s2["id"], "Hijacked", db_path=db_file)
    with pytest.raises(ChatMemoryError):
        record_message(conv.id, s2["id"], "user", "Unauthorized", db_path=db_file)
    with pytest.raises(ChatMemoryError):
        clear_conversation(conv.id, s2["id"], delete_conversation=True, db_path=db_file)
    with pytest.raises(ChatMemoryError):
        load_conversation(99999, s1["id"], db_path=db_file)


def test_atomic_turn_rollback_and_no_private_message_logging(
    tmp_path: Path, caplog: pytest.LogCaptureFixture
) -> None:
    db_file = tmp_path / "rollback.db"
    log_dir = tmp_path / "logs"
    init_db(db_file)
    setup_logging(log_dir=log_dir)

    s1 = create_student("Rollback Student", db_path=db_file)
    conv = start_conversation(s1["id"], title="Tx Check", db_path=db_file)

    # Empty assistant_content fails validation -> user_content must roll back atomically!
    with pytest.raises(DatabaseValidationError):
        save_chat_turn_atomic(
            conv.id,
            s1["id"],
            "Valid question should rollback",
            "   ",
            db_path=db_file,
        )
    loaded = load_conversation(conv.id, s1["id"], db_path=db_file)
    assert loaded.messages == []

    secret_phrase = "SUPER_PRIVATE_STUDENT_CONFESSION_XYZ987"
    record_message(conv.id, s1["id"], "user", secret_phrase, db_path=db_file)
    assert secret_phrase not in caplog.text
    log_file = log_dir / "conceptbridge.log"
    if log_file.exists():
        assert secret_phrase not in log_file.read_text(encoding="utf-8")
