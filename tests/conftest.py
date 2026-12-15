"""Keep integration tests away from the user's desktop and credential manager."""

from unittest.mock import Mock

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QApplication, QDialog, QFileDialog, QMessageBox, QSystemTrayIcon, QWidget

from global_rewriter import secrets_store
from global_rewriter.logging_setup import clear_registered_secrets


@pytest.fixture(scope="session", autouse=True)
def qt_application():
    # QApplication teardown deletes every QObject, including the process-wide theme bus.
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolate_desktop(monkeypatch):
    """Keep Windows QPA metrics and logical Qt visibility, but never map a top-level window."""
    from global_rewriter.ui import floating_icon, screenshot_overlay, status_pill, theme
    from global_rewriter.ui.dialogs import ThemedMessageDialog
    from global_rewriter.ui.popup import window

    def noop(*args, **kwargs):
        pass

    def forbidden_capture(*args):
        pytest.fail("Inject a synthetic QImage instead of capturing the desktop")

    monkeypatch.setattr(theme, "winreg", None)
    monkeypatch.setattr(screenshot_overlay, "_bitblt", forbidden_capture)
    monkeypatch.setattr(screenshot_overlay, "_place_overlay", noop)
    monkeypatch.setattr(screenshot_overlay, "get_cursor_physical_pos", lambda: (0, 0))
    monkeypatch.setattr(QDesktopServices, "openUrl", Mock(return_value=False))

    for method in ("show", "hide", "showMessage", "setVisible"):
        monkeypatch.setattr(QSystemTrayIcon, method, noop)
    # These aliases run before show() as well. Leave the DPI helper itself testable.
    for module in (floating_icon, status_pill, window):
        monkeypatch.setattr(module, "set_window_physical_position", noop)
    for module in (floating_icon, status_pill):
        monkeypatch.setattr(module, "apply_non_activating_topmost_style", noop)

    def hidden_show(method):
        def wrapped(widget, *args, **kwargs):
            if widget.isWindow():
                widget.setAttribute(Qt.WA_DontShowOnScreen)
            return method(widget, *args, **kwargs)
        return wrapped

    def no_activation(method):
        def wrapped(widget):
            if not widget.testAttribute(Qt.WA_DontShowOnScreen):
                return method(widget)
        return wrapped

    monkeypatch.setattr(QWidget, "show", hidden_show(QWidget.show))
    # Keep QDialog's virtual setVisible implementation: it exits the modal event loop on hide.
    monkeypatch.setattr(QDialog, "setVisible", hidden_show(QDialog.setVisible))
    monkeypatch.setattr(QWidget, "setVisible", hidden_show(QWidget.setVisible))
    monkeypatch.setattr(QDialog, "exec_", hidden_show(QDialog.exec_))
    monkeypatch.setattr(QDialog, "open", hidden_show(QDialog.open))
    for method in ("activateWindow", "raise_"):
        monkeypatch.setattr(QWidget, method, no_activation(getattr(QWidget, method)))

    # Fail at teardown rather than raising through a C++ slot or blocking on a native dialog.
    unexpected = []

    def cancel_message(*args, **kwargs):
        unexpected.append("QMessageBox")
        return QMessageBox.Cancel

    def cancel_file(*args, **kwargs):
        unexpected.append("QFileDialog")
        return "", ""

    def cancel_themed(dialog):
        unexpected.append("ThemedMessageDialog")
        dialog.reject()
        return QDialog.Rejected

    for method in ("exec_", "exec", "open"):
        monkeypatch.setattr(ThemedMessageDialog, method, cancel_themed)
    for method in ("exec_", "critical", "information", "question", "warning"):
        monkeypatch.setattr(QMessageBox, method, cancel_message)
    for method in ("getOpenFileName", "getSaveFileName"):
        monkeypatch.setattr(QFileDialog, method, cancel_file)
    yield
    assert not unexpected, f"Mock the expected modal dialog in this test: {unexpected}"


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch, tmp_path):
    # Optional packs and audio caches must never influence an offline test run.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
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


@pytest.fixture(scope="session")
def ecdict_packs(tmp_path_factory):
    """Exercise the real CLI on a synthetic CSV, including a reverse-only mapping."""
    import csv
    import subprocess
    import sys
    from pathlib import Path

    from global_rewriter.ecdict_schema import FIELDS

    root = tmp_path_factory.mktemp("ecdict-packs")
    source = root / "ecdict.csv"
    rows = [
        dict(word="run", phonetic="rʌn", definition=r"v. move quickly\nn. a race", translation=r"v. 跑步\nn. 赛跑",
             pos="v:80/n:20", collins=5, oxford=1, tag="cet4 ielts", bnc=234, frq=201,
             exchange="p:ran/i:running/3:runs"),
        dict(word="running", definition="participial form", exchange="0:run/1:i"),
        dict(word="meeting", translation="n. 会议", oxford=1, exchange="0:meet"),
        dict(word="meet", definition="to greet", pos="v:100", frq=400, exchange="i:meeting"),
        dict(word="gleam", translation="n. 微光", tag="cet6"),
        dict(word="gleamt", definition="synthetic", exchange="0:gleam/1:p"),
        dict(word="uncommon", definition="adj. rare", frq=100000),
        dict(word="apple", definition="n. a fruit", translation="n. 苹果", collins=3),
    ]
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "scripts/build_ecdict_pack.py"),
         str(source), "--out-dir", str(root), "--pack-version", "fixture-1",
         "--base-url", "https://packs.example.test/release"],
        check=True,
    )
    return root
