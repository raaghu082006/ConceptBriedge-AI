"""Authentication routes: registration, login, demo session, logout, and active profile inspection."""

from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status

from api.dependencies import (
    AuthenticatedContext,
    SESSION_COOKIE_NAME,
    get_api_settings,
    get_current_auth_context,
    get_db_path,
)
from api.schemas.auth import (
    AuthTokenResponse,
    ForgotPasswordRequest,
    LanguagePreferenceRequest,
    LoginRequest,
    ReactAuthUser,
    RegisterRequest,
    StudentPublic,
)
from api.schemas.common import APIMessageResponse
from config.settings import Settings
from database.db import DatabaseValidationError, DuplicateRecordError
from database.subject_ops import (
    ensure_demo_student_with_subjects,
    list_subjects_for_student,
    update_student_language_record,
)
from database.subscription_ops import (
    activate_trial_on_registration,
    get_student_subscription_status,
)
from modules.auth import (
    AuthConfigurationError,
    InvalidCredentialsError,
    authenticate_student,
    create_access_token,
    hash_password,
    register_student_account,
    revoke_access_token,
)

router = APIRouter(prefix="/api/auth", tags=["Authentication"])


def _to_react_user(student: dict) -> ReactAuthUser:
    raw_lang = str(student.get("preferred_language") or "").strip().lower()
    lang = raw_lang if raw_lang in {"english", "hindi", "kannada"} else None
    return ReactAuthUser(
        id=str(student["id"]),
        name=str(student["name"]),
        email=str(student.get("email") or ""),
        isDemo=bool(student.get("is_demo", False)),
        preferredLanguage=lang,  # type: ignore[arg-type]
        languageOnboarded=lang is not None,
        createdAt=str(student.get("created_at") or ""),
    )


def _set_session_cookie(
    request: Request,
    response: Response,
    token: str,
    *,
    remember_me: bool,
) -> None:
    is_https = request.url.scheme == "https" or "https" in (
        request.headers.get("x-forwarded-proto") or ""
    )
    response.set_cookie(
        key=SESSION_COOKIE_NAME,
        value=token,
        path="/",
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
        max_age=14 * 24 * 60 * 60 if remember_me else None,
    )


def _clear_session_cookie(request: Request, response: Response) -> None:
    is_https = request.url.scheme == "https" or "https" in (
        request.headers.get("x-forwarded-proto") or ""
    )
    response.delete_cookie(
        key=SESSION_COOKIE_NAME,
        path="/",
        httponly=True,
        samesite="none" if is_https else "lax",
        secure=is_https,
    )


@router.post(
    "/register",
    response_model=AuthTokenResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Register a new student account",
)
def register(
    payload: RegisterRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthTokenResponse:
    """Create a password-hashed student account and set signed HttpOnly + Bearer credentials."""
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

    sub = activate_trial_on_registration(
        int(student["id"]),
        student.get("email"),
        settings=settings,
        db_path=db_path,
    )
    _set_session_cookie(request, response, token, remember_me=payload.rememberMe)
    return AuthTokenResponse(
        access_token=token,
        expires_at=exp_ts,
        student=StudentPublic(**student),
        token=token,
        user=_to_react_user(student),
        subjects=[],
        subscription=sub,
    )


@router.post(
    "/login",
    response_model=AuthTokenResponse,
    summary="Authenticate student and issue session credentials",
)
def login(
    payload: LoginRequest,
    request: Request,
    response: Response,
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthTokenResponse:
    """Verify student email/password credentials and return token, cookie, and owned subjects."""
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

    subjects = list_subjects_for_student(int(student["id"]), db_path=db_path)
    sub = get_student_subscription_status(int(student["id"]), settings=settings, db_path=db_path)
    _set_session_cookie(request, response, token, remember_me=payload.rememberMe)
    return AuthTokenResponse(
        access_token=token,
        expires_at=exp_ts,
        student=StudentPublic(**student),
        token=token,
        user=_to_react_user(student),
        subjects=subjects,
        subscription=sub,
    )


@router.post(
    "/demo",
    response_model=AuthTokenResponse,
    summary="Start an isolated SQLite-backed demo student session",
)
def demo_login(
    request: Request,
    response: Response,
    settings: Settings = Depends(get_api_settings),
    db_path: Path = Depends(get_db_path),
) -> AuthTokenResponse:
    """Ensure the demo student workspace exists in SQLite and issue a session token."""
    demo_pw = hash_password(secrets.token_urlsafe(24))
    student = ensure_demo_student_with_subjects(password_hash=demo_pw, db_path=db_path)
    token, exp_ts = create_access_token(student, settings=settings)
    subjects = list_subjects_for_student(int(student["id"]), db_path=db_path)
    sub = get_student_subscription_status(int(student["id"]), settings=settings, db_path=db_path)
    _set_session_cookie(request, response, token, remember_me=True)
    return AuthTokenResponse(
        access_token=token,
        expires_at=exp_ts,
        student=StudentPublic(**student),
        token=token,
        user=_to_react_user(student),
        subjects=subjects,
        subscription=sub,
    )


@router.post(
    "/logout",
    response_model=APIMessageResponse,
    summary="Logout and revoke current session token",
)
def logout(
    request: Request,
    response: Response,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> APIMessageResponse:
    """Revoke the caller's active token server-side and clear session cookie."""
    revoke_access_token(ctx.token, settings=ctx.settings, db_path=db_path)
    _clear_session_cookie(request, response)
    return APIMessageResponse(message="Logged out successfully.")


@router.get(
    "/me",
    response_model=StudentPublic,
    summary="Get currently authenticated student profile and subjects",
)
def get_me(
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> StudentPublic:
    """Return public student profile and React workspace subjects without exposing secrets."""
    subjects = list_subjects_for_student(ctx.student_id, db_path=db_path)
    sub = get_student_subscription_status(ctx.student_id, settings=ctx.settings, db_path=db_path)
    return StudentPublic(
        **ctx.student,
        authenticated=True,
        user=_to_react_user(ctx.student),
        subjects=subjects,
        subscription=sub,
    )


@router.post(
    "/forgot-password",
    summary="Inspect password recovery support without fabricating email delivery",
)
def forgot_password(payload: ForgotPasswordRequest) -> dict:
    """Honest password recovery status when automated SMTP delivery is not configured."""
    return {
        "ok": False,
        "recoveryConfigured": False,
        "email": payload.email.strip(),
        "message": (
            "Automated email password recovery is not configured on this local server. "
            "Please sign in with your existing password, register a new student workspace, "
            "or explore the interactive Demo environment."
        ),
    }


@router.put(
    "/language",
    summary="Persist authenticated student's preferred learning & voice language",
)
@router.patch(
    "/language",
    summary="Update authenticated student's preferred learning & voice language",
)
def set_language_preference(
    payload: LanguagePreferenceRequest,
    ctx: AuthenticatedContext = Depends(get_current_auth_context),
    db_path: Path = Depends(get_db_path),
) -> dict:
    """Save English, Hindi, or Kannada preference to the authenticated student record."""
    updated = update_student_language_record(
        ctx.student_id,
        payload.language,
        db_path=db_path,
    )
    react_user = _to_react_user(updated)
    return {
        "ok": True,
        "preferredLanguage": react_user.preferredLanguage,
        "languageOnboarded": react_user.languageOnboarded,
        "user": react_user.model_dump(),
    }
