"""Gemini AI engine wrapper with safe configuration, error handling, and retries."""

from __future__ import annotations

import time
from typing import Any, Optional

from google import genai
from google.genai import types
from pydantic import BaseModel

from config.settings import Settings, get_settings
from utils.logger import log_event, redact_sensitive_data


# ---------------------------------------------------------------------------
# Custom Exceptions
# ---------------------------------------------------------------------------


class AIEngineError(Exception):
    """Base exception for AI engine failures."""


class AIConfigurationError(AIEngineError):
    """Raised when required AI provider, model, or API key configuration is missing."""


class AIAuthenticationError(AIEngineError):
    """Raised when Gemini rejects authentication or permissions (401/403)."""


class AIRateLimitError(AIEngineError):
    """Raised when Gemini quota or rate limits are exceeded (429)."""


class AINetworkError(AIEngineError):
    """Raised on transient network, timeout, or upstream 5xx errors."""


class AIModelError(AIEngineError):
    """Raised when the configured Gemini model is unavailable or invalid (400/404)."""


class AIResponseError(AIEngineError):
    """Raised when Gemini returns an empty or unusable response."""


# ---------------------------------------------------------------------------
# Response Model
# ---------------------------------------------------------------------------


class AIGenerationResult(BaseModel):
    text: str
    model: str
    provider: str
    attempts: int
    latency_ms: float


# ---------------------------------------------------------------------------
# Engine Implementation
# ---------------------------------------------------------------------------


