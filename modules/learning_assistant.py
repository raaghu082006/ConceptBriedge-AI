"""Document-grounded conversational AI learning assistant for ConceptBridge AI."""

from __future__ import annotations

import json
from pathlib import Path
import re
from typing import Any, Literal, Optional

from pydantic import BaseModel, Field, ValidationError, field_validator

from database.operations import get_student, get_student_concepts, get_student_documents
from modules.ai_engine import (
    AIAuthenticationError,
    AIConfigurationError,
    AIEngineError,
    AIModelError,
    AINetworkError,
    AIRateLimitError,
    AIResponseError,
    GeminiAIEngine,
)
from modules.chat_memory import (
    ChatMemoryError,
    SourceReference,
    derive_conversation_title,
    get_bounded_conversation_history,
    load_conversation,
    record_chat_exchange,
    start_conversation,
)
from modules.concept_validator import is_evidence_grounded
from modules.document_retriever import (
    DocumentRetrievalError,
    DocumentRetrieverProtocol,
    RetrievedChunk,
    get_default_retriever,
    retrieve_relevant_chunks,
)
from modules.knowledge_gap_detector import ConceptGapAnalysis, detect_student_knowledge_gaps
from modules.learning_profile import build_student_learning_profile
from utils.logger import log_event, redact_sensitive_data

ExplanationPreference = Literal[
    "Beginner",
    "Simple",
    "Detailed",
    "Step-by-Step",
    "Real-World Example",
]

ASSISTANT_EXPLANATION_STYLES: tuple[ExplanationPreference, ...] = (
    "Beginner",
    "Simple",
    "Detailed",
    "Step-by-Step",
    "Real-World Example",
)

_PROMPT_PATH = Path(__file__).resolve().parent.parent / "prompts" / "learning_assistant.txt"
_FENCE_RE = re.compile(r"^```(?:json)?\s*\n?(.*?)\n?```$", re.DOTALL | re.IGNORECASE)
_TOKEN_RE = re.compile(r"[a-z0-9]+")
_DEICTIC_FOLLOWUP_RE = re.compile(
    r"\b(it|this|that|those|these|they|them|more|another|again|step by step|simpler|example|clarify|elaborate)\b",
    re.IGNORECASE,
)


class LearningAssistantError(Exception):
    """Base error for conversational assistant failures."""


class AssistantConfigurationError(LearningAssistantError):
    """Raised when Gemini configuration/API key is missing."""


class AssistantAuthenticationError(LearningAssistantError):
    """Raised when Gemini rejects credentials."""


class AssistantRateLimitError(LearningAssistantError):
    """Raised when Gemini quota/rate limits are exceeded."""


class AssistantNetworkError(LearningAssistantError):
    """Raised on transient network/timeout errors calling Gemini."""


class AssistantResponseError(LearningAssistantError):
    """Raised when Gemini returns invalid, malformed, or unusable output."""


class _AssistantLLMResponse(BaseModel):
    insufficient_evidence: bool = False
    answer: str = Field(min_length=5, max_length=6000)
    step_by_step_points: list[str] = Field(default_factory=list, max_length=12)
    example: str = Field(default="", max_length=2000)
    general_context_note: str = Field(default="", max_length=1500)
    cited_chunk_ids: list[str] = Field(default_factory=list, max_length=10)
    supporting_excerpts: list[str] = Field(default_factory=list, max_length=10)
    follow_up_suggestions: list[str] = Field(default_factory=list, max_length=5)

    @field_validator("answer", "example", "general_context_note", mode="before")
    @classmethod
    def _clean_text(cls, value: Any, info: Any) -> str:
        if value is None and info.field_name != "answer":
            return ""
        if not isinstance(value, str):
            raise ValueError(f"{info.field_name} must be a string.")
        return value.strip()

    @field_validator(
        "step_by_step_points",
        "cited_chunk_ids",
        "supporting_excerpts",
        "follow_up_suggestions",
        mode="before",
    )
    @classmethod
    def _clean_str_list(cls, value: Any) -> list[str]:
        if value is None:
            return []
        if isinstance(value, str):
            value = [value]
        if not isinstance(value, list):
            raise ValueError("Expected a list of strings.")
        return [str(v).strip() for v in value if isinstance(v, str) and str(v).strip()]


