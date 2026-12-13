"""Central application controller wiring hooks, UIA, clipboard, LLM client, and PyQt5 UI."""

from __future__ import annotations

import logging
import os
import threading
import time
from dataclasses import dataclass, replace
from pathlib import Path

from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PyQt5.QtWidgets import QApplication, QFileDialog

from global_rewriter.i18n import Message, render, set_language, tr
from global_rewriter import APP_NAME
from global_rewriter.autostart import is_autostart_enabled, set_autostart_enabled
from global_rewriter.clipboard_win import ClipboardManager
from global_rewriter.config import (
    AppConfig,
    UiState,
    get_config_path,
    get_state_path,
    load_config,
    load_state,
    save_state,
    update_api_settings_in_config,
    update_ui_settings_in_config,
)
from global_rewriter.dict_store import DictionaryStore
from global_rewriter.llm_client import LLMClient, LLMError, is_loopback_url
from global_rewriter.prompts import (
    MODE_LABELS,
    MODE_TO_WRITE_TONE,
    build_hotkey_prompt,
    build_translate_prompt,
    build_write_prompt,
)
from global_rewriter.pronunciation import play_word_pronunciation_async
from global_rewriter.secrets_store import get_api_key
from global_rewriter.uia_helper import (
    SelectionProbe,
    UIAutomationWorker,
    get_root_hwnd,
    get_window_pid,
)
from global_rewriter.ui.floating_icon import FloatingIconWidget
from global_rewriter.ui.popup_window import PopupWindow
from global_rewriter.ui.settings_dialog import SettingsDialog
from global_rewriter.ui.status_pill import StatusPillWidget
from global_rewriter.ui.tray import ApiKeyDialog, TrayManager
from global_rewriter.win32_input import (
    InputHookService,
    SelectionGestureEvent,
    get_cursor_physical_pos,
    is_ime_composing,
    is_point_on_non_text_surface,
    is_point_on_own_process_window,
    restore_foreground_window,
    send_ctrl_c,
    send_ctrl_v,
    send_ctrl_z,
    user32,
)

logger = logging.getLogger("global_rewriter.controller")


@dataclass(frozen=True)
class SelectionContext:
    text: str
    source_hwnd: int
    root_hwnd: int
    process_name: str
    is_editable: bool
    cursor_phys_x: int
    cursor_phys_y: int
    anchor_right_x: int = 0
    anchor_bottom_y: int = 0
    anchor_left_x: int | None = None
    anchor_top_y: int | None = None
    gesture: str = "drag"


def should_auto_open_translate(
    ctx: SelectionContext,
    double_click_enabled: bool,
    allowed_processes: frozenset[str],
) -> bool:
    """Return True when double-clicking read-only webpage text should pop up translation directly."""
    return (
        double_click_enabled
        and ctx.gesture == "double_click"
        and not ctx.is_editable
        and ctx.process_name in allowed_processes
    )


def compute_selection_anchor(
    selection_rect: tuple[int, int, int, int] | None,
    event: SelectionGestureEvent,
) -> tuple[int, int, int | None, int | None]:
    """Compute (anchor_right_x, anchor_bottom_y, anchor_left_x, anchor_top_y).

    1. When UIA provides the exact last-line bounding rectangle (left, top, right, bottom),
       snap horizontally 3dp right of `right`, with badge top edge aligned to `bottom`!
    2. Otherwise (e.g. WeChat / UE Slate fallback), derive right edge and estimated text
       bottom (~10px below cursor midline) from drag start/end so even right-to-left drags
       align tightly below-right of the selected characters.
    """
    if selection_rect is not None:
        left, top, right, bottom = selection_rect
        return right, bottom, left, top

    est_half_line_px = 10
    if event.gesture == "drag":
        dx = abs(event.phys_x - event.down_phys_x)
        dy = abs(event.phys_y - event.down_phys_y)
        if dy <= 36:
            right_x = max(event.down_phys_x, event.phys_x)
            left_x = min(event.down_phys_x, event.phys_x)
            mid_y = (event.down_phys_y + event.phys_y) // 2
            return right_x, mid_y + est_half_line_px, (left_x if dx >= 6 else None), mid_y - est_half_line_px
        if event.phys_y >= event.down_phys_y:
            return event.phys_x, event.phys_y + est_half_line_px, None, event.phys_y - est_half_line_px
        return event.down_phys_x, event.down_phys_y + est_half_line_px, None, event.down_phys_y - est_half_line_px

    return event.phys_x + 4, event.phys_y + est_half_line_px, None, event.phys_y - est_half_line_px


@dataclass(frozen=True)
class UndoRecord:
    original_text: str
    replaced_text: str
    root_hwnd: int
    created_at: float


def validate_selection_text(text: str | None, max_chars: int) -> str | None:
    """Return text if non-empty, non-whitespace, and within max_chars; else None."""
    if not text or not text.strip():
        return None
    if len(text) > max_chars:
        return None
    return text


