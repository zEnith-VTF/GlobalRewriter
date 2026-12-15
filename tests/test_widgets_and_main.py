"""Qt interactions without a visible tray, and bootstrap tests without real hooks or timers."""

import ctypes
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock, call

import pytest
from PyQt5 import QtCore, QtGui, QtWidgets
from PyQt5.QtCore import QEvent, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QDialog, QLineEdit, QSystemTrayIcon

from global_rewriter import controller, main
from global_rewriter.i18n import tr
from global_rewriter.ui import floating_icon, icons, screenshot_overlay, status_pill, tray
from global_rewriter.ui.settings_dialog import SettingsDialog
from global_rewriter.ui.update_dialog import UpdateDialog
from global_rewriter.update_checker import RELEASES_PAGE_URL, UpdateInfo
from global_rewriter.win32_dpi import MonitorMetrics


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture
def placement(app, monkeypatch):
    position = Mock()
    for module in (floating_icon, status_pill):
        monkeypatch.setattr(module, "apply_non_activating_topmost_style", Mock())
        monkeypatch.setattr(module, "set_window_physical_position", position)
        monkeypatch.setattr(module, "get_monitor_metrics", lambda x, y: MonitorMetrics(0, 0, 1600, 900, 144))
    return position


def test_badge_hover_timeout_and_left_click_are_distinct(placement, monkeypatch):
    badge = floating_icon.FloatingIconWidget()
    badge.setAttribute(Qt.WA_DontShowOnScreen)
    badge.set_auto_hide_ms(10)
    hidden, activated = Mock(), Mock()
    badge.auto_hidden.connect(hidden)
    badge.activated.connect(activated)
    badge.show_near_physical_point(100, 200)
    assert placement.call_args.kwargs["no_activate"]
    _, x, y = placement.call_args.args
    assert badge.anchor_physical_pos == (x, y + 57)

    def bounds(hwnd, rect):
        rect._obj.left, rect._obj.top = x, y
        rect._obj.right, rect._obj.bottom = x + 57, y + 57
        return True

    monkeypatch.setattr(floating_icon, "user32", SimpleNamespace(GetWindowRect=bounds))
    assert badge.contains_physical_point(x + 1, y + 1)
    assert not badge.contains_physical_point(x - 1, y)
    floating_icon.user32.GetWindowRect = Mock(return_value=False)
    assert not badge.contains_physical_point(x, y)
    badge.enterEvent(QEvent(QEvent.Enter))
    assert not badge._hide_timer.isActive()
    badge._on_timeout()
    assert badge.isVisible()
    badge.leaveEvent(QEvent(QEvent.Leave))
    assert badge._hide_timer.isActive() and badge._hide_timer.interval() == 1000
    badge._hide_timer.timeout.emit()
    assert not badge.isVisible()
    hidden.assert_called_once_with()
    activated.assert_not_called()

    badge.show_near_physical_point(100, 200)
    QTest.mouseClick(badge, Qt.RightButton)
    activated.assert_not_called()
    QTest.mouseClick(badge, Qt.LeftButton)
    activated.assert_called_once_with()
    assert not badge.isVisible() and not badge._hide_timer.isActive()
    assert not badge.contains_physical_point(x, y)
    hidden.assert_called_once_with()


def test_busy_pill_animates_and_stops_without_activation(placement):
    pill = status_pill.StatusPillWidget()
    pill.setAttribute(Qt.WA_DontShowOnScreen)
    pill.show_busy(120, 220, "Working")
    assert placement.call_args.kwargs["no_activate"]
    assert pill._anim_timer.isActive() and pill._base_text == "Working"
    for expected in (2, 3, 1):
        pill._tick()
        assert pill._dots == expected
    assert not pill.grab().isNull()
    pill.dismiss()
    assert not pill.isVisible() and not pill._anim_timer.isActive()


@pytest.fixture
def manager(app, monkeypatch):
    fake = Mock(Warning=QSystemTrayIcon.Warning, Information=QSystemTrayIcon.Information)
    monkeypatch.setattr(tray, "QSystemTrayIcon", fake)
    instance = tray.TrayManager("idiomatic", True, False, False)
    yield instance
    instance.hide()
    instance._menu.close()