class AssistantRequest(BaseModel):
    """Validated input request to ask the conversational learning assistant."""

    student_id: int = Field(gt=0)
    question: str = Field(min_length=1, max_length=2000)
    conversation_id: Optional[int] = Field(default=None, gt=0)
    document_id: Optional[int] = Field(default=None, gt=0)
    explanation_style: ExplanationPreference = "Step-by-Step"
    top_k: int = Field(default=5, ge=1, le=10)

    @field_validator("question")
    @classmethod
    def _strip_question(cls, value: str) -> str:
        cleaned = " ".join(value.strip().split())
        if not cleaned:
            raise ValueError("Please enter a non-empty question.")
        return cleaned


class AssistantReply(BaseModel):
    """Verified, grounded conversational reply returned to caller/UI."""

    conversation_id: int
    user_message_id: int
    assistant_message_id: int
    question: str
    answer: str
    step_by_step_points: list[str] = Field(default_factory=list)
    example: str = ""
    general_context_note: str = ""
    explanation_style: ExplanationPreference
    insufficient_evidence: bool
    source_references: list[SourceReference] = Field(default_factory=list)
    follow_up_suggestions: list[str] = Field(default_factory=list)
    matched_concepts: list[str] = Field(default_factory=list)
    personalization_summary: str
    warnings: list[str] = Field(default_factory=list)
    model_used: str


def _strip_fences(raw_text: str) -> str:
    stripped = raw_text.strip()
    m = _FENCE_RE.match(stripped)
    return m.group(1).strip() if m else stripped


def _build_snippet_for_chunk(chunk: RetrievedChunk, raw_excerpt: Optional[str] = None) -> str:
    """Return a clean verbatim excerpt strictly contained within chunk.text."""
    if raw_excerpt:
        cleaned_ex = " ".join(raw_excerpt.split())
        norm_chunk = " ".join(chunk.text.split())
        if cleaned_ex and cleaned_ex.lower() in norm_chunk.lower():
            return cleaned_ex[:500]
        # Allow token-grounded excerpt only if >=50% content tokens match the actual chunk
        if is_evidence_grounded(
            [cleaned_ex],
            [chunk.start_page],
            {p: chunk.text for p in range(chunk.start_page, chunk.end_page + 1)},
            min_token_overlap=0.6,
        ):
            return cleaned_ex[:500]

    # Fall back deterministically to the actual chunk's leading text (never fabricated)
    clean_chunk = " ".join(chunk.text.split())
    return clean_chunk[:280].rstrip() + ("..." if len(clean_chunk) > 280 else "")


def _is_deictic_followup(question: str, history: list[dict[str, Any]]) -> bool:
    """Detect short referential follow-ups so prior topic keywords aid chunk retrieval."""
    if not history:
        return False
    tokens = _TOKEN_RE.findall(question.lower())
    return bool(_DEICTIC_FOLLOWUP_RE.search(question)) and len(tokens) <= 10


