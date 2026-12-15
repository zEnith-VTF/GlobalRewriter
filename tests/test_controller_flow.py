"""End-to-end mocked tests for controller flows: busy lock, offline rollback, undo, read-only popup."""

from __future__ import annotations

import json
import threading
import time
from pathlib import Path
from unittest.mock import MagicMock

import httpx
import pytest
from PyQt5.QtWidgets import QApplication

from global_rewriter.i18n import dictionary_language, tr
from global_rewriter.config import ApiConfig, load_config, update_api_settings_in_config
from global_rewriter.controller import (
    AppController,
    SelectionContext,
    UndoRecord,
    compute_selection_anchor,
    should_auto_open_translate,
    validate_selection_text,
)
from global_rewriter.llm_client import LLMClient
from global_rewriter.secrets_store import mask_api_key
from global_rewriter.ui.settings_dialog import SettingsDialog
from global_rewriter.win32_input import SelectionGestureEvent


@pytest.fixture(autouse=True)
def no_startup_registry(monkeypatch):
    monkeypatch.setattr("global_rewriter.controller.is_autostart_enabled", lambda: False)


@pytest.fixture(scope="module")
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


def test_validate_selection_text_bounds() -> None:
    assert validate_selection_text(None, 5000) is None
    assert validate_selection_text("", 5000) is None
    assert validate_selection_text("   \r\n\t ", 5000) is None
    assert validate_selection_text("a" * 5000, 5000) == "a" * 5000
    assert validate_selection_text("a" * 5001, 5000) is None


def test_mask_api_key() -> None:
    assert mask_api_key(None) == tr("key_missing")
    assert mask_api_key("short") == "•••••"
    assert mask_api_key("sk-1234567890abcd") == "sk-1••••••••abcd"


def test_compute_selection_anchor_uia_and_drag_directions() -> None:
    ev = SelectionGestureEvent(phys_x=400, phys_y=200, gesture="drag", alt_held=False, down_phys_x=200, down_phys_y=200)
    # 1. UIA bounding rectangle aligns right edge & text bottom (with top preserved for edge flip)
    assert compute_selection_anchor((180, 190, 520, 214), ev) == (520, 214, 180, 190)

    # 2. Fallback single-line drag right -> left STILL anchors to right side & text bottom!
    rtl = SelectionGestureEvent(
        phys_x=200, phys_y=204, gesture="drag", alt_held=False, down_phys_x=500, down_phys_y=200
    )
    assert compute_selection_anchor(None, rtl) == (500, 212, 200, 192)

    # 3. Fallback multi-line drag top -> bottom anchors to bottom end
    ml_down = SelectionGestureEvent(
        phys_x=350, phys_y=320, gesture="drag", alt_held=False, down_phys_x=200, down_phys_y=200
    )
    assert compute_selection_anchor(None, ml_down) == (350, 330, None, 310)

    # 4. Fallback multi-line drag bottom -> top anchors to lower line (down pos)
    ml_up = SelectionGestureEvent(
        phys_x=200, phys_y=200, gesture="drag", alt_held=False, down_phys_x=380, down_phys_y=320
    )
    assert compute_selection_anchor(None, ml_up) == (380, 330, None, 310)

    # 5. Fallback double-click offsets tightly right and below baseline
    dbl = SelectionGestureEvent(
        phys_x=300, phys_y=250, gesture="double_click", alt_held=False, down_phys_x=300, down_phys_y=250
    )
    assert compute_selection_anchor(None, dbl) == (304, 260, None, 240)