def test_tray_can_be_built_without_showing(manager, monkeypatch):
    manager._tray.show.assert_called_once_with()
    icon = Mock()
    monkeypatch.setattr(tray, "QSystemTrayIcon", Mock(return_value=icon))
    hidden = tray.TrayManager("idiomatic", True, False, False, show_tray=False)
    icon.show.assert_not_called()
    icon.setContextMenu.assert_called_once_with(hidden._menu)
    requested = Mock()
    hidden.export_vocab_requested.connect(requested)
    hidden._export_vocab_action.trigger()
    requested.assert_called_once_with()
    hidden.hide()
    hidden._menu.close()


def test_real_qt_widgets_stay_off_the_desktop(app, tmp_path, monkeypatch):
    monkeypatch.setattr(controller, "is_autostart_enabled", lambda: False)
    instance = controller.AppController(
        config_path=tmp_path / "config.toml", state_path=tmp_path / "state.json",
        llm_client=Mock(), clipboard=Mock(), uia_worker=Mock(), start_hooks=False,
    )
    settings = SettingsDialog(instance._config.api)
    frame = QtGui.QImage(420, 240, QtGui.QImage.Format_RGB32)
    frame.fill(Qt.white)
    overlay = screenshot_overlay.ScreenshotOverlay(frame, frame.rect())
    update = UpdateDialog(
        UpdateInfo("1.2.0", "1.3.0", True, RELEASES_PAGE_URL + "/tag/v1.3.0", "2026-12-12", "Changes"), Mock()
    )
    icon = instance._tray._tray
    try:
        assert isinstance(icon, QSystemTrayIcon) and not icon.isVisible()
        instance._popup.open_for_selection("running", False, 100, 120)
        instance._floating_icon.show_right_of_selection(120, 140)
        instance._status_pill.show_busy(100, 120, "Working")
        settings.show()
        overlay.present()
        update.show()
        app.processEvents()
        for widget in (instance._popup, instance._floating_icon, instance._status_pill, settings, overlay, update):
            assert widget.testAttribute(Qt.WA_DontShowOnScreen) and widget.isVisible()
            hwnd = int(widget.winId())
            assert not controller.user32.IsWindowVisible(ctypes.c_void_p(hwnd))
            assert controller.user32.GetForegroundWindow() != hwnd
        assert not icon.isVisible()
    finally:
        overlay.cancel()
        update.close()
        settings.close()
        instance.shutdown()


def test_pause_resume_modes_and_status(manager):
    paused, mode = Mock(), Mock()
    manager.paused_toggled.connect(paused)
    manager.mode_changed.connect(mode)
    manager._pause_action.trigger()
    assert manager._pause_action.text() == tr("resume")
    manager._tray.setToolTip.assert_called_with(f"{tray.APP_NAME} — {tr('paused')}")
    manager._pause_action.trigger()
    assert manager._pause_action.text() == tr("pause")
    assert paused.call_args_list == [call(True), call(False)]
    manager._mode_actions["formal"].trigger()
    mode.assert_called_once_with("formal")
    assert not manager._mode_actions["idiomatic"].isChecked()
    manager.set_status("busy")
    manager._tray.setToolTip.assert_called_with(f"{tray.APP_NAME} — {tr('busy')}…")
    manager.set_status("unknown")
    assert manager._status == "idle"


def test_menu_sync_is_silent_and_preserves_optional_toggle(manager):
    change = Mock()
    for signal in (manager.mode_changed, manager.floating_toggled, manager.alt_only_toggled,
                   manager.autostart_toggled, manager.double_click_translate_toggled):
        signal.connect(change)
    manager.sync_toggles("polish", False, True, True, False)
    assert manager._mode_actions["polish"].isChecked()
    assert not manager._floating_action.isChecked()
    assert manager._alt_only_action.isChecked() and manager.autostart_enabled
    manager.sync_toggles("unknown", True, False, False)
    assert not manager._dbl_translate_action.isChecked()
    change.assert_not_called()
    manager._dbl_translate_action.trigger()
    change.assert_called_once_with(True)
    manager.set_enabled(False)
    assert not manager._menu.isEnabled()


def test_export_count_and_notifications(manager):
    export = Mock()
    manager.export_vocab_requested.connect(export)
    manager.set_vocab_count(7)
    manager.retranslate()
    assert manager._export_vocab_action.text() == tr("export_count", count=7)
    manager._export_vocab_action.trigger()
    export.assert_called_once_with()
    manager.set_vocab_count(0)
    assert manager._export_vocab_action.text() == tr("export_count", count=0)
    manager.notify("Example", "Complete")
    manager.notify("Example", "Failed", is_error=True)
    assert manager._tray.showMessage.call_args_list == [
        call("Example", "Complete", QSystemTrayIcon.Information, 3500),
        call("Example", "Failed", QSystemTrayIcon.Warning, 3500),
    ]