def _build_personalization_context(
    student_id: int,
    matched_concepts: list[dict[str, Any]],
    explanation_style: ExplanationPreference,
    *,
    db_path: Optional[Path | str] = None,
) -> tuple[str, list[str]]:
    """Build concise, privacy-safe pedagogical guidance from Phase 6 learning modules."""
    profile = build_student_learning_profile(student_id, db_path=db_path)
    if not profile.has_history:
        return (
            f"No quiz history yet; use a neutral, supportive {explanation_style} explanation without assuming weaknesses.",
            [],
        )

    gaps: list[ConceptGapAnalysis] = detect_student_knowledge_gaps(student_id, db_path=db_path)
    gaps_by_cid = {g.concept_id: g for g in gaps}
    matched_cids = {int(c["id"]) for c in matched_concepts}

    focus_notes: list[str] = []
    highlighted_names: list[str] = []
    for g in gaps:
        if g.concept_id in matched_cids or g.status in ("Critical Gap", "Needs Revision"):
            if g.status == "Critical Gap":
                focus_notes.append(
                    f"Concept '{g.concept_name}' needs patient foundational scaffolding (simplify steps and clarify common misconceptions)."
                )
            elif g.status == "Needs Revision":
                focus_notes.append(
                    f"Concept '{g.concept_name}' needs targeted reinforcement and a clear concrete check."
                )
            elif g.status == "Improving":
                focus_notes.append(
                    f"Concept '{g.concept_name}' is improving; reinforce confidence while deepening understanding."
                )
            elif g.status == "Strong":
                focus_notes.append(
                    f"Concept '{g.concept_name}' is mastered; feel free to include deeper nuance or connections."
                )
            highlighted_names.append(g.concept_name)

    if not focus_notes:
        strong_count = len(profile.strong_concepts)
        weak_count = len(profile.weak_concepts)
        return (
            f"Student has learning history ({strong_count} strong, {weak_count} needing review). "
            f"Respond in '{explanation_style}' style clearly and supportively.",
            [],
        )

    # Check matched strong concepts specifically too
    for cid in matched_cids:
        g = gaps_by_cid.get(cid)
        if g and g.status == "Strong" and g.concept_name not in highlighted_names:
            focus_notes.append(
                f"Concept '{g.concept_name}' is strong; connect fundamentals cleanly to deeper insight."
            )
            highlighted_names.append(g.concept_name)

    return " ".join(focus_notes[:3]), highlighted_names


def _match_relevant_concepts(
    student_id: int,
    question: str,
    retrieved_chunks: list[RetrievedChunk],
    *,
    document_id: Optional[int] = None,
    db_path: Optional[Path | str] = None,
) -> list[dict[str, Any]]:
    """Find extracted concepts owned by this student related to the query or retrieved chunks."""
    all_concepts = get_student_concepts(student_id, db_path=db_path)
    if document_id is not None:
        all_concepts = [c for c in all_concepts if int(c["document_id"]) == document_id]
    if not all_concepts:
        return []

    chunk_cids = {c.document_id for c in retrieved_chunks}
    q_tokens = {t for t in _TOKEN_RE.findall(question.lower()) if len(t) >= 3}
    chunks_text = " ".join(c.text.lower() for c in retrieved_chunks)

    scored: list[tuple[int, dict[str, Any]]] = []
    for c in all_concepts:
        name = str(c.get("concept_name") or "").lower()
        kw = " ".join(str(k).lower() for k in (c.get("keywords") or []))
        c_tokens = {t for t in _TOKEN_RE.findall(f"{name} {kw}") if len(t) >= 3}
        overlap = len(q_tokens & c_tokens)
        in_chunk = 1 if (name and name in chunks_text) else 0
        same_doc = 1 if int(c["document_id"]) in chunk_cids else 0
        rank_score = overlap * 3 + in_chunk * 2 + same_doc
        if overlap > 0 or in_chunk > 0:
            scored.append((rank_score, c))

    scored.sort(key=lambda pair: (-pair[0], str(pair[1].get("concept_name") or "").lower()))
    return [c for _, c in scored[:6]]


