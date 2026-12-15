"""No real credentials, Windows profile, clipboard, network or exception dialogs."""

import logging
import sys
import threading
from dataclasses import replace
from unittest.mock import Mock

import pytest
from PyQt5.QtCore import PYQT_VERSION_STR
from PyQt5.QtWidgets import QApplication, QMessageBox

from global_rewriter import __version__, controller, diagnostics, i18n, logging_setup, main
from global_rewriter.config import ApiConfig, AppConfig, PromptsConfig, UiConfig
from global_rewriter.ui import tray


@pytest.fixture
def log(tmp_path, monkeypatch):
    logger = logging.getLogger("global_rewriter")
    monkeypatch.setattr(logger, "handlers", [])
    monkeypatch.setattr(logger, "propagate", False)
    monkeypatch.setattr(logger, "level", logging.INFO)
    path = logging_setup.init_logging(tmp_path / "logs")
    yield path
    for handler in logger.handlers:
        handler.close()


def test_uncaught_hooks_redact_payloads_and_restore_even_with_worker(log):
    original = sys.excepthook, threading.excepthook
    notify = Mock()
    value = "fixture-credential"
    logging_setup.register_secret(value)
    restore = logging_setup.install_exception_hooks(notify)
    try:
        try:
            raise RuntimeError(f"private-selection {value} " + r"C:\Users\Synthetic Name\project\file.py")
        except RuntimeError:
            sys.excepthook(*sys.exc_info())

        def fail_in_worker():
            raise ValueError(f"model-output-example {value}")

        thread = threading.Thread(target=fail_in_worker, name="never-export-this-name")
        thread.start()
        thread.join(timeout=5)
        assert not thread.is_alive()
        notify.assert_called_once_with()
        sys.excepthook(KeyboardInterrupt, KeyboardInterrupt(), None)
        notify.assert_called_once_with()
    finally:
        restore()
        restore()
    assert original == (sys.excepthook, threading.excepthook)
    text = log.read_text(encoding="utf8")
    assert "Unhandled main exception" in text and "Unhandled worker exception" in text
    assert "Traceback" in text and "RuntimeError" in text and "ValueError" in text
    assert "fail_in_worker" in text and "test_diagnostics.py" in text
    assert "[REDACTED]" in text and "<USER>" in text
    for private in (value, "Synthetic Name", "private-selection", "model-output-example", "never-export-this-name"):
        assert private not in text


def test_preserves_safe_error_codes_and_later_hook_replacements(log, monkeypatch):
    old = sys.excepthook
    monkeypatch.setattr(sys, "excepthook", old)
    restore = logging_setup.install_exception_hooks()
    replacement = Mock()
    try:
        sys.excepthook(PermissionError, PermissionError(13, "sensitive-path"), None)
        sys.excepthook = replacement
    finally:
        restore()
    assert sys.excepthook is replacement
    text = log.read_text(encoding="utf8")
    assert "EACCES" in text and "sensitive-path" not in text


