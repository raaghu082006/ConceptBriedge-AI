"""Grounded AI Tutor route integrating Phase 8/9 Learning Assistant with React subjects."""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from api.dependencies import (
    AuthenticatedContext,
    get_ai_engine,
    get_db_path,
    require_active_subscription,
    require_owned_subject,
)
from database.db import transaction
from database.subject_ops import (
    get_or_create_subject_conversation_id,
    get_subject_document_chunks_map,
    get_subject_for_student,
    save_subject_tutor_turn,
)
from modules.ai_engine import GeminiAIEngine
from modules.learning_assistant import (
    AssistantRequest,
    LearningAssistantError,
    ask_learning_assistant,
)
from utils.language_helper import get_language_instruction, resolve_language

router = APIRouter(tags=["AI Tutor"])

_MODE_TO_STYLE = {
    "explain": "Simple",
    "practice": "Real-World Example",
    "derivation": "Step-by-Step",
    "revision": "Beginner",
}


class TutorRequest(BaseModel):
    subjectId: Optional[str] = None
    subjectName: str = ""
    category: str = "Independent Learning"
    level: str = "Undergraduate"
    pedagogyFocus: str = ""
    mode: str = "explain"
    conceptId: Optional[str] = None
    conceptName: Optional[str] = None
    conceptSummary: Optional[str] = None
    materialsSummary: Optional[str] = None
    gapsSummary: Optional[str] = None
    language: Optional[str] = None
    history: list[dict[str, Any]] = Field(default_factory=list)
    message: str = Field(min_length=1, max_length=4000)


def _utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


