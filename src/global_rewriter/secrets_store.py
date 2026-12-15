"""Provider-scoped Windows credentials. Never infer a migration target from a UI preview."""

from __future__ import annotations

import hashlib
import logging
import os
import threading
from collections.abc import Iterator
from contextlib import contextmanager

import httpx
import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from global_rewriter import APP_NAME
from global_rewriter.config import ApiConfig
from global_rewriter.i18n import tr
from global_rewriter.llm_client import is_loopback_url
from global_rewriter.logging_setup import register_secret

logger = logging.getLogger("global_rewriter.secrets")
ENV_VAR_NAME = "REWRITER_API_KEY"
KEYRING_SERVICE = APP_NAME
KEYRING_USERNAME = "api_key"  # v1 only
_BACKEND_INITIALIZED = False
_LOCK = threading.RLock()
_OFFICIAL = {
    "https://api.deepseek.com": "deepseek",
    "https://api.openai.com": "openai",
    "https://generativelanguage.googleapis.com": "gemini",
    "https://openrouter.ai": "openrouter",
}


def endpoint_origin(base_url: str) -> str:
    """Use the HTTP client's normalized host and port, never userinfo, path or query."""
    try:
        url = httpx.URL(base_url.strip())
        host = url.raw_host.decode("ascii").lower().rstrip(".")
        if url.scheme not in ("http", "https") or not host or "%" in host:
            return ""
        if ":" in host:
            host = f"[{host}]"
        port = f":{url.port}" if url.port is not None else ""
        return f"{url.scheme}://{host}{port}"
    except (ValueError, httpx.InvalidURL):
        return ""


def provider_slot_for_url(base_url: str) -> str:
    origin = endpoint_origin(base_url)
    if not origin or is_loopback_url(origin):
        return ""
    if origin in _OFFICIAL:
        return "provider:" + _OFFICIAL[origin]
    return "provider:custom:" + hashlib.sha256(origin.encode()).hexdigest()[:12]


def _ensure_windows_backend() -> None:
    global _BACKEND_INITIALIZED
    if _BACKEND_INITIALIZED:
        return
    if "PYTHON_KEYRING_BACKEND" in os.environ:
        _BACKEND_INITIALIZED = True
        return
    try:
        backend = type(keyring.get_keyring())
        fallback = backend.__module__ in {"keyring.backends.fail", "keyring.backends.null"} or (
            backend.__name__ in {"FailKeyring", "NullKeyring"}
        )
    except Exception:
        fallback = True
    if fallback:
        try:
            from keyring.backends.Windows import WinVaultKeyring

            keyring.set_keyring(WinVaultKeyring())
        except Exception:
            logger.warning("Failed to initialize Windows Credential Manager backend")
    _BACKEND_INITIALIZED = True


def _read(slot: str) -> str:
    _ensure_windows_backend()
    value = (keyring.get_password(KEYRING_SERVICE, slot) or "").strip()
    if value:
        register_secret(value)
    return value


def _verified_write(slot: str, value: str) -> None:
    """A disabled backend may silently discard writes. Verify before removing the source."""
    keyring.set_password(KEYRING_SERVICE, slot, value)
    if _read(slot) != value:
        raise KeyringError("Credential write could not be verified")


def migrate_legacy_api_key(base_url: str) -> bool:
    """Called only for the original configured provider, never when browsing presets."""
    slot = provider_slot_for_url(base_url)
    if not slot:
        return False
    with _LOCK:
        try:
            legacy = _read(KEYRING_USERNAME)
            if not legacy:
                return True
            current = _read(slot)
            if current and current != legacy:
                # Preserve both. The controller records completion to prevent re-assignment.
                return True
            if not current:
                _verified_write(slot, legacy)
            keyring.delete_password(KEYRING_SERVICE, KEYRING_USERNAME)
            return not _read(KEYRING_USERNAME)
        except Exception:
            logger.warning("Legacy credential migration could not be completed")
            return False


def has_stored_api_key(base_url: str) -> bool:
    """Check the slot independently of environment overrides. Propagate read errors."""
    slot = provider_slot_for_url(base_url)
    with _LOCK:
        return bool(slot and _read(slot))


def store_plaintext_if_empty(base_url: str, value: str) -> None:
    slot = provider_slot_for_url(base_url)
    cleaned = value.strip()
    if not slot or not cleaned:
        raise ValueError("No eligible credential destination")
    with _LOCK:
        if _read(slot):
            raise KeyringError("Credential slot is occupied")
        register_secret(cleaned)
        _verified_write(slot, cleaned)


def get_api_key(base_url: str = ApiConfig.base_url) -> tuple[str | None, str]:
    """Read only the selected slot. Loopback and incomplete URLs never access cloud credentials."""
    slot = provider_slot_for_url(base_url)
    if not slot:
        return None, "local" if is_loopback_url(endpoint_origin(base_url)) else "none"
    env_val = os.environ.get(ENV_VAR_NAME, "").strip()
    if env_val:
        register_secret(env_val)
        return env_val, "env"
    with _LOCK:
        try:
            stored = _read(slot)
            if stored:
                return stored, "keyring"
        except Exception:
            logger.warning("Could not read the selected provider credential")
    return None, "none"


def set_api_key(api_key: str, base_url: str = ApiConfig.base_url) -> None:
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError(tr("key_blank"))
    slot = provider_slot_for_url(base_url)
    if not slot:
        raise ValueError(tr("need_url"))
    register_secret(cleaned)
    with _LOCK:
        _ensure_windows_backend()
        keyring.set_password(KEYRING_SERVICE, slot, cleaned)
    logger.info("Provider credential updated")


def delete_api_key(base_url: str = ApiConfig.base_url) -> None:
    slot = provider_slot_for_url(base_url)
    if not slot:
        return
    with _LOCK:
        _ensure_windows_backend()
        try:
            keyring.delete_password(KEYRING_SERVICE, slot)
            logger.info("Provider credential removed")
        except PasswordDeleteError:
            pass


@contextmanager
def verified_credential_change(base_url: str, expected: str) -> Iterator[None]:
    """Verify the actual provider slot even when an environment override is active."""
    slot = provider_slot_for_url(base_url)
    if not slot:
        raise ValueError(tr("need_url"))
    with _LOCK:
        previous = _read(slot)
        try:
            yield
            if _read(slot) != expected:
                raise KeyringError("Credential change could not be verified")
        except Exception:
            # Some backends can report an error after updating their persistent value.
            if _read(slot) != previous:
                if previous:
                    _verified_write(slot, previous)
                else:
                    keyring.delete_password(KEYRING_SERVICE, slot)
            raise


def mask_api_key(api_key: str | None) -> str:
    """Return a non-sensitive masked preview for UI display."""
    if not api_key:
        return tr("key_missing")
    s = api_key.strip()
    if len(s) <= 8:
        return "•" * len(s)
    return f"{s[:4]}{'•' * 8}{s[-4:]}"
