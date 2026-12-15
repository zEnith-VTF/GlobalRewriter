"""Tray and onboarding tests with hidden Qt surfaces and no real hooks or credentials."""

import json
from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QFrame, QLabel, QPushButton, QSystemTrayIcon

from global_rewriter import controller
from global_rewriter.config import HotkeyConfig
from global_rewriter.i18n import language_events, set_language, tr
from global_rewriter.ui.theme import build_menu_qss, current_palette, set_theme, theme_events
from global_rewriter.ui.tray import TrayManager
from global_rewriter.ui.welcome_dialog import WelcomeDialog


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


def test_welcome_live_appearance_and_current_shortcuts(qt_application):
    keys = HotkeyConfig(screenshot_ocr="Ctrl+Shift+Q", idiomatic="Win+E", undo="Alt+Z")
    dialog = WelcomeDialog(hotkeys=keys)
    dialog.show()
    for lang, mode in (("zh-CN", "dark"), ("en", "light"), ("zh-CN", "light"), ("en", "dark")):
        set_language(lang)
        set_theme(mode)
        for _ in range(3):
            qt_application.processEvents()
        assert dialog.isVisible() and not dialog.isModal()
        assert dialog.testAttribute(Qt.WA_DontShowOnScreen)
        assert dialog.width() == 540 and 410 <= dialog.height() <= 440
        assert len(dialog.findChildren(QFrame, "Card")) == 4
        assert tr("welcome_title", app=controller.APP_NAME) == dialog._title.text()
        assert "^" in dialog._subtitle.text() and current_palette().bg_card in dialog.styleSheet()
        assert dialog._configure_btn.text() == tr("welcome_configure")
        assert keys.screenshot_ocr in dialog._cards["ocr"][2].text()
        assert all(key in dialog._cards["write"][2].text() for key in ("Win+E", keys.formal, keys.undo))
        for widget in dialog.findChildren((QLabel, QPushButton)):
            assert widget.parentWidget().rect().contains(widget.geometry())
            if isinstance(widget, QLabel) and widget.wordWrap():
                assert widget.height() >= widget.heightForWidth(widget.width()), widget.text()
            elif widget.text():
                assert widget.width() >= widget.sizeHint().width(), widget.text()
        assert dialog.grab().width() == round(540 * dialog.devicePixelRatioF())
    dialog.close()


@pytest.mark.parametrize("enabled, hint", [(False, "welcome_ocr_off"), (True, "welcome_ocr_menu")])
def test_welcome_does_not_advertise_disabled_shortcut(enabled, hint):
    dialog = WelcomeDialog(hotkeys=HotkeyConfig(screenshot_ocr=""), ocr_enabled=enabled)
    assert dialog._cards["ocr"][2].text() == tr(hint)
    dialog.reject()


@pytest.mark.parametrize("action", ["try", "configure", "close", "escape", "shutdown"])
def test_welcome_is_deferred_and_persisted_before_settings(create, action, qt_application, monkeypatch):
    app = create(show_welcome=True)
    assert app._welcome_dialog is None and not app._state.onboarding_completed
    qt_application.processEvents()
    dialog = app._welcome_dialog
    assert dialog is not None and dialog.isVisible()
    dismissed = QSignalSpy(dialog.dismissed)
    configured = QSignalSpy(dialog.configure_requested)
    pages = []

    def inspect(settings):
        assert app._welcome_dialog is None and not dialog.isVisible()
        assert json.loads(app._state_path.read_bytes())["onboarding_completed"] is True
        pages.append(settings.current_page)
        settings.reject()
        return settings.result()

    monkeypatch.setattr(controller.SettingsDialog, "exec_", inspect)
    if action == "try":
        dialog._try_btn.click()
    elif action == "configure":
        dialog._configure_btn.click()
    elif action == "escape":
        QTest.keyClick(dialog, Qt.Key_Escape)
    elif action == "shutdown":
        app.shutdown()
    else:
        dialog.close()
    assert len(dismissed) == 1 and len(configured) == (action == "configure")
    assert pages == (["model"] if action == "configure" else [])
    assert app._state.onboarding_completed and app._welcome_dialog is None
    assert json.loads(app._state_path.read_bytes())["onboarding_completed"] is True
    app._show_welcome_if_needed()
    next_launch = create(start_hooks=True)
    qt_application.processEvents()
    assert app._welcome_dialog is next_launch._welcome_dialog is None


@pytest.mark.parametrize("options", [
    {}, {"show_tray": False, "show_welcome": True}, {"show_welcome": False, "start_hooks": True},
    {"measure_footprint": True, "show_tray": False, "show_welcome": True},
    {"measure_footprint": True, "start_hooks": True, "show_welcome": True},
])
def test_first_run_guard_does_not_queue_welcome(create, qt_application, monkeypatch, options):
    constructor = Mock()
    monkeypatch.setattr(controller, "WelcomeDialog", constructor)
    instance = create(**options)
    qt_application.processEvents()
    assert instance._welcome_dialog is None and not instance._welcome_pending
    constructor.assert_not_called()


@pytest.mark.parametrize("state, should_show", [
    (None, True), ({"onboarding_completed": False}, True), ({"last_tab": "write"}, False),
    ({"onboarding_completed": True}, False),
])
def test_normal_hook_start_and_legacy_upgrade(create, tmp_path, qt_application, state, should_show):
    if state is not None:
        (tmp_path / "state.json").write_text(json.dumps(state), encoding="utf8")
    instance = create(start_hooks=True)
    qt_application.processEvents()
    assert (instance._welcome_dialog is not None) == should_show
    if should_show:
        assert instance._welcome_dialog.isVisible()
        instance._welcome_dialog.reject()


def test_shutdown_invalidates_pending_welcome_timer(create, qt_application):
    instance = create(start_hooks=True)
    assert instance._welcome_pending
    instance.shutdown()
    qt_application.processEvents()
    assert not instance._welcome_pending and instance._welcome_dialog is None


def test_failed_onboarding_write_notifies_once(create, qt_application, monkeypatch):
    instance = create(show_welcome=True)
    instance._tray.notify = Mock()
    monkeypatch.setattr(controller, "save_state", Mock(return_value=False))
    qt_application.processEvents()
    instance._welcome_dialog.reject()
    instance._welcome_dismissed()
    instance._tray.notify.assert_called_once_with(controller.APP_NAME, tr("settings_save_error"), is_error=True)