class GeminiAIEngine:
    """Thread-safe, lazily initialized wrapper around the official google-genai SDK."""

    def __init__(
        self,
        settings: Optional[Settings] = None,
        *,
        client: Optional[Any] = None,
    ) -> None:
        self._settings = settings or get_settings()
        self._client = client

    @property
    def model_name(self) -> str:
        return (self._settings.llm_model or "").strip()

    @property
    def provider_name(self) -> str:
        return (self._settings.llm_provider or "").strip().lower()

    def _sanitize_error_text(self, message: str) -> str:
        sanitized = redact_sensitive_data(message)
        api_key = self._settings.llm_api_key
        if api_key and api_key in sanitized:
            sanitized = sanitized.replace(api_key, "[REDACTED]")
        return sanitized

    def _validate_configuration(self) -> None:
        if self.provider_name and self.provider_name != "google":
            raise AIConfigurationError(
                f"Unsupported LLM_PROVIDER '{self.provider_name}'. Expected 'google' for Gemini."
            )
        if not self._settings.llm_api_key:
            raise AIConfigurationError(
                "Gemini API key (LLM_API_KEY) is not configured. "
                "Add your key to the project .env file before running AI extraction."
            )
        if not self.model_name:
            raise AIConfigurationError(
                "Gemini model (LLM_MODEL) is not configured. "
                "Set LLM_MODEL in .env (for example, gemini-3.5-flash-lite)."
            )

    def _get_client(self, timeout_seconds: Optional[int] = None) -> Any:
        self._validate_configuration()
        if self._client is not None:
            return self._client

        timeout_ms = (
            (timeout_seconds or self._settings.api_timeout_seconds) * 1000
        )
        self._client = genai.Client(
            api_key=self._settings.llm_api_key,
            http_options=types.HttpOptions(timeout=timeout_ms),
        )
        return self._client

    def _classify_exception(self, exc: Exception) -> tuple[AIEngineError, bool]:
        """Map SDK/HTTP exceptions to safe application errors and retry eligibility."""
        if isinstance(exc, AIEngineError):
            retryable = isinstance(exc, (AIRateLimitError, AINetworkError))
            return exc, retryable

        raw_msg = str(exc)
        safe_msg = self._sanitize_error_text(raw_msg)
        lowered = raw_msg.lower()
        code = getattr(exc, "code", None) or getattr(exc, "status_code", None)

        if (
            code == 401
            or "api_key_invalid" in lowered
            or "unauthenticated" in lowered
            or "invalid api key" in lowered
        ):
            return (
                AIAuthenticationError(
                    "Gemini authentication failed. Please verify your LLM_API_KEY in .env."
                ),
                False,
            )

        if code == 403 or "permission_denied" in lowered or "forbidden" in lowered:
            return (
                AIAuthenticationError(
                    "Gemini API access denied (HTTP 403). Check API key permissions and billing status."
                ),
                False,
            )

        if (
            code == 429
            or "resource_exhausted" in lowered
            or "quota" in lowered
            or "rate limit" in lowered
        ):
            return (
                AIRateLimitError(
                    f"Gemini API rate limit or quota exceeded: {safe_msg[:220]}"
                ),
                True,
            )

        if code == 404 or ("model" in lowered and "not found" in lowered):
            return (
                AIModelError(
                    f"Configured Gemini model '{self.model_name}' was not found or is unavailable."
                ),
                False,
            )

        if code == 400 or "invalid_argument" in lowered:
            return (
                AIModelError(f"Invalid Gemini API request: {safe_msg[:220]}"),
                False,
            )

        if (
            isinstance(exc, (TimeoutError, ConnectionError, OSError))
            or code in (500, 502, 503, 504)
            or any(
                tok in lowered
                for tok in (
                    "timeout",
                    "timed out",
                    "getaddrinfo",
                    "connect",
                    "network",
                    "unavailable",
                    "internal error",
                )
            )
        ):
            return (
                AINetworkError(
                    f"Transient network or service error contacting Gemini: {safe_msg[:220]}"
                ),
                True,
            )

        return (
            AIEngineError(f"Gemini request failed: {safe_msg[:220]}"),
            False,
        )

    def generate_text(
        self,
        prompt: str,
        *,
        system_instruction: Optional[str] = None,
        temperature: float = 0.2,
        response_mime_type: Optional[str] = None,
        max_output_tokens: Optional[int] = None,
        timeout_seconds: Optional[int] = None,
        max_retries: Optional[int] = None,
        backoff_seconds: Optional[float] = None,
    ) -> AIGenerationResult:
        """Generate text from Gemini with bounded retries on transient failures."""
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError("Prompt must be a non-empty string.")

        client = self._get_client(timeout_seconds=timeout_seconds)
        retries = (
            self._settings.ai_max_retries if max_retries is None else max(0, max_retries)
        )
        base_backoff = (
            self._settings.ai_retry_backoff_seconds
            if backoff_seconds is None
            else max(0.0, backoff_seconds)
        )

        config_kwargs: dict[str, Any] = {"temperature": temperature}
        if system_instruction:
            config_kwargs["system_instruction"] = system_instruction
        if response_mime_type:
            config_kwargs["response_mime_type"] = response_mime_type
        if max_output_tokens is not None:
            config_kwargs["max_output_tokens"] = max_output_tokens
        gen_config = types.GenerateContentConfig(**config_kwargs)

        start_time = time.perf_counter()
        last_error: Optional[AIEngineError] = None

        for attempt in range(1, retries + 2):
            try:
                response = client.models.generate_content(
                    model=self.model_name,
                    contents=prompt,
                    config=gen_config,
                )
                text = (getattr(response, "text", None) or "").strip()
                if not text:
                    raise AIResponseError("Gemini returned an empty response.")

                latency_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
                log_event(
                    f"Gemini generation succeeded: model={self.model_name}, "
                    f"attempts={attempt}, latency_ms={latency_ms}",
                    logger_name="ai_engine",
                )
                return AIGenerationResult(
                    text=text,
                    model=self.model_name,
                    provider=self.provider_name or "google",
                    attempts=attempt,
                    latency_ms=latency_ms,
                )
            except Exception as exc:
                mapped_err, retryable = self._classify_exception(exc)
                last_error = mapped_err
                if not retryable or attempt > retries:
                    log_event(
                        f"Gemini generation failed ({type(mapped_err).__name__}) "
                        f"on attempt {attempt}: {self._sanitize_error_text(str(mapped_err))}",
                        logger_name="ai_engine",
                        level=40,
                    )
                    raise mapped_err from exc

                delay = base_backoff * (2 ** (attempt - 1))
                log_event(
                    f"Transient Gemini error ({type(mapped_err).__name__}) on attempt "
                    f"{attempt}/{retries + 1}; retrying in {delay:.1f}s.",
                    logger_name="ai_engine",
                    level=30,
                )
                if delay > 0:
                    time.sleep(delay)

        assert last_error is not None
        raise last_error


    @property
    def embedding_model_name(self) -> str:
        return (getattr(self._settings, "embedding_model", None) or "gemini-embedding-001").strip()

    def embed_texts(
        self,
        texts: list[str],
        *,
        model: Optional[str] = None,
        task_type: str = "RETRIEVAL_DOCUMENT",
        timeout_seconds: Optional[int] = None,
        max_retries: Optional[int] = None,
        backoff_seconds: Optional[float] = None,
    ) -> list[list[float]]:
        """Generate dense float embedding vectors via Gemini embed_content with safe retries."""
        if not isinstance(texts, list) or not texts:
            raise ValueError("texts must be a non-empty list of strings.")
        cleaned_texts: list[str] = []
        for idx, text in enumerate(texts):
            if not isinstance(text, str) or not text.strip():
                raise ValueError(f"texts[{idx}] must be a non-empty string.")
            cleaned_texts.append(text.strip())

        self._validate_configuration()
        client = self._get_client(timeout_seconds=timeout_seconds)
        resolved_model = (model or self.embedding_model_name).strip()
        retries = (
            self._settings.ai_max_retries if max_retries is None else max(0, max_retries)
        )
        base_backoff = (
            self._settings.ai_retry_backoff_seconds
            if backoff_seconds is None
            else max(0.0, backoff_seconds)
        )
        embed_config = types.EmbedContentConfig(task_type=task_type) if task_type else None
        start_time = time.perf_counter()

        for attempt in range(1, retries + 2):
            try:
                response = client.models.embed_content(
                    model=resolved_model,
                    contents=cleaned_texts,
                    config=embed_config,
                )
                raw_embeddings = getattr(response, "embeddings", None)
                if not raw_embeddings or len(raw_embeddings) != len(cleaned_texts):
                    raise AIResponseError(
                        f"Gemini returned unexpected embedding count: "
                        f"{len(raw_embeddings or [])} vs {len(cleaned_texts)}."
                    )
                vectors: list[list[float]] = []
                for vec_obj in raw_embeddings:
                    vals = getattr(vec_obj, "values", None)
                    if not vals:
                        raise AIResponseError("Gemini returned an empty embedding vector.")
                    vectors.append([float(v) for v in vals])

                latency_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
                log_event(
                    f"Gemini embeddings succeeded: model={resolved_model}, count={len(vectors)}, "
                    f"dims={len(vectors[0])}, attempts={attempt}, latency_ms={latency_ms}",
                    logger_name="ai_engine",
                )
                return vectors
            except Exception as exc:
                mapped_err, retryable = self._classify_exception(exc)
                if not retryable or attempt > retries:
                    log_event(
                        f"Gemini embeddings failed ({type(mapped_err).__name__}) "
                        f"on attempt {attempt}: {self._sanitize_error_text(str(mapped_err))}",
                        logger_name="ai_engine",
                        level=40,
                    )
                    raise mapped_err from exc

                delay = base_backoff * (2 ** (attempt - 1))
                log_event(
                    f"Transient Gemini embedding error ({type(mapped_err).__name__}) on attempt "
                    f"{attempt}/{retries + 1}; retrying in {delay:.1f}s.",
                    logger_name="ai_engine",
                    level=30,
                )
                if delay > 0:
                    time.sleep(delay)

        raise AIResponseError("Gemini embedding failed cleanly.")


def create_ai_engine(settings: Optional[Settings] = None) -> GeminiAIEngine:
    """Factory returning a configured GeminiAIEngine without calling the API."""
    return GeminiAIEngine(settings=settings)