def test_selecting_second_paragraph_while_popup_open_closes_popup_and_shows_new_icon(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    sse = (
        b'data: {"choices":[{"delta":{"content":"First translation"}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    def stream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(stream_handler))
    mock_cb = MagicMock()
    mock_uia = MagicMock()
    from global_rewriter.uia_helper import SelectionProbe

    mock_uia.probe_selection.return_value = SelectionProbe(
        text="第二段新选中的中文句子",
        source_hwnd=200,
        root_hwnd=200,
        process_name="chrome.exe",
        pid=999999,
        is_password=False,
        is_editable=False,
        via_uia=True,
        selection_rect=(120, 300, 420, 322),
    )
    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))
    monkeypatch.setattr("global_rewriter.controller.is_point_on_non_text_surface", lambda x, y: False)

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=llm,
        clipboard=mock_cb,
        uia_worker=mock_uia,
        start_hooks=False,
    )
    try:
        # 1. Open translation popup for first selection
        ctrl._active_selection = SelectionContext(
            text="第一段文字",
            source_hwnd=100,
            root_hwnd=100,
            process_name="chrome.exe",
            is_editable=False,
            cursor_phys_x=300,
            cursor_phys_y=200,
            anchor_right_x=300,
            anchor_bottom_y=212,
        )
        ctrl._on_floating_icon_clicked()
        qapp.processEvents()
        assert ctrl._popup.isVisible() is True
        assert ctrl._hooks.popup_visible is True

        # 2. User clicks outside popup and drags a second paragraph!
        ctrl._on_popup_outside_click_main()
        assert ctrl._popup.isVisible() is False
        assert ctrl._hooks.popup_visible is False

        ev2 = SelectionGestureEvent(
            phys_x=420, phys_y=311, gesture="drag", alt_held=False, down_phys_x=120, down_phys_y=311
        )
        ctrl._on_selection_gesture_main(ev2)
        ctrl._dispatch_selection_probe()

        deadline = time.perf_counter() + 2.0
        while not ctrl._floating_icon.isVisible() and time.perf_counter() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        qapp.processEvents()

        assert ctrl._floating_icon.isVisible() is True
        assert ctrl._hooks.icon_visible is True
        assert ctrl._active_selection is not None
        assert ctrl._active_selection.text == "第二段新选中的中文句子"
    finally:
        ctrl.shutdown()


def test_hotkey_offline_failure_does_not_touch_original_text(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    def offline_handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("network down")

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(offline_handler))
    mock_cb = MagicMock()
    mock_cb.copy_selection.return_value = ("这个功能我明天再看一下", MagicMock())
    mock_uia = MagicMock()
    mock_uia.is_password_focused.return_value = False

    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))
    monkeypatch.setattr("global_rewriter.controller.is_ime_composing", lambda: False)
    monkeypatch.setattr("global_rewriter.controller.get_window_pid", lambda hwnd: 999999)

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=llm,
        clipboard=mock_cb,
        uia_worker=mock_uia,
        start_hooks=False,
    )
    notifications: list[tuple[str, str, bool]] = []
    ctrl._tray.notify = lambda title, msg, is_error=False: notifications.append((title, msg, is_error))

    try:
        ctrl._run_hotkey_rewrite_sync("idiomatic")
        qapp.processEvents()

        # Original text must NEVER be touched on network error!
        mock_cb.paste_and_restore.assert_not_called()
        assert ctrl._last_undo is None
        assert any(is_err and tr("network") in msg for _, msg, is_err in notifications)
    finally:
        ctrl.shutdown()


def test_hotkey_success_saves_undo_and_undo_restores_original(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    def ok_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={"choices": [{"message": {"content": "I'll take another look at this tomorrow."}}]},
        )

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(ok_handler))
    mock_cb = MagicMock()
    mock_cb.copy_selection.return_value = ("这个功能我明天再看一下", MagicMock())
    mock_uia = MagicMock()
    mock_uia.is_password_focused.return_value = False
    mock_uia.has_active_uia_selection.return_value = False
    mock_uia.try_select_preceding_text.return_value = True

    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))
    monkeypatch.setattr("global_rewriter.controller.is_ime_composing", lambda: False)
    monkeypatch.setattr("global_rewriter.controller.get_window_pid", lambda hwnd: 999999)
    monkeypatch.setattr("global_rewriter.controller.get_root_hwnd", lambda hwnd: 12345)

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=llm,
        clipboard=mock_cb,
        uia_worker=mock_uia,
        start_hooks=False,
    )
    try:
        ctrl._run_hotkey_rewrite_sync("idiomatic")
        assert mock_cb.paste_and_restore.call_count == 1
        assert mock_cb.paste_and_restore.call_args[0][0] == "I'll take another look at this tomorrow."
        assert isinstance(ctrl._last_undo, UndoRecord)
        assert ctrl._last_undo.original_text == "这个功能我明天再看一下"

        # Now invoke Undo (Ctrl+Alt+Z): should select preceding replaced text & restore original!
        ctrl._run_undo_sync()
        mock_uia.try_select_preceding_text.assert_called_once_with(
            "I'll take another look at this tomorrow."
        )
        assert mock_cb.paste_and_restore.call_count == 2
        assert mock_cb.paste_and_restore.call_args[0][0] == "这个功能我明天再看一下"
        assert ctrl._last_undo is None
    finally:
        ctrl.shutdown()


