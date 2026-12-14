"""Keep integration tests away from the machine's credential manager."""

from unittest.mock import Mock

import pytest

from global_rewriter import secrets_store
from global_rewriter.logging_setup import clear_registered_secrets


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch):
    records = {}
    backend = Mock()
    backend.get_password.side_effect = lambda service, name: records.get((service, name))
    backend.set_password.side_effect = lambda service, name, value: records.__setitem__((service, name), value)
    backend.delete_password.side_effect = lambda service, name: records.pop((service, name), None)
    monkeypatch.delenv(secrets_store.ENV_VAR_NAME, raising=False)
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)
    monkeypatch.setattr(secrets_store, "keyring", backend)
    monkeypatch.setattr(secrets_store, "_BACKEND_INITIALIZED", False)
    clear_registered_secrets()
    yield records
    clear_registered_secrets()
