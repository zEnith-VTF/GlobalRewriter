"""Compose application services, own shared state and route Qt events on the GUI thread."""

from __future__ import annotations

import logging
import os
import threading
from contextlib import ExitStack
from dataclasses import replace
from pathlib import Path

from PyQt5.QtCore import QObject, QTimer, pyqtSignal
from PyQt5.QtWidgets import QApplication, QFileDialog

from global_rewriter import APP_NAME
from global_rewriter.autostart import is_autostart_enabled, set_autostart_enabled
from global_rewriter.clipboard_win import ClipboardManager
from global_rewriter.config import (
    AppConfig, UiState, get_config_path, get_state_path, load_config, load_state, save_state,
    scrub_plaintext_api_key_in_config, update_api_settings_in_config, update_ui_settings_in_config,
)
from global_rewriter.diagnostics import build_redacted_diagnostics
from global_rewriter.dict_store import DictionaryStore
from global_rewriter.ecdict_store import ECDictStore
from global_rewriter.i18n import Message, render, set_language, tr
from global_rewriter.llm_client import LLMClient, LLMError, is_loopback_url
from global_rewriter.migrations import CURRENT_CONFIG_SCHEMA_VERSION, atomic_write
from global_rewriter.ocr_flow import OcrFlow
from global_rewriter.popup_flow import PopupFlow
from global_rewriter.prompts import (
    MODE_LABELS, MODE_TO_WRITE_TONE, build_hotkey_prompt, build_translate_prompt, build_write_prompt,
)
from global_rewriter.pronunciation import play_word_pronunciation_async
from global_rewriter.rewrite_flow import RewriteFlow, UndoRecord, resolve_hotkey_mode
from global_rewriter.secrets_store import (
    get_api_key, has_stored_api_key, migrate_legacy_api_key, provider_slot_for_url, store_plaintext_if_empty,
)
from global_rewriter.selection_flow import (
    SelectionContext, SelectionFlow, compute_selection_anchor, should_auto_open_translate, validate_selection_text,
)
from global_rewriter.uia_helper import SelectionProbe, UIAutomationWorker, get_root_hwnd, get_window_pid
from global_rewriter.ui.floating_icon import FloatingIconWidget
from global_rewriter.ui.popup_window import PopupWindow
from global_rewriter.ui.settings_dialog import SettingsDialog
from global_rewriter.ui.status_pill import StatusPillWidget
from global_rewriter.ui.theme import set_theme
from global_rewriter.ui.tray import ApiKeyDialog, TrayManager, ask_plaintext_action
from global_rewriter.ui.update_dialog import UpdateDialog
from global_rewriter.ui.welcome_dialog import WelcomeDialog
from global_rewriter.update_checker import UpdateCheckError, UpdateInfo, check_for_updates
from global_rewriter.win32_input import (
    InputHookService, SelectionGestureEvent, get_cursor_physical_pos, is_ime_composing,
    is_point_on_non_text_surface, is_point_on_own_process_window, restore_foreground_window,
    send_ctrl_c, send_ctrl_v, send_ctrl_z, user32,
)

__all__ = [
    "AppController", "SelectionContext", "UndoRecord", "compute_selection_anchor",
    "resolve_hotkey_mode", "should_auto_open_translate", "validate_selection_text",
    "SelectionProbe", "LLMError", "QFileDialog", "build_hotkey_prompt", "build_translate_prompt", "build_write_prompt",
]

logger = logging.getLogger("global_rewriter.controller")


