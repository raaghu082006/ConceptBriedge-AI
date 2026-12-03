"""Secure local authentication and user learning telemetry using SQLite.

Uses Python standard library cryptography:
- PBKDF2-HMAC-SHA256 (200,000 iterations) with per-user 16-byte random salts.
- Constant-time hash comparison via hmac.compare_digest.
- SHA-256 hashed remember-me tokens and short-lived password reset codes.
No hardcoded passwords or external paid auth services are used.
"""

from __future__ import annotations

import hashlib
import hmac
import re
import secrets
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Dict, Iterator, List, Optional, Tuple

SUPPORTED_LANGUAGES = ("English", "Kannada", "Hindi")
PBKDF2_ITERATIONS = 200_000
DEFAULT_DB_PATH = Path(__file__).resolve().parent.parent / "data" / "conceptbridge.db"

_EMAIL_RE = re.compile(r"^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$")


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def _connect(db_path: Path | str | None = None) -> Iterator[sqlite3.Connection]:
    path = Path(db_path or DEFAULT_DB_PATH)
    path.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(path), timeout=10)
    conn.row_factory = sqlite3.Row
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_auth_db(db_path: Path | str | None = None) -> None:
    """Create authentication and user telemetry tables if they do not exist."""
    with _connect(db_path) as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS users (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                full_name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE,
                password_hash TEXT NOT NULL,
                preferred_language TEXT NOT NULL DEFAULT 'English',
                docs_analyzed INTEGER NOT NULL DEFAULT 0,
                created_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS remember_tokens (
                token_hash TEXT PRIMARY KEY,
                user_id INTEGER NOT NULL,
                expires_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );

            CREATE TABLE IF NOT EXISTS password_resets (
                email TEXT PRIMARY KEY,
                code_hash TEXT NOT NULL,
                expires_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS activity_log (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                user_id INTEGER NOT NULL,
                action TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL,
                FOREIGN KEY(user_id) REFERENCES users(id) ON DELETE CASCADE
            );
            """
        )


def hash_password(password: str) -> str:
    """Hash a password using PBKDF2-HMAC-SHA256 and a random 16-byte salt."""
    salt = secrets.token_bytes(16)
    digest = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, PBKDF2_ITERATIONS
    )
    return f"pbkdf2_sha256${PBKDF2_ITERATIONS}${salt.hex()}${digest.hex()}"


def verify_password(password: str, stored_hash: str) -> bool:
    """Verify a plaintext password against a stored PBKDF2-HMAC-SHA256 hash."""
    try:
        scheme, iter_str, salt_hex, digest_hex = stored_hash.split("$", 3)
        if scheme != "pbkdf2_sha256":
            return False
        iterations = int(iter_str)
        salt = bytes.fromhex(salt_hex)
        expected = bytes.fromhex(digest_hex)
    except Exception:
        return False

    actual = hashlib.pbkdf2_hmac(
        "sha256", password.encode("utf-8"), salt, iterations
    )
    return hmac.compare_digest(actual, expected)


def validate_email(email: str) -> Tuple[bool, str]:
    cleaned = email.strip().lower()
    if not cleaned:
        return False, "Please enter your email address."
    if not _EMAIL_RE.match(cleaned):
        return False, "Please enter a valid email address (for example: name@example.com)."
    return True, cleaned


def validate_password(password: str) -> Tuple[bool, str]:
    if len(password) < 8:
        return False, "Password must be at least 8 characters long."
    if not any(ch.isalpha() for ch in password) or not any(ch.isdigit() for ch in password):
        return False, "Password must include at least one letter and one number."
    return True, ""


def _row_to_user(row: sqlite3.Row) -> Dict:
    return {
        "id": int(row["id"]),
        "full_name": str(row["full_name"]),
        "email": str(row["email"]),
        "preferred_language": str(row["preferred_language"]),
        "docs_analyzed": int(row["docs_analyzed"]),
        "created_at": str(row["created_at"]),
    }


def register_user(
    full_name: str,
    email: str,
    password: str,
    confirm_password: str,
    preferred_language: str = "English",
    db_path: Path | str | None = None,
) -> Tuple[bool, str, Optional[Dict]]:
    """Validate inputs and create a new local user account."""
    init_auth_db(db_path)

    name_clean = re.sub(r"\s+", " ", full_name.strip())
    if len(name_clean) < 2:
        return False, "Please enter your full name (at least 2 characters).", None

    ok_email, email_or_err = validate_email(email)
    if not ok_email:
        return False, email_or_err, None

    ok_pw, pw_err = validate_password(password)
    if not ok_pw:
        return False, pw_err, None

    if password != confirm_password:
        return False, "Passwords do not match. Please re-enter carefully.", None

    lang = preferred_language if preferred_language in SUPPORTED_LANGUAGES else "English"
    pw_hash = hash_password(password)
    now_iso = _utc_now().isoformat()

    try:
        with _connect(db_path) as conn:
            cursor = conn.execute(
                """
                INSERT INTO users (full_name, email, password_hash, preferred_language, docs_analyzed, created_at)
                VALUES (?, ?, ?, ?, 0, ?)
                """,
                (name_clean, email_or_err, pw_hash, lang, now_iso),
            )
            user_id = cursor.lastrowid
            conn.execute(
                """
                INSERT INTO activity_log (user_id, action, detail, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (user_id, "Account Created", f"Joined ConceptBridge AI ({lang})", now_iso),
            )
            row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
            return True, "Account created successfully!", _row_to_user(row)
    except sqlite3.IntegrityError:
        return False, "An account with this email address already exists.", None


def authenticate_user(
    email: str,
    password: str,
    db_path: Path | str | None = None,
) -> Tuple[bool, str, Optional[Dict]]:
    """Authenticate an existing user by email and password."""
    init_auth_db(db_path)

    ok_email, email_or_err = validate_email(email)
    if not ok_email:
        return False, email_or_err, None

    if not password:
        return False, "Please enter your password.", None

    with _connect(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM users WHERE email = ?", (email_or_err,)
        ).fetchone()
        if row is None or not verify_password(password, row["password_hash"]):
            return False, "Invalid email address or password.", None

        conn.execute(
            """
            INSERT INTO activity_log (user_id, action, detail, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (int(row["id"]), "Signed In", "Entered ConceptBridge AI workspace", _utc_now().isoformat()),
        )
        return True, "Welcome back!", _row_to_user(row)


def _hash_token(raw_token: str) -> str:
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()


def create_remember_token(
    user_id: int,
    days_valid: int = 14,
    db_path: Path | str | None = None,
) -> str:
    """Create and persist a revocable opaque remember-me token."""
    init_auth_db(db_path)
    raw_token = secrets.token_urlsafe(32)
    token_hash = _hash_token(raw_token)
    expires = (_utc_now() + timedelta(days=days_valid)).isoformat()

    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT OR REPLACE INTO remember_tokens (token_hash, user_id, expires_at)
            VALUES (?, ?, ?)
            """,
            (token_hash, user_id, expires),
        )
    return raw_token


def verify_remember_token(
    raw_token: str,
    db_path: Path | str | None = None,
) -> Optional[Dict]:
    """Validate a remember-me token and return the associated user if active."""
    if not raw_token:
        return None
    init_auth_db(db_path)
    token_hash = _hash_token(raw_token)
    now_iso = _utc_now().isoformat()

    with _connect(db_path) as conn:
        row = conn.execute(
            """
            SELECT u.* FROM remember_tokens rt
            JOIN users u ON u.id = rt.user_id
            WHERE rt.token_hash = ? AND rt.expires_at > ?
            """,
            (token_hash, now_iso),
        ).fetchone()
        if row is None:
            return None
        return _row_to_user(row)


def revoke_remember_token(
    raw_token: str,
    db_path: Path | str | None = None,
) -> None:
    """Delete a remember-me token on logout."""
    if not raw_token:
        return
    init_auth_db(db_path)
    with _connect(db_path) as conn:
        conn.execute("DELETE FROM remember_tokens WHERE token_hash = ?", (_hash_token(raw_token),))


def request_password_reset(
    email: str,
    db_path: Path | str | None = None,
) -> Tuple[bool, str, Optional[str]]:
    """Generate a 6-digit single-use password reset code valid for 10 minutes."""
    init_auth_db(db_path)
    ok_email, email_or_err = validate_email(email)
    if not ok_email:
        return False, email_or_err, None

    with _connect(db_path) as conn:
        user = conn.execute("SELECT id FROM users WHERE email = ?", (email_or_err,)).fetchone()
        if user is None:
            return False, "No account found with that email address.", None

        code = f"{secrets.randbelow(900_000) + 100_000}"
        expires = (_utc_now() + timedelta(minutes=10)).isoformat()
        conn.execute(
            """
            INSERT OR REPLACE INTO password_resets (email, code_hash, expires_at)
            VALUES (?, ?, ?)
            """,
            (email_or_err, _hash_token(code), expires),
        )
    return True, "Verification code generated (valid for 10 minutes).", code


def complete_password_reset(
    email: str,
    code: str,
    new_password: str,
    confirm_password: str,
    db_path: Path | str | None = None,
) -> Tuple[bool, str]:
    """Verify the reset code and update the user's hashed password."""
    init_auth_db(db_path)
    ok_email, email_or_err = validate_email(email)
    if not ok_email:
        return False, email_or_err

    ok_pw, pw_err = validate_password(new_password)
    if not ok_pw:
        return False, pw_err

    if new_password != confirm_password:
        return False, "New passwords do not match."

    now_iso = _utc_now().isoformat()
    code_hash = _hash_token(code.strip())

    with _connect(db_path) as conn:
        reset_row = conn.execute(
            "SELECT * FROM password_resets WHERE email = ? AND expires_at > ?",
            (email_or_err, now_iso),
        ).fetchone()
        if reset_row is None or not hmac.compare_digest(reset_row["code_hash"], code_hash):
            return False, "Invalid or expired verification code."

        new_hash = hash_password(new_password)
        conn.execute(
            "UPDATE users SET password_hash = ? WHERE email = ?",
            (new_hash, email_or_err),
        )
        conn.execute("DELETE FROM password_resets WHERE email = ?", (email_or_err,))
        user_row = conn.execute("SELECT id FROM users WHERE email = ?", (email_or_err,)).fetchone()
        if user_row is not None:
            conn.execute(
                "DELETE FROM remember_tokens WHERE user_id = ?", (int(user_row["id"]),)
            )
            conn.execute(
                """
                INSERT INTO activity_log (user_id, action, detail, created_at)
                VALUES (?, ?, ?, ?)
                """,
                (int(user_row["id"]), "Password Reset", "Updated account password", now_iso),
            )
    return True, "Password updated successfully! You can now sign in."


def update_user_profile(
    user_id: int,
    full_name: str,
    preferred_language: str,
    db_path: Path | str | None = None,
) -> Tuple[bool, str, Optional[Dict]]:
    """Update a user's display name and preferred language."""
    init_auth_db(db_path)
    name_clean = re.sub(r"\s+", " ", full_name.strip())
    if len(name_clean) < 2:
        return False, "Full name must be at least 2 characters.", None

    lang = preferred_language if preferred_language in SUPPORTED_LANGUAGES else "English"
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE users SET full_name = ?, preferred_language = ? WHERE id = ?",
            (name_clean, lang, user_id),
        )
        conn.execute(
            """
            INSERT INTO activity_log (user_id, action, detail, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, "Profile Updated", f"Name: {name_clean} · Language: {lang}", _utc_now().isoformat()),
        )
        row = conn.execute("SELECT * FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return False, "User account not found.", None
        return True, "Profile saved successfully.", _row_to_user(row)


def change_user_password(
    user_id: int,
    current_password: str,
    new_password: str,
    confirm_password: str,
    db_path: Path | str | None = None,
) -> Tuple[bool, str]:
    """Change password for a logged-in user after verifying current password."""
    init_auth_db(db_path)
    with _connect(db_path) as conn:
        row = conn.execute("SELECT password_hash FROM users WHERE id = ?", (user_id,)).fetchone()
        if row is None:
            return False, "User account not found."
        if not verify_password(current_password, row["password_hash"]):
            return False, "Current password is incorrect."

    ok_pw, pw_err = validate_password(new_password)
    if not ok_pw:
        return False, pw_err
    if new_password != confirm_password:
        return False, "New passwords do not match."

    new_hash = hash_password(new_password)
    with _connect(db_path) as conn:
        conn.execute("UPDATE users SET password_hash = ? WHERE id = ?", (new_hash, user_id))
        conn.execute(
            """
            INSERT INTO activity_log (user_id, action, detail, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, "Security Updated", "Changed account password", _utc_now().isoformat()),
        )
    return True, "Password changed successfully."


def record_document_analyzed(
    user_id: int,
    filename: str,
    page_count: int,
    concept_count: int,
    db_path: Path | str | None = None,
) -> int:
    """Increment persisted documents analyzed count and record learning activity."""
    init_auth_db(db_path)
    now_iso = _utc_now().isoformat()
    with _connect(db_path) as conn:
        conn.execute(
            "UPDATE users SET docs_analyzed = docs_analyzed + 1 WHERE id = ?",
            (user_id,),
        )
        conn.execute(
            """
            INSERT INTO activity_log (user_id, action, detail, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (
                user_id,
                "Document Analyzed",
                f"{filename} ({page_count} pages · {concept_count} concepts)",
                now_iso,
            ),
        )
        row = conn.execute(
            "SELECT docs_analyzed FROM users WHERE id = ?", (user_id,)
        ).fetchone()
        return int(row["docs_analyzed"]) if row else 1


def log_user_activity(
    user_id: int,
    action: str,
    detail: str,
    db_path: Path | str | None = None,
) -> None:
    """Record a learning activity event for the signed-in user."""
    init_auth_db(db_path)
    with _connect(db_path) as conn:
        conn.execute(
            """
            INSERT INTO activity_log (user_id, action, detail, created_at)
            VALUES (?, ?, ?, ?)
            """,
            (user_id, action, detail, _utc_now().isoformat()),
        )


def get_user_activity(
    user_id: int,
    limit: int = 8,
    db_path: Path | str | None = None,
) -> List[Dict]:
    """Fetch recent learning activity entries for the user."""
    init_auth_db(db_path)
    with _connect(db_path) as conn:
        rows = conn.execute(
            """
            SELECT action, detail, created_at
            FROM activity_log
            WHERE user_id = ?
            ORDER BY id DESC
            LIMIT ?
            """,
            (user_id, limit),
        ).fetchall()
    return [
        {
            "action": str(r["action"]),
            "detail": str(r["detail"]),
            "created_at": str(r["created_at"]),
        }
        for r in rows
    ]