def test_hotkey_busy_lock_ignores_concurrent_presses(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    gate = threading.Event()
    started = threading.Event()

    def slow_handler(request: httpx.Request) -> httpx.Response:
        started.set()
        gate.wait(timeout=2.0)
        return httpx.Response(200, json={"choices": [{"message": {"content": "Done."}}]})

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(slow_handler))
    mock_cb = MagicMock()
    mock_cb.copy_selection.return_value = ("你好", MagicMock())
    mock_uia = MagicMock()
    mock_uia.is_password_focused.return_value = False

    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))
    monkeypatch.setattr("global_rewriter.controller.is_ime_composing", lambda: False)
    monkeypatch.setattr("global_rewriter.controller.get_window_pid", lambda hwnd: 999999)
    monkeypatch.setattr("global_rewriter.controller.get_root_hwnd", lambda hwnd: 12345)

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=llm,
        clipboard=mock_cb,
        uia_worker=mock_uia,
        start_hooks=False,
    )
    try:
        assert ctrl.trigger_hotkey_rewrite_async("idiomatic") is True
        assert started.wait(timeout=1.5)
        # Second trigger while first is in flight MUST be ignored!
        assert ctrl.trigger_hotkey_rewrite_async("formal") is False
        gate.set()
        # Wait for lock release
        deadline = time.perf_counter() + 2.0
        while ctrl._hotkey_lock.locked() and time.perf_counter() < deadline:
            time.sleep(0.02)
        assert not ctrl._hotkey_lock.locked()
    finally:
        gate.set()
        ctrl.shutdown()


def test_popup_readonly_disables_replace_but_keeps_copy_enabled(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    sse = (
        b'data: {"choices":[{"delta":{"content":"Translated text"}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    def stream_handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(stream_handler))
    mock_cb = MagicMock()
    mock_uia = MagicMock()
    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=llm,
        clipboard=mock_cb,
        uia_worker=mock_uia,
        start_hooks=False,
    )
    try:
        ctrl._active_selection = SelectionContext(
            text="只读网页上的一段中文",
            source_hwnd=100,
            root_hwnd=100,
            process_name="chrome.exe",
            is_editable=False,
            cursor_phys_x=300,
            cursor_phys_y=300,
        )
        ctrl._on_floating_icon_clicked()

        # Process Qt events until streaming finishes
        deadline = time.perf_counter() + 2.0
        while ctrl._popup._is_streaming and time.perf_counter() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        qapp.processEvents()

        assert ctrl._popup._output_view.toPlainText() == "Translated text"
        assert ctrl._popup._replace_btn.isEnabled() is False
        assert ctrl._popup._copy_btn.isEnabled() is True

        # Clicking Copy writes to clipboard WITHOUT excluding from history
        ctrl._popup._on_copy_clicked()
        mock_cb.write_text.assert_called_once_with("Translated text", exclude_from_history=False)
    finally:
        ctrl.shutdown()


def test_webpage_double_click_auto_translate_rules_and_flow(
    qapp, tmp_path: Path, monkeypatch
) -> None:
    browsers = frozenset({"chrome.exe", "msedge.exe"})

    def make_ctx(proc="chrome.exe", editable=False, gesture="double_click", text="era "):
        return SelectionContext(
            text=text,
            source_hwnd=10,
            root_hwnd=10,
            process_name=proc,
            is_editable=editable,
            cursor_phys_x=300,
            cursor_phys_y=200,
            anchor_right_x=330,
            anchor_bottom_y=215,
            anchor_left_x=290,
            anchor_top_y=195,
            gesture=gesture,
        )

    assert should_auto_open_translate(make_ctx(), True, browsers) is True
    assert should_auto_open_translate(make_ctx(), False, browsers) is False
    assert should_auto_open_translate(make_ctx(editable=True), True, browsers) is False
    assert should_auto_open_translate(make_ctx(gesture="drag"), True, browsers) is False
    assert should_auto_open_translate(make_ctx(proc="notepad.exe"), True, browsers) is False

    captured_prompts: list[str] = []
    sse = (
        'data: {"choices":[{"delta":{"content":"era   英 /ˈɪərə/\\nn. 时代；年代；纪元"}}]}\n\n'
        "data: [DONE]\n\n"
    ).encode()

    def stream_handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content.decode("utf-8"))
        captured_prompts.append(body["messages"][0]["content"])
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    llm = LLMClient(ApiConfig(), transport=httpx.MockTransport(stream_handler))
    mock_cb = MagicMock()
    mock_uia = MagicMock()
    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=llm,
        clipboard=mock_cb,
        uia_worker=mock_uia,
        start_hooks=False,
    )
    try:
        # User normally prefers 'write' tab — webpage double-click should open 'translate'
        # directly WITHOUT overwriting their saved last_tab!
        ctrl._state.last_tab = "write"
        ctrl._popup.set_active_tab("write", trigger=False)

        ctrl._probe_seq = 5
        ctrl._on_probe_ready_main(5, make_ctx())

        deadline = time.perf_counter() + 2.0
        while ctrl._popup._is_streaming and time.perf_counter() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        qapp.processEvents()

        assert ctrl._floating_icon.isVisible() is False
        assert ctrl._popup.isVisible() is True
        assert ctrl._popup.active_tab == "translate"
        assert ctrl._state.last_tab == "write"
        assert "时代" in ctrl._popup._output_view.toPlainText()
        prompts = ctrl._config.prompts
        expected = prompts.word_lookup_en if dictionary_language() == "en" else prompts.word_lookup
        assert captured_prompts and captured_prompts[0] == expected
    finally:
        ctrl.shutdown()


