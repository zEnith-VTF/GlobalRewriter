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
    account = (store.APP_NAME, "provider:openai")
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
def test_locked_unavailable_backends_install_windows_backend(backend, unavailable):
    current = unavailable()
    backend.get_keyring.return_value = current
    backend.get_password.return_value = "example"
    assert store.get_api_key() == ("example", "keyring")
    backend.vault.assert_called_once_with()
    backend.set_keyring.assert_called_once_with(backend.vault.return_value)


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


@pytest.mark.parametrize("backend_class", [fail.Keyring, null.Keyring])
def test_explicit_backend_is_respected(backend, backend_class, monkeypatch):
    current = backend_class()
    monkeypatch.setenv("PYTHON_KEYRING_BACKEND", f"{backend_class.__module__}.Keyring")
    backend.get_keyring.return_value = current
    backend.get_password.side_effect = current.get_password
    assert store.get_api_key() == (None, "none")
    backend.vault.assert_not_called()
    backend.set_keyring.assert_not_called()


@pytest.mark.parametrize(("host", "name"), [
    ("api.deepseek.com", "deepseek"), ("api.openai.com", "openai"),
    ("generativelanguage.googleapis.com", "gemini"), ("openrouter.ai", "openrouter"),
])
def test_official_provider_ids(host, name):
    assert store.provider_slot_for_url(f"https://{host.upper()}:443/v1") == f"provider:{name}"
    assert store.provider_slot_for_url(f"https://{host}.example.org").startswith("provider:custom:")
    assert store.provider_slot_for_url(f"http://{host}").startswith("provider:custom:")


def test_custom_slot_contains_only_origin_digest():
    import hashlib

    url = "https://sample:unlisted@EXAMPLE.org:9443/path?q=private"
    origin = "https://example.org:9443"
    assert store.endpoint_origin(url) == origin
    slot = store.provider_slot_for_url(url)
    assert slot == "provider:custom:" + hashlib.sha256(origin.encode()).hexdigest()[:12]
    assert store.provider_slot_for_url(origin + "/other") == slot
    assert store.provider_slot_for_url("https://example.org") != slot
    assert store.provider_slot_for_url("http://example.org:9443") != slot
    assert store.endpoint_origin("http://[2001:db8::1]:9000/models") == "http://[2001:db8::1]:9000"


@pytest.mark.parametrize("endpoint", [
    "http://localhost:11434/v1", "http://127.0.0.1/v1", "http://[::1]:9000", "http://user@localhost/v1",
])
def test_loopback_never_touches_vault_or_environment(backend, monkeypatch, endpoint):
    monkeypatch.setenv(store.ENV_VAR_NAME, "remote-only")
    assert store.get_api_key(endpoint) == (None, "local")
    assert not store.provider_slot_for_url(endpoint)
    assert not store.migrate_legacy_api_key(endpoint)
    assert not store.has_stored_api_key(endpoint)
    with pytest.raises(ValueError):
        store.set_api_key("fixture", endpoint)
    store.delete_api_key(endpoint)
    assert not backend.mock_calls


def test_independent_slots_and_environment_override(memory_keyring, monkeypatch):
    urls = [f"https://{host}/v1" for host in (*[u.split("//")[1] for u in store._OFFICIAL], "custom.test")]
    for i, url in enumerate(urls):
        store.set_api_key(f"fixture-{i}", url)
    for i, url in enumerate(urls):
        assert store.get_api_key(url) == (f"fixture-{i}", "keyring")
    monkeypatch.setenv(store.ENV_VAR_NAME, "override")
    for url in urls:
        assert store.get_api_key(url) == ("override", "env")
    store.delete_api_key(urls[0])
    monkeypatch.delenv(store.ENV_VAR_NAME)
    assert store.get_api_key(urls[0]) == (None, "none")
    assert store.get_api_key(urls[1]) == ("fixture-1", "keyring")


def test_legacy_transfer_only_after_configured_provider_is_known(memory_keyring):
    old = (store.APP_NAME, "api_key")
    memory_keyring[old] = "prior-example"
    url = "https://api.deepseek.com/v1"
    assert store.get_api_key(url) == (None, "none")
    assert old in memory_keyring
    assert store.migrate_legacy_api_key(url)
    assert old not in memory_keyring
    assert store.get_api_key(url) == ("prior-example", "keyring")
    assert store.get_api_key("https://api.openai.com") == (None, "none")


def test_failed_copy_preserves_legacy_and_plaintext(backend):
    backend.get_password.side_effect = ["old-example", None, None, None, None]
    assert not store.migrate_legacy_api_key("https://api.openai.com")
    backend.delete_password.assert_not_called()
    with pytest.raises(store.KeyringError):
        store.store_plaintext_if_empty("https://api.openai.com", "example")