@pytest.mark.parametrize("source", ["env", "keyring"])
def test_key_dialog_masks_and_reports_storage_errors(app, monkeypatch, source):
    monkeypatch.setattr(tray, "get_api_key", lambda url: ("example-value", source))
    monkeypatch.setattr("global_rewriter.ui.dialogs.apply_win11_window_style", Mock())
    messages = Mock()
    monkeypatch.setattr(tray, "show_notice", messages)
    save, clear = Mock(side_effect=OSError), Mock(side_effect=OSError)
    monkeypatch.setattr(tray, "set_api_key", save)
    monkeypatch.setattr(tray, "delete_api_key", clear)
    dialog = tray.ApiKeyDialog()
    assert "example-value" not in dialog._status_label.text()
    assert dialog._input.echoMode() == QLineEdit.Password
    dialog._toggle_btn.click()
    assert dialog._input.echoMode() == QLineEdit.Normal
    dialog._on_save()
    messages.assert_called_once_with(dialog, tray.APP_NAME, tr("key_required"), kind="warning")
    save.assert_not_called()
    dialog._input.setText(" example ")
    dialog._on_save()
    save.assert_called_once_with("example", dialog._base_url)
    dialog._on_clear()
    assert messages.call_args_list[1:] == [
        call(dialog, tray.APP_NAME, tr("key_save_error"), kind="error"),
        call(dialog, tray.APP_NAME, tr("key_clear_error"), kind="error"),
    ]
    assert dialog.result() != QDialog.Accepted
    save.side_effect = clear.side_effect = None
    if source == "env":
        dialog._on_save()
    else:
        dialog._on_clear()
    assert dialog.result() == QDialog.Accepted


@pytest.mark.parametrize(("handle", "error", "duplicate"), [(None, 0, False), (42, 0, False), (42, 183, True)])
def test_mutex_creation_and_existing_instance(monkeypatch, handle, error, duplicate):
    kernel = Mock()
    kernel.CreateMutexW.return_value = handle
    kernel.GetLastError.return_value = error
    monkeypatch.setattr(main, "kernel32", kernel)
    assert main._acquire_single_instance_mutex() == (handle, duplicate)
    kernel.CreateMutexW.assert_called_once_with(None, False, main.MUTEX_NAME)
    assert kernel.GetLastError.called == bool(handle)


@pytest.fixture
def startup(monkeypatch, tmp_path):
    kernel = Mock()
    kernel.CreateMutexW.return_value = 42
    kernel.GetLastError.return_value = 0
    monkeypatch.setattr(main, "kernel32", kernel)
    monkeypatch.setattr(main, "enable_per_monitor_dpi_v2", Mock())
    monkeypatch.setattr(main, "init_logging", Mock())
    monkeypatch.setattr(main, "signal", Mock())
    monkeypatch.setattr(main, "sys", SimpleNamespace(argv=["app"]))
    monkeypatch.setattr(main, "tempfile", Mock(mkdtemp=Mock(return_value=str(tmp_path / "isolated"))))
    for key in ("APPDATA", "LOCALAPPDATA"):
        monkeypatch.setenv(key, str(tmp_path))
    monkeypatch.setenv("QT_QPA_PLATFORM", "offscreen")
    monkeypatch.setattr(QtWidgets, "QApplication", Mock())
    monkeypatch.setattr(QtGui, "QFont", MagicMock())
    monkeypatch.setattr(QtCore, "QTimer", Mock())
    monkeypatch.setattr(icons, "build_tray_icon", Mock())
    monkeypatch.setattr(controller, "AppController", Mock())
    app = QtWidgets.QApplication.return_value
    app.exec_.return_value = 0
    return app


def test_duplicate_exits_before_opening_configuration(startup):
    main.kernel32.GetLastError.return_value = main.ERROR_ALREADY_EXISTS
    assert main.main() == 0
    main.init_logging.assert_not_called()
    controller.AppController.assert_not_called()
    main.kernel32.CloseHandle.assert_called_once_with(42)


