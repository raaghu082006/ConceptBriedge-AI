"""Common FastAPI response and health schemas."""

from __future__ import annotations

from typing import Optional

from pydantic import BaseModel


class APIErrorResponse(BaseModel):
    """Consistent error envelope returned across all API failures."""

    detail: str
    error_code: str = "error"


class APIMessageResponse(BaseModel):
    """Generic confirmation response."""

    message: str
    success: bool = True


class HealthResponse(BaseModel):
    """API and service readiness payload (never exposes secrets)."""

    status: str
    app_name: str
    database_valid: bool
    tables_count: int
    ai_configured: bool
    llm_model: Optional[str] = None
    embedding_model: str
