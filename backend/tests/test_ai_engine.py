"""Automated tests for modules/ai_engine.py (all Gemini calls mocked)."""

from __future__ import annotations

import logging
from pathlib import Path
from types import SimpleNamespace

import pytest

from config.settings import Settings
from modules.ai_engine import (
    AIAuthenticationError,
    AIConfigurationError,
    AIModelError,
    AINetworkError,
    AIRateLimitError,
    AIResponseError,
    GeminiAIEngine,
)
from utils.logger import setup_logging


class _FakeModels:
    def __init__(self, outcomes: list[object]) -> None:
        self._outcomes = list(outcomes)
        self.calls: list[dict[str, object]] = []

    def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        outcome = self._outcomes.pop(0)
        if isinstance(outcome, Exception):
            raise outcome
        return outcome


class _FakeClient:
    def __init__(self, outcomes: list[object]) -> None:
        self.models = _FakeModels(outcomes)


class _StatusError(Exception):
    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


def _make_settings(tmp_path: Path, *, api_key: str | None = "AIzaTestFakeKey12345") -> Settings:
    return Settings(
        app_env="testing",
        database_path=tmp_path / "ai_test.db",
        upload_dir=tmp_path / "uploads",
        log_dir=tmp_path / "logs",
        llm_provider="google",
        llm_api_key=api_key,
        llm_model="gemini-3.5-flash-lite",
        ai_max_retries=2,
        ai_retry_backoff_seconds=0.1,
    )


def test_missing_api_key_raises_configuration_error(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path, api_key=None)
    engine = GeminiAIEngine(settings=settings)
    with pytest.raises(AIConfigurationError, match="LLM_API_KEY"):
        engine.generate_text("Explain binary search.")


def test_successful_generation(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    fake_client = _FakeClient([SimpleNamespace(text='{"concepts": []}')])
    engine = GeminiAIEngine(settings=settings, client=fake_client)

    result = engine.generate_text("Extract concepts", response_mime_type="application/json")
    assert result.text == '{"concepts": []}'
    assert result.model == "gemini-3.5-flash-lite"
    assert result.attempts == 1
    assert len(fake_client.models.calls) == 1


def test_authentication_error_not_retried_and_secret_never_leaked(tmp_path: Path) -> None:
    secret = "AIzaSuperSecretDoNotLeak999"
    settings = _make_settings(tmp_path, api_key=secret)
    logger = setup_logging(log_dir=tmp_path, log_file="ai_auth.log", level=logging.INFO)

    fake_client = _FakeClient(
        [_StatusError(f"401 API_KEY_INVALID for key={secret}", code=401)]
    )
    engine = GeminiAIEngine(settings=settings, client=fake_client)

    with pytest.raises(AIAuthenticationError) as exc_info:
        engine.generate_text("Test prompt")

    # Must not retry authentication failures
    assert len(fake_client.models.calls) == 1
    assert secret not in str(exc_info.value)

    for h in logger.handlers:
        h.flush()
    log_text = (tmp_path / "ai_auth.log").read_text(encoding="utf-8")
    assert secret not in log_text


def test_quota_error_retries_and_succeeds_or_raises(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)
    # Transient 429 followed by success on attempt 2
    fake_client_recover = _FakeClient(
        [
            _StatusError("429 RESOURCE_EXHAUSTED quota exceeded", code=429),
            SimpleNamespace(text="Recovered response"),
        ]
    )
    engine_recover = GeminiAIEngine(settings=settings, client=fake_client_recover)
    res = engine_recover.generate_text("Test", backoff_seconds=0.0)
    assert res.text == "Recovered response"
    assert res.attempts == 2

    # Exhausts retries -> AIRateLimitError
    fake_client_fail = _FakeClient(
        [
            _StatusError("429 RESOURCE_EXHAUSTED", code=429),
            _StatusError("429 RESOURCE_EXHAUSTED", code=429),
            _StatusError("429 RESOURCE_EXHAUSTED", code=429),
        ]
    )
    engine_fail = GeminiAIEngine(settings=settings, client=fake_client_fail)
    with pytest.raises(AIRateLimitError):
        engine_fail.generate_text("Test", max_retries=2, backoff_seconds=0.0)
    assert len(fake_client_fail.models.calls) == 3


def test_network_retry_model_error_and_empty_response(tmp_path: Path) -> None:
    settings = _make_settings(tmp_path)

    # Model 404 is non-retryable
    model_client = _FakeClient([_StatusError("404 model not found", code=404)])
    with pytest.raises(AIModelError):
        GeminiAIEngine(settings=settings, client=model_client).generate_text(
            "Test", backoff_seconds=0.0
        )
    assert len(model_client.models.calls) == 1

    # Network error retries
    net_client = _FakeClient([TimeoutError("timed out"), TimeoutError("timed out")])
    with pytest.raises(AINetworkError):
        GeminiAIEngine(settings=settings, client=net_client).generate_text(
            "Test", max_retries=1, backoff_seconds=0.0
        )
    assert len(net_client.models.calls) == 2

    # Empty response -> AIResponseError
    empty_client = _FakeClient([SimpleNamespace(text="   ")])
    with pytest.raises(AIResponseError):
        GeminiAIEngine(settings=settings, client=empty_client).generate_text(
            "Test", backoff_seconds=0.0
        )
