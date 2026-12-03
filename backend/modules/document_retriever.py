"""Document-grounded keyword, semantic, and hybrid chunk retrieval scoped by student."""

from __future__ import annotations

import logging
import math
from pathlib import Path
import re
from typing import Optional, Protocol, runtime_checkable

from pydantic import BaseModel, Field

from database.db import DatabaseError
from database.operations import (
    get_document,
    get_document_chunks,
    get_student_chunk_embeddings,
    get_student_documents,
)
from modules.ai_engine import AIEngineError, GeminiAIEngine
from modules.document_embeddings import cosine_similarity, is_valid_embedding_vector
from utils.logger import log_event, redact_sensitive_data

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a",
        "an",
        "and",
        "are",
        "as",
        "at",
        "be",
        "by",
        "can",
        "could",
        "describe",
        "did",
        "do",
        "does",
        "explain",
        "for",
        "from",
        "give",
        "had",
        "has",
        "have",
        "how",
        "in",
        "into",
        "is",
        "it",
        "its",
        "me",
        "of",
        "on",
        "or",
        "please",
        "say",
        "tell",
        "that",
        "the",
        "their",
        "them",
        "these",
        "this",
        "those",
        "to",
        "understand",
        "was",
        "what",
        "when",
        "where",
        "which",
        "who",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
    }
)


class DocumentRetrievalError(Exception):
    """Raised when document retrieval fails validation or student ownership checks."""


class SemanticRetrievalUnavailableError(DocumentRetrievalError):
    """Raised internally when semantic embeddings are absent, invalid, or API-unavailable."""


class RetrievedChunk(BaseModel):
    """Structured retrieval hit grounded in an uploaded document chunk."""

    document_id: int
    document_name: str
    chunk_id: str
    chunk_db_id: int
    chunk_index: int
    start_page: int = Field(ge=1)
    end_page: int = Field(ge=1)
    page_label: str
    text: str
    relevance_score: float = Field(ge=0.0)
    matched_terms: list[str] = Field(default_factory=list)
    retrieval_mode: str = "keyword"
    keyword_score: Optional[float] = None
    semantic_score: Optional[float] = None


@runtime_checkable
class DocumentRetrieverProtocol(Protocol):
    """Pluggable retriever interface supporting keyword, semantic, and hybrid retrieval."""

    def retrieve(
        self,
        student_id: int,
        query: str,
        *,
        document_id: Optional[int] = None,
        top_k: int = 5,
        min_score: float = 0.05,
        db_path: Optional[Path | str] = None,
    ) -> list[RetrievedChunk]:
        """Return ranked chunks matching query for the given student."""
        ...


def _normalize_whitespace_lower(text: str) -> str:
    return " ".join(text.lower().split())


def _stem_token(tok: str) -> str:
    if len(tok) > 4 and tok.endswith("ies"):
        return tok[:-3] + "y"
    if len(tok) > 4 and tok.endswith("s") and not tok.endswith("ss"):
        return tok[:-1]
    return tok


def _tokenize_ordered(text: str) -> list[str]:
    tokens = [_stem_token(t) for t in _TOKEN_RE.findall(text.lower())]
    return [t for t in tokens if len(t) >= 2 and t not in _STOPWORDS]


def format_page_label(start_page: int, end_page: int) -> str:
    """Format a human-readable page reference label."""
    if start_page == end_page:
        return f"Page {start_page}"
    return f"Pages {start_page}-{end_page}"


def _validate_student_target_docs(
    student_id: int,
    document_id: Optional[int],
    *,
    db_path: Optional[Path | str] = None,
) -> list[dict]:
    if isinstance(student_id, bool) or not isinstance(student_id, int) or student_id <= 0:
        raise DocumentRetrievalError("student_id must be a positive integer.")

    student_docs = get_student_documents(student_id, db_path=db_path)
    docs_by_id = {int(doc["id"]): doc for doc in student_docs}

    if document_id is not None:
        if isinstance(document_id, bool) or not isinstance(document_id, int) or document_id <= 0:
            raise DocumentRetrievalError("document_id must be a positive integer.")
        if document_id not in docs_by_id:
            existing = get_document(document_id, db_path=db_path)
            if existing is None:
                raise DocumentRetrievalError(f"Document {document_id} was not found.")
            raise DocumentRetrievalError(
                f"Access denied: Document {document_id} does not belong to student {student_id}."
            )
        return [docs_by_id[document_id]]
    return student_docs