@pytest.fixture
def diagnostic_controller(app, tmp_path, monkeypatch):
    hooks = Mock()
    monkeypatch.setattr(controller, "InputHookService", Mock(return_value=hooks))
    monkeypatch.setattr(controller, "get_api_key", Mock())
    monkeypatch.setattr(controller, "is_autostart_enabled", Mock())
    monkeypatch.setattr(controller, "set_language", Mock())
    monkeypatch.setattr(tray, "QSystemTrayIcon", Mock())

    def create(start_hooks=False):
        return controller.AppController(
            config_path=tmp_path / "config.toml",
            state_path=tmp_path / "state.json",
            llm_client=Mock(),
            clipboard=Mock(),
            uia_worker=Mock(),
            start_hooks=start_hooks,
            measure_footprint=True,
            show_tray=start_hooks,
        )

    return create


@pytest.mark.parametrize("start_hooks", [False, True], ids=["smoke", "footprint"])
def test_diagnostic_controller_skips_credentials_startup_and_hotkeys(diagnostic_controller, start_hooks):
    instance = diagnostic_controller(start_hooks)
    hooks = instance._hooks
    try:
        controller.get_api_key.assert_not_called()
        controller.is_autostart_enabled.assert_not_called()
        assert hooks.paused and not instance._tray._menu.isEnabled()
        if start_hooks:
            hooks.start.assert_called_once_with({})
            instance._tray._tray.show.assert_called_once_with()
        else:
            hooks.start.assert_not_called()
            instance._tray._tray.show.assert_not_called()
    finally:
        instance.shutdown()
    hooks.stop.assert_called_once_with()


def test_stale_completion_does_not_stop_active_spinner_or_fill_cache(diagnostic_controller):
    instance = diagnostic_controller()
    popup = instance._popup
    popup.setAttribute(Qt.WA_DontShowOnScreen)
    try:
        popup.show()
        popup.begin_streaming()
        spinner = popup._spinner
        spinner._timer.timeout.emit()
        assert not spinner.grab().isNull()
        key = ("translate", "en")
        instance._on_stream_done_main(instance._popup_req_id - 1, "stale", 0.3, key)
        assert key not in instance._popup_cache and spinner._timer.isActive()
        instance._on_stream_done_main(instance._popup_req_id, "current", 0.5, key)
        assert instance._popup_cache[key] == popup._current_output == "current"
        assert not spinner.isVisible() and not spinner._timer.isActive()
    finally:
        instance.shutdown()


@pytest.mark.parametrize(("flag", "suffix", "hooks", "delay"), [
    ("--smoke-test", "_Smoke", False, 1500),
    ("--measure-footprint", "_Footprint", True, 30000),
])
def test_diagnostic_modes_isolate_mutex_and_schedule_clean_exit(startup, tmp_path, flag, suffix, hooks, delay):
    main.sys.argv.append(flag)
    assert main.main() == 0
    main.kernel32.CreateMutexW.assert_called_once_with(None, False, main.MUTEX_NAME + suffix)
    controller.AppController.assert_called_once_with(start_hooks=hooks, measure_footprint=True, show_tray=hooks)
    startup.aboutToQuit.connect.assert_called_once_with(controller.AppController.return_value.shutdown)
    QtCore.QTimer.singleShot.assert_called_once_with(delay, Qt.PreciseTimer, startup.quit)
    expected = tmp_path / "isolated" if flag == "--smoke-test" else tmp_path
    assert main.os.environ["APPDATA"] == main.os.environ["LOCALAPPDATA"] == str(expected)
    main.kernel32.CloseHandle.assert_called_once_with(42)


def test_normal_mode_has_no_timer_and_releases_mutex_on_event_loop_failure(startup):
    startup.exec_.side_effect = RuntimeError("event loop")
    with pytest.raises(RuntimeError, match="event loop"):
        main.main()
    controller.AppController.assert_called_once_with(start_hooks=True, measure_footprint=False, show_tray=True)
    QtCore.QTimer.singleShot.assert_not_called()
    main.kernel32.CloseHandle.assert_called_once_with(42)


def test_signal_queues_shutdown_on_the_qt_thread(startup):
    assert main.main() == 0
    handler = main.signal.signal.call_args.args[1]
    handler()
    QtCore.QTimer.singleShot.assert_called_once_with(0, controller.AppController.return_value.shutdown_and_quit)


def test_unavailable_signal_handlers_do_not_block_startup(startup):
    main.signal.signal.side_effect = ValueError
    startup.exec_.return_value = 5
    assert main.main() == 5
    main.kernel32.CloseHandle.assert_called_once_with(42)
