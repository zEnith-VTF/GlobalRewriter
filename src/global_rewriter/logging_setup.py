"""Logging setup with strict API-key redaction and rotating file output."""

from __future__ import annotations

import errno
import logging
import ntpath
import os
import re
import sys
import threading
import traceback
from collections.abc import Callable
from logging.handlers import RotatingFileHandler
from pathlib import Path
from types import TracebackType

from global_rewriter import APP_NAME

_SECRET_LOCK = threading.Lock()
_REGISTERED_SECRETS: set[str] = set()
_PROFILE = re.compile(r"(?i)([a-z]:[\\/]+users[\\/]+)[^\\/\r\n]+")
_URL = re.compile(r"""(?i)\b(?:https?|socks[45]h?)://[^\s<>"']+""")
_HANDLING = threading.local()

_SECRET_PATTERNS: tuple[tuple[re.Pattern[str], str], ...] = (
    (re.compile(r"""(?i)data:image/[^\s"'<>]+"""), "[REDACTED IMAGE]"),
    (
        re.compile(r"""(?i)(authorization["']?\s*[:=]\s*["']?(?:bearer|basic|token)\s+)[^\s"',;}\]]+"""),
        r"\1[REDACTED]",
    ),
    (
        re.compile(r"""(?i)(bearer\s+)[^\s"',;}\]]+"""),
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
        re.compile(
            r"""(?i)((?:api[_-]?key|x-api-key|secret|token|password|authorization)["']?\s*[:=]\s*["']?)"""
            r"""[^\s"',;}\]]+"""
        ),
        r"\1[REDACTED]",
    ),
)


def register_secret(secret: str | None) -> None:
    """Register an active secret so it is unconditionally redacted from all logs."""
    if not secret:
        return
    cleaned = secret.strip()
    if not cleaned:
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
    result = _PROFILE.sub(r"\g<1><USER>", text)
    result = _URL.sub("[REDACTED URL]", result)
    with _SECRET_LOCK:
        secrets_snapshot = sorted(_REGISTERED_SECRETS, key=len, reverse=True)
    for secret in secrets_snapshot:
        if secret in result:
            if len(secret) < 4:
                result = re.sub(r"(?<!\w)" + re.escape(secret) + r"(?!\w)", "[REDACTED]", result)
            else:
                result = result.replace(secret, "[REDACTED]")
    for pattern, repl in _SECRET_PATTERNS:
        result = pattern.sub(repl, result)
    return result


class RedactingFormatter(logging.Formatter):
    """Formatter that redacts secrets from both message text and formatted exceptions."""

    def format(self, record: logging.LogRecord) -> str:
        formatted = super().format(record)
        return sanitize_text(formatted)

    def formatException(self, ei) -> str:
        return safe_traceback(*ei)


class SecretRedactionFilter(logging.Filter):
    """Extra defense-in-depth filter redacting message fields before emission."""

    def filter(self, record: logging.LogRecord) -> bool:
        # Format first so redaction cannot corrupt a %-placeholder.
        record.msg = sanitize_text(record.getMessage())
        record.args = ()
        if record.exc_info:
            record.exc_text = safe_traceback(*record.exc_info)
        return True


def _safe_reason(error: BaseException) -> str:
    """Third-party exception arguments can contain an entire request or response."""
    if isinstance(error, OSError) and type(error.errno) is int:
        return errno.errorcode.get(error.errno, f"errno {error.errno}")
    if len(error.args) == 1 and isinstance(error.args[0], str):
        message = sanitize_text(error.args[0])
        if message.lower() in {"timed out", "connection reset", "permission denied", "file not found", "cancelled"}:
            return message
        if "<USER>" in message:
            return "[REDACTED] (profile <USER>)"
    return "[REDACTED]"


def safe_traceback(kind: type[BaseException], error: BaseException, tb: TracebackType | None) -> str:
    """Keep locations and safe error codes, never source lines, locals or arbitrary payloads."""
    if kind is None or error is None:
        return "[REDACTED]"
    lines = ["Traceback (most recent call last):"]
    for frame, line in traceback.walk_tb(tb):
        code = frame.f_code
        filename = ntpath.basename(code.co_filename)
        lines.append(f'  File "{filename}", line {line}, in {code.co_name}')
    lines.append(f"{kind.__name__}: {_safe_reason(error)}")
    return sanitize_text("\n".join(lines))


def report_uncaught_exception(
    kind: type[BaseException],
    error: BaseException,
    tb: TracebackType | None,
    *,
    on_main_error: Callable[[], None] | None = None,
) -> None:
    if issubclass(kind, (SystemExit, KeyboardInterrupt)) or getattr(_HANDLING, "active", False):
        return
    _HANDLING.active = True
    try:
        main = threading.current_thread() is threading.main_thread()
        logging.getLogger("global_rewriter.crash").error(
            "Unhandled %s exception\n%s", "main" if main else "worker", safe_traceback(kind, error, tb)
        )
        if main and on_main_error:
            try:
                on_main_error()
            except Exception:
                logging.getLogger("global_rewriter.crash").error("Could not display the error dialog")
    finally:
        _HANDLING.active = False


def install_exception_hooks(on_main_error: Callable[[], None] | None = None) -> Callable[[], None]:
    """Install both hooks and return a restorer that leaves later replacements alone."""
    previous_main, previous_thread = sys.excepthook, threading.excepthook

    def main_hook(kind, error, tb):
        report_uncaught_exception(kind, error, tb, on_main_error=on_main_error)

    def worker_hook(args):
        report_uncaught_exception(args.exc_type, args.exc_value, args.exc_traceback)

    def restore():
        if sys.excepthook is main_hook:
            sys.excepthook = previous_main
        if threading.excepthook is worker_hook:
            threading.excepthook = previous_thread

    sys.excepthook = main_hook
    threading.excepthook = worker_hook
    return restore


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
