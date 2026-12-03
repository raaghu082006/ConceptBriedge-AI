"""Authentication routes: registration, login, logout, and active profile inspection."""

from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, status

from api.dependencies import (
    AuthenticatedContext,
    get_api_settings,
    get_current_auth_context,
    get_db_path,
)
from api.schemas.auth import (
    AuthTokenResponse,
    LoginRequest,
    RegisterRequest,
    StudentPublic,
)
from api.schemas.common import APIMessageResponse
from config.settings import Settings
from database.db import DatabaseValidationError, DuplicateRecordError
from modules.auth import (
    AuthConfigurationError,
    InvalidCredentialsError,
    authenticate_student,
    register_student_account,
    revoke_access_token,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new student account",
)
def register(
    payload: RegisterRequest,
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthTokenResponse:
    """Create a password-hashed student account and return a signed bearer token."""
    try:
        student, token, exp_ts = register_student_account(
            payload.name,
            payload.email,
            payload.password,
            settings=settings,
            db_path=db_path,
        )
    except DuplicateRecordError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email address already exists.",
        ) from exc
    except (ValueError, DatabaseValidationError) as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=str(exc),
        ) from exc
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return AuthTokenResponse(
        access_token=token,
        expires_at=exp_ts,
        student=StudentPublic(**student),
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate student and issue bearer token",
)
def login(
    payload: LoginRequest,
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthTokenResponse:
    """Verify student email/password credentials and return an expiring bearer token."""
    try:
        student, token, exp_ts = authenticate_student(
            payload.email,
            payload.password,
            settings=settings,
            db_path=db_path,
        )
    except InvalidCredentialsError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail=str(exc),
            headers={"WWW-Authenticate": "Bearer"},
        ) from exc
    except AuthConfigurationError as exc:
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=str(exc),
        ) from exc

    return AuthTokenResponse(
        access_token=token,
        expires_at=exp_ts,
        student=StudentPublic(**student),
    )


@router.post(
    "/logout",
    response_model=APIMessageResponse,
    summary="Logout and revoke current bearer token",
)
def logout(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> APIMessageResponse:
    """Revoke the caller's active bearer token server-side."""
    revoke_access_token(ctx.token, settings=ctx.settings, db_path=db_path)
    return APIMessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=StudentPublic,
    summary="Get currently authenticated student profile",
)
def get_me(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
) -> StudentPublic:
    """Return the authenticated student's public profile (never returns password hashes)."""
    return StudentPublic(**ctx.student)
