"""Tray and onboarding tests with hidden Qt surfaces and no real hooks or credentials."""

from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QEvent
from PyQt5.QtTest import QSignalSpy
from PyQt5.QtWidgets import QSystemTrayIcon

from global_rewriter import controller
from global_rewriter.i18n import language_events, set_language, tr
from global_rewriter.ui.theme import build_menu_qss, current_palette, set_theme, theme_events
from global_rewriter.ui.tray import TrayManager


@pytest.fixture(autouse=True)
def isolate(qt_application, monkeypatch):
    saved = language_events.preference, theme_events.preference
    monkeypatch.setattr(controller, "is_autostart_enabled", lambda: False)
    monkeypatch.setattr(controller, "get_cursor_physical_pos", lambda: (80, 100))
    hooks = Mock()
    hooks.start.return_value = []
    monkeypatch.setattr(controller, "InputHookService", Mock(return_value=hooks))
    set_language("zh-CN")
    set_theme("dark")
    yield
    set_language(saved[0])
    set_theme(saved[1])
    qt_application.sendPostedEvents(None, QEvent.DeferredDelete)
    qt_application.processEvents()


@pytest.fixture
def create(tmp_path):
    instances = []
    path = tmp_path / "config.toml"
    path.write_text(
        'schema_version = 2\n[ui]\nui_language="zh-CN"\ntheme="dark"\n[api]\nbase_url="http://localhost:11434/v1"\n',
        encoding="utf8",
    )

    def make(**kwargs):
        kwargs.setdefault("start_hooks", False)
        app = controller.AppController(
            path, tmp_path / "state.json", llm_client=Mock(), clipboard=Mock(), uia_worker=Mock(), **kwargs
        )
        instances.append(app)
        return app

    yield make
    for app in instances:
        app.shutdown()


def test_only_tray_single_click_and_menu_open_quick_input(create):
    app = create()
    tray = app._tray
    spy = QSignalSpy(tray.quick_input_requested)
    for reason in (QSystemTrayIcon.Context, QSystemTrayIcon.DoubleClick, QSystemTrayIcon.MiddleClick,
                   QSystemTrayIcon.Unknown):
        tray._tray.activated.emit(reason)
    assert not spy and not app._popup.isVisible()
    tray._tray.activated.emit(QSystemTrayIcon.Trigger)
    assert len(spy) == 1 and app._popup.isVisible()
    assert app._active_selection.gesture == "quick_input"
    app._popup._source_edit.setPlainText("preserve my draft")
    tray._quick_input_action.trigger()
    assert len(spy) == 2 and app._popup.source_text == "preserve my draft"
    app._llm.stream_completion.assert_not_called()
    tray.set_enabled(False)
    tray._tray.activated.emit(QSystemTrayIcon.Trigger)
    assert len(spy) == 2


def test_tray_sections_language_and_palette():
    tray = TrayManager("formal", True, False, False, show_tray=False)
    tray.set_ocr(True, "Alt+F9")
    tray.set_vocab_count(42)
    for locale, mode in (("en", "light"), ("zh-CN", "dark")):
        set_language(locale)
        set_theme(mode)
        groups = [[]]
        for action in tray._menu.actions():
            if action.isSeparator():
                groups.append([])
            else:
                groups[-1].append(action.text())
        assert groups == [
            [tr("quick_menu"), tr("ocr_menu") + "\tAlt+F9", tr("pause")],
            [tr("trigger_menu"), tr("mode"), tr("interface")],
            [tr("settings_menu"), tr("export_count", count=42), tr("update_menu")],
            [tr("quit")],
        ]
        for menu in (tray._menu, tray._trigger_menu, tray._mode_menu, tray._language_menu):
            assert menu.styleSheet() == build_menu_qss(current_palette())
        assert tray._trigger_menu.actions() == [
            tray._floating_action, tray._alt_only_action, tray._dbl_translate_action,
        ]
    tray.hide()


def test_three_trigger_switches_drive_selection_and_sync_silently(create):
    app = create()
    tray = app._tray
    signals = [QSignalSpy(signal) for signal in (
        tray.floating_toggled, tray.alt_only_toggled, tray.double_click_translate_toggled
    )]
    for action in tray._trigger_menu.actions():
        action.trigger()
    assert [list(spy) for spy in signals] == [[[False]], [[True]], [[False]]]
    assert not app.floating_enabled and app.alt_only and not app.double_click_auto_translate
    assert not app._hooks.selection_enabled
    tray.sync_toggles("formal", True, False, False, True)
    assert [item.isChecked() for item in tray._trigger_menu.actions()] == [True, False, True]
    assert all(len(spy) == 1 for spy in signals)
