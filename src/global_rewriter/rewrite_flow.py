"""Execute hotkey rewrites, guarded popup replacement and the last undo operation."""

from __future__ import annotations

import logging
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from global_rewriter import APP_NAME
from global_rewriter.i18n import Message
from global_rewriter.llm_client import LLMError
from global_rewriter.prompts import MODE_LABELS, build_hotkey_prompt, build_write_prompt

if TYPE_CHECKING:
    from global_rewriter.controller import AppController
    from global_rewriter.ui.status_pill import StatusPillWidget

logger = logging.getLogger("global_rewriter.controller")


@dataclass(frozen=True)
class UndoRecord:
    original_text: str
    replaced_text: str
    root_hwnd: int
    created_at: float


def resolve_hotkey_mode(action: str, active_mode: str) -> str:
    """Option A: Ctrl+Alt+E follows active tray mode; F/G stay fixed to formal/polish."""
    if action == "formal":
        return "formal"
    if action == "polish":
        return "polish"
    return active_mode if active_mode in MODE_LABELS else "idiomatic"


@dataclass(frozen=True, slots=True)
class RewriteFlow:
    """Serialize hotkey actions and track undo for both hotkey and popup replacements."""

    composing: Callable[[], bool]
    foreground_root: Callable[[], int]
    window_pid: Callable[[int], int]
    cursor_pos: Callable[[], tuple[int, int]]
    restore_window: Callable[[int], bool]
    copy_shortcut: Callable[[], None]
    paste_shortcut: Callable[[], None]
    undo_shortcut: Callable[[], None]

    def setup(self, app: AppController, pill: type[StatusPillWidget]) -> None:
        app._last_undo: UndoRecord | None = None
        app._hotkey_lock = threading.Lock()
        app._status_pill = pill()

    def replace_from_popup(self, app: AppController, replacement_text: str) -> None:
        ctx = app._active_selection
        if ctx is None or not ctx.is_editable:
            return
        app._popup.close_popup()

        def _replace_worker() -> None:
            try:
                self.restore_window(ctx.root_hwnd)
                time.sleep(0.07)
                if not app._uia.verify_selection_intact(ctx.root_hwnd):
                    app._sig_notify.emit(
                        APP_NAME,
                        Message("selection_lost"),
                        True,
                    )
                    return
                app._clipboard.paste_and_restore(
                    replacement_text, self.paste_shortcut, restore_delay_ms=300
                )
                app._last_undo = UndoRecord(
                    original_text=ctx.original_text if ctx.original_text is not None else ctx.text,
                    replaced_text=replacement_text,
                    root_hwnd=ctx.root_hwnd,
                    created_at=time.monotonic(),
                )
            except Exception as exc:
                logger.warning("Popup replace failed: %s", type(exc).__name__)
                app._sig_notify.emit(APP_NAME, Message("replace_error"), True)

        threading.Thread(
            target=_replace_worker, name="GlobalRewriter-Replace", daemon=True
        ).start()

    def on_hotkey(self, app: AppController, action: str) -> None:
        if app._paused:
            return
        app._floating_icon.dismiss()
        app._hooks.icon_visible = False

        if action == "undo":
            app.trigger_undo_async()
        else:
            mode = resolve_hotkey_mode(action, app._state.active_mode)
            app.trigger_hotkey_rewrite_async(mode)

    def trigger_rewrite(self, app: AppController, mode: str) -> bool:
        """Start hotkey direct replacement; returns False if another request is already active."""
        if not app._hotkey_lock.acquire(blocking=False):
            logger.info("Ignoring hotkey press because a rewrite request is in progress")
            return False

        def _worker() -> None:
            try:
                app._run_hotkey_rewrite_sync(mode)
            finally:
                app._hotkey_lock.release()

        threading.Thread(
            target=_worker, name="GlobalRewriter-Hotkey", daemon=True
        ).start()
        return True

    def rewrite(self, app: AppController, mode: str) -> None:
        if self.composing():
            logger.info("Skipping hotkey rewrite while Chinese IME candidate box is open")
            return

        root_hwnd = self.foreground_root()
        if self.window_pid(root_hwnd) == app._own_pid:
            return
        if app._uia.is_password_focused():
            return

        # Step 1-2: Backup -> Clear -> Ctrl+C -> wait <= 500ms -> Read -> Restore immediately.
        selected_text, _ = app._clipboard.copy_selection(self.copy_shortcut, timeout_ms=500)
        if not selected_text or not selected_text.strip():
            app._sig_notify.emit(APP_NAME, Message("no_text"), False)
            return

        max_chars = app._config.floating_icon.max_selection_chars
        if len(selected_text) > max_chars:
            app._sig_notify.emit(
                APP_NAME, Message("too_long", limit=max_chars), True
            )
            return

        cx, cy = self.cursor_pos()
        app._sig_hotkey_busy.emit(True, cx, cy, "")

        try:
            base_url, api_key = app._request_credentials()
            config = app._config
            output = config.hotkeys.output_language
            if output == "en":
                system_prompt = build_hotkey_prompt(mode, config.prompts)
            else:
                system_prompt, _ = build_write_prompt(selected_text, mode, config.prompts, output_language=output)
            rewritten = app._llm.complete_once(
                system_prompt=system_prompt,
                user_text=selected_text,
                api_key=api_key,
                expected_base_url=base_url,
                mode_tag=f"hotkey:{mode}",
            )
        except LLMError as exc:
            # Failure: DO NOT touch original text! Clipboard is already restored.
            app._sig_hotkey_busy.emit(False, 0, 0, "")
            app._sig_notify.emit(Message("rewrite_failed"), exc.user_message, True)
            return
        except Exception:
            app._sig_hotkey_busy.emit(False, 0, 0, "")
            app._sig_notify.emit(
                Message("rewrite_failed"), Message("rewrite_error"), True
            )
            return

        # Success: write result -> Ctrl+V -> restore clipboard after 300ms.
        try:
            cur_root = self.foreground_root()
            if root_hwnd and cur_root != root_hwnd:
                self.restore_window(root_hwnd)
                time.sleep(0.05)

            app._clipboard.paste_and_restore(
                rewritten, self.paste_shortcut, restore_delay_ms=300
            )
            app._last_undo = UndoRecord(
                original_text=selected_text,
                replaced_text=rewritten,
                root_hwnd=root_hwnd,
                created_at=time.monotonic(),
            )
        except Exception as exc:
            logger.warning("Hotkey paste failed: %s", type(exc).__name__)
            app._sig_notify.emit(
                Message("replace_failed"), Message("paste_error"), True
            )
        finally:
            app._sig_hotkey_busy.emit(False, 0, 0, "")

    def trigger_undo(self, app: AppController) -> bool:
        if not app._hotkey_lock.acquire(blocking=False):
            return False

        def _worker() -> None:
            try:
                app._run_undo_sync()
            finally:
                app._hotkey_lock.release()

        threading.Thread(
            target=_worker, name="GlobalRewriter-Undo", daemon=True
        ).start()
        return True

    def undo(self, app: AppController) -> None:
        if self.composing():
            return
        record = app._last_undo
        if record is None:
            app._sig_notify.emit(APP_NAME, Message("no_undo"), False)
            return

        cur_root = self.foreground_root()
        try:
            # 1. If user already selected text (e.g. re-selected the replaced text), paste original directly.
            if app._uia.has_active_uia_selection():
                app._clipboard.paste_and_restore(
                    record.original_text, self.paste_shortcut, restore_delay_ms=300
                )
            # 2. If caret is immediately after replaced text in a UIA-capable app, select it and paste original.
            elif app._uia.try_select_preceding_text(record.replaced_text):
                time.sleep(0.02)
                app._clipboard.paste_and_restore(
                    record.original_text, self.paste_shortcut, restore_delay_ms=300
                )
            # 3. Fallback for non-UIA apps (WeChat/UE Slate) while still in original window: native Ctrl+Z.
            elif cur_root == record.root_hwnd:
                self.undo_shortcut()
            else:
                app._sig_notify.emit(
                    APP_NAME,
                    Message("undo_focus"),
                    False,
                )
                return

            app._last_undo = None
            logger.info("Undo restored original text (chars=%d)", len(record.original_text))
        except Exception as exc:
            logger.warning("Undo failed: %s", type(exc).__name__)
            app._sig_notify.emit(APP_NAME, Message("undo_error"), True)

    def on_busy(
        self, app: AppController, busy: bool, phys_x: int, phys_y: int, label: str
    ) -> None:
        if busy:
            app._tray.set_status("busy")
            app._status_pill.show_busy(phys_x, phys_y, label)
        else:
            app._status_pill.dismiss()
            app._tray.set_status("paused" if app._paused else "idle")
