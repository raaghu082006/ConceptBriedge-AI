"""FastAPI dependency providers for settings, DB resolution, AI engine, and student auth."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any, Optional

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from config.settings import Settings, get_settings
from database.operations import get_document, get_concept, get_quiz, get_study_plan
from modules.ai_engine import GeminiAIEngine
from modules.auth import (
    AuthError,
    InvalidTokenError,
    TokenExpiredError,
    TokenPayload,
    get_authenticated_student,
)

_BEARER_SCHEME = HTTPBearer(auto_error=False)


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
    credentials: Optional[HTTPAuthorizationCredentials] = Depends(_BEARER_SCHEME),
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthenticatedContext:
    """Verify Bearer token and resolve the authenticated student without trusting client IDs."""
    if credentials is None or credentials.scheme.lower() != "bearer" or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication credentials were not provided.",
            headers={"WWW-Authenticate": "Bearer"},
        )
    try:
        student, claims = get_authenticated_student(
            credentials.credentials,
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
        token=credentials.credentials,
        settings=settings,
    )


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