def _validate_and_build_citations(
    parsed: _AssistantLLMResponse,
    retrieved_chunks: list[RetrievedChunk],
) -> tuple[bool, list[SourceReference], str, str, list[str]]:
    """Enforce zero fabricated citations and verify grounding against retrieved chunks."""
    warnings: list[str] = []
    retrieved_by_id = {c.chunk_id: c for c in retrieved_chunks}
    answer = parsed.answer
    general_note = parsed.general_context_note
    insufficient = parsed.insufficient_evidence

    if not retrieved_chunks:
        # Strict safeguard: with zero retrieved chunks, never allow any citation or claim of document backing.
        if parsed.cited_chunk_ids:
            warnings.append("Removed ungrounded citation references because no matching chunks were retrieved.")
        insufficient = True
        lower_ans = answer.lower()
        if "uploaded" not in lower_ans and "document" not in lower_ans and "material" not in lower_ans:
            answer = (
                "Your uploaded study materials do not contain sufficient information to answer this question directly."
            )
            if not general_note and len(parsed.answer.strip()) >= 10:
                general_note = parsed.answer.strip()
        return insufficient, [], answer, general_note, warnings

    valid_refs: list[SourceReference] = []
    seen_chunk_ids: set[str] = set()
    invalid_cites: list[str] = []

    for idx, cid in enumerate(parsed.cited_chunk_ids):
        chunk = retrieved_by_id.get(cid)
        if chunk is None:
            invalid_cites.append(cid)
            continue
        if cid in seen_chunk_ids:
            continue
        seen_chunk_ids.add(cid)
        raw_ex = (
            parsed.supporting_excerpts[idx]
            if idx < len(parsed.supporting_excerpts)
            else (parsed.supporting_excerpts[0] if parsed.supporting_excerpts else None)
        )
        valid_refs.append(
            SourceReference(
                document_id=chunk.document_id,
                document_name=chunk.document_name,
                chunk_id=chunk.chunk_id,
                start_page=chunk.start_page,
                end_page=chunk.end_page,
                page_label=chunk.page_label,
                excerpt=_build_snippet_for_chunk(chunk, raw_ex),
            )
        )

    if invalid_cites:
        warnings.append(
            f"Ignored {len(invalid_cites)} invalid/unrecognized chunk citation(s) not present in retrieved sources."
        )

    if insufficient:
        return True, valid_refs, answer, general_note, warnings

    # If model asserted sufficiency without citing any valid retrieved chunk_id, check lexical overlap
    # with top retrieved chunk; attach verified top chunk ONLY if answer actually discusses it,
    # otherwise flag insufficient evidence rather than inventing support!
    if not valid_refs:
        top_chunk = retrieved_chunks[0]
        ans_tokens = {t for t in _TOKEN_RE.findall(answer.lower()) if len(t) >= 4}
        chunk_tokens = {t for t in _TOKEN_RE.findall(top_chunk.text.lower()) if len(t) >= 4}
        overlap_ratio = len(ans_tokens & chunk_tokens) / max(1, len(top_chunk.matched_terms) + 3)
        if top_chunk.matched_terms and overlap_ratio >= 0.35:
            valid_refs.append(
                SourceReference(
                    document_id=top_chunk.document_id,
                    document_name=top_chunk.document_name,
                    chunk_id=top_chunk.chunk_id,
                    start_page=top_chunk.start_page,
                    end_page=top_chunk.end_page,
                    page_label=top_chunk.page_label,
                    excerpt=_build_snippet_for_chunk(top_chunk),
                )
            )
        else:
            insufficient = True
            warnings.append("Answer lacked verifiable citation alignment with retrieved chunks.")

    return insufficient, valid_refs, answer, general_note, warnings


