"""Centralized configuration management for ConceptBridge AI."""

from __future__ import annotations

import logging
import os
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal, Optional

from dotenv import load_dotenv
from pydantic import Field, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from utils.logger import log_config_issue, log_event, setup_logging

PROJECT_ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = PROJECT_ROOT.parent


def _resolve_default_env_file() -> Path:
    """Locate .env in backend/ first, falling back to repository root."""
    backend_env = PROJECT_ROOT / ".env"
    if backend_env.exists():
        return backend_env
    root_env = REPO_ROOT / ".env"
    if root_env.exists():
        return root_env
    return backend_env


class ConfigurationError(RuntimeError):
    """Raised when application configuration is invalid."""


def _empty_to_none(value: Any) -> Any:
    """Convert blank strings from environment variables into None."""
    if isinstance(value, str):
        stripped = value.strip()
        return stripped if stripped else None
    return value


class Settings(BaseSettings):
    """Validated application settings loaded from environment and .env files."""

    model_config = SettingsConfigDict(
        env_file=str(PROJECT_ROOT / ".env"),
        env_file_encoding="utf-8",
        case_sensitive=False,
        extra="ignore",
    )

    app_name: str = Field(default="ConceptBridge AI")
    app_env: Literal["development", "testing", "production"] = Field(
        default="development"
    )
    debug: bool = Field(default=True)

    database_path: Path = Field(default=Path("data/conceptbridge.db"))
    upload_dir: Path = Field(default=Path("uploads"))
    log_dir: Path = Field(default=Path("logs"))
    max_upload_size_mb: int = Field(default=25, ge=1, le=500)
    max_pdf_pages: int = Field(default=150, ge=1, le=2000)
    min_extractable_chars: int = Field(default=50, ge=1, le=10000)
    default_chunk_size: int = Field(default=1000, ge=100, le=10000)
    default_chunk_overlap: int = Field(default=150, ge=0, le=2000)

    llm_provider: Optional[str] = Field(default=None)
    llm_api_key: Optional[str] = Field(default=None, repr=False)
    llm_model: Optional[str] = Field(default=None)
    embedding_model: str = Field(default="gemini-embedding-001")
    embedding_batch_size: int = Field(default=16, ge=1, le=100)
    api_timeout_seconds: int = Field(default=30, ge=1, le=600)
    ai_max_retries: int = Field(default=3, ge=0, le=10)
    ai_retry_backoff_seconds: float = Field(default=1.0, ge=0.1, le=30.0)
    concept_batch_size: int = Field(default=4, ge=1, le=20)
    concept_max_malformed_retries: int = Field(default=2, ge=0, le=5)
    auth_secret_key: Optional[str] = Field(default=None, repr=False)
    auth_token_ttl_minutes: int = Field(default=720, ge=5, le=43200)
    cors_allowed_origins: list[str] | str = Field(
        default_factory=lambda: [
            "http://localhost:3000",
            "http://127.0.0.1:3000",
            "http://localhost:5173",
            "http://127.0.0.1:5173",
            "http://localhost:8501",
            "http://127.0.0.1:8501",
        ]
    )
    max_api_request_bytes: int = Field(default=30 * 1024 * 1024, ge=1024)

    # Subscription, Free Trial & Razorpay Payment Configuration
    trial_days: int = Field(default=15, ge=1, le=90)
    subscription_cancellation_policy: Literal["period_end", "immediate"] = Field(
        default="period_end"
    )
    basic_plan_price_inr: int = Field(default=299, ge=0)
    pro_plan_price_inr: int = Field(default=699, ge=0)
    razorpay_key_id: Optional[str] = Field(default=None)
    razorpay_key_secret: Optional[str] = Field(default=None, repr=False)
    razorpay_webhook_secret: Optional[str] = Field(default=None, repr=False)
    razorpay_mode: Literal["test", "live"] = Field(default="test")
    tax_rate_percent: float = Field(default=0.0, ge=0.0, le=50.0)
    payment_sandbox_mode: bool = Field(default=False)

    # Configurable Multilingual Text-to-Speech (Hindi / Kannada / Indian English)
    tts_provider: Literal["none", "google_cloud", "custom_http"] = Field(default="none")
    google_application_credentials: Optional[Path] = Field(default=None)
    google_cloud_project: Optional[str] = Field(default=None)
    tts_api_key: Optional[str] = Field(default=None, repr=False)
    tts_custom_endpoint: Optional[str] = Field(default=None)
    tts_default_language: str = Field(default="kn-IN")
    tts_voice_en_in: str = Field(default="en-IN-Standard-A")
    tts_voice_hi_in: str = Field(default="hi-IN-Standard-A")
    tts_voice_kn_in: str = Field(default="kn-IN-Standard-A")
    tts_cache_dir: Path = Field(default=Path("data/tts_cache"))

    @field_validator("app_name")
    @classmethod
    def validate_app_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("APP_NAME must not be empty.")
        return cleaned

    @field_validator("app_env", mode="before")
    @classmethod
    def normalize_app_env(cls, value: Any) -> str:
        if isinstance(value, str):
            return value.strip().lower()
        return str(value)

    @field_validator(
        "llm_provider",
        "llm_api_key",
        "llm_model",
        "auth_secret_key",
        "razorpay_key_id",
        "razorpay_key_secret",
        "razorpay_webhook_secret",
        "google_cloud_project",
        "tts_api_key",
        "tts_custom_endpoint",
        mode="before",
    )
    @classmethod
    def normalize_optional_str(cls, value: Any) -> Optional[str]:
        return _empty_to_none(value)

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def parse_cors_origins(cls, value: Any) -> list[str]:
        if value is None:
            return [
                "http://localhost:3000",
                "http://127.0.0.1:3000",
                "http://localhost:5173",
                "http://127.0.0.1:5173",
            ]
        if isinstance(value, str):
            stripped = value.strip()
            if not stripped:
                return []
            if stripped.startswith("["):
                import json

                parsed = json.loads(stripped)
                if isinstance(parsed, list):
                    return [str(o).strip().rstrip("/") for o in parsed if str(o).strip()]
            return [part.strip().rstrip("/") for part in stripped.split(",") if part.strip()]
        if isinstance(value, (list, tuple)):
            return [str(o).strip().rstrip("/") for o in value if str(o).strip()]
        raise ValueError("CORS_ALLOWED_ORIGINS must be a comma-separated string or list.")

    @field_validator("embedding_model", mode="before")
    @classmethod
    def validate_embedding_model(cls, value: Any) -> str:
        cleaned = _empty_to_none(value)
        return str(cleaned) if cleaned else "gemini-embedding-001"

    @field_validator("database_path", "upload_dir", "log_dir", "tts_cache_dir", mode="before")
    @classmethod
    def validate_non_empty_path(cls, value: Any) -> Path:
        if value is None or (isinstance(value, str) and not value.strip()):
            raise ValueError("Configured path must not be empty.")
        return Path(value)

    @model_validator(mode="after")
    def resolve_relative_paths(self) -> "Settings":
        """Resolve relative paths against the ConceptBridgeAI project root."""
        if not self.database_path.is_absolute():
            self.database_path = (PROJECT_ROOT / self.database_path).resolve()
        if not self.upload_dir.is_absolute():
            self.upload_dir = (PROJECT_ROOT / self.upload_dir).resolve()
        if not self.log_dir.is_absolute():
            self.log_dir = (PROJECT_ROOT / self.log_dir).resolve()
        if not self.tts_cache_dir.is_absolute():
            self.tts_cache_dir = (PROJECT_ROOT / self.tts_cache_dir).resolve()
        if (
            self.google_application_credentials is not None
            and not self.google_application_credentials.is_absolute()
        ):
            self.google_application_credentials = (
                PROJECT_ROOT / self.google_application_credentials
            ).resolve()

        if str(self.database_path).endswith(os.sep) or self.database_path.is_dir():
            raise ValueError("DATABASE_PATH must point to a SQLite file, not a directory.")

        if self.app_env == "production":
            if not self.auth_secret_key or len(self.auth_secret_key) < 16:
                raise ValueError(
                    "AUTH_SECRET_KEY (at least 16 characters) is required when APP_ENV=production."
                )
            if "*" in self.cors_allowed_origins:
                raise ValueError(
                    "Wildcard '*' CORS_ALLOWED_ORIGINS is not permitted when APP_ENV=production."
                )

        return self

    @property
    def project_root(self) -> Path:
        return PROJECT_ROOT

    @property
    def data_dir(self) -> Path:
        return self.database_path.parent

    @property
    def max_upload_size_bytes(self) -> int:
        return self.max_upload_size_mb * 1024 * 1024

    @property
    def is_llm_configured(self) -> bool:
        return bool(self.llm_provider and self.llm_api_key and self.llm_model)

    @property
    def is_razorpay_configured(self) -> bool:
        return bool(self.razorpay_key_id and self.razorpay_key_secret)

    @property
    def is_tts_configured(self) -> bool:
        if self.tts_provider == "google_cloud":
            creds_file_ok = bool(
                self.google_application_credentials is not None
                and self.google_application_credentials.is_file()
            )
            return creds_file_ok or bool(self.tts_api_key)
        if self.tts_provider == "custom_http":
            return bool(self.tts_custom_endpoint)
        return False

    def ensure_directories(self) -> dict[str, Path]:
        """Create required runtime directories (data, uploads, logs) safely."""
        directories = {
            "data_dir": self.data_dir,
            "upload_dir": self.upload_dir,
            "log_dir": self.log_dir,
        }
        for directory in directories.values():
            directory.mkdir(parents=True, exist_ok=True)
        return directories

    def safe_summary(self) -> dict[str, Any]:
        """Return non-sensitive settings metadata safe for logs and diagnostics."""
        return {
            "app_name": self.app_name,
            "app_env": self.app_env,
            "debug": self.debug,
            "database_path": str(self.database_path),
            "upload_dir": str(self.upload_dir),
            "log_dir": str(self.log_dir),
            "max_upload_size_mb": self.max_upload_size_mb,
            "max_pdf_pages": self.max_pdf_pages,
            "min_extractable_chars": self.min_extractable_chars,
            "default_chunk_size": self.default_chunk_size,
            "default_chunk_overlap": self.default_chunk_overlap,
            "llm_provider": self.llm_provider or "not_set",
            "llm_model": self.llm_model or "not_set",
            "embedding_model": self.embedding_model,
            "llm_api_key": "configured" if self.llm_api_key else "not_set",
            "auth_secret_key": "configured" if self.auth_secret_key else "runtime_ephemeral",
            "razorpay_configured": self.is_razorpay_configured,
            "razorpay_mode": self.razorpay_mode,
            "payment_sandbox_mode": self.payment_sandbox_mode and self.app_env != "production",
            "tts_provider": self.tts_provider,
            "tts_configured": self.is_tts_configured,
            "tts_voices": {
                "en-IN": self.tts_voice_en_in,
                "hi-IN": self.tts_voice_hi_in,
                "kn-IN": self.tts_voice_kn_in,
            },
            "cors_allowed_origins_count": len(self.cors_allowed_origins),
            "api_timeout_seconds": self.api_timeout_seconds,
        }


