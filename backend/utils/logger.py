"""Centralized logging configuration and helpers for ConceptBridge AI."""

from __future__ import annotations

import logging
import re
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Any, Optional

PROJECT_ROOT = Path(__file__).resolve().parent.parent
DEFAULT_LOG_DIR = PROJECT_ROOT / "logs"
DEFAULT_LOG_FILE = "conceptbridge.log"

_SENSITIVE_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(
            r"(?i)(llm_api_key|api_key|apikey|secret|token|password|authorization)"
            r"(\s*[=:]\s*)([^\s,;\"']+)"
        ),
        r"\1\2[REDACTED]",
    ),
    (
        re.compile(r"(?i)(Bearer\s+)([A-Za-z0-9._\-]+)"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\b(sk-[A-Za-z0-9_\-]{8,}|AIza[A-Za-z0-9_\-]{12,}|rzp_(?:live|test)_[A-Za-z0-9]{6,})\b"),
        "[REDACTED_KEY]",
    ),
)

_LOG_FORMAT = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"
_DATE_FORMAT = "%Y-%m-%d %H:%M:%S"


def redact_sensitive_data(message: str) -> str:
    """Mask potential API keys, tokens, and secrets in log text."""
    sanitized = message
    for pattern, replacement in _SENSITIVE_PATTERNS:
        sanitized = pattern.sub(replacement, sanitized)
    return sanitized


class SensitiveDataFilter(logging.Filter):
    """Logging filter that strips sensitive credentials from log records."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = redact_sensitive_data(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: redact_sensitive_data(str(v)) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    redact_sensitive_data(arg) if isinstance(arg, str) else arg
                    for arg in record.args
                )
        return True


def setup_logging(
    log_dir: Optional[Path | str] = None,
    log_file: str = DEFAULT_LOG_FILE,
    level: int = logging.INFO,
    enable_console: bool = False,
) -> logging.Logger:
    """Configure the root 'conceptbridge' logger with file rotation and redaction."""
    resolved_dir = Path(log_dir) if log_dir is not None else DEFAULT_LOG_DIR
    resolved_dir.mkdir(parents=True, exist_ok=True)
    log_path = resolved_dir / log_file

    logger = logging.getLogger("conceptbridge")
    logger.setLevel(level)
    logger.propagate = False

    # Avoid adding duplicate handlers for the same target log file.
    target_path_str = str(log_path.resolve())
    has_file_handler = any(
        isinstance(h, logging.FileHandler)
        and getattr(h, "baseFilename", None) == target_path_str
        for h in logger.handlers
    )

    formatter = logging.Formatter(_LOG_FORMAT, datefmt=_DATE_FORMAT)
    sensitive_filter = SensitiveDataFilter()

    if not has_file_handler:
        file_handler = RotatingFileHandler(
            log_path,
            maxBytes=2 * 1024 * 1024,
            backupCount=3,
            encoding="utf-8",
        )
        file_handler.setLevel(level)
        file_handler.setFormatter(formatter)
        file_handler.addFilter(sensitive_filter)
        logger.addHandler(file_handler)

    if enable_console and not any(
        isinstance(h, logging.StreamHandler) and not isinstance(h, logging.FileHandler)
        for h in logger.handlers
    ):
        stream_handler = logging.StreamHandler()
        stream_handler.setLevel(level)
        stream_handler.setFormatter(formatter)
        stream_handler.addFilter(sensitive_filter)
        logger.addHandler(stream_handler)

    return logger


def get_logger(name: str = "conceptbridge") -> logging.Logger:
    """Return a child logger under 'conceptbridge', initializing logging if needed."""
    root_logger = logging.getLogger("conceptbridge")
    if not root_logger.handlers:
        setup_logging()

    if name == "conceptbridge" or name.startswith("conceptbridge."):
        return logging.getLogger(name)
    return logging.getLogger(f"conceptbridge.{name}")


def log_event(message: str, logger_name: str = "app", level: int = logging.INFO) -> None:
    """Log a standard application event."""
    get_logger(logger_name).log(level, redact_sensitive_data(message))


def log_config_issue(message: str, level: int = logging.WARNING) -> None:
    """Log a configuration warning or error safely."""
    get_logger("config").log(level, redact_sensitive_data(message))


def log_database_error(operation: str, error: Exception) -> None:
    """Log a database error with operation context."""
    get_logger("database").error(
        "Database error during '%s': %s",
        operation,
        redact_sensitive_data(str(error)),
    )


def log_unexpected_exception(
    context: str, error: Exception, extra: Optional[dict[str, Any]] = None
) -> None:
    """Log an unexpected exception with stack trace and sanitized context."""
    detail = f" ({extra})" if extra else ""
    get_logger("app").exception(
        "Unexpected error in %s%s: %s",
        context,
        redact_sensitive_data(detail),
        redact_sensitive_data(str(error)),
    )
