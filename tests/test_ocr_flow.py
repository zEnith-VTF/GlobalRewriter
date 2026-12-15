"""Synthetic screens and a real hidden Qt popup. Never capture the user's desktop."""

import threading
import time
from dataclasses import replace
from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QPoint, QRect, Qt
from PyQt5.QtGui import QImage
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication

from global_rewriter import controller, i18n, ocr_flow
from global_rewriter.config import OcrConfig, load_config
from global_rewriter.ocr_engine import OcrError, OcrResult, image_to_png
from global_rewriter.ui import screenshot_overlay as screen
from global_rewriter.win32_input import SelectionGestureEvent


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


def wait(app, predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(.005)
    assert predicate()


def desktop():
    image = QImage(500, 300, QImage.Format_RGB32)
    image.fill(Qt.white)
    image.setPixelColor(60, 50, Qt.blue)
    return image, QRect(-200, -40, 500, 300)


def result(text, engine="windows"):
    return OcrResult(text, engine, "en-US", 7, (text,))


@pytest.fixture
def ctrl(app, tmp_path, monkeypatch):
    monkeypatch.setattr(controller, "is_autostart_enabled", lambda: False)
    monkeypatch.setattr(screen, "capture_desktop", desktop)
    old = i18n.language_events.preference
    config = tmp_path / "config.toml"
    config.write_text(
        'schema_version = 2\n[api]\nbase_url = "http://localhost:11434/v1"\n[ui]\nui_language = "en"\n',
        encoding="utf-8",
    )
    client = Mock()
    client.stream_completion.return_value = "translation"
    instance = controller.AppController(
        config, tmp_path / "state.json", llm_client=client, clipboard=Mock(), uia_worker=Mock(), start_hooks=False,
    )
    try:
        yield instance
    finally:
        instance.shutdown()
        i18n.set_language(old)
        app.processEvents()


def test_physical_cross_screen_crop_and_reverse_drag():
    left = screen.physical_screen(QRect(-1920, -120, 1920, 1080), 1)
    main = screen.physical_screen(QRect(0, 0, 1706, 960), 1.5)
    assert left == QRect(-1920, -120, 1920, 1080)
    assert main == QRect(0, 0, 2559, 1440)
    bounds = left.united(main)
    assert screen.selection_rect(bounds, QPoint(420, 128), QPoint(-300, 0)) == QRect(-300, 0, 720, 128)
    assert screen.selection_rect(bounds, QPoint(-3000, -400), QPoint(5000, 3000)) == bounds
    image, bounds = desktop()
    cropped = screen.crop_selection(image, bounds, QRect(-140, 10, 420, 128))
    assert cropped.width() == 420 and cropped.height() == 128
    assert cropped.pixelColor(0, 0) == Qt.blue
    assert screen.crop_selection(image, bounds, QRect(-220, -50, 28, 18)).width() == 8
    for w, h in ((7, 9), (9, 7), (0, 0)):
        assert screen.crop_selection(image, bounds, QRect(1, 1, w, h)).isNull()


@pytest.mark.parametrize("key", ["esc", "right", "close"])
def test_cancel_and_guard_during_selection(ctrl, app, key):
    ctrl._tray._ocr_action.trigger()
    wait(app, lambda: ctrl._ocr_flow.overlay is not None)
    overlay = ctrl._ocr_flow.overlay
    assert overlay.isVisible() and overlay.testAttribute(Qt.WA_DontShowOnScreen)
    assert not overlay.grab().isNull()
    ctrl._on_hotkey_main("screenshot_ocr")
    ctrl._on_selection_gesture_main(SelectionGestureEvent(1, 1, "drag", False))
    ctrl._on_popup_outside_click_main()
    assert not ctrl._selection_timer.isActive() and not ctrl._hooks.selection_enabled
    assert ctrl._ocr_flow.overlay is overlay
    if key == "esc":
        QTest.keyClick(overlay, Qt.Key_Escape)
    elif key == "right":
        QTest.mouseClick(overlay, Qt.RightButton)
    else:
        overlay.close()
    assert overlay._image.isNull() and not ctrl._ocr_flow.selecting
    assert ctrl._ocr_png_bytes is None and ctrl._hooks.selection_enabled
    assert not ctrl._hooks.ocr_active and not ctrl._status_pill.isVisible()


def test_hotkey_to_real_offline_dictionary_and_controls(ctrl, app, monkeypatch, ecdict_packs):
    ctrl._offline_dict.import_file(ecdict_packs / "ecdict-standard.sqlite.gz")
    recognize = Mock(return_value=result("running"))
    monkeypatch.setattr(ocr_flow, "recognize_image", recognize)
    audio = Mock()
    monkeypatch.setattr(controller, "play_word_pronunciation_async", audio)
    ctrl._on_hotkey_main("screenshot_ocr")
    wait(app, lambda: ctrl._ocr_flow.overlay is not None)
    overlay = ctrl._ocr_flow.overlay
    cursor = Mock(side_effect=[(10, 10), (15, 15), (-140, 10), (280, 138), (280, 138)])
    monkeypatch.setattr(screen, "get_cursor_physical_pos", cursor)
    QTest.mouseClick(overlay, Qt.LeftButton)
    assert overlay.isVisible() and ctrl._ocr_png_bytes is None
    QTest.mousePress(overlay, Qt.LeftButton)
    overlay.mouseMoveEvent(None)
    assert not overlay.grab().isNull()
    QTest.mouseRelease(overlay, Qt.LeftButton)
    assert ctrl._status_pill.isVisible()
    popup = ctrl._popup
    wait(app, popup.isVisible)
    assert not ctrl._status_pill.isVisible() and not ctrl._ocr_flow.selecting
    assert ctrl._ocr_flow._anchor == (-140, 138)
    cropped = QImage.fromData(ctrl._ocr_png_bytes)
    assert cropped.width() == 420 and cropped.height() == 128 and cropped.pixelColor(0, 0) == Qt.blue
    assert recognize.call_args.args[0] == ctrl._ocr_png_bytes
    assert recognize.call_args.kwargs["api_key"] is None
    assert ctrl._active_selection.gesture == "ocr" and not ctrl._active_selection.is_editable
    assert ctrl._word_result.lemma == "run" and "run ← running" in popup._output_view.toPlainText()
    ctrl._llm.stream_completion.assert_not_called()
    assert popup._offline_card and popup._deep_dive_btn.isVisible() and not popup._replace_btn.isEnabled()
    for btn in (popup._us_audio_btn, popup._uk_audio_btn):
        btn.click()
    assert [call.kwargs["accent"] for call in audio.call_args_list] == ["us", "uk"]
    popup._star_btn.click()
    assert ctrl._dict_store.favorite_count() == 1
    popup._ocr_copy_btn.click()
    ctrl._clipboard.write_text.assert_called_once_with("running", exclude_from_history=False)
    assert popup._ocr_copy_btn.text() == i18n.tr("copied")
    popup._deep_dive_btn.click()
    wait(app, lambda: not popup._is_streaming)
    ctrl._llm.stream_completion.assert_called_once()
    popup.close()
    assert ctrl._ocr_png_bytes is None and ctrl._active_selection is None
    assert popup._source_panel.isHidden()


def test_ocr_sentence_stream_write_and_vision_refresh(ctrl, app, monkeypatch):
    def stream(**kwargs):
        kwargs["on_chunk"]("part")
        return "done"

    ctrl._llm.stream_completion.side_effect = stream
    recognize = Mock(side_effect=[result("one sentence"), result("better sentence", "vision")])
    monkeypatch.setattr(ocr_flow, "recognize_image", recognize)
    png = image_to_png(desktop()[0])
    ctrl._ocr_flow._selected(png, -95, 100)
    popup = ctrl._popup
    wait(app, lambda: popup._current_output == "done")
    assert ctrl._llm.stream_completion.call_args.kwargs["user_text"] == "one sentence"
    assert popup._ocr_vision_btn.isVisible() and not popup._replace_btn.isEnabled()
    popup._tab_write_btn.click()
    wait(app, lambda: not popup._is_streaming)
    assert ctrl._llm.stream_completion.call_args.kwargs["mode_tag"].startswith("popup:write:")
    popup._ocr_vision_btn.click()
    wait(app, lambda: popup.isVisible() and not popup._is_streaming)
    assert recognize.call_args.args == (png, replace(ctrl._config.ocr, engine="vision"))
    assert ctrl._config.ocr.engine == "windows"
    assert not popup._ocr_vision_btn.isVisible() and popup._ocr_copy_btn.isVisible()
    assert popup._source_text == "better sentence" and popup.active_tab == "translate"
    ctrl._on_selection_gesture_main(SelectionGestureEvent(80, 100, "drag", False))
    assert ctrl._ocr_png_bytes is None and not popup.isVisible()
    popup.open_for_selection("ordinary text", False, 30, 40)
    assert not popup._source_panel.isVisible()


@pytest.mark.parametrize("code", ["no_text", "no_language_pack", "engine_unavailable"])
def test_offline_failure_vision_retry_and_close(ctrl, app, monkeypatch, code):
    recognize = Mock(side_effect=[OcrError(code), result("recognized sentence", "vision")])
    monkeypatch.setattr(ocr_flow, "recognize_image", recognize)
    png = image_to_png(desktop()[0])
    ctrl._ocr_flow._selected(png, 100, 100)
    popup = ctrl._popup
    wait(app, popup.isVisible)
    assert popup._error_banner.isVisible() and not popup._ocr_copy_btn.isVisible()
    assert popup._ocr_vision_btn.isVisible() and popup._ocr_vision_btn.text() == "Retry with Vision"
    assert not ctrl._status_pill.isVisible() and not popup._regen_btn.isEnabled()
    ctrl._llm.stream_completion.assert_not_called()
    i18n.set_language("zh-CN")
    assert popup._error_label.text() == i18n.tr("ocr_" + code)
    popup._ocr_vision_btn.click()
    wait(app, lambda: popup.isVisible() and not popup._is_streaming)
    assert not popup._error_banner.isVisible() and not popup._ocr_vision_btn.isVisible()
    assert recognize.call_args.args[0] == png and recognize.call_args.kwargs["api_key"] is None
    assert recognize.call_args.kwargs["expected_base_url"] == ctrl._config.api.base_url
    popup.close_popup()
    assert ctrl._ocr_png_bytes is None


@pytest.mark.parametrize("code", ["missing_key", "vision_unsupported", "cancelled"])
def test_vision_failure_never_auto_retries(ctrl, app, monkeypatch, code):
    ctrl._config = replace(ctrl._config, ocr=OcrConfig(engine="vision"))
    recognize = Mock(side_effect=OcrError(code))
    monkeypatch.setattr(ocr_flow, "recognize_image", recognize)
    ctrl._ocr_flow._selected(b"fixture", 20, 30)
    wait(app, lambda: not ctrl._status_pill.isVisible())
    popup = ctrl._popup
    assert not popup._ocr_vision_btn.isVisible()
    assert popup._error_key_btn.isVisible() == (code == "missing_key")
    assert popup.isVisible() == (code != "cancelled")
    assert (ctrl._ocr_png_bytes is None) == (code == "cancelled")
    recognize.assert_called_once()


@pytest.mark.parametrize("cancel", ["new", "pause", "esc", "gesture", "shutdown"])
def test_cancel_and_ignore_stale_worker(ctrl, app, monkeypatch, cancel):
    started, stopped = threading.Event(), threading.Event()

    def slow(*args, cancel_event, **kwargs):
        started.set()
        cancel_event.wait(2)
        stopped.set()
        return result("old selection")

    monkeypatch.setattr(ocr_flow, "recognize_image", slow)
    ctrl._ocr_flow._selected(b"fixture", 1, 2)
    assert started.wait(1)
    stop = ctrl._ocr_flow._stop
    if cancel == "new":
        ctrl.screenshot_ocr_requested.emit()
    elif cancel == "pause":
        ctrl._on_paused_toggled(True)
    elif cancel == "esc":
        ctrl._on_dismiss_main("ocr_cancel")
    elif cancel == "gesture":
        ctrl._on_selection_gesture_main(SelectionGestureEvent(10, 10, "drag", False))
    else:
        ctrl.shutdown()
    assert ctrl._ocr_png_bytes is None and stop.is_set() and stopped.wait(1)
    ctrl._ocr_flow.finished.emit(stop, result("old selection"), True)
    assert not ctrl._popup.isVisible() and not ctrl._status_pill.isVisible()


def test_settings_apply_ocr_and_refresh_hotkey(ctrl, monkeypatch):
    registration = Mock(return_value=[])
    monkeypatch.setattr(ctrl._hooks, "reload_hotkeys", registration)

    def edit(dialog):
        dialog._ocr_enabled.setChecked(False)
        dialog._ocr_engine.setCurrentIndex(1)
        dialog._ocr_model.setText("qwen2.5vl")
        dialog._on_save()
        return dialog.result()

    monkeypatch.setattr(controller.SettingsDialog, "exec_", edit)
    ctrl._on_open_settings()
    assert ctrl._config.ocr == OcrConfig(enabled=False, engine="vision", vision_model="qwen2.5vl")
    assert load_config(ctrl._config_path)[0].ocr == ctrl._config.ocr
    assert not ctrl._tray._ocr_action.isEnabled() and "screenshot_ocr" not in registration.call_args.args[0]
    ctrl.screenshot_ocr_requested.emit()
    assert not ctrl._ocr_flow.selecting


def test_capture_failure_restores_normal_hooks(ctrl, app, monkeypatch):
    monkeypatch.setattr(screen, "capture_desktop", Mock(side_effect=OSError))
    notify = Mock()
    monkeypatch.setattr(ctrl._tray, "notify", notify)
    ctrl.screenshot_ocr_requested.emit()
    wait(app, lambda: notify.called)
    assert ctrl._hooks.selection_enabled and not ctrl._ocr_flow.selecting
    assert ctrl._ocr_png_bytes is None and not ctrl._status_pill.isVisible()


@pytest.mark.parametrize("copied,rows", [(True, 20), (True, 19), (False, 0)])
def test_gdi_uses_virtual_origin_and_always_releases_handles(copied, rows):
    import ctypes
    import struct

    user, gdi = Mock(), Mock()
    user.GetDC.return_value = 100
    gdi.CreateCompatibleDC.return_value = 101
    gdi.CreateCompatibleBitmap.return_value = 102
    gdi.SelectObject.return_value = 103
    gdi.BitBlt.return_value = copied

    def pixels(dc, bitmap, start, height, data, header, flags):
        assert struct.unpack_from("<IiiHH", header) == (40, 50, -20, 1, 32)
        ctypes.memmove(data, b"\x00\x00\xff\xff" * 1000, 4000)
        return rows

    gdi.GetDIBits.side_effect = pixels
    bounds = QRect(-30, -10, 50, 20)
    if rows == 20:
        image = screen._read_pixels(bounds, user, gdi)
        assert image.pixelColor(0, 0) == Qt.red and image.size() == bounds.size()
    else:
        with pytest.raises(OSError):
            screen._read_pixels(bounds, user, gdi)
    gdi.BitBlt.assert_called_once_with(101, 0, 0, 50, 20, 100, -30, -10, screen.SRCCOPY | screen.CAPTUREBLT)
    gdi.SelectObject.assert_called_with(101, 103)
    gdi.DeleteObject.assert_called_once_with(102)
    gdi.DeleteDC.assert_called_once_with(101)
    user.ReleaseDC.assert_called_once_with(None, 100)