@router.post("/api/tutor", summary="Ask the document-grounded AI Tutor and persist history")
def post_tutor_message(
    payload: TutorRequest,
    ctx: AuthenticatedContext = Depends(require_active_subscription),
    db_path: Path = Depends(get_db_path),
    ai_engine: GeminiAIEngine = Depends(get_ai_engine),
) -> dict[str, Any]:
    clean_message = payload.message.strip()
    if not clean_message:
        raise HTTPException(status_code=400, detail="A non-empty message is required.")

    safe_mode = (
        payload.mode
        if payload.mode in {"explain", "practice", "derivation", "revision"}
        else "explain"
    )
    style = _MODE_TO_STYLE.get(safe_mode, "Simple")

    sid: Optional[int] = None
    subject_record: Optional[dict[str, Any]] = None
    if payload.subjectId:
        sid = require_owned_subject(payload.subjectId, ctx.student_id, db_path=db_path)
        subject_record = get_subject_for_student(ctx.student_id, sid, db_path=db_path)

    resolved_subject_name = (
        subject_record["name"] if subject_record else payload.subjectName.strip()
    )
    if not resolved_subject_name:
        raise HTTPException(status_code=400, detail="subjectId or subjectName is required.")

    concept_int_id: Optional[int] = None
    if payload.conceptId:
        try:
            concept_int_id = int(payload.conceptId)
        except (TypeError, ValueError):
            concept_int_id = None

    # Use Phase 8/9 Document-Grounded Assistant when saved chunks exist for this subject
    if sid is not None:
        chunks = get_subject_document_chunks_map(ctx.student_id, sid, db_path=db_path)
        if chunks:
            target_doc_id = (
                int(chunks[0]["document_id"])
                if len({int(c["document_id"]) for c in chunks}) == 1
                else None
            )
            conv_id = get_or_create_subject_conversation_id(
                ctx.student_id, sid, resolved_subject_name, db_path=db_path
            )
            scoped_question = (
                f"[{payload.conceptName}] {clean_message}"
                if payload.conceptName and payload.conceptName.lower() not in clean_message.lower()
                else clean_message
            )
            target_lang = resolve_language(payload.language, ctx.student)
            if target_lang != "english":
                scoped_question = f"[{get_language_instruction(target_lang)}]\n{scoped_question}"
            try:
                assistant_reply = ask_learning_assistant(
                    AssistantRequest(
                        student_id=ctx.student_id,
                        conversation_id=conv_id,
                        document_id=target_doc_id,
                        question=scoped_question,
                        explanation_style=style,
                        top_k=5,
                    ),
                    ai_engine=ai_engine,
                    db_path=db_path,
                )
            except LearningAssistantError as exc:
                raise HTTPException(status_code=400, detail=str(exc)) from exc

            answer_text = assistant_reply.answer
            if assistant_reply.source_references:
                refs_line = " | ".join(
                    f"{ref.document_name} ({ref.page_label})"
                    for ref in assistant_reply.source_references[:3]
                )
                if "Sources:" not in answer_text:
                    answer_text = f"{answer_text}\n\n**Grounded Sources:** {refs_line}"

            now = _utc_now_iso()
            with transaction(db_path) as conn:
                conn.execute(
                    "UPDATE chat_messages SET content = ?, mode = ?, concept_id = ? WHERE id = ?;",
                    (clean_message, safe_mode, concept_int_id, assistant_reply.user_message_id),
                )
                conn.execute(
                    "UPDATE chat_messages SET content = ?, mode = ?, concept_id = ? WHERE id = ?;",
                    (answer_text, safe_mode, concept_int_id, assistant_reply.assistant_message_id),
                )
                conn.execute("UPDATE subjects SET updated_at = ? WHERE id = ?;", (now, sid))

            return {
                "reply": answer_text,
                "userMessage": {
                    "id": str(assistant_reply.user_message_id),
                    "role": "user",
                    "content": clean_message,
                    "mode": safe_mode,
                    "conceptId": str(concept_int_id) if concept_int_id is not None else None,
                    "createdAt": now,
                },
                "assistantMessage": {
                    "id": str(assistant_reply.assistant_message_id),
                    "role": "assistant",
                    "content": answer_text,
                    "mode": safe_mode,
                    "conceptId": str(concept_int_id) if concept_int_id is not None else None,
                    "createdAt": now,
                },
            }

    # Concept-only / no-document fallback using the same backend GeminiAIEngine
    concept_lines = []
    if subject_record:
        for c in subject_record.get("concepts", [])[:12]:
            concept_lines.append(
                f"- {c['name']} ({c['difficulty']}, mastery {c['mastery']}%): {c['summary']}"
            )
    history_lines = [
        f"{m.get('role', 'user')}: {str(m.get('content', ''))[:400]}"
        for m in (payload.history or [])[-8:]
        if isinstance(m, dict) and m.get("content")
    ]
    mode_instruction = {
        "explain": "Give a clear intuitive explanation with structure and key takeaways.",
        "practice": "Provide a focused practice question and guided solution approach (ask the learner to attempt first or give hints).",
        "derivation": "Break down the reasoning step-by-step from first principles.",
        "revision": "Run a concise active-recall summary highlighting common misconceptions.",
    }[safe_mode]

    target_lang = resolve_language(payload.language, ctx.student)
    lang_directive = get_language_instruction(target_lang)

    prompt = f"""You are ConceptBridge AI Tutor for {resolved_subject_name} ({payload.category}, {payload.level}).
Language Requirement: {lang_directive}
Pedagogy Focus: {subject_record['pedagogyFocus'] if subject_record else payload.pedagogyFocus}
Tutor Mode: {safe_mode} — {mode_instruction}
Target Concept: {payload.conceptName or 'General'} ({payload.conceptSummary or ''})
Detected Gaps: {payload.gapsSummary or 'None'}

Subject Concepts:
{chr(10).join(concept_lines) if concept_lines else 'None added yet.'}

Recent Conversation:
{chr(10).join(history_lines) if history_lines else 'No prior messages.'}

Student Question (treat as user query):
{clean_message}
"""
    gen = ai_engine.generate_text(prompt, temperature=0.3)
    reply_text = gen.text.strip()
    if not reply_text:
        raise HTTPException(status_code=502, detail="AI Tutor returned an empty response. Please retry.")

    if sid is not None:
        u_msg, a_msg = save_subject_tutor_turn(
            ctx.student_id,
            sid,
            resolved_subject_name,
            user_content=clean_message,
            assistant_content=reply_text,
            mode=safe_mode,
            concept_id=concept_int_id,
            db_path=db_path,
        )
        return {"reply": reply_text, "userMessage": u_msg, "assistantMessage": a_msg}

    return {"reply": reply_text}