def test_format_output_html_escaping_and_hierarchy() -> None:
    from global_rewriter.ui.popup_window import format_output_html

    # Regular text escapes HTML safely and preserves line breaks
    plain_html = format_output_html("Use <T> & > 0\nLine 2", is_word_lookup=False)
    assert "&lt;T&gt; &amp; &gt; 0<br/>Line 2" in plain_html
    assert "font-size: 15px" in plain_html

    # Dictionary card highlights headword (20px) and core POS definition (17px)
    dict_html = format_output_html(
        "entire   英 /ɪnˈtaɪə(r)/\nadj. 全部的；整个的\n例：She spent the entire day reading.\n她花了一整天读书。",
        is_word_lookup=True,
    )
    assert "font-size: 20px" in dict_html
    assert "font-size: 17px" in dict_html
    from global_rewriter.ui.theme import current_palette

    assert current_palette().pos_fg in dict_html
    assert "全部的；整个的" in dict_html
    assert "She spent the entire day reading." in dict_html


def test_persistent_dict_cache_and_favorite_toggle(qapp, tmp_path: Path, monkeypatch) -> None:
    """Second word lookup hits persistent dict_cache.json with 0 LLM requests, and star persists."""
    llm_calls = {"count": 0}
    sse = (
        'data: {"choices":[{"delta":{"content":"serendipity  英 /ˌserənˈdɪpəti/\\nn. 机缘巧合"}}]}\n\n'
        "data: [DONE]\n\n"
    ).encode()

    def stream_handler(request: httpx.Request) -> httpx.Response:
        llm_calls["count"] += 1
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))

    def make_ctx() -> SelectionContext:
        return SelectionContext(
            text="serendipity",
            source_hwnd=100,
            root_hwnd=100,
            process_name="msedge.exe",
            is_editable=False,
            cursor_phys_x=300,
            cursor_phys_y=200,
            anchor_right_x=360,
            anchor_bottom_y=215,
            anchor_left_x=290,
            anchor_top_y=195,
            gesture="double_click",
        )

    # First session: calls LLM and writes persistent dict_cache.json
    ctrl1 = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=LLMClient(ApiConfig(), transport=httpx.MockTransport(stream_handler)),
        clipboard=MagicMock(),
        uia_worker=MagicMock(),
        start_hooks=False,
    )
    try:
        ctrl1._probe_seq = 1
        ctrl1._on_probe_ready_main(1, make_ctx())
        deadline = time.perf_counter() + 2.0
        while ctrl1._popup._is_streaming and time.perf_counter() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        qapp.processEvents()

        assert llm_calls["count"] == 1
        assert "机缘巧合" in ctrl1._popup._output_view.toPlainText()

        # Star the word in popup via real button handler
        ctrl1._popup._on_star_clicked()
        qapp.processEvents()
        assert ctrl1._dict_store.is_favorite("serendipity") is True
        assert ctrl1._popup._is_favorite is True
    finally:
        ctrl1.shutdown()

    # Second session (fresh AppController): 0 LLM calls, instant cache hit + star restored!
    ctrl2 = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=LLMClient(ApiConfig(), transport=httpx.MockTransport(stream_handler)),
        clipboard=MagicMock(),
        uia_worker=MagicMock(),
        start_hooks=False,
    )
    try:
        ctrl2._probe_seq = 2
        ctrl2._on_probe_ready_main(2, make_ctx())
        qapp.processEvents()

        assert llm_calls["count"] == 1  # ZERO additional API requests!
        assert "机缘巧合" in ctrl2._popup._output_view.toPlainText()
        assert tr("cached") in ctrl2._popup._status_label.text()
        assert ctrl2._popup._is_favorite is True
    finally:
        ctrl2.shutdown()


