"""Automated tests for modules/adaptive_explainer.py and Adaptive Explanation UI."""

from __future__ import annotations

import json
from pathlib import Path
from types import SimpleNamespace

import pytest
from streamlit.testing.v1 import AppTest

from config.settings import PROJECT_ROOT, Settings, get_settings, reload_settings
from database.db import init_db
from database.operations import create_student, save_concepts, save_document
from modules.adaptive_explainer import (
    EXPLANATION_STYLES,
    AdaptiveExplanationError,
    generate_adaptive_explanation,
)
from modules.ai_engine import AIConfigurationError, GeminiAIEngine


class _SequentialClient:
    def __init__(self, responses: list[object]) -> None:
        self._responses = list(responses)
        self.models = self

    def generate_content(self, **kwargs):
        item = self._responses.pop(0)
        if isinstance(item, Exception):
            raise item
        return SimpleNamespace(text=item)


def _make_settings(tmp_path: Path, *, api_key: str | None = "AIzaExplainMockKey1234") -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "explainer.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key=api_key,
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=1,
        ai_retry_backoff_seconds=0.1,
        concept_max_malformed_retries=1,
    )


def _seed_concept(settings: Settings) -> dict:
    init_db(settings.database_path)
    student = create_student("Explainer Learner", db_path=settings.database_path)
    doc = save_document(student["id"], "notes.pdf", page_count=3, db_path=settings.database_path)
    concepts = save_concepts(
        doc["id"],
        student["id"],
        [
            {
                "concept_name": "Stack (LIFO)",
                "definition": "A linear data structure operating in Last-In-First-Out order.",
                "explanation": "Elements are pushed onto and popped from the top of the stack in O(1) time.",
                "key_points": ["Push adds to top", "Pop removes from top"],
                "examples": ["Undo history in text editors"],
                "source_pages": [1, 2],
                "source_evidence": ["pushed onto and popped from the top of the stack"],
            }
        ],
        db_path=settings.database_path,
    )
    return concepts[0]


def test_adaptive_explanation_valid_and_repair(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    concept = _seed_concept(settings)

    valid_json = json.dumps(
        {
            "summary": "A Stack stores items so the last item added is removed first.",
            "explanation": "Like a stack of plates, new items go on top (push) and are removed from the top (pop) in O(1) time.",
            "step_by_step_points": ["1. Push places element on top", "2. Pop removes top element"],
            "example_or_analogy": "Undo history in text editors pops the latest edit first.",
            "key_takeaways": ["Follows LIFO order", "O(1) push and pop"],
            "source_pages": [1],
            "grounded_evidence": ["pushed onto and popped from the top of the stack"],
        }
    )

    engine = GeminiAIEngine(settings=settings, client=_SequentialClient(["{broken", valid_json]))
    res = generate_adaptive_explanation(
        concept["id"],
        EXPLANATION_STYLES[4],  # Analogy-Based Explanation
        ai_engine=engine,
        settings=settings,
        db_path=settings.database_path,
    )
    assert res.concept_name == "Stack (LIFO)"
    assert res.content.source_pages == [1]
    assert any("Repaired malformed" in w for w in res.warnings)


def test_adaptive_explanation_rejects_bad_pages_ungrounded_evidence_and_missing_key(
    tmp_path: Path,
) -> None:
    settings = _make_settings(tmp_path)
    concept = _seed_concept(settings)

    bad_page_json = json.dumps(
        {
            "summary": "Stack summary text here.",
            "explanation": "A valid length explanation about stack push and pop operations.",
            "step_by_step_points": ["Step 1"],
            "example_or_analogy": "Stack of plates.",
            "key_takeaways": ["LIFO"],
            "source_pages": [99],
            "grounded_evidence": ["pushed onto and popped from the top of the stack"],
        }
    )
    with pytest.raises(AdaptiveExplanationError, match="invalid page"):
        generate_adaptive_explanation(
            concept["id"],
            "Simple Explanation",
            ai_engine=GeminiAIEngine(settings=settings, client=_SequentialClient([bad_page_json])),
            settings=settings,
            db_path=settings.database_path,
        )

    ungrounded_json = json.dumps(
        {
            "summary": "Stack summary text here.",
            "explanation": "A valid length explanation about stack push and pop operations.",
            "step_by_step_points": ["Step 1"],
            "example_or_analogy": "Stack of plates.",
            "key_takeaways": ["LIFO"],
            "source_pages": [1],
            "grounded_evidence": ["quantum holographic neutrino memory array"],
        }
    )
    with pytest.raises(AdaptiveExplanationError, match="grounded_evidence"):
        generate_adaptive_explanation(
            concept["id"],
            "Simple Explanation",
            ai_engine=GeminiAIEngine(settings=settings, client=_SequentialClient([ungrounded_json])),
            settings=settings,
            db_path=settings.database_path,
        )

    no_key_settings = _make_settings(tmp_path, api_key=None)
    with pytest.raises(AIConfigurationError):
        generate_adaptive_explanation(
            concept["id"],
            "Explain Like I'm a Beginner",
            settings=no_key_settings,
            db_path=settings.database_path,
        )


def test_adaptive_explanation_ui_renders_without_calling_gemini(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("DATABASE_PATH", str(tmp_path / "ui_exp.db"))
    monkeypatch.setenv("UPLOAD_DIR", str(tmp_path / "uploads"))
    monkeypatch.setenv("LOG_DIR", str(tmp_path / "logs"))
    monkeypatch.setenv("LLM_API_KEY", "")
    reload_settings()

    try:
        settings = get_settings()
        _seed_concept(settings)
        at = AppTest.from_file(str(PROJECT_ROOT / "pages" / "adaptive_explanation.py"))
        at.run(timeout=30)
        assert len(at.exception) == 0
        assert [t.value for t in at.title] == ["Adaptive Explanation"]
        assert len(at.button) >= 1
    finally:
        get_settings.cache_clear()