def load_settings(env_file: Optional[Path | str] = None) -> Settings:
    """Load and validate application settings from environment and optional .env file."""
    resolved_env_file = (
        Path(env_file) if env_file is not None else _resolve_default_env_file()
    )
    if resolved_env_file.exists():
        load_dotenv(dotenv_path=resolved_env_file, override=False)

    try:
        if env_file is not None or resolved_env_file.exists():
            settings = Settings(_env_file=str(resolved_env_file))
        else:
            settings = Settings()
    except ValidationError as exc:
        setup_logging()
        log_config_issue(f"Invalid application configuration: {exc}", level=logging.ERROR)
        raise ConfigurationError(f"Invalid application configuration: {exc}") from exc

    settings.ensure_directories()
    log_level = logging.INFO if not settings.debug else logging.INFO
    setup_logging(log_dir=settings.log_dir, level=log_level)

    if not settings.is_llm_configured:
        log_config_issue(
            "LLM credentials are not fully configured; AI features remain disabled until LLM_PROVIDER, LLM_API_KEY, and LLM_MODEL are set.",
            level=logging.WARNING,
        )

    log_event(f"Configuration loaded: {settings.safe_summary()}", logger_name="config")
    return settings


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated Settings instance."""
    return load_settings()


def reload_settings() -> Settings:
    """Clear cached settings and reload from current environment."""
    get_settings.cache_clear()
    return get_settings()