def _score_chunk_relevance(
    query: str,
    query_tokens: list[str],
    query_bigrams: set[tuple[str, str]],
    chunk_text: str,
    document_name: str,
) -> tuple[float, list[str]]:
    """Compute transparent keyword + phrase relevance score for a chunk."""
    if not query_tokens or not chunk_text.strip():
        return 0.0, []

    norm_query = _normalize_whitespace_lower(query)
    norm_chunk = _normalize_whitespace_lower(chunk_text)
    chunk_tokens = _tokenize_ordered(chunk_text)
    doc_tokens = set(_tokenize_ordered(document_name))
    if not chunk_tokens:
        return 0.0, []

    chunk_token_counts: dict[str, int] = {}
    for tok in chunk_tokens:
        chunk_token_counts[tok] = chunk_token_counts.get(tok, 0) + 1

    unique_query_tokens = list(dict.fromkeys(query_tokens))
    matched_terms: list[str] = []
    tf_weight_sum = 0.0
    for q_tok in unique_query_tokens:
        cnt = chunk_token_counts.get(q_tok, 0)
        if cnt > 0:
            matched_terms.append(q_tok)
            tf_weight_sum += 1.0 + math.log1p(cnt)

    if not matched_terms:
        cleaned_meaningful = " ".join(unique_query_tokens)
        if len(cleaned_meaningful) >= 4 and cleaned_meaningful in norm_chunk:
            return 0.5, [cleaned_meaningful]
        return 0.0, []

    coverage = len(matched_terms) / len(unique_query_tokens)
    tf_density = min(1.0, tf_weight_sum / (len(unique_query_tokens) * 2.2))

    exact_phrase_bonus = 0.0
    meaningful_phrase = " ".join(query_tokens)
    if len(norm_query) >= 6 and norm_query in norm_chunk:
        exact_phrase_bonus = 1.25
    elif len(query_tokens) >= 2 and meaningful_phrase in norm_chunk:
        exact_phrase_bonus = 0.95

    bigram_bonus = 0.0
    if query_bigrams:
        chunk_bigrams = set(zip(chunk_tokens, chunk_tokens[1:]))
        overlap_bigrams = len(query_bigrams & chunk_bigrams)
        if overlap_bigrams > 0:
            bigram_bonus = 0.5 * (overlap_bigrams / len(query_bigrams))

    title_bonus = 0.1 * len(set(unique_query_tokens) & doc_tokens)

    total_score = round(
        (0.75 * coverage) + (0.25 * tf_density) + exact_phrase_bonus + bigram_bonus + title_bonus,
        4,
    )
    return total_score, matched_terms


class KeywordDocumentRetriever:
    """Lightweight deterministic keyword and phrase retriever over SQLite chunks."""

    def retrieve(
        self,
        student_id: int,
        query: str,
        *,
        document_id: Optional[int] = None,
        top_k: int = 5,
        min_score: float = 0.05,
        db_path: Optional[Path | str] = None,
    ) -> list[RetrievedChunk]:
        """Retrieve ranked relevant chunks strictly owned by ``student_id``."""
        target_docs = _validate_student_target_docs(student_id, document_id, db_path=db_path)
        if not isinstance(query, str) or not query.strip():
            return []
        if top_k <= 0:
            raise DocumentRetrievalError("top_k must be a positive integer.")
        if not target_docs:
            return []

        query_tokens = _tokenize_ordered(query)
        if not query_tokens:
            query_tokens = [t for t in _TOKEN_RE.findall(query.lower()) if len(t) >= 2]
        if not query_tokens:
            return []

        query_bigrams = set(zip(query_tokens, query_tokens[1:]))

        hits: list[RetrievedChunk] = []
        for doc in target_docs:
            doc_id = int(doc["id"])
            doc_name = str(doc.get("filename") or f"Document {doc_id}")
            chunks = get_document_chunks(doc_id, db_path=db_path)
            for chunk in chunks:
                text = str(chunk.get("text_content") or "")
                score, matched = _score_chunk_relevance(
                    query,
                    query_tokens,
                    query_bigrams,
                    text,
                    doc_name,
                )
                if score >= min_score and matched:
                    s_page = int(chunk["start_page"])
                    e_page = int(chunk["end_page"])
                    hits.append(
                        RetrievedChunk(
                            document_id=doc_id,
                            document_name=doc_name,
                            chunk_id=str(
                                chunk.get("chunk_uid")
                                or chunk.get("chunk_id")
                                or f"c{chunk['chunk_index']}"
                            ),
                            chunk_db_id=int(chunk["id"]),
                            chunk_index=int(chunk["chunk_index"]),
                            start_page=s_page,
                            end_page=e_page,
                            page_label=format_page_label(s_page, e_page),
                            text=text,
                            relevance_score=score,
                            matched_terms=matched,
                            retrieval_mode="keyword",
                            keyword_score=score,
                        )
                    )

        hits.sort(key=lambda h: (-h.relevance_score, h.document_id, h.chunk_index))
        selected = hits[:top_k]
        log_event(
            f"Keyword retrieval returned {len(selected)}/{len(hits)} chunk(s) "
            f"for student_id={student_id} (document_id={document_id}).",
            logger_name="document_retriever",
        )
        return selected