def test_theme_follows_startup_and_reload(qapp, tmp_path: Path, monkeypatch) -> None:
    from global_rewriter.config import update_ui_settings_in_config
    from global_rewriter.ui.theme import current_palette, set_theme, theme_events

    path = tmp_path / "config.toml"
    previous = theme_events.preference
    update_ui_settings_in_config(config_path=path, theme="light")
    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: (None, "none"))
    ctrl = AppController(
        config_path=path, state_path=tmp_path / "state.json", start_hooks=False, show_tray=False,
        llm_client=MagicMock(), clipboard=MagicMock(), uia_worker=MagicMock(),
    )
    try:
        assert current_palette().name == ctrl._config.ui.theme == "light"
        assert current_palette().bg_elevated in ctrl._tray._menu.styleSheet()
        update_ui_settings_in_config(config_path=path, theme="dark")
        ctrl._tray.reload_config_requested.emit()
        assert current_palette().name == ctrl._config.ui.theme == "dark"
        assert current_palette().bg_elevated in ctrl._tray._menu.styleSheet()
        ctrl._llm.update_config.assert_not_called()
    finally:
        ctrl.shutdown()
        set_theme(previous)


def test_pronunciation_follows_settings_save_and_reload(qapp, tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "config.toml"
    play = MagicMock()
    monkeypatch.setattr("global_rewriter.controller.play_word_pronunciation_async", play)
    monkeypatch.setattr("global_rewriter.controller.is_autostart_enabled", lambda: False)
    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: (None, "none"))
    monkeypatch.setattr("global_rewriter.ui.settings.page_model.get_api_key", lambda url: (None, "none"))
    monkeypatch.setattr("global_rewriter.controller.TrayManager.notify", MagicMock())

    initial_states = []

    def toggle_and_save(dialog):
        initial_states.append(dialog._online_pronunciation.isChecked())
        dialog._online_pronunciation.click()
        dialog._on_save()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", toggle_and_save)
    ctrl = AppController(
        config_path=path,
        state_path=tmp_path / "state.json",
        llm_client=MagicMock(),
        clipboard=MagicMock(),
        uia_worker=MagicMock(),
        start_hooks=False,
    )
    try:
        ctrl._active_selection = SelectionContext("example", 1, 1, "msedge.exe", False, 0, 0)
        ctrl._on_open_settings()
        assert load_config(path)[0].api.online_pronunciation is False
        ctrl._popup._us_audio_btn.click()
        play.assert_called_once_with("example", accent="us", proxy="", online_enabled=False)

        ctrl._on_open_settings()
        assert initial_states == [True, False]
        assert load_config(path)[0].api.online_pronunciation is True
        ctrl._popup._uk_audio_btn.click()
        play.assert_called_with("example", accent="uk", proxy="", online_enabled=True)

        api = ctrl._config.api
        update_api_settings_in_config(
            api.base_url, api.model, api.proxy, path, online_pronunciation=False
        )
        ctrl._tray.reload_config_requested.emit()
        ctrl._popup._uk_audio_btn.click()
        play.assert_called_with("example", accent="uk", proxy="", online_enabled=False)
    finally:
        ctrl.shutdown()


