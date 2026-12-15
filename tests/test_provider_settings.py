"""Provider switches, migration retries and plaintext confirmation with an in-memory vault."""

import codecs
import tomllib
from unittest.mock import Mock

import pytest
from PyQt5.QtWidgets import QApplication, QDialog

from global_rewriter import config, controller, i18n, secrets_store as store
from global_rewriter.logging_setup import sanitize_text
from global_rewriter.ui import settings_dialog, tray

OPENAI = "https://api.openai.com/v1"
DEEPSEEK = "https://api.deepseek.com/v1"
LOCAL = "http://[::1]:11434/v1"
LEGACY = (store.APP_NAME, "api_key")


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def launch(app, tmp_path, monkeypatch):
    controllers = []
    old = i18n.language_events.preference
    monkeypatch.setattr(controller, "is_autostart_enabled", Mock(return_value=False))
    monkeypatch.setattr(controller, "TrayManager", Mock(side_effect=lambda **kwargs: Mock()))
    hooks = Mock()
    hooks.reload_hotkeys.return_value = []
    monkeypatch.setattr(controller, "InputHookService", Mock(return_value=hooks))
    monkeypatch.setattr(controller, "ask_plaintext_action", Mock(return_value="keep"))

    def start(diagnostic=False):
        instance = controller.AppController(
            config_path=tmp_path / "config.toml", state_path=tmp_path / "state.json",
            clipboard=Mock(), uia_worker=Mock(), llm_client=Mock(), start_hooks=False,
            measure_footprint=diagnostic,
        )
        controllers.append(instance)
        return instance

    yield start
    for ctrl in controllers:
        ctrl.shutdown()
    i18n.set_language(old)


def write_config(path, url=OPENAI, value="plain-example", version=2):
    text = (
        f'schema_version = {version}\n[api]\nbase_url = "{url}"\n'
        f'api_key = "{value}" # keep this note\nmodel = "sample"\n'
        '[prompts]\ntranslate = """Example\n[api]\napi_key = "prompt example"\n"""\n'
    )
    path.write_bytes(codecs.BOM_UTF8 + text.replace("\n", "\r\n").encode())


@pytest.mark.parametrize("action", ["move", "remove", "keep"])
def test_confirmation_and_redaction(launch, tmp_path, action, caplog):
    path = tmp_path / "config.toml"
    write_config(path, value="plain#example")
    original = path.read_bytes()
    controller.ask_plaintext_action.return_value = action
    ctrl = launch()
    controller.ask_plaintext_action.assert_called_once_with(True, OPENAI)
    assert "plain#example" not in repr(ctrl._config)
    assert "plain#example" not in caplog.text
    assert "plain#example" not in sanitize_text("sample plain#example message")
    assert ctrl._request_credentials() == (OPENAI, "plain#example" if action == "move" else None)
    if action == "keep":
        assert path.read_bytes() == original
        return
    assert path.read_bytes() == original.replace(b'api_key = "plain#example" ', b"")
    parsed = tomllib.loads(path.read_bytes().decode("utf-8-sig"))
    assert "api_key" not in parsed["api"] and 'api_key = "prompt example"' in parsed["prompts"]["translate"]
    ctrl._tray.notify.assert_called_with(controller.APP_NAME, i18n.tr("plaintext_removed"), is_error=False)
    assert not config.scrub_plaintext_api_key_in_config(path)


@pytest.mark.parametrize("url", [OPENAI, LOCAL])
def test_remove_only_preserves_existing_and_loopback_never_uses_keyring(launch, tmp_path, url):
    store.set_api_key("retained", OPENAI)
    store.keyring.reset_mock()
    path = tmp_path / "config.toml"
    write_config(path, url)
    controller.ask_plaintext_action.return_value = "remove"
    ctrl = launch()
    controller.ask_plaintext_action.assert_called_once_with(False, url)
    assert "api_key" not in tomllib.loads(path.read_bytes().decode("utf-8-sig"))["api"]
    if url == LOCAL:
        assert ctrl._request_credentials() == (LOCAL, None)
        assert not store.keyring.mock_calls
    assert store.get_api_key(OPENAI)[0] == "retained"


def test_empty_key_on_reload_and_isolated_mode(launch, tmp_path):
    path = tmp_path / "config.toml"
    ctrl = launch()
    write_config(path, value="")
    controller.ask_plaintext_action.return_value = "remove"
    ctrl._on_reload_config()
    controller.ask_plaintext_action.assert_called_once_with(False, OPENAI)
    assert not config.load_config(path)[0].has_plaintext_api_key
    write_config(path)
    controller.ask_plaintext_action.reset_mock()
    store.keyring.reset_mock()
    isolated = launch(diagnostic=True)
    isolated._on_reload_config()
    controller.ask_plaintext_action.assert_not_called()
    assert not store.keyring.mock_calls
    assert config.load_config(path)[0].has_plaintext_api_key


def test_no_overwrite_if_slot_changes_while_dialog_is_open(launch, tmp_path):
    path = tmp_path / "config.toml"
    write_config(path)
    original = path.read_bytes()

    def save_elsewhere(can_move, url):
        assert can_move
        store.set_api_key("other-example", OPENAI)
        return "move"

    controller.ask_plaintext_action.side_effect = save_elsewhere
    ctrl = launch()
    assert store.get_api_key(OPENAI)[0] == "other-example"
    assert path.read_bytes() == original
    ctrl._tray.notify.assert_called_with(controller.APP_NAME, i18n.tr("plaintext_failed"), is_error=True)


