"""Debounce gestures and coordinate UI Automation probes and clipboard fallback."""

from __future__ import annotations

import logging
import threading
from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from global_rewriter.uia_helper import SelectionProbe
from global_rewriter.win32_input import SelectionGestureEvent

if TYPE_CHECKING:
    from PyQt5.QtCore import QTimer

    from global_rewriter.controller import AppController
    from global_rewriter.ui.floating_icon import FloatingIconWidget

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
    # Editing the popup source changes generation input, not the text in the originating app.
    original_text: str | None = None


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


def validate_selection_text(text: str | None, max_chars: int) -> str | None:
    """Return text if non-empty, non-whitespace, and within max_chars; else None."""
    if not text or not text.strip():
        return None
    if len(text) > max_chars:
        return None
    return text


@dataclass(frozen=True, slots=True)
class SelectionFlow:
    """Route matching probes back to the GUI using the controller's sequence number."""

    is_non_text_surface: Callable[[int, int], bool]
    copy_shortcut: Callable[[], None]

    def setup(self, app: AppController, timer: type[QTimer], icon: type[FloatingIconWidget]) -> None:
        app._probe_seq = 0
        app._pending_gesture: SelectionGestureEvent | None = None
        app._active_selection: SelectionContext | None = None
        # Debounce timer (150ms default)
        app._selection_timer = timer(app)
        app._selection_timer.setSingleShot(True)
        app._selection_timer.timeout.connect(app._dispatch_selection_probe)

        app._floating_icon = icon(
            auto_hide_ms=app._config.floating_icon.auto_hide_ms
        )
        app._floating_icon.activated.connect(app._on_floating_icon_clicked)
        app._floating_icon.auto_hidden.connect(app._on_floating_icon_auto_hidden)

    def on_gesture(self, app: AppController, event: SelectionGestureEvent) -> None:
        if app._paused or not app._selection_hook_needed:
            return
        if app.alt_only and not event.alt_held:
            return
        app._pending_gesture = event
        app._selection_timer.start(app._config.floating_icon.trigger_delay_ms)

    def dismiss(self, app: AppController, reason: str) -> None:
        app._selection_timer.stop()
        app._pending_gesture = None
        app._probe_seq += 1
        app._floating_icon.dismiss()
        app._hooks.icon_visible = False

    def icon_hidden(self, app: AppController) -> None:
        app._hooks.icon_visible = False

    def dispatch_probe(self, app: AppController) -> None:
        event = app._pending_gesture
        app._pending_gesture = None
        if event is None or app._paused or not app._selection_hook_needed:
            return
        app._probe_seq += 1
        seq = app._probe_seq
        cfg_fi = app._config.floating_icon

        def _worker() -> None:
            try:
                if self.is_non_text_surface(event.phys_x, event.phys_y):
                    return
                probe: SelectionProbe = app._uia.probe_selection(
                    event.phys_x, event.phys_y, max_chars=cfg_fi.max_selection_chars
                )
                if probe.pid == app._own_pid or probe.is_password:
                    return
                if probe.process_name in cfg_fi.blacklist_processes:
                    return

                text = probe.text
                if not text and probe.process_name not in cfg_fi.no_clipboard_fallback_processes:
                    text, _ = app._clipboard.copy_selection(self.copy_shortcut, timeout_ms=500)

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
                app._sig_probe_ready.emit(seq, ctx)
            except Exception as exc:
                logger.debug("Selection probe error: %s", type(exc).__name__)

        threading.Thread(
            target=_worker, name="GlobalRewriter-Probe", daemon=True
        ).start()

    def probe_ready(self, app: AppController, seq: int, ctx: SelectionContext) -> None:
        if seq != app._probe_seq or app._paused or not app._selection_hook_needed:
            return
        app._active_selection = ctx

        # Webpage read-only double-click: open translation popup directly beneath the word!
        if should_auto_open_translate(
            ctx,
            app.double_click_auto_translate,
            app._config.floating_icon.double_click_translate_processes,
        ):
            app._popup_flow.open_translation(app, ctx)
            return

        if not app.floating_enabled:
            return
        app._floating_icon.show_right_of_selection(
            anchor_right_x=ctx.anchor_right_x or ctx.cursor_phys_x,
            anchor_bottom_y=ctx.anchor_bottom_y or ctx.cursor_phys_y,
            anchor_left_x=ctx.anchor_left_x,
            anchor_top_y=ctx.anchor_top_y,
        )
        app._hooks.icon_visible = True