def ask_learning_assistant(
    request: AssistantRequest,
    *,
    retriever: Optional[DocumentRetrieverProtocol] = None,
    ai_engine: Optional[GeminiAIEngine] = None,
    db_path: Optional[Path | str] = None,
) -> AssistantReply:
    """Answer a student question strictly grounded in their uploaded documents and save history."""
    student = get_student(request.student_id, db_path=db_path)
    if student is None:
        raise LearningAssistantError(f"Student {request.student_id} was not found.")

    if not _PROMPT_PATH.is_file():
        raise LearningAssistantError(f"System prompt template not found: {_PROMPT_PATH}")

    # Load or create conversation safely scoped to student_id
    try:
        if request.conversation_id is not None:
            conversation = load_conversation(
                request.conversation_id, request.student_id, db_path=db_path
            )
            effective_doc_id = request.document_id if request.document_id is not None else conversation.document_id
        else:
            conversation = start_conversation(
                request.student_id,
                title=derive_conversation_title(request.question),
                document_id=request.document_id,
                db_path=db_path,
            )
            effective_doc_id = request.document_id

        history = get_bounded_conversation_history(
            conversation.id,
            request.student_id,
            max_messages=8,
            max_chars=3200,
            db_path=db_path,
        )
    except ChatMemoryError as exc:
        raise LearningAssistantError(str(exc)) from exc

    # Initialize AI engine and default Hybrid retriever (with safe keyword fallback)
    engine = ai_engine or GeminiAIEngine()
    active_retriever = retriever or get_default_retriever(ai_engine=engine)

    # Retrieve relevant chunks (with safe follow-up query augmentation only for short referential follow-ups)
    try:
        retrieved_chunks = retrieve_relevant_chunks(
            request.student_id,
            request.question,
            document_id=effective_doc_id,
            top_k=request.top_k,
            retriever=active_retriever,
            db_path=db_path,
        )
        if not retrieved_chunks and _is_deictic_followup(request.question, history):
            prior_user_msgs = [m["content"] for m in history if m.get("role") == "user"]
            if prior_user_msgs:
                augmented_query = f"{prior_user_msgs[-1]} {request.question}"
                retrieved_chunks = retrieve_relevant_chunks(
                    request.student_id,
                    augmented_query,
                    document_id=effective_doc_id,
                    top_k=request.top_k,
                    retriever=active_retriever,
                    db_path=db_path,
                )
    except DocumentRetrievalError as exc:
        raise LearningAssistantError(str(exc)) from exc

    matched_concepts = _match_relevant_concepts(
        request.student_id,
        request.question,
        retrieved_chunks,
        document_id=effective_doc_id,
        db_path=db_path,
    )
    personalization_summary, _ = _build_personalization_context(
        request.student_id,
        matched_concepts,
        request.explanation_style,
        db_path=db_path,
    )

    compact_concepts = [
        {
            "concept_name": c.get("concept_name"),
            "definition": c.get("definition") or c.get("description") or "",
            "difficulty": c.get("difficulty_label") or c.get("difficulty") or "Intermediate",
            "source_pages": c.get("source_pages") or [],
        }
        for c in matched_concepts
    ]
    compact_chunks = [
        {
            "chunk_id": ch.chunk_id,
            "document_id": ch.document_id,
            "document_name": ch.document_name,
            "page_label": ch.page_label,
            "relevance_score": ch.relevance_score,
            "text": ch.text,
        }
        for ch in retrieved_chunks
    ]

    prompt_template = _PROMPT_PATH.read_text(encoding="utf-8")
    prompt = prompt_template.format(
        explanation_style=request.explanation_style,
        personalization_context=personalization_summary,
        concepts_json=json.dumps(compact_concepts, indent=2),
        history_json=json.dumps(history, indent=2),
        chunks_json=json.dumps(compact_chunks, indent=2),
        question=request.question,
    )

    try:
        gen_result = engine.generate_text(
            prompt,
            temperature=0.25,
            response_mime_type="application/json",
        )
    except AIConfigurationError as exc:
        raise AssistantConfigurationError(redact_sensitive_data(str(exc))) from exc
    except AIAuthenticationError as exc:
        raise AssistantAuthenticationError(
            "Gemini API authentication failed. Please verify your API key in `.env`."
        ) from exc
    except AIRateLimitError as exc:
        raise AssistantRateLimitError(
            "Gemini API rate limit or quota reached. Please wait a moment and try again."
        ) from exc
    except AINetworkError as exc:
        raise AssistantNetworkError(
            "Unable to reach Gemini right now due to a network or service issue. Please try again."
        ) from exc
    except (AIModelError, AIResponseError, AIEngineError) as exc:
        raise AssistantResponseError(
            f"AI assistant returned an unusable response: {redact_sensitive_data(str(exc))}"
        ) from exc

    cleaned_json = _strip_fences(gen_result.text)
    try:
        raw_payload = json.loads(cleaned_json)
        parsed = _AssistantLLMResponse.model_validate(raw_payload)
    except (json.JSONDecodeError, ValidationError, ValueError) as exc:
        raise AssistantResponseError(
            f"Assistant returned malformed structured output: {redact_sensitive_data(str(exc))}"
        ) from exc

    insufficient, source_refs, answer, general_note, warnings = _validate_and_build_citations(
        parsed, retrieved_chunks
    )

    formatted_answer = answer
    if parsed.step_by_step_points and not insufficient:
        steps_md = "\n".join(f"{idx}. {pt}" for idx, pt in enumerate(parsed.step_by_step_points, start=1))
        if steps_md not in formatted_answer:
            formatted_answer = f"{formatted_answer}\n\n**Step-by-Step Breakdown:**\n{steps_md}"
    if parsed.example and not insufficient and parsed.example not in formatted_answer:
        formatted_answer = f"{formatted_answer}\n\n**Practical Example:** {parsed.example}"
    if general_note:
        formatted_answer = (
            f"{formatted_answer}\n\n> **General Educational Context (beyond uploaded excerpts):** {general_note}"
        )

    matched_names = [str(c["concept_name"]) for c in matched_concepts if c.get("concept_name")]
    valid_followups = [
        f for f in parsed.follow_up_suggestions[:3] if len(f) >= 4
    ]

    try:
        u_msg, a_msg = record_chat_exchange(
            conversation.id,
            request.student_id,
            request.question,
            formatted_answer,
            source_references=source_refs,
            assistant_metadata={
                "explanation_style": request.explanation_style,
                "insufficient_evidence": insufficient,
                "matched_concepts": matched_names,
                "model_used": gen_result.model,
            },
            user_metadata={"explanation_style": request.explanation_style},
            auto_title=derive_conversation_title(request.question),
            db_path=db_path,
        )
    except ChatMemoryError as exc:
        raise LearningAssistantError(str(exc)) from exc

    log_event(
        f"Assistant replied in conversation_id={conversation.id} for student_id={request.student_id} "
        f"(citations={len(source_refs)}, insufficient={insufficient}).",
        logger_name="learning_assistant",
    )

    return AssistantReply(
        conversation_id=conversation.id,
        user_message_id=u_msg.id,
        assistant_message_id=a_msg.id,
        question=request.question,
        answer=formatted_answer,
        step_by_step_points=parsed.step_by_step_points,
        example=parsed.example,
        general_context_note=general_note,
        explanation_style=request.explanation_style,
        insufficient_evidence=insufficient,
        source_references=source_refs,
        follow_up_suggestions=valid_followups,
        matched_concepts=matched_names,
        personalization_summary=personalization_summary,
        warnings=warnings,
        model_used=gen_result.model,
    )