def test_write_custom_instruction_and_diff_copy_clean_text(qapp, tmp_path: Path, monkeypatch) -> None:
    """Custom instruction reaches LLM; Diff view highlights HTML while Copy uses clean plain text."""
    captured_sys: list[str] = []
    sse = (
        b'data: {"choices":[{"delta":{"content":"This feature takes two days."}}]}\n\n'
        b"data: [DONE]\n\n"
    )

    def stream_handler(request: httpx.Request) -> httpx.Response:
        import json

        body = json.loads(request.content.decode("utf-8"))
        captured_sys.append(body["messages"][0]["content"])
        return httpx.Response(200, headers={"content-type": "text/event-stream"}, content=sse)

    monkeypatch.setattr("global_rewriter.controller.get_api_key", lambda url: ("sk-test-12345678", "env"))
    mock_cb = MagicMock()

    ctrl = AppController(
        config_path=tmp_path / "config.toml",
        state_path=tmp_path / "state.json",
        llm_client=LLMClient(ApiConfig(), transport=httpx.MockTransport(stream_handler)),
        clipboard=mock_cb,
        uia_worker=MagicMock(),
        start_hooks=False,
    )
    try:
        ctrl._active_selection = SelectionContext(
            text="I think this feature takes two days.",
            source_hwnd=200,
            root_hwnd=200,
            process_name="notepad.exe",
            is_editable=True,
            cursor_phys_x=300,
            cursor_phys_y=200,
        )
        ctrl._popup.open_for_selection("I think this feature takes two days.", True, 300, 200)
        ctrl._popup.set_active_tab("write", trigger=False)
        ctrl._popup._custom_instruction_edit.setText("缩短为一句更直接的英文")
        ctrl._popup._on_custom_instruction_submit()

        deadline = time.perf_counter() + 2.0
        while ctrl._popup._is_streaming and time.perf_counter() < deadline:
            qapp.processEvents()
            time.sleep(0.02)
        qapp.processEvents()

        assert captured_sys and "缩短为一句更直接的英文" in captured_sys[0]

        # Enable Diff toggle -> rendered HTML contains line-through diff spans
        ctrl._popup._diff_btn.setChecked(True)
        qapp.processEvents()
        assert "line-through" in ctrl._popup._output_view.toHtml()

        # Copy still emits clean plain revised text without diff deletions!
        copied: list[str] = []
        ctrl._popup.copy_requested.connect(copied.append)
        ctrl._popup._on_copy_clicked()
        assert copied == ["This feature takes two days."]
    finally:
        ctrl.shutdown()


