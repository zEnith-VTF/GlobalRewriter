"""Secure API key storage using REWRITER_API_KEY env var or Windows Credential Manager."""

from __future__ import annotations

import logging
import os

import keyring
from keyring.errors import KeyringError, PasswordDeleteError

from global_rewriter.i18n import tr
from global_rewriter import APP_NAME
from global_rewriter.logging_setup import register_secret

logger = logging.getLogger("global_rewriter.secrets")

ENV_VAR_NAME = "REWRITER_API_KEY"
KEYRING_SERVICE = APP_NAME
KEYRING_USERNAME = "api_key"

_BACKEND_INITIALIZED = False


def _ensure_windows_backend() -> None:
    """Ensure WinVaultKeyring works reliably even inside PyInstaller onefile bundles."""
    global _BACKEND_INITIALIZED
    if _BACKEND_INITIALIZED:
        return
    try:
        current = keyring.get_keyring()
        name = type(current).__name__
        if "Fail" in name or "Null" in name:
            from keyring.backends.Windows import WinVaultKeyring

            keyring.set_keyring(WinVaultKeyring())
    except Exception:
        try:
            from keyring.backends.Windows import WinVaultKeyring

            keyring.set_keyring(WinVaultKeyring())
        except Exception:
            logger.warning("Failed to initialize Windows Credential Manager backend")
    _BACKEND_INITIALIZED = True


def get_api_key() -> tuple[str | None, str]:
    """Return (api_key, source) where source is 'env', 'keyring', or 'none'."""
    env_val = os.environ.get(ENV_VAR_NAME, "").strip()
    if env_val:
        register_secret(env_val)
        return env_val, "env"

    _ensure_windows_backend()
    try:
        stored = keyring.get_password(KEYRING_SERVICE, KEYRING_USERNAME)
        if stored and stored.strip():
            cleaned = stored.strip()
            register_secret(cleaned)
            return cleaned, "keyring"
    except KeyringError:
        logger.warning("Could not read API key from Windows Credential Manager")
    except Exception:
        logger.warning("Unexpected error reading API key from credential store")

    return None, "none"


def set_api_key(api_key: str) -> None:
    """Store API key in Windows Credential Manager."""
    cleaned = api_key.strip()
    if not cleaned:
        raise ValueError(tr("key_blank"))
    register_secret(cleaned)
    _ensure_windows_backend()
    keyring.set_password(KEYRING_SERVICE, KEYRING_USERNAME, cleaned)
    logger.info("API key updated in Windows Credential Manager")


def delete_api_key() -> None:
    """Delete API key from Windows Credential Manager if present."""
    _ensure_windows_backend()
    try:
        keyring.delete_password(KEYRING_SERVICE, KEYRING_USERNAME)
        logger.info("API key removed from Windows Credential Manager")
    except PasswordDeleteError:
        pass


def mask_api_key(api_key: str | None) -> str:
    """Return a non-sensitive masked preview for UI display."""
    if not api_key:
        return tr("key_missing")
    s = api_key.strip()
    if len(s) <= 8:
        return "•" * len(s)
    return f"{s[:4]}{'•' * 8}{s[-4:]}"
