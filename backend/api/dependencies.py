"""FastAPI dependency providers for settings, DB resolution, AI engine, and student auth."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config.settings import Settings, get_settings
from database.db import RecordNotFoundError
from database.operations import get_concept, get_document, get_quiz, get_study_plan
from database.subject_ops import require_subject_row
from database.subscription_ops import get_student_subscription_status
from modules.ai_engine import GeminiAIEngine
from modules.auth import (
    AuthError,
    InvalidTokenError,
    TokenExpiredError,
    TokenPayload,
    get_authenticated_student,
)

_BEARER_SCHEME = HTTPBearer(auto_error=False)
SESSION_COOKIE_NAME = "cb_session"


@dataclass
class AuthenticatedContext:
    """Verified student identity and token claims for protected endpoints."""

    student: dict[str, Any]
    claims: TokenPayload
    token: str
    settings: Settings

    @property
    def student_id(self) -> int:
        return int(self.student["id"])


def get_api_settings() -> Settings:
    """Provide application Settings instance cleanly (overrideable in tests)."""
    return get_settings()


def get_db_path(settings: Settings = Depends(get_api_settings)) -> Path:
    """Resolve active SQLite database path from Settings."""
    return settings.database_path


def get_ai_engine(settings: Settings = Depends(get_api_settings)) -> GeminiAIEngine:
    """Provide a GeminiAIEngine configured from current settings (overrideable in tests)."""
    return GeminiAIEngine(settings=settings)


def get_current_auth_context(
    request: Request,
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_BEARER_SCHEME),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthenticatedContext:
    """Verify Bearer token or HttpOnly session cookie (with CSRF check) cleanly."""
    bearer_token = (
        credentials.credentials.strip()
        if credentials is not None and credentials.scheme.lower() == "bearer" and credentials.credentials
        else ""
    )
    cookie_token = (request.cookies.get(SESSION_COOKIE_NAME) or "").strip()
    token = bearer_token or cookie_token

    if not token:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    # CSRF protection for cookie-authenticated state-changing requests
    if not bearer_token and cookie_token and request.method.upper() not in {"GET", "HEAD", "OPTIONS"}:
        xrw = (request.headers.get("x-requested-with") or "").strip()
        origin = (request.headers.get("origin") or "").strip()
        host = (request.headers.get("host") or "").strip()
        same_origin = bool(origin and host and host in origin)
        allowed_origin = bool(origin and origin in set(settings.cors_allowed_origins))
        if xrw != "ConceptBridgeAI" and not (same_origin or allowed_origin):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="Cross-origin cookie mutation rejected (missing CSRF header).",
            )

    try:
        student, claims = get_authenticated_student(
            token,
            settings=settings,
            db_path=db_path,
        )
    except TokenExpiredError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except (InvalidTokenError, AuthError) as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc

    return AuthenticatedContext(
        student=student,
        claims=claims,
        token=token,
        settings=settings,
    )


def require_active_subscription(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> AuthenticatedContext:
    """Enforce active 15-day trial, active paid subscription, or demo sandbox access."""
    sub = get_student_subscription_status(
        ctx.student_id,
        settings=ctx.settings,
        db_path=db_path,
    )
    if not sub.get("hasAccess", False):
        raise HTTPException(
            status_code=status.HTTP_402_PAYMENT_REQUIRED,
            detail=(
                "Your 15-day free trial or subscription has ended. "
                "Your learning history is preserved — upgrade in Pricing or Settings to unlock AI Tutor, quizzes, and explanations."
            ),
        )
    return ctx


def require_owned_subject(
    subject_id: str | int,
    student_id: int,
    *,
    db_path: Path,
) -> int:
    """Parse subject_id, verify existence, and enforce ownership strictly."""
    try:
        sid = int(subject_id)
    except (TypeError, ValueError) as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Subject '{subject_id}' was not found.",
        ) from exc
    try:
        require_subject_row(student_id, sid, db_path=db_path)
    except RecordNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except PermissionError as exc:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail=str(exc)) from exc
    return sid


def get_current_student(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
) -> dict[str, Any]:
    """Return authenticated public student dictionary."""
    return ctx.student


def require_owned_document(
    document_id: int,
    student_id: int,
    *,
    db_path: Path,
) -> dict[str, Any]:
    """Verify a document exists and belongs strictly to ``student_id``."""
    doc = get_document(document_id, db_path=db_path)
    if doc is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Document {document_id} was not found.",
        )
    if int(doc["student_id"]) != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own this document.",
        )
    return doc


def require_owned_concept(
    concept_id: int,
    student_id: int,
    *,
    db_path: Path,
) -> dict[str, Any]:
    """Verify an extracted concept exists and belongs strictly to ``student_id``."""
    concept = get_concept(concept_id, db_path=db_path)
    if concept is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Concept {concept_id} was not found.",
        )
    if int(concept["student_id"]) != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own this concept.",
        )
    return concept


def require_owned_quiz(
    quiz_id: int,
    student_id: int,
    *,
    db_path: Path,
) -> dict[str, Any]:
    """Verify a quiz exists and belongs strictly to ``student_id``."""
    quiz = get_quiz(quiz_id, db_path=db_path)
    if quiz is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Quiz {quiz_id} was not found.",
        )
    if int(quiz["student_id"]) != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own this quiz.",
        )
    return quiz


def require_owned_study_plan(
    plan_id: int,
    student_id: int,
    *,
    db_path: Path,
) -> dict[str, Any]:
    """Verify a study plan exists and belongs strictly to ``student_id``."""
    plan = get_study_plan(study_plan_id=plan_id, db_path=db_path)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Study plan {plan_id} was not found.",
        )
    if int(plan["student_id"]) != student_id:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Access denied: you do not own this study plan.",
        )
    return plan
