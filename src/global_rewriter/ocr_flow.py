"""GUI-thread ownership of screenshot selection, cancellation and popup state."""

from __future__ import annotations

import threading
from dataclasses import replace
from typing import TYPE_CHECKING

from PyQt5.QtCore import QObject, QTimer, pyqtSignal

from global_rewriter import APP_NAME
from global_rewriter.i18n import Message, tr
from global_rewriter.ocr_engine import OcrError, OcrResult, recognize_image
from global_rewriter.selection_flow import SelectionContext
from global_rewriter.ui import screenshot_overlay

if TYPE_CHECKING:
    from global_rewriter.controller import AppController


class OcrFlow(QObject):
    finished = pyqtSignal(object, object, bool)

    def __init__(self, app: AppController):
        super().__init__(app)
        self.app = app
        app._ocr_png_bytes: bytes | None = None
        self.overlay: screenshot_overlay.ScreenshotOverlay | None = None
        self._defer = QTimer(self)
        self._defer.setSingleShot(True)
        self._defer.timeout.connect(self._capture)
        self._stop: threading.Event | None = None
        self._anchor = (0, 0)
        self._windows = False
        self._action = "translate"
        self.finished.connect(self._finish)
        app.screenshot_ocr_requested.connect(self.begin)
        app._popup.copy_ocr_requested.connect(self.copy_original)
        app._popup.vision_ocr_requested.connect(self.retry_with_vision)

    @property
    def selecting(self) -> bool:
        return self._defer.isActive() or self.overlay is not None

    def begin(self) -> None:
        app = self.app
        if app._paused or not app._config.ocr.enabled or self.selecting:
            return
        self.cancel()
        app._popup.close_popup()
        app._selection_flow.dismiss(app, "ocr")
        app._active_selection = None
        app._hooks.selection_enabled = False
        app._hooks.ocr_active = True
        # Let the shell menu, floating icon and old popup disappear before BitBlt.
        self._defer.start(100)

    def _capture(self) -> None:
        try:
            self.overlay = screenshot_overlay.ScreenshotOverlay(*screenshot_overlay.capture_desktop())
            self.overlay.captured.connect(self._selected)
            self.overlay.cancelled.connect(self._released)
            self.overlay.failed.connect(self._failed)
            self.overlay.present()
        except Exception:
            self._failed()

    def _released(self) -> None:
        self.overlay = None
        self.cancel()

    def _failed(self) -> None:
        self.cancel()
        self.app._tray.notify(APP_NAME, tr("ocr_capture_error"), is_error=True)

    def _selected(self, png: bytes, x: int, y: int, action: str = "translate") -> None:
        mode = action if action in ("translate", "copy_only", "vision") else "translate"
        self.overlay = None
        self.app._hooks.selection_enabled = self.app._selection_hook_needed
        self.app._ocr_png_bytes = png
        self._anchor = (x, y)
        self._start(vision=mode == "vision", action=mode)

    def cancel(self) -> None:
        app = self.app
        self._defer.stop()
        self._action = "translate"
        if self.overlay is not None:
            self.overlay.release()
            self.overlay = None
        app._hooks.selection_enabled = app._selection_hook_needed
        app._hooks.ocr_active = False
        if self._stop is not None:
            self._stop.set()
            self._stop = None
            app._status_pill.dismiss()
        if app._ocr_png_bytes is not None:
            app._ocr_png_bytes = None
            app._active_selection = None
            self._windows = False
            app._popup.close_popup()
            app._popup.set_ocr_actions()
            app._popup_cache.clear()

    def copy_original(self) -> None:
        app = self.app
        ctx = app._active_selection
        text = app._popup.source_text
        if ctx and ctx.gesture == "ocr" and text.strip() and app._popup_flow.copy_text(app, text):
            app._popup.show_ocr_copied()

    def retry_with_vision(self) -> None:
        if self._windows and self._stop is None and self.app._ocr_png_bytes is not None:
            self._start(vision=True, action="translate")

    def _start(self, *, vision: bool, action: str = "translate") -> None:
        app = self.app
        self._action = action
        config = app._config.ocr
        if vision:
            config = replace(config, engine="vision")
            app._cancel_popup_stream()
            app._popup.hide()
            app._hooks.popup_visible = False
        png = app._ocr_png_bytes
        url = app._config.api.base_url
        stop = self._stop = threading.Event()
        app._hooks.ocr_active = True
        app._status_pill.show_busy(*self._anchor, Message("ocr_busy"))

        def worker() -> None:
            result: OcrResult | OcrError
            try:
                key = None
                if config.engine == "vision" or config.auto_fallback_to_vision:
                    current_url, key = app._request_credentials()
                    if url != current_url:
                        raise OcrError("cancelled")
                result = recognize_image(
                    png, config, client=app._llm, api_key=key, expected_base_url=url, cancel_event=stop
                )
            except OcrError as exc:
                # Do not queue a traceback retaining the request and its image.
                result = OcrError(exc.code, exc.user_message)
            except Exception:
                result = OcrError("engine_unavailable")
            if not stop.is_set():
                self.finished.emit(stop, result, config.engine == "windows" and not config.auto_fallback_to_vision)

        threading.Thread(target=worker, name="GlobalRewriter-OCR", daemon=True).start()

    def _finish(self, stop: threading.Event, result: OcrResult | OcrError, offline: bool) -> None:
        if self._stop is not stop or stop.is_set():
            return
        app = self.app
        app._hooks.ocr_active = False
        self._stop = None
        action, self._action = self._action, "translate"
        app._status_pill.dismiss()
        x, y = self._anchor
        if isinstance(result, OcrError):
            if result.code == "cancelled":
                self.cancel()
                return
            self._windows = offline
            # A failed offline pass can still be corrected manually in the source editor.
            ctx = app._active_selection or SelectionContext("", 0, 0, "", False, x, y, gesture="ocr")
            app._active_selection = ctx
            app._popup.set_active_tab("translate")
            app._popup.set_offline_card(False)
            app._popup.set_ocr_actions(copy=bool(ctx.text), vision=self._windows and app._ocr_png_bytes is not None)
            app._popup.open_for_selection(ctx.text, False, x, y, ocr=True)
            app._popup.show_error(result.user_message, show_key_button=result.code in ("missing_key", "auth"))
            app._hooks.popup_visible = True
            return
        if action == "copy_only":
            copied = app._popup_flow.copy_text(app, result.text)
            app._ocr_png_bytes = None
            app._active_selection = None
            self._windows = False
            app._popup.set_ocr_actions()
            if copied:
                app._tray.notify(APP_NAME, tr("ocr_copied", count=len(result.text.strip())), is_error=False)
            return
        self._windows = result.engine == "windows"
        ctx = SelectionContext(result.text, 0, 0, "", False, x, y, gesture="ocr")
        app._active_selection = ctx
        app._popup.set_ocr_actions(copy=True, vision=self._windows and app._ocr_png_bytes is not None)
        app._popup_flow.open_translation(app, ctx)
