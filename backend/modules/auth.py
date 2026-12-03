"""Secure password hashing, signed expiring bearer tokens, and student authentication."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
from pathlib import Path
import secrets
import time
from typing import Any, Optional

from pydantic import BaseModel

from config.settings import Settings, get_settings
from database.operations import (
    get_student,
    get_student_auth_record,
    is_token_revoked,
    register_student_credentials,
    revoke_auth_token,
)
from utils.logger import log_event

_PBKDF2_ITERATIONS = 240_000
_RUNTIME_FALLBACK_SECRET = secrets.token_urlsafe(48)
_DEV_SECRET_CACHE: dict[str, str] = {}


class AuthError(Exception):
    """Base authentication/authorization failure."""


class AuthConfigurationError(AuthError):
    """Raised when token signing configuration is invalid."""


class InvalidCredentialsError(AuthError):
    """Raised when email/password verification fails."""


class InvalidTokenError(AuthError):
    """Raised when a bearer token is malformed, revoked, or fails signature verification."""


class TokenExpiredError(InvalidTokenError):
    """Raised when a bearer token has passed its expiration timestamp."""


class TokenPayload(BaseModel):
    """Verified claims extracted from a signed bearer token."""

    sub: int
    email: str
    jti: str
    iat: int
    exp: int


def _b64url_encode(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def _b64url_decode(encoded: str) -> bytes:
    padding = "=" * (-len(encoded) % 4)
    return base64.urlsafe_b64decode(encoded + padding)


def _resolve_signing_secret(settings: Optional[Settings] = None) -> bytes:
    cfg = settings or get_settings()
    secret = cfg.auth_secret_key
    if secret:
        return secret.encode("utf-8")
    if cfg.app_env == "production":
        raise AuthConfigurationError(
            "AUTH_SECRET_KEY must be configured in production environment."
        )
    # Persist a local dev-only secret beside non-memory SQLite DBs so uvicorn --reload
    # or restarts do not unexpectedly log out active development sessions on refresh.
    db_path = getattr(cfg, "database_path", None)
    if db_path is not None and str(db_path) != ":memory:":
        secret_file = Path(db_path).resolve().parent / ".dev_auth_secret"
        cache_key = str(secret_file)
        if cache_key in _DEV_SECRET_CACHE:
            return _DEV_SECRET_CACHE[cache_key].encode("utf-8")
        try:
            if secret_file.is_file():
                persisted = secret_file.read_text(encoding="utf-8").strip()
                if len(persisted) >= 32:
                    _DEV_SECRET_CACHE[cache_key] = persisted
                    return persisted.encode("utf-8")
            secret_file.parent.mkdir(parents=True, exist_ok=True)
            generated = secrets.token_urlsafe(48)
            secret_file.write_text(generated, encoding="utf-8")
            _DEV_SECRET_CACHE[cache_key] = generated
            return generated.encode("utf-8")
        except OSError:
            pass
    return _RUNTIME_FALLBACK_SECRET.encode("utf-8")


def hash_password(password: str) -> str:
    """Hash a password cleanly using PBKDF2-HMAC-SHA256 with a random 16-byte salt."""
    if not isinstance(password, str) or len(password) < 8:
        raise ValueError("Password must be at least 8 characters long.")
    if len(password) > 128:
        raise ValueError("Password exceeds maximum allowed length (128 characters).")
    salt = secrets.token_bytes(16)
    derived = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        _PBKDF2_ITERATIONS,
    )
    return (
        f"pbkdf2_sha256${_PBKDF2_ITERATIONS}$"
        f"{_b64url_encode(salt)}${_b64url_encode(derived)}"
    )


def verify_password(password: str, stored_hash: Optional[str]) -> bool:
    """Verify a plaintext password against a stored PBKDF2 hash in constant time."""
    if not password or not stored_hash or not isinstance(stored_hash, str):
        return False
    parts = stored_hash.split("$")
    if len(parts) != 4 or parts[0] != "pbkdf2_sha256":
        return False
    try:
        iterations = int(parts[1])
        salt = _b64url_decode(parts[2])
        expected = _b64url_decode(parts[3])
    except (ValueError, TypeError):
        return False
    if iterations < 10_000 or not salt or not expected:
        return False
    candidate = hashlib.pbkdf2_hmac(
        "sha256",
        password.encode("utf-8"),
        salt,
        iterations,
    )
    return hmac.compare_digest(candidate, expected)


def create_access_token(
    student: dict[str, Any],
    *,
    ttl_minutes: Optional[int] = None,
    settings: Optional[Settings] = None,
) -> tuple[str, int]:
    """Create a signed, expiring HMAC-SHA256 access token and return (token, exp_ts)."""
    cfg = settings or get_settings()
    secret = _resolve_signing_secret(cfg)
    now_ts = int(time.time())
    ttl = ttl_minutes if ttl_minutes is not None else cfg.auth_token_ttl_minutes
    exp_ts = now_ts + (int(ttl) * 60 if ttl_minutes is not None else max(1, int(ttl)) * 60)

    payload = {
        "sub": int(student["id"]),
        "email": str(student.get("email") or ""),
        "jti": secrets.token_urlsafe(18),
        "iat": now_ts,
        "exp": exp_ts,
    }
    payload_bytes = json.dumps(payload, separators=(",", ":"), sort_keys=True).encode("utf-8")
    payload_b64 = _b64url_encode(payload_bytes)
    sig = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
    token = f"v1.{payload_b64}.{_b64url_encode(sig)}"
    return token, exp_ts


def verify_access_token(
    token: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> TokenPayload:
    """Validate token signature, expiry, revocation status, and active student identity."""
    if not isinstance(token, str) or not token.strip():
        raise InvalidTokenError("Missing authentication token.")
    parts = token.strip().split(".")
    if len(parts) != 3 or parts[0] != "v1":
        raise InvalidTokenError("Malformed authentication token.")

    _, payload_b64, sig_b64 = parts
    cfg = settings or get_settings()
    secret = _resolve_signing_secret(cfg)
    expected_sig = hmac.new(secret, payload_b64.encode("ascii"), hashlib.sha256).digest()
    try:
        provided_sig = _b64url_decode(sig_b64)
    except Exception as exc:
        raise InvalidTokenError("Invalid token encoding.") from exc

    if not hmac.compare_digest(provided_sig, expected_sig):
        raise InvalidTokenError("Invalid token signature.")

    try:
        raw_payload = json.loads(_b64url_decode(payload_b64).decode("utf-8"))
        claims = TokenPayload.model_validate(raw_payload)
    except Exception as exc:
        raise InvalidTokenError("Malformed token payload.") from exc

    if int(time.time()) >= claims.exp:
        raise TokenExpiredError("Authentication token has expired.")

    if is_token_revoked(claims.jti, db_path=db_path):
        raise InvalidTokenError("Authentication token has been revoked.")

    return claims


def register_student_account(
    name: str,
    email: str,
    password: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], str, int]:
    """Register a student with a hashed password and issue an initial access token."""
    pw_hash = hash_password(password)
    student = register_student_credentials(name, email, pw_hash, db_path=db_path)
    token, exp_ts = create_access_token(student, settings=settings)
    log_event(
        f"Registered authenticated student id={student['id']}.",
        logger_name="auth",
    )
    return student, token, exp_ts


def authenticate_student(
    email: str,
    password: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], str, int]:
    """Verify student credentials and return (public_student_dict, access_token, exp_ts)."""
    record = get_student_auth_record(email, db_path=db_path)
    if record is None or not verify_password(password, record.get("password_hash")):
        raise InvalidCredentialsError("Invalid email or password.")
    if not record.get("is_active", True):
        raise InvalidCredentialsError("Student account is inactive.")

    public_student = {k: v for k, v in record.items() if k != "password_hash"}
    token, exp_ts = create_access_token(public_student, settings=settings)
    log_event(
        f"Authenticated student id={public_student['id']}.",
        logger_name="auth",
    )
    return public_student, token, exp_ts


def get_authenticated_student(
    token: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> tuple[dict[str, Any], TokenPayload]:
    """Resolve verified bearer token into active student record and claims."""
    claims = verify_access_token(token, settings=settings, db_path=db_path)
    student = get_student(claims.sub, db_path=db_path)
    if student is None or not student.get("is_active", True):
        raise InvalidTokenError("Authenticated student account was not found or is inactive.")
    return student, claims


def revoke_access_token(
    token: str,
    *,
    settings: Optional[Settings] = None,
    db_path: Optional[Path | str] = None,
) -> None:
    """Revoke a verified token server-side on logout."""
    claims = verify_access_token(token, settings=settings, db_path=db_path)
    revoke_auth_token(claims.jti, claims.sub, claims.exp, db_path=db_path)
    log_event(
        f"Logged out and revoked token for student_id={claims.sub}.",
        logger_name="auth",
    )
