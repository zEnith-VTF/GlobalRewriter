"""Credential behavior with no access to a real keyring."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from keyring.backends import fail, null

from global_rewriter import secrets_store as store


@pytest.fixture
def backend(monkeypatch):
    fake = Mock()
    monkeypatch.delenv(store.ENV_VAR_NAME, raising=False)
    monkeypatch.setattr(store, "keyring", fake)
    monkeypatch.setattr(store, "register_secret", Mock())
    monkeypatch.setattr(store, "_BACKEND_INITIALIZED", False)
    monkeypatch.setitem(sys.modules, "keyring.backends.Windows", SimpleNamespace(WinVaultKeyring=fake.vault))
    return fake


def test_environment_precedes_backend_and_registers_cleaned_value(backend, monkeypatch):
    monkeypatch.setenv(store.ENV_VAR_NAME, "  example  ")
    assert store.get_api_key() == ("example", "env")
    store.register_secret.assert_called_once_with("example")
    assert not backend.mock_calls


def test_store_read_write_and_idempotent_delete(backend, monkeypatch):
    monkeypatch.setenv(store.ENV_VAR_NAME, "  ")
    account = (store.APP_NAME, "api_key")
    store.set_api_key("  example  ")
    backend.set_password.assert_called_once_with(*account, "example")
    store.register_secret.assert_called_once_with("example")
    store.register_secret.reset_mock()
    backend.get_password.return_value = "\texample "
    assert store.get_api_key() == ("example", "keyring")
    backend.get_password.assert_called_once_with(*account)
    store.register_secret.assert_called_once_with("example")

    store.delete_api_key()
    backend.delete_password.assert_called_once_with(*account)
    backend.delete_password.side_effect = store.PasswordDeleteError()
    store.delete_api_key()
    assert backend.delete_password.call_count == 2
    backend.get_keyring.assert_called_once_with()
    backend.set_keyring.assert_not_called()


@pytest.mark.parametrize("stored", [None, "", "  ", store.KeyringError("locked"), OSError("unavailable")])
def test_unavailable_or_empty_store_is_not_a_credential(backend, stored):
    backend.get_password.side_effect = [stored]
    assert store.get_api_key() == (None, "none")
    store.register_secret.assert_not_called()


@pytest.mark.parametrize("name", ["FailKeyring", "NullKeyring", None])
def test_named_fail_null_or_discovery_error_installs_windows_backend_once(backend, name):
    if name:
        backend.get_keyring.return_value = type(name, (), {})()
    else:
        backend.get_keyring.side_effect = RuntimeError
    backend.get_password.return_value = None
    store.get_api_key()
    store.get_api_key()
    backend.vault.assert_called_once_with()
    backend.set_keyring.assert_called_once_with(backend.vault.return_value)


@pytest.mark.parametrize("unavailable", [fail.Keyring, null.Keyring])
def test_locked_unavailable_backends_return_no_credential(backend, unavailable):
    # In keyring 25.7 both classes are named Keyring, unlike the named doubles above.
    current = unavailable()
    backend.get_keyring.return_value = current
    backend.get_password.side_effect = current.get_password
    assert store.get_api_key() == (None, "none")
    store.register_secret.assert_not_called()


def test_failed_vault_initialization_and_read_degrade_to_missing(backend):
    backend.get_keyring.side_effect = RuntimeError
    backend.vault.side_effect = OSError
    backend.get_password.side_effect = store.KeyringError()
    assert store.get_api_key() == (None, "none")
    backend.set_keyring.assert_not_called()


def test_blank_and_failed_writes_do_not_report_success(backend):
    with pytest.raises(ValueError):
        store.set_api_key(" \t ")
    assert not backend.mock_calls
    backend.set_password.side_effect = store.KeyringError("denied")
    with pytest.raises(store.KeyringError):
        store.set_api_key("example")
    backend.delete_password.side_effect = OSError
    with pytest.raises(OSError):
        store.delete_api_key()


@pytest.mark.parametrize(("value", "expected"), [
    (None, None), ("", None), ("  ", ""), (" a ", "•"), ("12345678", "•" * 8),
    (" 123456789 ", "1234" + "•" * 8 + "6789"),
])
def test_mask_boundaries(value, expected):
    assert store.mask_api_key(value) == (store.tr("key_missing") if expected is None else expected)