def resolve_hotkey_mode(action: str, active_mode: str) -> str:
    """Option A: Ctrl+Alt+E follows active tray mode; F/G stay fixed to formal/polish."""
    if action == "formal":
        return "formal"
    if action == "polish":
        return "polish"
    return active_mode if active_mode in MODE_LABELS else "idiomatic"


class AppController(QObject):
    """Coordinates all UI widgets, background workers, hotkeys, and user flows."""

    # Internal thread-safe bridge signals -> main GUI thread
    _sig_selection_gesture = pyqtSignal(object)
    _sig_dismiss = pyqtSignal(str)
    _sig_popup_outside_click = pyqtSignal()
    _sig_hotkey = pyqtSignal(str)
    _sig_probe_ready = pyqtSignal(int, object)
    _sig_stream_chunk = pyqtSignal(int, str)
    _sig_stream_done = pyqtSignal(int, str, float, object)
    _sig_stream_error = pyqtSignal(int, str, object)
    _sig_hotkey_busy = pyqtSignal(bool, int, int, str)
    _sig_notify = pyqtSignal(object, object, bool)

    def __init__(
        self,
        config_path: Path | None = None,
        state_path: Path | None = None,
        llm_client: LLMClient | None = None,
        clipboard: ClipboardManager | None = None,
        uia_worker: UIAutomationWorker | None = None,
        start_hooks: bool = True,
        measure_footprint: bool = False,
    ) -> None:
        super().__init__()
        self._config_path = config_path or get_config_path()
        self._state_path = state_path or get_state_path()

        self._config, startup_warnings = load_config(self._config_path)
        set_language(self._config.ui.ui_language)
        self._state: UiState = load_state(self._state_path)

        self._local_credential: tuple[str, str] | None = None
        self._llm = llm_client or LLMClient(self._config.api)
        self._clipboard = clipboard or ClipboardManager()
        self._uia = uia_worker or UIAutomationWorker()
        self._dict_store = DictionaryStore(self._config_path.parent)

        self._own_pid = os.getpid()
        self._paused = measure_footprint
        self._probe_seq = 0
        self._pending_gesture: SelectionGestureEvent | None = None
        self._active_selection: SelectionContext | None = None
        self._last_undo: UndoRecord | None = None
        self._hotkey_lock = threading.Lock()

        # Popup streaming state
        self._popup_req_id = 0
        self._stream_cancel_event: threading.Event | None = None
        self._popup_cache: dict[tuple[str, str], str] = {}
        self._last_popup_had_key_error = False

        # Connect thread-safe signals
        self._sig_selection_gesture.connect(self._on_selection_gesture_main)
        self._sig_dismiss.connect(self._on_dismiss_main)
        self._sig_popup_outside_click.connect(self._on_popup_outside_click_main)
        self._sig_hotkey.connect(self._on_hotkey_main)
        self._sig_probe_ready.connect(self._on_probe_ready_main)
        self._sig_stream_chunk.connect(self._on_stream_chunk_main)
        self._sig_stream_done.connect(self._on_stream_done_main)
        self._sig_stream_error.connect(self._on_stream_error_main)
        self._sig_hotkey_busy.connect(self._on_hotkey_busy_main)
        self._sig_notify.connect(self._on_notify_main)

        # Debounce timer (150ms default)
        self._selection_timer = QTimer(self)
        self._selection_timer.setSingleShot(True)
        self._selection_timer.timeout.connect(self._dispatch_selection_probe)

        # Build UI components
        self._floating_icon = FloatingIconWidget(
            auto_hide_ms=self._config.floating_icon.auto_hide_ms
        )
        self._floating_icon.activated.connect(self._on_floating_icon_clicked)
        self._floating_icon.auto_hidden.connect(self._on_floating_icon_auto_hidden)

        self._popup = PopupWindow(
            target_languages=self._config.translation.target_languages,
            initial_tab=self._state.last_tab,
            initial_target_lang=self._state.last_target_lang,
            initial_tone=self._state.last_write_tone,
            initial_width=self._state.popup_width,
            initial_height=self._state.popup_height,
        )
        self._popup.request_generation.connect(self._on_popup_request_generation)
        self._popup.replace_requested.connect(self._on_popup_replace)
        self._popup.copy_requested.connect(self._on_popup_copy)
        self._popup.configure_key_requested.connect(self._on_set_api_key)
        self._popup.open_settings_requested.connect(self._on_open_settings)
        self._popup.pronounce_requested.connect(self._on_pronounce_word)
        self._popup.favorite_toggle_requested.connect(self._on_toggle_favorite)
        self._popup.closed_signal.connect(self._on_popup_closed)
        self._popup.size_changed.connect(self._on_popup_size_changed)

        self._status_pill = StatusPillWidget()

        self._tray = TrayManager(
            active_mode=self._state.active_mode,
            floating_enabled=self.floating_enabled,
            alt_only=self.alt_only,
            autostart_enabled=False if measure_footprint else is_autostart_enabled(),
            double_click_translate=self.double_click_auto_translate,
        )
        self._tray.language_requested.connect(self._on_language_requested)
        self._tray.set_vocab_count(self._dict_store.favorite_count())
        self._tray.mode_changed.connect(self._on_mode_changed)
        self._tray.floating_toggled.connect(self._on_floating_toggled)
        self._tray.alt_only_toggled.connect(self._on_alt_only_toggled)
        self._tray.double_click_translate_toggled.connect(
            self._on_double_click_translate_toggled
        )
        self._tray.paused_toggled.connect(self._on_paused_toggled)
        self._tray.open_settings_requested.connect(self._on_open_settings)
        self._tray.open_config_requested.connect(self._on_open_config)
        self._tray.reload_config_requested.connect(self._on_reload_config)
        self._tray.set_api_key_requested.connect(self._on_set_api_key)
        self._tray.export_vocab_requested.connect(self._on_export_vocab)
        self._tray.autostart_toggled.connect(self._on_autostart_toggled)
        self._tray.quit_requested.connect(self.shutdown_and_quit)

        # Win32 hook & hotkey service
        self._hooks = InputHookService(
            on_selection_gesture=self._sig_selection_gesture.emit,
            on_dismiss=self._sig_dismiss.emit,
            on_hotkey=self._sig_hotkey.emit,
            is_point_in_own_ui=self._is_point_in_own_ui,
            on_popup_outside_click=self._sig_popup_outside_click.emit,
        )
        self._hooks.selection_enabled = self._selection_hook_needed
        self._hooks.paused = self._paused

        conflicts: list[str] = []
        if start_hooks:
            conflicts = self._hooks.start({} if measure_footprint else self._hotkey_map())

        if measure_footprint:
            # Keep the normal widgets and hooks resident without accessing credentials.
            self._tray.set_enabled(False)
            return

        # Surface startup warnings / hotkey conflicts / missing API key hint
        if conflicts:
            msg = "\n".join(map(render, conflicts))
            logger.warning("Hotkey registration conflicts: %d", len(conflicts))
            self._tray.notify(f"{APP_NAME} — {tr('hotkey_conflict')}", msg, is_error=True)
        elif startup_warnings:
            self._tray.notify(APP_NAME, startup_warnings[0], is_error=True)
        elif not is_loopback_url(self._config.api.base_url):
            api_key, _ = get_api_key()
            if not api_key:
                self._tray.notify(
                    APP_NAME,
                    tr("started"),
                    is_error=False,
                )

    def _request_credentials(self) -> tuple[str, str | None]:
        base_url = self._config.api.base_url
        if is_loopback_url(base_url):
            local = self._local_credential
            return base_url, local[1] if local and local[0] == base_url else None
        return base_url, get_api_key()[0]

    @property
    def floating_enabled(self) -> bool:
        if self._state.floating_enabled is not None:
            return self._state.floating_enabled
        return self._config.floating_icon.enabled

    @property
    def alt_only(self) -> bool:
        if self._state.alt_only is not None:
            return self._state.alt_only
        return self._config.floating_icon.alt_only

    @property
    def double_click_auto_translate(self) -> bool:
        if self._state.double_click_auto_translate is not None:
            return self._state.double_click_auto_translate
        return self._config.floating_icon.double_click_auto_translate

    @property
    def _selection_hook_needed(self) -> bool:
        return self.floating_enabled or self.double_click_auto_translate

    def _hotkey_map(self) -> dict[str, str]:
        hk = self._config.hotkeys
        return {
            "idiomatic": hk.idiomatic,
            "formal": hk.formal,
            "polish": hk.polish,
            "undo": hk.undo,
        }

    def _is_point_in_own_ui(self, phys_x: int, phys_y: int) -> bool:
        return is_point_on_own_process_window(phys_x, phys_y, self._own_pid)

    # --- Floating Icon Selection Flow ---

    def _on_popup_outside_click_main(self) -> None:
        if self._tray.is_tray_interaction():
            return
        # Close open popup cleanly on outside click WITHOUT canceling
        # any new drag-selection that started with that outside click!
        if self._popup.isVisible():
            self._popup.close_popup()
        self._hooks.popup_visible = False

    def _on_selection_gesture_main(self, event: SelectionGestureEvent) -> None:
        if self._paused or not self._selection_hook_needed:
            return
        if self.alt_only and not event.alt_held:
            return
        self._pending_gesture = event
        self._selection_timer.start(self._config.floating_icon.trigger_delay_ms)

    def _on_dismiss_main(self, reason: str) -> None:
        self._selection_timer.stop()
        self._pending_gesture = None
        self._probe_seq += 1
        self._floating_icon.dismiss()
        self._hooks.icon_visible = False

    def _on_floating_icon_auto_hidden(self) -> None:
        self._hooks.icon_visible = False

    def _dispatch_selection_probe(self) -> None:
        event = self._pending_gesture
        self._pending_gesture = None
        if event is None or self._paused or not self._selection_hook_needed:
            return
        self._probe_seq += 1
        seq = self._probe_seq
        cfg_fi = self._config.floating_icon

        def _worker() -> None:
            try:
                if is_point_on_non_text_surface(event.phys_x, event.phys_y):
                    return
                probe: SelectionProbe = self._uia.probe_selection(
                    event.phys_x, event.phys_y, max_chars=cfg_fi.max_selection_chars
                )
                if probe.pid == self._own_pid or probe.is_password:
                    return
                if probe.process_name in cfg_fi.blacklist_processes:
                    return

                text = probe.text
                if not text and probe.process_name not in cfg_fi.no_clipboard_fallback_processes:
                    text, _ = self._clipboard.copy_selection(send_ctrl_c, timeout_ms=500)

                valid = validate_selection_text(text, cfg_fi.max_selection_chars)
                if valid is None:
                    return

                anchor_right_x, anchor_bottom_y, anchor_left_x, anchor_top_y = compute_selection_anchor(
                    probe.selection_rect, event
                )
                ctx = SelectionContext(
                    text=valid,
                    source_hwnd=probe.source_hwnd,
                    root_hwnd=probe.root_hwnd,
                    process_name=probe.process_name,
                    is_editable=probe.is_editable,
                    cursor_phys_x=event.phys_x,
                    cursor_phys_y=event.phys_y,
                    anchor_right_x=anchor_right_x,
                    anchor_bottom_y=anchor_bottom_y,
                    anchor_left_x=anchor_left_x,
                    anchor_top_y=anchor_top_y,
                    gesture=event.gesture,
                )
                self._sig_probe_ready.emit(seq, ctx)
            except Exception as exc:
                logger.debug("Selection probe error: %s", type(exc).__name__)

        threading.Thread(
            target=_worker, name="GlobalRewriter-Probe", daemon=True
        ).start()

    def _on_probe_ready_main(self, seq: int, ctx: SelectionContext) -> None:
        if seq != self._probe_seq or self._paused or not self._selection_hook_needed:
            return
        self._active_selection = ctx

        # Webpage read-only double-click: open translation popup directly beneath the word!
        if should_auto_open_translate(
            ctx,
            self.double_click_auto_translate,
            self._config.floating_icon.double_click_translate_processes,
        ):
            self._floating_icon.dismiss()
            self._hooks.icon_visible = False
            self._popup_cache.clear()
            self._last_popup_had_key_error = False
            self._popup.set_active_tab("translate", trigger=False)
            anchor_x = ctx.anchor_left_x if ctx.anchor_left_x is not None else ctx.cursor_phys_x
            anchor_y = ctx.anchor_bottom_y or ctx.cursor_phys_y
            self._popup.open_for_selection(
                source_text=ctx.text,
                is_editable=ctx.is_editable,
                anchor_phys_x=anchor_x,
                anchor_phys_y=anchor_y,
            )
            self._hooks.popup_visible = True
            self._start_popup_generation(
                tab="translate",
                target_lang=self._popup.current_target_language,
                tone=self._popup.current_write_tone,
                force_refresh=False,
                persist_tab=False,
                prefer_word_lookup=True,
            )
            return

        if not self.floating_enabled:
            return
        self._floating_icon.show_right_of_selection(
            anchor_right_x=ctx.anchor_right_x or ctx.cursor_phys_x,
            anchor_bottom_y=ctx.anchor_bottom_y or ctx.cursor_phys_y,
            anchor_left_x=ctx.anchor_left_x,
            anchor_top_y=ctx.anchor_top_y,
        )
        self._hooks.icon_visible = True

    def _on_floating_icon_clicked(self) -> None:
        self._hooks.icon_visible = False
        ctx = self._active_selection
        if ctx is None:
            return
        self._popup_cache.clear()
        self._last_popup_had_key_error = False
        self._popup.set_active_tab(self._state.last_tab, trigger=False)
        ax, ay = self._floating_icon.anchor_physical_pos
        if ax == 0 and ay == 0:
            ax = ctx.anchor_right_x or ctx.cursor_phys_x
            ay = ctx.anchor_bottom_y or ctx.cursor_phys_y
        self._popup.open_for_selection(
            source_text=ctx.text,
            is_editable=ctx.is_editable,
            anchor_phys_x=ax,
            anchor_phys_y=ay,
        )
        self._hooks.popup_visible = True
        self._start_popup_generation(
            tab=self._popup.active_tab,
            target_lang=self._popup.current_target_language,
            tone=self._popup.current_write_tone,
            force_refresh=False,
        )

    # --- Popup Generation, Copy & Replace ---

    def _cancel_popup_stream(self) -> None:
        if self._stream_cancel_event is not None:
            self._stream_cancel_event.set()
            self._stream_cancel_event = None
        self._popup_req_id += 1

    def _on_popup_request_generation(
        self, tab: str, target_lang: str, tone: str, force_refresh: bool
    ) -> None:
        self._start_popup_generation(tab, target_lang, tone, force_refresh)

    def _start_popup_generation(
        self,
        tab: str,
        target_lang: str,
        tone: str,
        force_refresh: bool,
        persist_tab: bool = True,
        prefer_word_lookup: bool = False,
    ) -> None:
        ctx = self._active_selection
        if ctx is None:
            return

        # Persist last used tab and dropdown options
        changed = False
        if persist_tab and self._state.last_tab != tab:
            self._state.last_tab = tab
            changed = True
        if tab == "translate" and self._state.last_target_lang != target_lang:
            self._state.last_target_lang = target_lang
            changed = True
        if tab == "write" and self._state.last_write_tone != tone:
            self._state.last_write_tone = tone
            changed = True
        if changed:
            save_state(self._state, self._state_path)

        use_word_lookup = prefer_word_lookup or (
            ctx.gesture == "double_click"
            and not ctx.is_editable
            and ctx.process_name in self._config.floating_icon.double_click_translate_processes
        )

        is_dict_card = False
        if tab == "translate":
            system_prompt, src_label, resolved_target = build_translate_prompt(
                ctx.text,
                target_lang,
                self._config.prompts,
                prefer_word_lookup=use_word_lookup,
                dictionary_language=self._config.ui.dictionary_language,
            )
            is_dict_card = src_label == "dictionary"
            self._popup.set_context_badges(translate_direction=(src_label, resolved_target))
            if is_dict_card:
                self._popup.set_favorite_state(self._dict_store.is_favorite(ctx.text))
            cache_key = ("dictionary" if is_dict_card else "translate", resolved_target)
            mode_tag = "popup:dictionary" if is_dict_card else "popup:translate"
        else:
            custom_inst = self._popup.current_custom_instruction
            system_prompt, mode_hint = build_write_prompt(
                ctx.text,
                tone,
                self._config.prompts,
                custom_instruction=custom_inst,
            )
            self._popup.set_context_badges(write_hint=mode_hint)
            cache_key = ("write", f"{tone}:{custom_inst}")
            mode_tag = f"popup:write:{tone}"

        self._cancel_popup_stream()

        if not force_refresh and cache_key in self._popup_cache:
            self._popup.show_cached_result(
                self._popup_cache[cache_key], is_word_lookup=is_dict_card
            )
            return

        # Persistent local dictionary cache: instant 0ms & 0-token lookup for previously queried words!
        if is_dict_card and not force_refresh:
            persisted = self._dict_store.get_cached(ctx.text, resolved_target)
            if persisted:
                self._popup_cache[cache_key] = persisted
                self._popup.show_cached_result(
                    persisted, is_word_lookup=True, status_text=Message("cached")
                )
                return

        req_id = self._popup_req_id
        cancel_event = threading.Event()
        self._stream_cancel_event = cancel_event
        self._last_popup_had_key_error = False
        self._popup.begin_streaming(is_word_lookup=is_dict_card)

        source_text = ctx.text.strip() if is_dict_card else ctx.text

        def _stream_worker() -> None:
            t0 = time.perf_counter()
            try:
                base_url, api_key = self._request_credentials()
                full_text = self._llm.stream_completion(
                    system_prompt=system_prompt,
                    user_text=source_text,
                    api_key=api_key,
                    expected_base_url=base_url,
                    on_chunk=lambda c: self._sig_stream_chunk.emit(req_id, c),
                    cancel_event=cancel_event,
                    mode_tag=mode_tag,
                )
                elapsed = time.perf_counter() - t0
                self._sig_stream_done.emit(req_id, full_text, elapsed, cache_key)
            except LLMError as exc:
                if exc.code == "cancelled":
                    return
                self._sig_stream_error.emit(req_id, exc.code, exc.user_message)
            except Exception:
                self._sig_stream_error.emit(req_id, "unknown", Message("generate_error"))

        threading.Thread(
            target=_stream_worker, name="GlobalRewriter-Stream", daemon=True
        ).start()

    def _on_stream_chunk_main(self, req_id: int, chunk: str) -> None:
        if req_id != self._popup_req_id or not self._popup.isVisible():
            return
        self._popup.append_stream_chunk(chunk)

    def _on_stream_done_main(
        self, req_id: int, full_text: str, elapsed_s: float, cache_key: tuple[str, str]
    ) -> None:
        if req_id != self._popup_req_id:
            return
        self._popup_cache[cache_key] = full_text
        kind, target = cache_key
        if kind == "dictionary" and self._active_selection is not None:
            # A language switch during streaming must not relabel this result.
            self._dict_store.put_cached(self._active_selection.text, full_text, target)
        if self._popup.isVisible():
            self._popup.finish_streaming(full_text, elapsed_s)

    def _on_stream_error_main(self, req_id: int, code: str, message: str) -> None:
        if req_id != self._popup_req_id or not self._popup.isVisible():
            return
        show_key_btn = code in ("missing_key", "auth")
        self._last_popup_had_key_error = show_key_btn
        self._popup.show_error(message, show_key_button=show_key_btn)

    def _on_popup_copy(self, text: str) -> None:
        try:
            # Explicit user Copy SHOULD appear in Windows Clipboard History (Win+V).
            self._clipboard.write_text(text, exclude_from_history=False)
        except Exception:
            self._tray.notify(APP_NAME, tr("copy_error"), is_error=True)

    def _on_popup_replace(self, replacement_text: str) -> None:
        ctx = self._active_selection
        if ctx is None or not ctx.is_editable:
            return
        self._popup.close_popup()

        def _replace_worker() -> None:
            try:
                restore_foreground_window(ctx.root_hwnd)
                time.sleep(0.07)
                if not self._uia.verify_selection_intact(ctx.root_hwnd):
                    self._sig_notify.emit(
                        APP_NAME,
                        Message("selection_lost"),
                        True,
                    )
                    return
                self._clipboard.paste_and_restore(
                    replacement_text, send_ctrl_v, restore_delay_ms=300
                )
                self._last_undo = UndoRecord(
                    original_text=ctx.text,
                    replaced_text=replacement_text,
                    root_hwnd=ctx.root_hwnd,
                    created_at=time.monotonic(),
                )
            except Exception as exc:
                logger.warning("Popup replace failed: %s", type(exc).__name__)
                self._sig_notify.emit(APP_NAME, Message("replace_error"), True)

        threading.Thread(
            target=_replace_worker, name="GlobalRewriter-Replace", daemon=True
        ).start()

    def _on_popup_closed(self) -> None:
        self._hooks.popup_visible = False
        self._cancel_popup_stream()

    def _on_popup_size_changed(self, width: int, height: int) -> None:
        if (width, height) != (self._state.popup_width, self._state.popup_height):
            self._state.popup_width = width
            self._state.popup_height = height
            save_state(self._state, self._state_path)

    # --- Hotkey Direct-Replace & Undo Flow ---

    def _on_hotkey_main(self, action: str) -> None:
        if self._paused:
            return
        self._floating_icon.dismiss()
        self._hooks.icon_visible = False

        if action == "undo":
            self.trigger_undo_async()
        else:
            mode = resolve_hotkey_mode(action, self._state.active_mode)
            self.trigger_hotkey_rewrite_async(mode)

    def trigger_hotkey_rewrite_async(self, mode: str) -> bool:
        """Start hotkey direct replacement; returns False if another request is already active."""
        if not self._hotkey_lock.acquire(blocking=False):
            logger.info("Ignoring hotkey press because a rewrite request is in progress")
            return False

        def _worker() -> None:
            try:
                self._run_hotkey_rewrite_sync(mode)
            finally:
                self._hotkey_lock.release()

        threading.Thread(
            target=_worker, name="GlobalRewriter-Hotkey", daemon=True
        ).start()
        return True

    def _run_hotkey_rewrite_sync(self, mode: str) -> None:
        if is_ime_composing():
            logger.info("Skipping hotkey rewrite while Chinese IME candidate box is open")
            return

        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        root_hwnd = get_root_hwnd(fg_hwnd)
        if get_window_pid(root_hwnd) == self._own_pid:
            return
        if self._uia.is_password_focused():
            return

        # Step 1-2: Backup -> Clear -> Ctrl+C -> wait <= 500ms -> Read -> Restore immediately.
        selected_text, _ = self._clipboard.copy_selection(send_ctrl_c, timeout_ms=500)
        if not selected_text or not selected_text.strip():
            self._sig_notify.emit(APP_NAME, Message("no_text"), False)
            return

        max_chars = self._config.floating_icon.max_selection_chars
        if len(selected_text) > max_chars:
            self._sig_notify.emit(
                APP_NAME, Message("too_long", limit=max_chars), True
            )
            return

        cx, cy = get_cursor_physical_pos()
        self._sig_hotkey_busy.emit(True, cx, cy, "")

        try:
            base_url, api_key = self._request_credentials()
            system_prompt = build_hotkey_prompt(mode, self._config.prompts)
            rewritten = self._llm.complete_once(
                system_prompt=system_prompt,
                user_text=selected_text,
                api_key=api_key,
                expected_base_url=base_url,
                mode_tag=f"hotkey:{mode}",
            )
        except LLMError as exc:
            # Failure: DO NOT touch original text! Clipboard is already restored.
            self._sig_hotkey_busy.emit(False, 0, 0, "")
            self._sig_notify.emit(Message("rewrite_failed"), exc.user_message, True)
            return
        except Exception:
            self._sig_hotkey_busy.emit(False, 0, 0, "")
            self._sig_notify.emit(
                Message("rewrite_failed"), Message("rewrite_error"), True
            )
            return

        # Success: write result -> Ctrl+V -> restore clipboard after 300ms.
        try:
            cur_root = get_root_hwnd(int(user32.GetForegroundWindow() or 0))
            if root_hwnd and cur_root != root_hwnd:
                restore_foreground_window(root_hwnd)
                time.sleep(0.05)

            self._clipboard.paste_and_restore(
                rewritten, send_ctrl_v, restore_delay_ms=300
            )
            self._last_undo = UndoRecord(
                original_text=selected_text,
                replaced_text=rewritten,
                root_hwnd=root_hwnd,
                created_at=time.monotonic(),
            )
        except Exception as exc:
            logger.warning("Hotkey paste failed: %s", type(exc).__name__)
            self._sig_notify.emit(
                Message("replace_failed"), Message("paste_error"), True
            )
        finally:
            self._sig_hotkey_busy.emit(False, 0, 0, "")

    def trigger_undo_async(self) -> bool:
        if not self._hotkey_lock.acquire(blocking=False):
            return False

        def _worker() -> None:
            try:
                self._run_undo_sync()
            finally:
                self._hotkey_lock.release()

        threading.Thread(
            target=_worker, name="GlobalRewriter-Undo", daemon=True
        ).start()
        return True

    def _run_undo_sync(self) -> None:
        if is_ime_composing():
            return
        record = self._last_undo
        if record is None:
            self._sig_notify.emit(APP_NAME, Message("no_undo"), False)
            return

        cur_root = get_root_hwnd(int(user32.GetForegroundWindow() or 0))
        try:
            # 1. If user already selected text (e.g. re-selected the replaced text), paste original directly.
            if self._uia.has_active_uia_selection():
                self._clipboard.paste_and_restore(
                    record.original_text, send_ctrl_v, restore_delay_ms=300
                )
            # 2. If caret is immediately after replaced text in a UIA-capable app, select it and paste original.
            elif self._uia.try_select_preceding_text(record.replaced_text):
                time.sleep(0.02)
                self._clipboard.paste_and_restore(
                    record.original_text, send_ctrl_v, restore_delay_ms=300
                )
            # 3. Fallback for non-UIA apps (WeChat/UE Slate) while still in original window: native Ctrl+Z.
            elif cur_root == record.root_hwnd:
                send_ctrl_z()
            else:
                self._sig_notify.emit(
                    APP_NAME,
                    Message("undo_focus"),
                    False,
                )
                return

            self._last_undo = None
            logger.info("Undo restored original text (chars=%d)", len(record.original_text))
        except Exception as exc:
            logger.warning("Undo failed: %s", type(exc).__name__)
            self._sig_notify.emit(APP_NAME, Message("undo_error"), True)

    def _on_hotkey_busy_main(
        self, busy: bool, phys_x: int, phys_y: int, label: str
    ) -> None:
        if busy:
            self._tray.set_status("busy")
            self._status_pill.show_busy(phys_x, phys_y, label)
        else:
            self._status_pill.dismiss()
            self._tray.set_status("paused" if self._paused else "idle")

    def _on_notify_main(self, title: str, message: str, is_error: bool) -> None:
        if isinstance(title, Message):
            title = f"{APP_NAME} — {render(title)}"
        self._tray.notify(title, render(message), is_error=is_error)

    # --- Tray Menu Handlers ---

    def _on_mode_changed(self, mode: str) -> None:
        if mode not in MODE_LABELS:
            return
        self._state.active_mode = mode
        mapped_tone = MODE_TO_WRITE_TONE.get(mode, "idiomatic")
        self._state.last_write_tone = mapped_tone
        self._popup.set_write_tone(mapped_tone, trigger=False)
        save_state(self._state, self._state_path)
        logger.info("Switched active mode to %s", mode)

    def _on_floating_toggled(self, enabled: bool) -> None:
        self._state.floating_enabled = enabled
        self._hooks.selection_enabled = self._selection_hook_needed
        if not enabled:
            self._floating_icon.dismiss()
            self._hooks.icon_visible = False
        save_state(self._state, self._state_path)

    def _on_alt_only_toggled(self, alt_only: bool) -> None:
        self._state.alt_only = alt_only
        save_state(self._state, self._state_path)

    def _on_double_click_translate_toggled(self, enabled: bool) -> None:
        self._state.double_click_auto_translate = enabled
        self._hooks.selection_enabled = self._selection_hook_needed
        save_state(self._state, self._state_path)

    def _on_paused_toggled(self, paused: bool) -> None:
        self._paused = paused
        self._hooks.paused = paused
        if paused:
            self._selection_timer.stop()
            self._floating_icon.dismiss()
            self._hooks.icon_visible = False
            self._status_pill.dismiss()

    def _on_pronounce_word(self, accent: str) -> None:
        ctx = self._active_selection
        if ctx is None:
            return
        play_word_pronunciation_async(
            ctx.text.strip(),
            accent=accent,
            proxy=self._config.api.proxy,
            online_enabled=self._config.api.online_pronunciation,
        )

    def _on_toggle_favorite(self, definition_text: str) -> None:
        ctx = self._active_selection
        if ctx is None:
            return
        starred = self._dict_store.toggle_favorite(ctx.text.strip(), definition_text)
        self._popup.set_favorite_state(starred)
        self._tray.set_vocab_count(self._dict_store.favorite_count())

    def _on_export_vocab(self) -> None:
        if self._dict_store.favorite_count() == 0:
            self._tray.notify(
                APP_NAME,
                tr("vocab_empty"),
                is_error=False,
            )
            return
        default_name = str(Path.home() / "Desktop" / tr("vocab_file"))
        file_path, _ = QFileDialog.getSaveFileName(
            None,
            f"{APP_NAME} — {tr('export_title')}",
            default_name,
            tr("filters"),
        )
        if not file_path:
            return
        try:
            count = self._dict_store.export_favorites(Path(file_path))
            self._tray.notify(
                APP_NAME,
                tr("exported", count=count, name=Path(file_path).name),
                is_error=False,
            )
        except Exception:
            self._tray.notify(APP_NAME, tr("export_error"), is_error=True)

    def _on_language_requested(self, preference: str) -> None:
        try:
            update_ui_settings_in_config(preference, config_path=self._config_path)
        except (OSError, ValueError):
            self._tray.retranslate()
            self._tray.notify(APP_NAME, tr("save_error"), is_error=True)
            return
        ui = replace(self._config.ui, ui_language=preference)
        self._config = replace(self._config, ui=ui)
        set_language(preference)

    def _on_open_settings(self) -> None:
        local = self._local_credential
        dlg = SettingsDialog(
            self._config.api,
            ui_config=self._config.ui,
            local_api_key=local[1] if local and local[0] == self._config.api.base_url else None,
        )
        dlg.open_config_file_requested.connect(self._on_open_config)
        if dlg.exec_() == dlg.Accepted:
            try:
                update_api_settings_in_config(
                    base_url=dlg.result_base_url,
                    model=dlg.result_model,
                    proxy=dlg.result_proxy,
                    config_path=self._config_path,
                    online_pronunciation=dlg.result_online_pronunciation,
                    ui_language=dlg.result_ui_language,
                    dictionary_language=dlg.result_dictionary_language,
                )
            except Exception:
                self._tray.notify(APP_NAME, tr("save_error"), is_error=True)
                return

            new_cfg, _ = load_config(self._config_path)
            self._local_credential = None
            if is_loopback_url(new_cfg.api.base_url) and dlg.result_local_api_key:
                self._local_credential = (new_cfg.api.base_url, dlg.result_local_api_key)
            api_changed = new_cfg.api != self._config.api
            language_changed = new_cfg.ui != self._config.ui
            self._config = new_cfg
            set_language(new_cfg.ui.ui_language)
            if api_changed:
                self._llm.update_config(new_cfg.api)
            self._tray.notify(
                APP_NAME,
                tr("saved", model=new_cfg.api.model),
                is_error=False,
            )
            if (
                self._popup.isVisible()
                and not language_changed
                and (self._last_popup_had_key_error or dlg.api_key_changed)
            ):
                self._start_popup_generation(
                    self._popup.active_tab,
                    self._popup.current_target_language,
                    self._popup.current_write_tone,
                    force_refresh=True,
                )

    def _on_open_config(self) -> None:
        try:
            os.startfile(str(self._config_path))
        except Exception:
            self._tray.notify(APP_NAME, tr("open_error"), is_error=True)

    def _on_reload_config(self) -> None:
        new_cfg, warnings = load_config(self._config_path)
        if new_cfg.api.base_url != self._config.api.base_url:
            self._local_credential = None
        if new_cfg.api != self._config.api:
            self._llm.update_config(new_cfg.api)
        self._config = new_cfg
        set_language(new_cfg.ui.ui_language)
        self._floating_icon.set_auto_hide_ms(new_cfg.floating_icon.auto_hide_ms)
        self._popup.update_target_languages(new_cfg.translation.target_languages)
        self._hooks.selection_enabled = self._selection_hook_needed
        conflicts = self._hooks.reload_hotkeys(self._hotkey_map())

        notes = conflicts + warnings
        if notes:
            self._tray.notify(f"{APP_NAME} — {tr('reload_title')}", "\n".join(map(render, notes)), is_error=True)
        else:
            self._tray.notify(APP_NAME, tr("reloaded"), is_error=False)
        logger.info("Reloaded configuration (conflicts=%d, warnings=%d)", len(conflicts), len(warnings))

    def _on_set_api_key(self) -> None:
        if is_loopback_url(self._config.api.base_url):
            self._on_open_settings()
            return
        dlg = ApiKeyDialog()
        if dlg.exec_() == dlg.Accepted:
            api_key, source = get_api_key()
            if api_key:
                self._tray.notify(
                    APP_NAME,
                    tr("key_saved")
                    if source == "keyring"
                    else tr("key_override"),
                    is_error=False,
                )
                if self._popup.isVisible() and self._last_popup_had_key_error:
                    self._start_popup_generation(
                        self._popup.active_tab,
                        self._popup.current_target_language,
                        self._popup.current_write_tone,
                        force_refresh=True,
                    )
            else:
                self._tray.notify(APP_NAME, tr("key_cleared"), is_error=False)

    def _on_autostart_toggled(self, enabled: bool) -> None:
        actual = set_autostart_enabled(enabled)
        self._tray.sync_toggles(
            active_mode=self._state.active_mode,
            floating_enabled=self.floating_enabled,
            alt_only=self.alt_only,
            autostart_enabled=actual,
        )

    def shutdown(self) -> None:
        """Cleanly release all hooks, COM workers, sockets, and UI handles."""
        self._selection_timer.stop()
        self._cancel_popup_stream()
        self._floating_icon.dismiss()
        self._popup.hide()
        self._status_pill.dismiss()
        self._hooks.stop()
        self._uia.shutdown()
        self._llm.close()
        self._tray.hide()
        logger.info("Application shut down cleanly")

    def shutdown_and_quit(self) -> None:
        self.shutdown()
        app = QApplication.instance()
        if app is not None:
            app.quit()