class SemanticDocumentRetriever:
    """Cosine-similarity semantic retriever backed by persisted Gemini chunk embeddings."""

    def __init__(self, *, ai_engine: Optional[GeminiAIEngine] = None) -> None:
        self._ai_engine = ai_engine

    def retrieve(
        self,
        student_id: int,
        query: str,
        *,
        document_id: Optional[int] = None,
        top_k: int = 5,
        min_score: float = 0.55,
        db_path: Optional[Path | str] = None,
    ) -> list[RetrievedChunk]:
        """Rank chunks strictly owned by ``student_id`` by embedding cosine similarity."""
        target_docs = _validate_student_target_docs(student_id, document_id, db_path=db_path)
        if not isinstance(query, str) or not query.strip():
            return []
        if top_k <= 0:
            raise DocumentRetrievalError("top_k must be a positive integer.")
        if not target_docs:
            return []

        engine = self._ai_engine or GeminiAIEngine()
        target_model = engine.embedding_model_name

        stored_rows = get_student_chunk_embeddings(
            student_id,
            document_id=document_id,
            embedding_model=target_model,
            db_path=db_path,
        )
        if not stored_rows:
            raise SemanticRetrievalUnavailableError(
                "No stored chunk embeddings available for the requested documents."
            )

        # Embed query via Gemini RETRIEVAL_QUERY task type
        try:
            q_vecs = engine.embed_texts(
                [query.strip()],
                model=target_model,
                task_type="RETRIEVAL_QUERY",
            )
        except (AIEngineError, ValueError) as exc:
            raise SemanticRetrievalUnavailableError(
                f"Query embedding generation failed: {redact_sensitive_data(str(exc))}"
            ) from exc

        query_vec = q_vecs[0] if q_vecs else []
        if not is_valid_embedding_vector(query_vec):
            raise SemanticRetrievalUnavailableError("Query embedding vector was invalid.")
        query_dim = len(query_vec)

        valid_count = 0
        hits: list[RetrievedChunk] = []
        for row in stored_rows:
            vec = row.get("embedding")
            if not is_valid_embedding_vector(vec, expected_dim=query_dim):
                continue
            sim = cosine_similarity(query_vec, vec)
            valid_count += 1
            clamped_sim = round(max(0.0, sim), 4)
            if clamped_sim >= min_score:
                s_page = int(row["start_page"])
                e_page = int(row["end_page"])
                hits.append(
                    RetrievedChunk(
                        document_id=int(row["document_id"]),
                        document_name=str(row["document_name"]),
                        chunk_id=str(row["chunk_uid"]),
                        chunk_db_id=int(row["chunk_db_id"]),
                        chunk_index=int(row["chunk_index"]),
                        start_page=s_page,
                        end_page=e_page,
                        page_label=format_page_label(s_page, e_page),
                        text=str(row["text_content"]),
                        relevance_score=clamped_sim,
                        matched_terms=[],
                        retrieval_mode="semantic",
                        semantic_score=clamped_sim,
                    )
                )

        if valid_count == 0:
            raise SemanticRetrievalUnavailableError(
                "Stored chunk embeddings failed vector validation or dimension matching."
            )

        hits.sort(key=lambda h: (-h.relevance_score, h.document_id, h.chunk_index))
        selected = hits[:top_k]
        log_event(
            f"Semantic retrieval returned {len(selected)}/{len(hits)} chunk(s) "
            f"for student_id={student_id} (document_id={document_id}).",
            logger_name="document_retriever",
        )
        return selected


