"""Logging setup with strict API-key redaction and rotating file output."""

from __future__ import annotations

import logging
import os
import re
import threading
from logging.handlers import RotatingFileHandler
from pathlib import Path

from global_rewriter import APP_NAME

_SECRET_LOCK = threading.Lock()
_REGISTERED_SECRETS: set[str] = set()

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (
        re.compile(r"(?i)(authorization\s*[:=]\s*bearer\s+)[^\s\"',;}\]]+"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"(?i)(bearer\s+)[A-Za-z0-9._\-+/=]{8,}"),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"\bsk-[A-Za-z0-9_\-]{8,}\b"),
        "[REDACTED]",
    ),
    (
        re.compile(r"\bAIza[A-Za-z0-9_\-]{16,}\b"),
        "[REDACTED]",
    ),
    (
        re.compile(r"(?i)((?:api[_-]?key|x-api-key|secret|token)\s*[:=]\s*[\"']?)[^\s\"',;}\]]+"),
        r"\1[REDACTED]",
    ),
)


def register_secret(secret: str | None) -> None:
    """Register an active secret so it is unconditionally redacted from all logs."""
    if not secret:
        return
    cleaned = secret.strip()
    if len(cleaned) < 4:
        return
    with _SECRET_LOCK:
        _REGISTERED_SECRETS.add(cleaned)


def clear_registered_secrets() -> None:
    """Clear registered secrets (intended for tests)."""
    with _SECRET_LOCK:
        _REGISTERED_SECRETS.clear()


def sanitize_text(text: str) -> str:
    """Redact registered secrets and common API key/Bearer token patterns."""
    if not text:
        return text
    result = text
    with _SECRET_LOCK:
        secrets_snapshot = sorted(_REGISTERED_SECRETS, key=len, reverse=True)
    for secret in secrets_snapshot:
        if secret in result:
            result = result.replace(secret, "[REDACTED]")
    for pattern, repl in _SECRET_PATTERNS:
        result = pattern.sub(repl, result)
    return result


class RedactingFormatter(logging.Formatter):
    """Formatter that redacts secrets from both message text and formatted exceptions."""

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return sanitize_text(formatted)


class SecretRedactionFilter(logging.Filter):
    """Extra defense-in-depth filter redacting message fields before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        if isinstance(record.msg, str):
            record.msg = sanitize_text(record.msg)
        if record.args:
            if isinstance(record.args, dict):
                record.args = {
                    k: sanitize_text(v) if isinstance(v, str) else v
                    for k, v in record.args.items()
                }
            elif isinstance(record.args, tuple):
                record.args = tuple(
                    sanitize_text(a) if isinstance(a, str) else a
                    for a in record.args
                )
        return True


def get_default_log_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / APP_NAME / "logs"


def init_logging(
    log_dir: Path | None = None,
    level: int = logging.INFO,
) -> Path:
    """Configure rotating file logging with mandatory secret redaction."""
    target_dir = log_dir or get_default_log_dir()
    target_dir.mkdir(parents=True, exist_ok=True)
    log_path = target_dir / "rewriter.log"

    formatter = RedactingFormatter(
        fmt="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    redaction_filter = SecretRedactionFilter()

    file_handler = RotatingFileHandler(
        log_path,
        maxBytes=1_000_000,
        backupCount=3,
        encoding="utf-8",
    )
    file_handler.setLevel(level)
    file_handler.setFormatter(formatter)
    file_handler.addFilter(redaction_filter)

    app_logger = logging.getLogger("global_rewriter")
    app_logger.setLevel(level)
    app_logger.propagate = False
    for existing in list(app_logger.handlers):
        app_logger.removeHandler(existing)
        try:
            existing.close()
        except Exception:
            pass
    app_logger.addHandler(file_handler)

    # Silence noisy HTTP libraries so request headers/URLs never leak into logs.
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    logging.getLogger("comtypes").setLevel(logging.WARNING)

    return log_path
