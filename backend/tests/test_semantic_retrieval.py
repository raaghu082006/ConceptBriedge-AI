"""Automated tests for Phase 9 embeddings, hybrid semantic retrieval, and Learning Assistant integration."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import pymupdf as fitz
from streamlit.testing.v1 import AppTest

from config import settings as settings_mod
from config.settings import Settings
from database.db import DatabaseValidationError, init_db
from database.operations import (
    create_student,
    delete_document,
    get_document_chunks,
    get_student_chunk_embeddings,
    upsert_chunk_embeddings,
)
from modules.ai_engine import (
    AINetworkError,
    GeminiAIEngine,
)
from modules.document_embeddings import (
    EmbeddingError,
    compute_text_hash,
    generate_and_store_chunk_embeddings,
)
from modules.document_retriever import (
    DocumentRetrievalError,
    HybridDocumentRetriever,
    KeywordDocumentRetriever,
    SemanticDocumentRetriever,
)
from modules.learning_assistant import AssistantRequest, ask_learning_assistant
from modules.pdf_processor import save_processed_document


def _make_pdf_bytes(pages: list[str]) -> bytes:
    doc = fitz.open()
    for text in pages:
        page = doc.new_page()
        page.insert_textbox(fitz.Rect(50, 50, 540, 780), text, fontsize=11)
    raw = doc.tobytes()
    doc.close()
    return raw


def _deterministic_semantic_vector(text: str) -> list[float]:
    """Produce deterministic 4-D semantic unit-like vector capturing domain concepts + synonyms."""
    low = text.lower()
    # Dim 0: binary search / halving / logarithmic
    d0 = 1.0 if any(k in low for k in ("binary search", "halv", "logarithm", "sorted array", "midpoint")) else 0.05
    # Dim 1: stack / lifo / last in first out
    d1 = 1.0 if any(k in low for k in ("stack", "lifo", "last-in", "push", "pop")) else 0.05
    # Dim 2: photosynthesis / sunlight / chlorophyll / plant energy
    d2 = 1.0 if any(k in low for k in ("photosynthesis", "sunlight", "chlorophyll", "plant", "glucose")) else 0.05
    # Dim 3: unrelated culinary
    d3 = 1.0 if any(k in low for k in ("sourdough", "baking", "oven", "flour")) else 0.05
    return [d0, d1, d2, d3]


class _FakeSemanticModels:
    def __init__(
        self,
        *,
        embed_error: Exception | None = None,
        bad_vector: list[float] | None = None,
        chat_responses: list[str] | None = None,
    ) -> None:
        self.embed_calls: int = 0
        self.embed_error = embed_error
        self.bad_vector = bad_vector
        self.chat_responses = list(chat_responses or [])

    def embed_content(self, *, model: str, contents, config=None):
        self.embed_calls += 1
        if self.embed_error is not None:
            raise self.embed_error
        texts = [contents] if isinstance(contents, str) else list(contents)
        embs = []
        for t in texts:
            vec = self.bad_vector if self.bad_vector is not None else _deterministic_semantic_vector(str(t))
            embs.append(SimpleNamespace(values=vec))
        return SimpleNamespace(embeddings=embs)

    def generate_content(self, **kwargs):
        txt = self.chat_responses.pop(0) if len(self.chat_responses) > 1 else self.chat_responses[0]
        return SimpleNamespace(text=txt)


def _make_hybrid_engine(
    *,
    embed_error: Exception | None = None,
    bad_vector: list[float] | None = None,
    chat_responses: list[str] | None = None,
) -> tuple[GeminiAIEngine, _FakeSemanticModels]:
    settings = Settings(
        llm_provider="google",
        llm_model="gemini-3.5-flash-lite",
        embedding_model="gemini-embedding-001",
        llm_api_key="AIzaMockSemanticTestKey123",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
    )
    fake_models = _FakeSemanticModels(
        embed_error=embed_error,
        bad_vector=bad_vector,
        chat_responses=chat_responses,
    )
    engine = GeminiAIEngine(settings=settings, client=SimpleNamespace(models=fake_models))
    return engine, fake_models


def test_embedding_persistence_dedup_validation_and_cascade_delete(tmp_path: Path) -> None:
    db_file = tmp_path / "emb_persist.db"
    init_db(db_file)
    s1 = create_student("Alice", db_path=db_file)
    s2 = create_student("Bob", db_path=db_file)

    doc_s1 = save_processed_document(
        s1["id"],
        _make_pdf_bytes(
            [
                "Binary Search divides a sorted array cleanly in half using midpoint checks.",
                "Stack follows LIFO insertion and removal with push and pop operations.",
            ]
        ),
        filename="ds.pdf",
        upload_dir=tmp_path / "uploads",
        chunk_size=100,
        chunk_overlap=10,
        db_path=db_file,
    )
    chunks = get_document_chunks(doc_s1.document_id, db_path=db_file)
    assert len(chunks) >= 2

    engine, fake_models = _make_hybrid_engine()
    rep1 = generate_and_store_chunk_embeddings(s1["id"], ai_engine=engine, db_path=db_file)
    assert rep1.total_chunks == len(chunks)
    assert rep1.newly_embedded == len(chunks)
    assert rep1.skipped_existing == 0
    assert fake_models.embed_calls == 1

    # Idempotent second run skips unchanged chunks -> 0 API calls!
    rep2 = generate_and_store_chunk_embeddings(s1["id"], ai_engine=engine, db_path=db_file)
    assert rep2.newly_embedded == 0
    assert rep2.skipped_existing == len(chunks)
    assert fake_models.embed_calls == 1

    # Cross-student access & invalid embedding rejection
    with pytest.raises(EmbeddingError, match="does not belong"):
        generate_and_store_chunk_embeddings(
            s2["id"], document_id=doc_s1.document_id, ai_engine=engine, db_path=db_file
        )
    with pytest.raises(DatabaseValidationError):
        upsert_chunk_embeddings(
            s1["id"],
            [
                {
                    "chunk_id": chunks[0]["id"],
                    "document_id": doc_s1.document_id,
                    "embedding_model": "gemini-embedding-001",
                    "content_hash": compute_text_hash(chunks[0]["text_content"]),
                    "embedding": [float("nan"), 0.5],
                }
            ],
            db_path=db_file,
        )

    # Deleting document cascades embeddings cleanly -> 0 orphaned embeddings
    delete_document(doc_s1.document_id, remove_file=False, db_path=db_file)
    assert get_student_chunk_embeddings(s1["id"], db_path=db_file) == []


def test_synonym_semantic_and_hybrid_ranking_and_safe_fallback(tmp_path: Path) -> None:
    db_file = tmp_path / "hybrid_rank.db"
    init_db(db_file)
    s1 = create_student("Semantic Alice", db_path=db_file)
    s2 = create_student("Isolated Bob", db_path=db_file)

    doc1 = save_processed_document(
        s1["id"],
        _make_pdf_bytes(
            [
                "Binary Search finds items in a sorted array by inspecting the midpoint repeatedly.",
                "Photosynthesis converts sunlight inside plant chlorophyll to produce glucose energy.",
            ]
        ),
        filename="study_notes.pdf",
        upload_dir=tmp_path / "uploads",
        chunk_size=100,
        chunk_overlap=10,
        db_path=db_file,
    )
    chunks = get_document_chunks(doc1.document_id, db_path=db_file)
    assert len(chunks) >= 2

    engine, _ = _make_hybrid_engine()
    generate_and_store_chunk_embeddings(s1["id"], ai_engine=engine, db_path=db_file)

    # Query uses synonyms ("halving", "logarithmic") with ZERO exact words from Binary Search chunk!
    synonym_query = "Which algorithm works by halving to reach logarithmic steps?"
    kw_only = KeywordDocumentRetriever().retrieve(s1["id"], synonym_query, db_path=db_file)
    assert kw_only == []  # Keyword-only misses pure synonym!

    hybrid = HybridDocumentRetriever(ai_engine=engine)
    hyb_hits = hybrid.retrieve(s1["id"], synonym_query, db_path=db_file)
    assert hyb_hits
    assert hybrid.last_mode_used == "hybrid"
    assert hyb_hits[0].document_id == doc1.document_id
    assert hyb_hits[0].start_page == 1
    assert "Binary Search" in hyb_hits[0].text
    assert hyb_hits[0].semantic_score is not None and hyb_hits[0].semantic_score > 0.8

    # Unrelated query does NOT return noisy chunks just to fill Top-K
    unrelated_hits = hybrid.retrieve(
        s1["id"], "How hot should an oven be when baking sourdough bread?", db_path=db_file
    )
    assert unrelated_hits == []

    # Cross-student isolation in semantic/hybrid retrieval
    assert hybrid.retrieve(s2["id"], "Binary Search", db_path=db_file) == []
    with pytest.raises(DocumentRetrievalError, match="does not belong"):
        hybrid.retrieve(s2["id"], "Binary Search", document_id=doc1.document_id, db_path=db_file)

    # API failure triggers safe fallback to KeywordDocumentRetriever
    failing_engine, _ = _make_hybrid_engine(embed_error=AINetworkError("Simulated network down"))
    fallback_hybrid = HybridDocumentRetriever(ai_engine=failing_engine)
    exact_hits = fallback_hybrid.retrieve(s1["id"], "Binary Search midpoint", db_path=db_file)
    assert exact_hits
    assert fallback_hybrid.last_mode_used == "keyword_fallback"
    assert fallback_hybrid.last_fallback_reason is not None
    assert "AIzaMockSemanticTestKey123" not in fallback_hybrid.last_fallback_reason

    # Stored mismatched/invalid dimensions also trigger safe keyword fallback without crashing
    mismatch_engine, _ = _make_hybrid_engine(bad_vector=[1.0, 2.0])  # 2D vs stored 4D
    mismatch_hybrid = HybridDocumentRetriever(ai_engine=mismatch_engine)
    mismatch_hits = mismatch_hybrid.retrieve(s1["id"], "Photosynthesis chlorophyll", db_path=db_file)
    assert mismatch_hits
    assert mismatch_hybrid.last_mode_used == "keyword_fallback"
    assert mismatch_hits[0].chunk_id == chunks[1]["chunk_uid"]


def test_learning_assistant_with_hybrid_synonym_retrieval_and_upload_backfill_ui(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    db_file = tmp_path / "assistant_hybrid.db"
    init_db(db_file)
    student = create_student("Hybrid Learner", db_path=db_file)

    doc_rep = save_processed_document(
        student["id"],
        _make_pdf_bytes(
            [
                "Binary Search works on a sorted array by inspecting the midpoint repeatedly.",
            ]
        ),
        filename="algorithms.pdf",
        upload_dir=tmp_path / "uploads",
        db_path=db_file,
    )
    chunks = get_document_chunks(doc_rep.document_id, db_path=db_file)

    chat_reply = json.dumps(
        {
            "insufficient_evidence": False,
            "answer": "Binary Search achieves logarithmic scaling by checking the sorted array midpoint.",
            "step_by_step_points": ["Inspect midpoint", "Halve remaining range"],
            "cited_chunk_ids": [chunks[0]["chunk_uid"]],
            "supporting_excerpts": ["Binary Search works on a sorted array by inspecting the midpoint"],
        }
    )
    engine, _ = _make_hybrid_engine(chat_responses=[chat_reply])
    generate_and_store_chunk_embeddings(student["id"], ai_engine=engine, db_path=db_file)

    # Synonym query uses hybrid retrieval -> finds Page 1 chunk -> grounded citation!
    reply = ask_learning_assistant(
        AssistantRequest(
            student_id=student["id"],
            question="Which method relies on halving to get logarithmic steps?",
            explanation_style="Step-by-Step",
        ),
        ai_engine=engine,
        db_path=db_file,
    )
    assert reply.insufficient_evidence is False
    assert len(reply.source_references) == 1
    assert reply.source_references[0].document_name == "algorithms.pdf"
    assert reply.source_references[0].page_label == "Page 1"

    # Streamlit UI test: upload_material.py renders backfill panel cleanly with zero auto API calls on load
    monkeypatch.setenv("DATABASE_PATH", str(db_file))
    monkeypatch.setenv("LLM_API_KEY", "AIzaMockSemanticTestKey123")
    settings_mod.get_settings.cache_clear()
    project_root = Path(__file__).resolve().parent.parent
    try:
        at = AppTest.from_file(str(project_root / "pages" / "upload_material.py"))
        at.session_state["active_student_id"] = student["id"]
        at.run(timeout=15)
        assert not at.exception
        assert "All 1 chunk(s) are indexed" in " ".join(s.value for s in at.success)
    finally:
        settings_mod.get_settings.cache_clear()