class AppController(QObject):
    """Coordinates all UI widgets, background workers, hotkeys, and user flows."""

    # Internal thread-safe bridge signals -> main GUI thread
    _sig_selection_gesture = pyqtSignal(object)
    _sig_dismiss = pyqtSignal(str)
    _sig_popup_outside_click = pyqtSignal()
    _sig_hotkey = pyqtSignal(str)
    screenshot_ocr_requested = pyqtSignal()
    _sig_probe_ready = pyqtSignal(int, object)
    _sig_stream_chunk = pyqtSignal(int, str)
    _sig_stream_done = pyqtSignal(int, str, float, object)
    _sig_stream_error = pyqtSignal(int, str, object)
    _sig_hotkey_busy = pyqtSignal(bool, int, int, str)
    _sig_notify = pyqtSignal(object, object, bool)
    _sig_update_ready = pyqtSignal(object, object)

    def __init__(
        self,
        config_path: Path | None = None,
        state_path: Path | None = None,
        llm_client: LLMClient | None = None,
        clipboard: ClipboardManager | None = None,
        uia_worker: UIAutomationWorker | None = None,
        start_hooks: bool = True,
        measure_footprint: bool = False,
        show_tray: bool = True,
        show_welcome: bool | None = None,
    ) -> None:
        super().__init__()
        self._config_path = config_path or get_config_path()
        self._state_path = state_path or get_state_path()

        self._config, startup_warnings = load_config(self._config_path)
        set_theme(self._config.ui.theme)
        set_language(self._config.ui.ui_language)
        self._state: UiState = load_state(
            self._state_path, warnings=startup_warnings, target_languages=self._config.translation.target_languages
        )

        self._local_credential: tuple[str, str] | None = None
        self._llm = llm_client or LLMClient(self._config.api)
        self._clipboard = clipboard or ClipboardManager()
        self._uia = uia_worker or UIAutomationWorker()
        self._dict_store = DictionaryStore(self._config_path.parent)
        self._offline_dict = ECDictStore()

        self._own_pid = os.getpid()
        self._diagnostic_mode = measure_footprint
        self._paused = measure_footprint
        self._settings_dialog: SettingsDialog | None = None
        self._welcome_dialog: WelcomeDialog | None = None
        self._welcome_pending = (
            not measure_footprint and show_tray and not self._state.onboarding_completed
            and (show_welcome is True or (show_welcome is None and start_hooks))
        )
        self._update_dialog: UpdateDialog | None = None
        self._update_stop: threading.Event | None = None
        self._update_from_settings = False

        # Resolve platform functions at call time, even when replaced after startup.
        self._selection_flow = SelectionFlow(
            is_non_text_surface=lambda x, y: is_point_on_non_text_surface(x, y),
            copy_shortcut=lambda: send_ctrl_c(),
        )
        self._rewrite_flow = RewriteFlow(
            composing=lambda: is_ime_composing(),
            foreground_root=lambda: get_root_hwnd(int(user32.GetForegroundWindow() or 0)),
            window_pid=lambda hwnd: get_window_pid(hwnd),
            cursor_pos=lambda: get_cursor_physical_pos(),
            restore_window=lambda hwnd: restore_foreground_window(hwnd),
            copy_shortcut=lambda: send_ctrl_c(),
            paste_shortcut=lambda: send_ctrl_v(),
            undo_shortcut=lambda: send_ctrl_z(),
        )
        self._popup_flow = PopupFlow(
            pronounce=lambda *a, **kw: play_word_pronunciation_async(*a, **kw),
            cursor_pos=lambda: get_cursor_physical_pos(),
        )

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
        self._sig_update_ready.connect(self._on_update_ready)

        self._selection_flow.setup(self, QTimer, FloatingIconWidget)
        self._popup_flow.setup(self, PopupWindow)
        self._rewrite_flow.setup(self, StatusPillWidget)
        self._ocr_flow = OcrFlow(self)

        self._tray = TrayManager(
            active_mode=self._state.active_mode,
            floating_enabled=self.floating_enabled,
            alt_only=self.alt_only,
            autostart_enabled=False if measure_footprint else is_autostart_enabled(),
            double_click_translate=self.double_click_auto_translate,
            show_tray=show_tray,
            hotkey_language=self._config.hotkeys.output_language,
        )
        self._tray.language_requested.connect(self._on_language_requested)
        self._tray.quick_input_requested.connect(self.open_quick_input)
        self._tray.screenshot_ocr_requested.connect(self.screenshot_ocr_requested)
        self._tray.set_ocr(self._config.ocr.enabled, self._config.hotkeys.screenshot_ocr)
        self._tray.set_vocab_count(self._dict_store.favorite_count())
        self._tray.mode_changed.connect(self._on_mode_changed)
        self._tray.floating_toggled.connect(self._on_floating_toggled)
        self._tray.alt_only_toggled.connect(self._on_alt_only_toggled)
        self._tray.double_click_translate_toggled.connect(self._on_double_click_translate_toggled)
        self._tray.paused_toggled.connect(self._on_paused_toggled)
        self._tray.open_settings_requested.connect(self._on_open_settings)
        self._tray.open_config_requested.connect(self._on_open_config)
        self._tray.reload_config_requested.connect(self._on_reload_config)
        self._tray.set_api_key_requested.connect(self._on_set_api_key)
        self._tray.export_vocab_requested.connect(self._on_export_vocab)
        self._tray.export_diagnostics_requested.connect(self._on_export_diagnostics)
        self._tray.check_updates_requested.connect(self._check_updates)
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

        self._migrate_configured_key()
        # Surface startup warnings / hotkey conflicts / missing API key hint
        if conflicts:
            msg = "\n".join(map(render, conflicts))
            logger.warning("Hotkey registration conflicts: %d", len(conflicts))
            self._tray.notify(f"{APP_NAME} — {tr('hotkey_conflict')}", msg, is_error=True)
        elif startup_warnings:
            self._tray.notify(APP_NAME, startup_warnings[0], is_error=True)
        elif not self._welcome_pending and not is_loopback_url(self._config.api.base_url):
            api_key, _ = get_api_key(self._config.api.base_url)
            if not api_key:
                self._tray.notify(
                    APP_NAME,
                    tr("started"),
                    is_error=False,
                )
        self._review_plaintext()
        if self._welcome_pending:
            QTimer.singleShot(0, self._show_welcome_if_needed)

    def _show_welcome_if_needed(self) -> None:
        if not self._welcome_pending or self._state.onboarding_completed:
            return
        self._welcome_pending = False
        dialog = self._welcome_dialog = WelcomeDialog(
            hotkeys=self._config.hotkeys, ocr_enabled=self._config.ocr.enabled,
        )
        dialog.dismissed.connect(self._welcome_dismissed)
        dialog.configure_requested.connect(self._on_open_settings)
        dialog.show()

    def _welcome_dismissed(self) -> None:
        dialog, self._welcome_dialog = self._welcome_dialog, None
        if dialog is None:
            return
        dialog.deleteLater()
        self._state.onboarding_completed = True
        if not save_state(self._state, self._state_path):
            self._tray.notify(APP_NAME, tr("settings_save_error"), is_error=True)

    def _migrate_configured_key(self) -> None:
        """Never let a retry follow a provider change, even after a restart."""
        if self._diagnostic_mode or not self._config.loaded_from_disk:
            return
        if self._config.schema_version != CURRENT_CONFIG_SCHEMA_VERSION:
            return
        url = self._config.api.base_url
        slot = provider_slot_for_url(url)
        if not slot or self._state.legacy_key_slot not in ("", slot):
            return
        self._state.legacy_key_slot = slot
        if not save_state(self._state, self._state_path):
            self._tray.notify(APP_NAME, tr("credential_migration_failed"), is_error=True)
            return
        if migrate_legacy_api_key(url):
            self._state.legacy_key_slot = "done"
            save_state(self._state, self._state_path)
        else:
            self._tray.notify(APP_NAME, tr("credential_migration_failed"), is_error=True)

    def _review_plaintext(self) -> None:
        cfg = self._config
        if self._diagnostic_mode or not cfg.has_plaintext_api_key:
            return
        if cfg.schema_version != CURRENT_CONFIG_SCHEMA_VERSION:
            return
        url = cfg.api.base_url
        can_move = cfg.plaintext_nonempty and bool(provider_slot_for_url(url))
        if can_move:
            try:
                can_move = not has_stored_api_key(url)
            except Exception:
                can_move = False
        try:
            snapshot = self._config_path.read_bytes()
            action = ask_plaintext_action(can_move, url)
            if action not in ("move", "remove") or (action == "move" and not can_move):
                return
            scrub_plaintext_api_key_in_config(
                self._config_path,
                expected=snapshot,
                expected_url=url,
                move=(lambda value: store_plaintext_if_empty(url, value)) if action == "move" else None,
            )
        except Exception:
            self._tray.notify(APP_NAME, tr("plaintext_failed"), is_error=True)
            return
        self._config = replace(self._config, has_plaintext_api_key=False, plaintext_nonempty=False)
        self._tray.notify(APP_NAME, tr("plaintext_removed"), is_error=False)

    def _request_credentials(self) -> tuple[str, str | None]:
        base_url = self._config.api.base_url
        if is_loopback_url(base_url):
            local = self._local_credential
            return base_url, local[1] if local and local[0] == base_url else None
        return base_url, get_api_key(base_url)[0]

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
        shortcuts = {
            "idiomatic": hk.idiomatic,
            "formal": hk.formal,
            "polish": hk.polish,
            "undo": hk.undo,
        }
        if self._config.ocr.enabled and hk.screenshot_ocr:
            shortcuts["screenshot_ocr"] = hk.screenshot_ocr
        return shortcuts

    def _is_point_in_own_ui(self, phys_x: int, phys_y: int) -> bool:
        return is_point_on_own_process_window(phys_x, phys_y, self._own_pid)

    # Keep Qt receivers on the controller, including queued signals from workers.

    def _on_selection_gesture_main(self, event: SelectionGestureEvent) -> None:
        if self._ocr_flow.selecting or (self._popup.isVisible() and self._popup.is_pinned):
            return
        if self._ocr_png_bytes is not None:
            self._ocr_flow.cancel()
        self._selection_flow.on_gesture(self, event)

    def _on_dismiss_main(self, reason: str) -> None:
        if reason == "ocr_cancel":
            self._ocr_flow.cancel()
            return
        self._selection_flow.dismiss(self, reason)

    def _on_floating_icon_auto_hidden(self) -> None:
        self._selection_flow.icon_hidden(self)

    def _dispatch_selection_probe(self) -> None:
        self._selection_flow.dispatch_probe(self)

    def _on_probe_ready_main(self, seq: int, ctx: SelectionContext) -> None:
        self._selection_flow.probe_ready(self, seq, ctx)

    def _on_popup_outside_click_main(self) -> None:
        if self._ocr_flow.selecting:
            return
        self._popup_flow.outside_click(self)

    def _on_floating_icon_clicked(self) -> None:
        self._popup_flow.open_from_icon(self)

    def open_quick_input(self) -> None:
        """Open the scratchpad without probing the foreground window or clipboard."""
        self._popup_flow.open_quick_input(self)

    def _on_source_submitted(self, text: str) -> None:
        self._popup_flow.submit_source(self, text)

    def _on_pin_toggled(self, pinned: bool) -> None:
        if pinned:
            # Invalidate any probe already queued for an outside selection.
            self._selection_flow.dismiss(self, "pin")

    def _cancel_popup_stream(self) -> None:
        self._popup_flow.cancel_stream(self)

    def _on_popup_request_generation(self, tab: str, target_lang: str, tone: str, force_refresh: bool) -> None:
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
        self._popup_flow.start_generation(self, tab, target_lang, tone, force_refresh, persist_tab, prefer_word_lookup)

    def _on_stream_chunk_main(self, req_id: int, chunk: str) -> None:
        self._popup_flow.stream_chunk(self, req_id, chunk)

    def _on_stream_done_main(
        self, req_id: int, full_text: str, elapsed_s: float, cache_key: tuple[str, ...]
    ) -> None:
        self._popup_flow.stream_done(self, req_id, full_text, elapsed_s, cache_key)

    def _on_stream_error_main(self, req_id: int, code: str, message: str) -> None:
        self._popup_flow.stream_error(self, req_id, code, message)

    def _on_popup_copy(self, text: str) -> None:
        self._popup_flow.copy_text(self, text)

    def _on_popup_closed(self) -> None:
        if self._ocr_png_bytes is not None:
            self._ocr_flow.cancel()
        self._popup_flow.close(self)

    def _on_popup_size_changed(self, width: int, height: int) -> None:
        self._popup_flow.resize(self, width, height)

    def _on_pronounce_word(self, accent: str) -> None:
        self._popup_flow.pronounce_word(self, accent)

    def _on_deep_dive(self) -> None:
        self._popup_flow.deep_dive(self)

    def _on_toggle_favorite(self, definition_text: str) -> None:
        self._popup_flow.toggle_favorite(self, definition_text)

    def _on_export_vocab(self) -> None:
        self._popup_flow.export_vocab(self)

    def _on_export_diagnostics(self) -> None:
        if self._diagnostic_mode:
            return
        try:
            filename, _ = QFileDialog.getSaveFileName(
                None, tr("export_diagnostics"), f"{APP_NAME}-diagnostics.txt", tr("diagnostics_filter")
            )
            if not filename:
                return
            target = Path(filename)
            if target.suffix.lower() != ".txt":
                raise ValueError("Expected a text file")
            url = self._config.api.base_url
            source = "local" if is_loopback_url(url) else get_api_key(url)[1]
            report = build_redacted_diagnostics(
                self._config, credential_source=source, floating_enabled=self.floating_enabled,
                log_path=self._config_path.parent / "logs" / "rewriter.log",
            )
            atomic_write(target, report.encode("utf-8"))
        except Exception:
            self._tray.notify(APP_NAME, tr("diagnostics_failed"), is_error=True)
            return
        self._tray.notify(APP_NAME, tr("diagnostics_saved"), is_error=False)

    def _on_popup_replace(self, replacement_text: str) -> None:
        self._rewrite_flow.replace_from_popup(self, replacement_text)

    def _on_hotkey_main(self, action: str) -> None:
        settings = self._settings_dialog
        if settings is not None and settings.capture_registered_hotkey(
            getattr(self._config.hotkeys, action, "")
        ) is True:
            return
        if action == "screenshot_ocr":
            if not self._paused and self._config.ocr.enabled and self._config.hotkeys.screenshot_ocr:
                self.screenshot_ocr_requested.emit()
            return
        if self._ocr_flow.selecting:
            return
        if self._ocr_png_bytes is not None:
            self._ocr_flow.cancel()
        self._rewrite_flow.on_hotkey(self, action)

    def trigger_hotkey_rewrite_async(self, mode: str) -> bool:
        """Start hotkey direct replacement; returns False if another request is already active."""
        return self._rewrite_flow.trigger_rewrite(self, mode)

    def _run_hotkey_rewrite_sync(self, mode: str) -> None:
        self._rewrite_flow.rewrite(self, mode)

    def trigger_undo_async(self) -> bool:
        return self._rewrite_flow.trigger_undo(self)

    def _run_undo_sync(self) -> None:
        self._rewrite_flow.undo(self)

    def _on_hotkey_busy_main(self, busy: bool, phys_x: int, phys_y: int, label: str) -> None:
        self._rewrite_flow.on_busy(self, busy, phys_x, phys_y, label)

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
        self._tray.set_ocr(self._config.ocr.enabled, self._config.hotkeys.screenshot_ocr)
        if paused:
            self._ocr_flow.cancel()
            self._selection_timer.stop()
            self._floating_icon.dismiss()
            self._hooks.icon_visible = False
            self._status_pill.dismiss()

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

    def _check_updates(self) -> None:
        if self._diagnostic_mode or self._update_stop is not None:
            return
        if self._update_dialog is not None:
            self._update_dialog.raise_()
            return
        stop = self._update_stop = threading.Event()
        self._update_from_settings = self._settings_dialog is not None
        proxy = self._config.api.proxy
        self._tray.set_update_busy(True)
        if self._settings_dialog is not None:
            self._settings_dialog.set_update_status(Message("update_checking"), busy=True)

        def worker() -> None:
            try:
                result = check_for_updates(proxy=proxy)
            except UpdateCheckError as exc:
                result = exc.user_message
            except Exception:
                result = Message("update_network")
            if self._update_stop is stop:
                self._sig_update_ready.emit(stop, result)

        threading.Thread(target=worker, name="GlobalRewriter-Update", daemon=True).start()

    def _on_update_ready(self, stop: threading.Event, result: UpdateInfo | Message) -> None:
        if self._update_stop is not stop:
            return
        self._update_stop = None
        self._tray.set_update_busy(False)
        settings = self._settings_dialog
        if stop.is_set():
            if settings:
                settings.set_update_status()
            return
        if isinstance(result, UpdateInfo) and not result.has_update:
            message = Message("update_latest", version=result.current_version)
            if settings:
                settings.set_update_status(message)
            else:
                self._tray.notify(APP_NAME, render(message))
            return
        if settings:
            error = isinstance(result, Message)
            settings.set_update_status(result if error else Message("update_available"), error=error)
        dialog = self._update_dialog = UpdateDialog(result, self._clipboard, settings)
        dialog.finished.connect(self._update_closed)
        dialog.show()

    def _update_closed(self) -> None:
        if self._update_dialog is not None:
            self._update_dialog.deleteLater()
            self._update_dialog = None

    def _on_open_settings(self, initial_page: str = "model") -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.select_page(initial_page)
            self._settings_dialog.raise_()
            return
        local = self._local_credential
        startup = not self._diagnostic_mode and is_autostart_enabled()
        saved = None
        reload_requested = False

        def persist(dialog):
            nonlocal saved
            saved = self._persist_settings(dialog, startup)

        def request_reload():
            nonlocal reload_requested
            reload_requested = True

        dlg = SettingsDialog(
            self._config.api, initial_page=initial_page, save_handler=persist,
            ui_config=self._config.ui, ocr_config=self._config.ocr, hotkeys=self._config.hotkeys,
            floating_icon=self._config.floating_icon, floating_enabled=self.floating_enabled,
            alt_only=self.alt_only, double_click_auto_translate=self.double_click_auto_translate,
            autostart_enabled=startup, vocab_count=self._dict_store.favorite_count(),
            target_languages=self._config.translation.target_languages,
            dictionary_config=self._config.dictionary, offline_store=self._offline_dict,
            local_api_key=local[1] if local and local[0] == self._config.api.base_url else None,
        )
        dlg.open_config_file_requested.connect(self._on_open_config)
        dlg.check_updates_requested.connect(self._check_updates)
        dlg.export_vocab_requested.connect(self._on_export_vocab)
        dlg.export_diagnostics_requested.connect(self._on_export_diagnostics)
        dlg.reload_config_requested.connect(request_reload)
        self._settings_dialog = dlg
        if self._update_stop is not None:
            dlg.set_update_status(Message("update_checking"), busy=True)
        try:
            accepted = dlg.exec_() == dlg.Accepted
        finally:
            self._settings_dialog = None
            if self._update_stop is not None and self._update_from_settings:
                self._update_stop.set()
            if self._update_dialog is not None and self._update_dialog.parent() is dlg:
                self._update_dialog.reject()
        if reload_requested:
            self._on_reload_config()
        elif accepted and saved is not None:
            self._apply_settings(dlg, *saved)

    @staticmethod
    def _restore_settings_file(path: Path, original: bytes | None, written: bytes) -> None:
        """Compensate only our own writes. Never overwrite a concurrent external change."""
        if original is not None:
            atomic_write(path, original, expected=written)
        elif path.read_bytes() == written and not path.is_symlink():
            # The failed save created this state file. Preserve first-run semantics.
            path.unlink()

    def _persist_settings(self, dlg: SettingsDialog, startup: bool) -> tuple[AppConfig, UiState]:
        """Commit the draft before accepting the dialog, with credentials as the last step."""
        floating = dlg.result_floating_icon
        state = replace(
            self._state, floating_enabled=floating.enabled, alt_only=floating.alt_only,
            double_click_auto_translate=floating.double_click_auto_translate,
        )
        config_before = self._config_path.read_bytes()
        state_before = self._state_path.read_bytes() if self._state_path.exists() else None
        with ExitStack() as rollback:
            update_api_settings_in_config(
                base_url=dlg.result_base_url, model=dlg.result_model, proxy=dlg.result_proxy,
                config_path=self._config_path, online_pronunciation=dlg.result_online_pronunciation,
                offline_enabled=dlg.result_offline_enabled, ocr=dlg.result_ocr,
                ui_language=dlg.result_ui_language, dictionary_language=dlg.result_dictionary_language,
                theme=dlg.result_theme, hotkeys=dlg.result_hotkeys,
                floating_icon={
                    "enabled": floating.enabled, "alt_only": floating.alt_only,
                    "double_click_auto_translate": floating.double_click_auto_translate,
                    "blacklist_processes": sorted(floating.blacklist_processes),
                },
            )
            rollback.callback(self._restore_settings_file, self._config_path, config_before,
                              self._config_path.read_bytes())
            new_cfg, _ = load_config(self._config_path)
            if not new_cfg.loaded_from_disk or new_cfg.schema_version != CURRENT_CONFIG_SCHEMA_VERSION:
                raise ValueError("Saved configuration cannot be read")
            if not save_state(state, self._state_path):
                raise OSError("Cannot save settings state")
            rollback.callback(self._restore_settings_file, self._state_path, state_before,
                              self._state_path.read_bytes())
            if dlg.result_autostart_enabled != startup:
                if set_autostart_enabled(dlg.result_autostart_enabled) != dlg.result_autostart_enabled:
                    raise OSError(Message("startup_save_error"))
                rollback.callback(set_autostart_enabled, startup)
            dlg.commit_credential()
            rollback.pop_all()
        return new_cfg, state

    def _apply_settings(self, dlg: SettingsDialog, new_cfg: AppConfig, state: UiState) -> None:
        previous = self._config
        self._local_credential = None
        if is_loopback_url(new_cfg.api.base_url) and dlg.result_local_api_key:
            self._local_credential = (new_cfg.api.base_url, dlg.result_local_api_key)
        language_changed = (
            new_cfg.ui.ui_language != previous.ui.ui_language
            or new_cfg.ui.dictionary_language != previous.ui.dictionary_language
        )
        refresh_ocr = new_cfg.ocr != previous.ocr or new_cfg.hotkeys != previous.hotkeys
        if refresh_ocr or new_cfg.api.base_url != previous.api.base_url:
            self._ocr_flow.cancel()
        self._config, self._state = new_cfg, state
        self._tray.sync_toggles(
            active_mode=state.active_mode, floating_enabled=self.floating_enabled, alt_only=self.alt_only,
            double_click_translate=self.double_click_auto_translate, autostart_enabled=dlg.result_autostart_enabled,
        )
        self._tray.set_hotkey_language(new_cfg.hotkeys.output_language)
        self._tray.set_ocr(new_cfg.ocr.enabled, new_cfg.hotkeys.screenshot_ocr)
        self._hooks.selection_enabled = self._selection_hook_needed
        if not self.floating_enabled or previous.floating_icon != new_cfg.floating_icon:
            self._floating_icon.dismiss()
            self._hooks.icon_visible = False
        self._migrate_configured_key()
        if new_cfg.api != previous.api:
            self._llm.update_config(new_cfg.api)
        conflicts = []
        if refresh_ocr and not self._diagnostic_mode:
            conflicts = self._hooks.reload_hotkeys(self._hotkey_map())
        if conflicts:
            self._tray.notify(tr("hotkey_conflict"), "\n".join(map(render, conflicts)), is_error=True)
        else:
            self._tray.notify(APP_NAME, tr("saved", model=new_cfg.api.model), is_error=False)
        if (
            self._popup.isVisible() and not language_changed
            and (self._last_popup_had_key_error or dlg.api_key_changed)
        ):
            self._start_popup_generation(
                self._popup.active_tab, self._popup.current_target_language, self._popup.current_write_tone,
                force_refresh=True,
            )

    def _on_open_config(self) -> None:
        try:
            os.startfile(str(self._config_path))
        except Exception:
            self._tray.notify(APP_NAME, tr("open_error"), is_error=True)

    def _on_reload_config(self) -> None:
        if self._settings_dialog is not None:
            self._settings_dialog.request_reload()
            return
        new_cfg, warnings = load_config(self._config_path)
        if new_cfg.ocr != self._config.ocr or new_cfg.api.base_url != self._config.api.base_url:
            self._ocr_flow.cancel()
        self._tray.set_ocr(new_cfg.ocr.enabled, new_cfg.hotkeys.screenshot_ocr)
        if new_cfg.api.base_url != self._config.api.base_url:
            self._local_credential = None
        if new_cfg.api != self._config.api:
            self._llm.update_config(new_cfg.api)
        self._config = new_cfg
        set_theme(self._config.ui.theme)
        set_language(new_cfg.ui.ui_language)
        self._migrate_configured_key()
        self._floating_icon.set_auto_hide_ms(new_cfg.floating_icon.auto_hide_ms)
        self._popup.update_target_languages(new_cfg.translation.target_languages)
        self._tray.set_hotkey_language(new_cfg.hotkeys.output_language)
        if self._state.last_write_lang != self._popup.current_write_language:
            self._state.last_write_lang = self._popup.current_write_language
            save_state(self._state, self._state_path)
            # A removed target falls back to Match source. Never display the old language
            # under the new selection, or send another request just because settings changed.
            if self._popup.isVisible() and self._popup.active_tab == "write":
                self._cancel_popup_stream()
                self._popup.set_context_badges(write_hint=Message("write_same"))
                self._popup.show_cached_result("")
        self._hooks.selection_enabled = self._selection_hook_needed
        conflicts = [] if self._diagnostic_mode else self._hooks.reload_hotkeys(self._hotkey_map())

        notes = conflicts + warnings
        if notes:
            self._tray.notify(f"{APP_NAME} — {tr('reload_title')}", "\n".join(map(render, notes)), is_error=True)
        else:
            self._tray.notify(APP_NAME, tr("reloaded"), is_error=False)
        logger.info("Reloaded configuration (conflicts=%d, warnings=%d)", len(conflicts), len(warnings))
        self._review_plaintext()

    def _on_set_api_key(self) -> None:
        if is_loopback_url(self._config.api.base_url):
            self._on_open_settings()
            return
        dlg = ApiKeyDialog(base_url=self._config.api.base_url)
        if dlg.exec_() == dlg.Accepted:
            api_key, source = get_api_key(self._config.api.base_url)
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
        self._welcome_pending = False
        if self._welcome_dialog is not None:
            self._welcome_dialog.reject()
        if self._update_stop is not None:
            self._update_stop.set()
            self._update_stop = None
        if self._update_dialog is not None:
            self._update_dialog.reject()
        self._ocr_flow.cancel()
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