@pytest.mark.parametrize("mode", ["normal", "--smoke-test", "--measure-footprint"])
def test_main_hooks_active_for_loop_and_restored_at_exit(mode, tmp_path, log, monkeypatch):
    original = sys.excepthook, threading.excepthook
    notify = Mock()
    monkeypatch.setattr(main, "_show_error", notify)
    monkeypatch.setattr(main, "_acquire_single_instance_mutex", lambda name: (None, False))
    monkeypatch.setattr(main, "enable_per_monitor_dpi_v2", Mock())
    monkeypatch.setattr(main, "init_logging", lambda: log)
    monkeypatch.setattr(sys, "argv", ["app", mode])
    for variable in ("APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(variable, str(tmp_path))

    def event_loop(smoke, measure, log_path):
        assert sys.excepthook is not original[0] and threading.excepthook is not original[1]
        sys.excepthook(RuntimeError, RuntimeError("timed out"), None)
        return 0

    monkeypatch.setattr(main, "_run_qt", event_loop)
    assert main.run() == 0
    assert notify.call_count == (mode == "normal")
    assert "RuntimeError: timed out" in log.read_text(encoding="utf8")
    assert original == (sys.excepthook, threading.excepthook)


def test_entrypoint_handles_bootstrap_failure_without_printing_exception(log, monkeypatch, capsys):
    monkeypatch.setattr(main, "main", Mock(side_effect=RuntimeError("private-bootstrap-data")))
    monkeypatch.setattr(main, "_show_error", Mock())
    monkeypatch.setattr(sys, "argv", ["app"])
    assert main.run() == 1
    main._show_error.assert_called_once_with()
    assert "private-bootstrap-data" not in log.read_text(encoding="utf8") + capsys.readouterr().err


@pytest.mark.parametrize("language", ["zh-CN", "en"])
def test_error_dialog_points_to_localized_settings_action(monkeypatch, language):
    app = QApplication.instance() or QApplication([])
    previous = i18n.language_events.preference
    monkeypatch.setattr(QMessageBox, "critical", Mock())
    try:
        i18n.set_language(language)
        app.processEvents()
        main._show_error()
        text = QMessageBox.critical.call_args.args[2]
        assert i18n.tr("export_safe") in text
    finally:
        i18n.set_language(previous)


def test_registered_values_cannot_leak_through_model_or_endpoint(tmp_path):
    logging_setup.register_secret("synthetic-value")
    api = ApiConfig(base_url="https://synthetic-value.example.org/sample", model="org/synthetic-value")
    cfg = AppConfig(api=api)
    report = diagnostics.build_redacted_diagnostics(cfg, log_path=tmp_path / "missing")
    assert "synthetic-value" not in report
    assert "model = [REDACTED]" in report and "base_url = [REDACTED]" in report


@pytest.mark.parametrize(("path", "expected"), [
    (r"C:\Users\Synthetic Name\document.txt", r"C:\Users\<USER>\document.txt"),
    (r"D:/USERS/Test.Person/data", "D:/USERS/<USER>/data"),
    (r"C:\\Users\\Example\\logs", r"C:\\Users\\<USER>\\logs"),
])
def test_profile_and_url_redaction(path, expected):
    assert logging_setup.sanitize_text(path) == expected
    text = logging_setup.sanitize_text('proxy=https://user:pass@host.test/path?token=data "api_key": "fixture-value"')
    assert "user:pass" not in text and "token=data" not in text and "fixture-value" not in text


def test_report_only_contains_allowlisted_metadata_and_last_100_lines(tmp_path):
    cfg = AppConfig(
        api=ApiConfig(
            base_url="https://url-user:url-pass@api.example.test:8443/private-path?token=query-value",
            model="org/model-v2:free", proxy="http://proxy-user:proxy-pass@private-proxy.test:8080",
            online_pronunciation=False,
        ),
        ui=UiConfig(ui_language="en", dictionary_language="zh-CN"),
        prompts=PromptsConfig(translate="private-prompt"),
    )
    for name in ("dict_cache.json", "vocabulary.json"):
        (tmp_path / name).write_text("never-export-" + name, encoding="utf8")
    log = tmp_path / "rewriter.log"
    logging_setup.register_secret("fake-value")
    prefix = "2026-12-14 09:00:00 [INFO] global_rewriter.controller: "
    lines = [prefix + f"Hotkey registration conflicts: {i}" for i in range(105)]
    lines.extend([
        prefix + r"C:\Users\HiddenUser\private\rewriter.log fake-value",
        "Authorization: Bearer synthetic-secret",
        "clipboard private-clipboard",
        "model output private-response",
        "prompt private-prompt",
        "https://proxy-user:proxy-pass@private-proxy.test:8080/private-path",
        "example••••••••mask",
    ])
    log.write_text("\n".join(lines), encoding="utf8")
    text = diagnostics.build_redacted_diagnostics(
        cfg, log_path=log, credential_source="keyring", floating_enabled=False
    )
    assert len(text.split(f"[{i18n.tr('diagnostics_logs')}]\n", 1)[1].splitlines()) == 100
    assert text.splitlines()[-100] == prefix + "Hotkey registration conflicts: 12"
    assert prefix + "Hotkey registration conflicts: 11\n" not in text
    assert prefix + "Hotkey registration conflicts: 104" in text
    for expected in (
        __version__, "Windows", "amd64", sys.version.split()[0], PYQT_VERSION_STR, "source",
        "schema_version = 2", "ui_language = en", "dictionary_language = zh-CN", "online_pronunciation = False",
        "floating_enabled = False", "base_url = https://api.example.test:8443", "model = org/model-v2:free",
        "proxy = configured", "credential_source = keyring", "Ctrl+Alt+Z", "Ctrl+Alt+E", "[REDACTED]", "<USER>",
    ):
        assert expected in text
    for private in (
        "HiddenUser", "fake-value", "synthetic-secret", "query-value", "private-path", "url-user", "url-pass",
        "private-proxy", "proxy-user", "proxy-pass", "private-prompt", "never-export", "private-clipboard",
        "private-response", "dict_cache.json", "vocabulary.json", "••••",
    ):
        assert private not in text


def test_missing_log_local_mode_and_bad_metadata(tmp_path, monkeypatch):
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    cfg = AppConfig(api=ApiConfig(base_url="http://127.0.0.1:11434/v1", model="bad\nprivate", proxy="sensitive"))
    text = diagnostics.build_redacted_diagnostics(cfg, log_path=tmp_path / "missing", credential_source="not-a-source")
    assert "credential_source = local" in text and "proxy = none" in text and "packaged EXE" in text
    assert "not-a-source" not in text and "private" not in text and "sensitive" not in text
    remote = replace(cfg, api=ApiConfig())
    text = diagnostics.build_redacted_diagnostics(remote, log_path=tmp_path / "missing", credential_source="env")
    assert "proxy = system" in text and "credential_source = env" in text


def test_settings_export_success_cancel_failure_and_translation(tmp_path, monkeypatch, log):
    app = QApplication.instance() or QApplication([])
    previous = i18n.language_events.preference
    monkeypatch.setattr(controller, "is_autostart_enabled", Mock(return_value=False))
    monkeypatch.setattr(controller, "InputHookService", Mock())
    monkeypatch.setattr(tray, "QSystemTrayIcon", Mock())
    monkeypatch.setattr(controller, "get_api_key", Mock(return_value=("never-show-this", "keyring")))
    ctrl = controller.AppController(
        config_path=tmp_path / "config.toml", state_path=tmp_path / "state.json", clipboard=Mock(),
        llm_client=Mock(), uia_worker=Mock(), start_hooks=False,
    )
    try:
        ctrl._tray.notify = Mock()
        def export(dialog):
            assert dialog.current_page == "about"
            assert dialog._diagnostics_btn.text() == i18n.tr("export_safe")
            dialog._diagnostics_btn.click()
            dialog.reject()
            return dialog.result()

        monkeypatch.setattr(controller.SettingsDialog, "exec_", export)
        target = tmp_path / "diagnostics.txt"
        select = Mock(return_value=(str(target), ""))
        monkeypatch.setattr(controller.QFileDialog, "getSaveFileName", select)
        for language in ("zh-CN", "en"):
            i18n.set_language(language)
            app.processEvents()
            ctrl._on_open_settings("about")
            text = target.read_text(encoding="utf8")
            assert "never-show-this" not in text and "credential_source = keyring" in text
            assert i18n.tr("diagnostics_environment") in text
            ctrl._tray.notify.assert_called_with(controller.APP_NAME, i18n.tr("diagnostics_saved"), is_error=False)
        ctrl._tray.notify.reset_mock()
        select.return_value = ("", "")
        ctrl._on_open_settings("about")
        ctrl._tray.notify.assert_not_called()
        select.return_value = (str(tmp_path / "unavailable" / "test.txt"), "")
        ctrl._on_open_settings("about")
        ctrl._tray.notify.assert_called_once_with(controller.APP_NAME, i18n.tr("diagnostics_failed"), is_error=True)
    finally:
        ctrl.shutdown()
        i18n.set_language(previous)


def test_ocr_diagnostic_allowlist(tmp_path):
    from global_rewriter.config import OcrConfig

    cfg = AppConfig(ocr=OcrConfig(False, "vision", "private-language", "private-model", True))
    path = tmp_path / "missing.log"
    report = diagnostics.build_redacted_diagnostics(cfg, log_path=path)
    assert [line for line in report.splitlines() if line.startswith("ocr.")] == [
        "ocr.enabled = False", "ocr.engine = vision", "ocr.auto_fallback_to_vision = True",
    ]
    assert "private" not in report
    untrusted = replace(cfg, ocr=OcrConfig(engine="private-engine"))
    report = diagnostics.build_redacted_diagnostics(untrusted, log_path=path)
    assert "private-engine" not in report and "ocr.engine = windows" in report