class HybridDocumentRetriever:
    """Combines keyword/phrase matching and semantic cosine similarity with safe fallback."""

    def __init__(
        self,
        *,
        ai_engine: Optional[GeminiAIEngine] = None,
        keyword_retriever: Optional[KeywordDocumentRetriever] = None,
        semantic_retriever: Optional[SemanticDocumentRetriever] = None,
        semantic_weight: float = 0.60,
        keyword_weight: float = 0.40,
    ) -> None:
        self._keyword = keyword_retriever or KeywordDocumentRetriever()
        self._semantic = semantic_retriever or SemanticDocumentRetriever(ai_engine=ai_engine)
        self._semantic_weight = semantic_weight
        self._keyword_weight = keyword_weight
        self.last_mode_used: str = "keyword"
        self.last_fallback_reason: Optional[str] = None

    def retrieve(
        self,
        student_id: int,
        query: str,
        *,
        document_id: Optional[int] = None,
        top_k: int = 5,
        min_score: float = 0.05,
        db_path: Optional[Path | str] = None,
    ) -> list[RetrievedChunk]:
        """Combine keyword + semantic relevance with automatic keyword-only fallback."""
        self.last_fallback_reason = None
        keyword_hits = self._keyword.retrieve(
            student_id,
            query,
            document_id=document_id,
            top_k=max(top_k * 3, 12),
            min_score=min_score,
            db_path=db_path,
        )

        try:
            semantic_hits = self._semantic.retrieve(
                student_id,
                query,
                document_id=document_id,
                top_k=max(top_k * 3, 12),
                min_score=0.45,
                db_path=db_path,
            )
        except (SemanticRetrievalUnavailableError, AIEngineError, DatabaseError, ValueError) as exc:
            reason = redact_sensitive_data(str(exc))
            self.last_mode_used = "keyword_fallback"
            self.last_fallback_reason = reason
            log_event(
                f"Hybrid retriever fell back to KeywordDocumentRetriever for student_id={student_id}: {reason}",
                level=logging.INFO,
                logger_name="document_retriever",
            )
            return keyword_hits[:top_k]

        self.last_mode_used = "hybrid"
        by_chunk_db_id: dict[int, dict[str, object]] = {}

        for kh in keyword_hits:
            by_chunk_db_id[kh.chunk_db_id] = {
                "chunk": kh,
                "kw": float(kh.relevance_score),
                "sem": 0.0,
            }

        for sh in semantic_hits:
            entry = by_chunk_db_id.get(sh.chunk_db_id)
            if entry is None:
                by_chunk_db_id[sh.chunk_db_id] = {
                    "chunk": sh,
                    "kw": 0.0,
                    "sem": float(sh.relevance_score),
                }
            else:
                entry["sem"] = float(sh.relevance_score)

        fused: list[RetrievedChunk] = []
        for entry in by_chunk_db_id.values():
            base: RetrievedChunk = entry["chunk"]  # type: ignore[assignment]
            kw_raw = float(entry["kw"])  # type: ignore[arg-type]
            sem_raw = float(entry["sem"])  # type: ignore[arg-type]

            # Relevance gate prevents returning noisy unrelated chunks simply to fill Top-K
            if kw_raw < 0.35 and sem_raw < 0.56:
                continue

            kw_norm = min(1.0, kw_raw / 2.2)
            sem_norm = max(0.0, min(1.0, sem_raw))
            phrase_synergy = 0.08 if kw_raw >= 1.2 and sem_norm >= 0.55 else 0.0
            hybrid_score = round(
                (self._semantic_weight * sem_norm)
                + (self._keyword_weight * kw_norm)
                + phrase_synergy,
                4,
            )

            fused.append(
                base.model_copy(
                    update={
                        "relevance_score": hybrid_score,
                        "retrieval_mode": "hybrid",
                        "keyword_score": round(kw_raw, 4),
                        "semantic_score": round(sem_raw, 4),
                    }
                )
            )

        fused.sort(key=lambda h: (-h.relevance_score, h.document_id, h.chunk_index))
        selected = fused[:top_k]
        log_event(
            f"Hybrid retrieval returned {len(selected)}/{len(fused)} chunk(s) "
            f"for student_id={student_id} (document_id={document_id}).",
            logger_name="document_retriever",
        )
        return selected


def get_default_retriever(
    *,
    ai_engine: Optional[GeminiAIEngine] = None,
    use_hybrid: bool = True,
) -> DocumentRetrieverProtocol:
    """Return HybridDocumentRetriever (with safe keyword fallback) or KeywordDocumentRetriever."""
    if use_hybrid:
        return HybridDocumentRetriever(ai_engine=ai_engine)
    return KeywordDocumentRetriever()


def retrieve_relevant_chunks(
    student_id: int,
    query: str,
    *,
    document_id: Optional[int] = None,
    top_k: int = 5,
    min_score: float = 0.05,
    retriever: Optional[DocumentRetrieverProtocol] = None,
    db_path: Optional[Path | str] = None,
) -> list[RetrievedChunk]:
    """Retrieve ranked relevant document chunks using the configured retriever."""
    active_retriever = retriever or get_default_retriever()
    return active_retriever.retrieve(
        student_id,
        query,
        document_id=document_id,
        top_k=top_k,
        min_score=min_score,
        db_path=db_path,
    )