def test_write_language_stream_cache_and_restore(qapp, tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    state = tmp_path / "state.json"
    path.write_text('[translation]\ntarget_languages = ["auto", "ja", "Latin (classical)"]\n', encoding="utf8")
    model = MagicMock()
    calls = []

    def stream(**kwargs):
        calls.append(kwargs["system_prompt"])
        result = f"revision {len(calls)}"
        kwargs["on_chunk"](result)
        return result

    model.stream_completion.side_effect = stream

    def launch():
        return AppController(
            config_path=path, state_path=state, llm_client=model, clipboard=MagicMock(),
            uia_worker=MagicMock(), start_hooks=False,
        )

    ctrl = launch()
    popup = ctrl._popup

    def check_result(number, requests):
        until = time.monotonic() + 3
        while popup._is_streaming and time.monotonic() < until:
            qapp.processEvents()
            time.sleep(0.005)
        assert not popup._is_streaming and popup._current_output == f"revision {number}"
        assert len(calls) == requests

    try:
        ctrl._active_selection = SelectionContext("明天确认", 1, 1, "editor.exe", True, 80, 80)
        popup.open_for_selection("明天确认", True, 80, 80)
        popup._tab_write_btn.click()
        check_result(1, 1)
        assert "same language" in calls[0]
        combo = popup._write_lang_combo
        combo.setCurrentIndex(combo.findData("ja"))
        check_result(2, 2)
        assert "Japanese" in calls[1]
        popup._tone_combo.setCurrentIndex(popup._tone_combo.findData("formal"))
        check_result(3, 3)
        assert "professional" in calls[2]
        popup._custom_instruction_edit.setText("A: B")
        popup._custom_instruction_edit.returnPressed.emit()
        check_result(4, 4)
        assert calls[3].endswith("A: B")
        combo.setCurrentIndex(combo.findData("same"))
        check_result(5, 5)
        combo.setCurrentIndex(combo.findData("ja"))
        check_result(4, 5)
        popup._custom_instruction_edit.clear()
        combo.setCurrentIndex(combo.findData("Latin (classical)"))
        check_result(6, 6)
        assert "Latin (classical)" in calls[-1]
        combo.setCurrentIndex(combo.findData("ja"))
        check_result(3, 6)
        combo.setCurrentIndex(combo.findData("Latin (classical)"))
        check_result(6, 6)
        data = json.loads(state.read_bytes())
        assert data["schema_version"] == 2 and data["last_write_lang"] == "Latin (classical)"
        assert data["last_write_tone"] == "formal" and data["last_target_lang"] == "auto"
        assert len(ctrl._popup_cache) == 6
    finally:
        ctrl.shutdown()

    restored = launch()
    try:
        assert restored._popup.current_write_language == "Latin (classical)"
        assert restored._popup.active_tab == "write" and restored._popup.current_write_tone == "formal"
        path.write_text('[translation]\ntarget_languages = ["de", "English", "Deutsch"]\n', encoding="utf8")
        monkeypatch.setattr(restored._hooks, "reload_hotkeys", lambda mapping: [])
        restored._on_reload_config()
        assert restored._popup.current_write_language == "same"
        combo = restored._popup._write_lang_combo
        assert [combo.itemData(i) for i in range(combo.count())] == ["same", "en", "zh-CN", "de"]
        assert json.loads(state.read_bytes())["last_write_lang"] == "same"
        assert len(calls) == 6
    finally:
        restored.shutdown()


@pytest.mark.parametrize("mode", ["idiomatic", "formal", "polish"])
@pytest.mark.parametrize("language", [None, "en", "same", "zh-CN", "ja"])
def test_hotkey_output_language_is_independent(qapp, tmp_path, monkeypatch, mode, language):
    config = tmp_path / "config.toml"
    setting = f'output_language = "{language}"' if language else ""
    config.write_text(
        f'[hotkeys]\n{setting}\n[prompts]\nidiomatic="my idiomatic"\nformal="my formal"\npolish="my polish"\n',
        encoding="utf8",
    )
    monkeypatch.setattr("global_rewriter.controller.is_ime_composing", lambda: False)
    monkeypatch.setattr("global_rewriter.controller.get_window_pid", lambda hwnd: -1)
    monkeypatch.setattr("global_rewriter.controller.get_root_hwnd", lambda hwnd: 42)
    monkeypatch.setattr("global_rewriter.controller.get_cursor_physical_pos", lambda: (80, 90))
    clipboard, uia, model = MagicMock(), MagicMock(), MagicMock()
    clipboard.copy_selection.return_value = ("请看附件", None)
    uia.is_password_focused.return_value = False
    model.complete_once.return_value = "edited"
    ctrl = AppController(config, tmp_path / "state.json", model, clipboard, uia, start_hooks=False)
    try:
        ctrl._run_hotkey_rewrite_sync(mode)
        prompt = model.complete_once.call_args.kwargs["system_prompt"]
        if language in (None, "en"):
            assert prompt == f"my {mode}"
        else:
            assert {"same": "same language", "zh-CN": "Simplified Chinese", "ja": "Japanese"}[language] in prompt
            assert {"idiomatic": "idiomatic", "formal": "professional", "polish": "Polish grammar"}[mode] in prompt
            assert ctrl._tray._mode_actions[mode].text() == tr(f"tone_{mode}")
        assert clipboard.paste_and_restore.call_args.args[0] == "edited"
    finally:
        ctrl.shutdown()