def test_changed_file_or_future_schema_blocks_cleanup_and_transfer(tmp_path):
    path = tmp_path / "config.toml"
    write_config(path)
    before = path.read_bytes()
    write_config(path, DEEPSEEK)
    move = Mock()
    with pytest.raises(OSError):
        config.scrub_plaintext_api_key_in_config(path, expected=before, move=move)
    with pytest.raises(ValueError):
        config.scrub_plaintext_api_key_in_config(path, expected_url=OPENAI, move=move)
    write_config(path, version=9)
    raw = path.read_bytes()
    with pytest.raises(ValueError):
        config.scrub_plaintext_api_key_in_config(path, move=move)
    assert path.read_bytes() == raw
    move.assert_not_called()


def test_pending_legacy_transfer_cannot_move_to_another_provider_on_retry(launch, tmp_path, memory_keyring):
    memory_keyring[LEGACY] = "legacy-example"
    store.keyring.delete_password.side_effect = OSError
    ctrl = launch()
    assert ctrl._request_credentials() == (OPENAI, "legacy-example")
    assert LEGACY in memory_keyring
    config.update_api_settings_in_config(DEEPSEEK, "model", "", tmp_path / "config.toml")
    ctrl._on_reload_config()
    assert ctrl._request_credentials() == (DEEPSEEK, None)
    assert launch()._request_credentials() == (DEEPSEEK, None)


def test_existing_slot_is_not_overwritten_by_legacy_or_reassigned(launch, tmp_path, memory_keyring):
    memory_keyring[LEGACY] = "legacy-example"
    store.set_api_key("new-example", OPENAI)
    ctrl = launch()
    assert ctrl._request_credentials() == (OPENAI, "new-example")
    config.update_api_settings_in_config(DEEPSEEK, "model", "", tmp_path / "config.toml")
    assert launch()._request_credentials() == (DEEPSEEK, None)


def test_remote_start_migrates_once_even_under_environment_override(launch, tmp_path, memory_keyring, monkeypatch):
    memory_keyring[LEGACY] = "old-example"
    monkeypatch.setenv(store.ENV_VAR_NAME, "override-example")
    config.update_api_settings_in_config(DEEPSEEK, "model", "", tmp_path / "config.toml")
    ctrl = launch()
    assert ctrl._request_credentials() == (DEEPSEEK, "override-example")
    assert LEGACY not in memory_keyring
    monkeypatch.delenv(store.ENV_VAR_NAME)
    assert ctrl._request_credentials() == (DEEPSEEK, "old-example")
    config.update_api_settings_in_config(OPENAI, "model", "", tmp_path / "config.toml")
    ctrl._on_reload_config()
    assert ctrl._request_credentials() == (OPENAI, None)
    assert "old-example" not in (tmp_path / "state.json").read_text(encoding="utf8")


def test_multiline_cleanup_preserves_v1_backup_and_prompt(tmp_path):
    path = tmp_path / "config.toml"
    original = (
        b"[api]\n'api_key' = '''line one\nline two''' # note\n"
        b'[prompts]\ntranslate = """example\napi_key = "inside"\n"""'
    )
    path.write_bytes(original)
    assert config.scrub_plaintext_api_key_in_config(path)
    assert (tmp_path / "config.toml.v1.bak").read_bytes() == original
    assert b"# note\n" in path.read_bytes()
    parsed = tomllib.loads(path.read_text(encoding="utf8"))
    assert parsed["api"] == {} and 'api_key = "inside"' in parsed["prompts"]["translate"]


def test_provider_switches_refresh_status_and_clear_only_current(app, monkeypatch):
    store.set_api_key("aaaa-one-bbbb", OPENAI)
    store.set_api_key("cccc-two-dddd", DEEPSEEK)
    dialog = settings_dialog.SettingsDialog(config.ApiConfig())
    assert "aaaa" in dialog._key_status_label.text()
    dialog._key_edit.setText("unsaved")
    dialog._preset_combo.setCurrentIndex(0)
    assert not dialog._key_edit.text() and "cccc" in dialog._key_status_label.text()
    assert dialog._effective_api_key_for_probe() == "cccc-two-dddd"
    dialog._on_clear_key()
    assert dialog._effective_api_key_for_probe() is None
    assert store.get_api_key(DEEPSEEK)[0] == "cccc-two-dddd"
    dialog._base_url_edit.setText(OPENAI)
    assert "aaaa" in dialog._key_status_label.text()
    dialog._base_url_edit.setText("https://custom.test/v1")
    assert "aaaa" not in dialog._key_status_label.text()
    dialog._key_edit.setText("custom-example")
    dialog._on_save()
    assert dialog.result() == QDialog.Accepted
    assert store.get_api_key("https://custom.test/other")[0] == "custom-example"
    assert store.get_api_key(DEEPSEEK)[0] == "cccc-two-dddd"
    assert store.get_api_key(OPENAI)[0] == "aaaa-one-bbbb"
    monkeypatch.setenv(store.ENV_VAR_NAME, "override-example")
    env = settings_dialog.SettingsDialog(config.ApiConfig())
    assert store.ENV_VAR_NAME in env._key_status_label.text()
    env._key_edit.setText("unsaved")
    assert env._effective_api_key_for_probe() == "override-example"
    env.close()


def test_tray_dialog_uses_active_origin_for_read_write_and_delete(app):
    store.set_api_key("keep-example", OPENAI)
    dialog = tray.ApiKeyDialog(base_url=DEEPSEEK)
    assert dialog._provider_label.text() == "https://api.deepseek.com"
    dialog._input.setText("saved-example")
    dialog._on_save()
    assert store.get_api_key(DEEPSEEK)[0] == "saved-example"
    tray.ApiKeyDialog(base_url=DEEPSEEK)._on_clear()
    assert store.get_api_key(DEEPSEEK)[0] is None
    assert store.get_api_key(OPENAI)[0] == "keep-example"
