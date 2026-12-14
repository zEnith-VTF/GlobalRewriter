"""Export a small allowlist of runtime facts and sanitized application log records."""

from __future__ import annotations

import re
import sys
import sysconfig
from collections import deque
from pathlib import Path

from PyQt5.QtCore import PYQT_VERSION_STR, QT_VERSION_STR

from global_rewriter import APP_NAME, __version__
from global_rewriter.config import AppConfig
from global_rewriter.i18n import tr
from global_rewriter.llm_client import is_loopback_url
from global_rewriter.logging_setup import get_default_log_dir, sanitize_text
from global_rewriter.secrets_store import endpoint_origin
from global_rewriter.win32_input import parse_hotkey

_HEADER = re.compile(
    r"^(\d{4}-\d\d-\d\d \d\d:\d\d:\d\d \[(?:DEBUG|INFO|WARNING|ERROR|CRITICAL)\] "
    r"global_rewriter(?:\.[a-z_]+)*: )(.*)$"
)
# Old log files can contain arbitrary exception payloads or multiline user text.
# Only retain known event shapes and numeric metadata, never arbitrary suffixes.
_EVENT = re.compile(
    r"Application shut down cleanly|(?:Smoke test|Footprint) ready GUI PID=\d+|"
    r"Unhandled (?:main|worker) exception|Hotkey registration conflicts: \d+|"
    r"Reloaded configuration \(conflicts=\d+, warnings=\d+\)|"
    r"Switched active mode to (?:idiomatic|formal|polish)|"
    r"Updated configuration sections: (?:api|ui)(?:, ui)?|"
    r"Provider credential (?:updated|removed)|Legacy credential migration could not be completed|"
    r"Ignored a plaintext credential field in config.toml|"
    r"UIA probe timed out after \d+\.\d+s|Undo restored original text \(chars=\d+\)|"
    r"LLM (?:complete_once ok|stream ok|request failed|stream failed|exception|stream exception): "
    r"mode=(?:hotkey|popup):(?:translate|dictionary|write|idiomatic|formal|polish) chars_in=\d+ "
    r"(?:chars_out=\d+|status=\d+|code=[a-z_]+) elapsed_ms=\d+"
)
_TRACE = re.compile(
    r"Traceback \(most recent call last\):|"
    r'  File "[a-zA-Z_]\w*\.py", line \d+, in [a-zA-Z_]\w*|'
    r"[A-Za-z_]\w*(?:Error|Exception): (?:\[REDACTED\](?: \(profile <USER>\))?|E[A-Z]+|errno \d+|"
    r"timed out|connection reset|permission denied|file not found|cancelled)"
)


def _safe_log_line(raw: str) -> str:
    line = sanitize_text(raw.rstrip("\r\n"))
    if _TRACE.fullmatch(line):
        return line
    match = _HEADER.fullmatch(line)
    if match and _EVENT.fullmatch(match[2]):
        return line
    header = match[1] if match else ""
    if match and match[2].startswith("Starting GlobalRewriter (log="):
        return header + "Starting GlobalRewriter"
    return header + ("[REDACTED] (<USER>)" if "<USER>" in line else "[REDACTED]")


def _log_tail(path: Path) -> list[str]:
    try:
        with path.open(encoding="utf-8", errors="replace") as stream:
            recent = deque(stream, maxlen=100)
    except OSError:
        return []
    return [_safe_log_line(line) for line in recent]


def _hotkey(value: str) -> str:
    try:
        return sanitize_text("".join(parse_hotkey(value).raw.split()))
    except ValueError:
        return "[REDACTED]"


def build_redacted_diagnostics(
    config: AppConfig,
    *,
    credential_source: str = "none",
    floating_enabled: bool | None = None,
    log_path: Path | None = None,
) -> str:
    """Build text only. No credential lookup, clipboard access or directory enumeration."""
    api = config.api
    origin = endpoint_origin(api.base_url)
    local = is_loopback_url(origin)
    host = origin.partition("://")[2]
    if sanitize_text(host) != host:
        origin = ""
    if local:
        credential_source = "local"
    elif credential_source not in ("env", "keyring", "none"):
        credential_source = "none"
    proxy = "none" if local else ("configured" if api.proxy else "system")
    model = sanitize_text(api.model)
    if not re.fullmatch(r"[\w./:+-]{1,160}", model):
        model = "[REDACTED]"
    if floating_enabled is None:
        floating_enabled = config.floating_icon.enabled
    win = sys.getwindowsversion()
    mode = "packaged EXE" if getattr(sys, "frozen", False) else "source"
    lines = [
        f"{APP_NAME} {__version__}",
        tr("diagnostics_review"),
        "",
        f"[{tr('diagnostics_environment')}]",
        f"Windows = {win.major}.{win.minor}.{win.build} ({sysconfig.get_platform()})",
        f"Python = {sys.version.split()[0]}",
        f"PyQt5 = {PYQT_VERSION_STR} (Qt {QT_VERSION_STR})",
        f"mode = {mode}",
        "",
        f"[{tr('diagnostics_config')}]",
        f"schema_version = {config.schema_version}",
        f"ui_language = {config.ui.ui_language}",
        f"dictionary_language = {config.ui.dictionary_language}",
        f"online_pronunciation = {api.online_pronunciation}",
        f"floating_enabled = {floating_enabled}",
        f"ocr.enabled = {config.ocr.enabled is True}",
        f"ocr.engine = {'vision' if config.ocr.engine == 'vision' else 'windows'}",
        f"ocr.auto_fallback_to_vision = {config.ocr.auto_fallback_to_vision is True}",
        f"base_url = {origin or '[REDACTED]'}",
        f"model = {model}",
        f"proxy = {proxy}",
        f"credential_source = {credential_source}",
    ]
    for name in ("idiomatic", "formal", "polish", "undo"):
        lines.append(f"hotkeys.{name} = {_hotkey(getattr(config.hotkeys, name))}")
    lines.extend(("", f"[{tr('diagnostics_logs')}]"))
    lines.extend(_log_tail(log_path or get_default_log_dir() / "rewriter.log") or [tr("diagnostics_no_logs")])
    return "\n".join(lines) + "\n"