def get_suggested_questions_for_student(
    student_id: int,
    *,
    document_id: Optional[int] = None,
    max_suggestions: int = 4,
    db_path: Optional[Path | str] = None,
) -> list[str]:
    """Generate suggested starter questions grounded strictly in real extracted concepts."""
    docs = get_student_documents(student_id, db_path=db_path)
    if not docs:
        return []
    concepts = get_student_concepts(student_id, db_path=db_path)
    if document_id is not None:
        concepts = [c for c in concepts if int(c["document_id"]) == document_id]
    if not concepts:
        return []

    gaps = detect_student_knowledge_gaps(student_id, db_path=db_path)
    gap_order = {"Critical Gap": 0, "Needs Revision": 1, "Improving": 2, "Strong": 3}
    gap_by_cid = {g.concept_id: g for g in gaps}

    sorted_concepts = sorted(
        concepts,
        key=lambda c: (
            gap_order.get(gap_by_cid[int(c["id"])].status, 2)
            if int(c["id"]) in gap_by_cid
            else 2,
            str(c.get("concept_name") or "").lower(),
        ),
    )

    suggestions: list[str] = []
    if len(sorted_concepts) >= 1:
        c0 = str(sorted_concepts[0]["concept_name"])
        suggestions.append(f"Explain {c0} step by step based on my uploaded notes.")
        suggestions.append(f"Give me a simple real-world example of {c0}.")
    if len(sorted_concepts) >= 2:
        c0 = str(sorted_concepts[0]["concept_name"])
        c1 = str(sorted_concepts[1]["concept_name"])
        suggestions.append(f"What is the difference between {c0} and {c1}?")
    if len(sorted_concepts) >= 3:
        c2 = str(sorted_concepts[2]["concept_name"])
        suggestions.append(f"Why is {c2} important, and how does it work?")

    return suggestions[:max_suggestions]
