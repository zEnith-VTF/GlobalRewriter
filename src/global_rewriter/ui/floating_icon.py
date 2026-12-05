"""DeepL-inspired neutral matte-charcoal 34x34 squircle floating badge positioned 3dp right of selection."""

from __future__ import annotations

import ctypes
from ctypes import wintypes

from PyQt5.QtCore import QRectF, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QPainter
from PyQt5.QtWidgets import QWidget

from global_rewriter.ui.icons import paint_brand_badge
from global_rewriter.win32_dpi import (
    apply_non_activating_topmost_style,
    compute_right_of_selection_pos,
    get_monitor_metrics,
    set_window_physical_position,
)

user32 = ctypes.windll.user32
_RECT = wintypes.RECT


class FloatingIconWidget(QWidget):
    """DeepL-style neutral dark squircle badge (34x34 visible, 38x38 with soft shadow)."""

    activated = pyqtSignal()
    auto_hidden = pyqtSignal()

    CANVAS_SIZE_DP = 38
    BADGE_SIZE_DP = 34
    SHADOW_PAD_DP = 2
    SELECTION_GAP_DP = 3

    def __init__(self, auto_hide_ms: int = 3000) -> None:
        super().__init__(None)
        self._auto_hide_ms = max(1000, auto_hide_ms)
        self._hovered = False
        self._pressed = False
        self._anchor_phys: tuple[int, int] = (0, 0)

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.CANVAS_SIZE_DP, self.CANVAS_SIZE_DP)
        self.setCursor(Qt.PointingHandCursor)

        self._hide_timer = QTimer(self)
        self._hide_timer.setSingleShot(True)
        self._hide_timer.timeout.connect(self._on_timeout)

        self.winId()
        apply_non_activating_topmost_style(int(self.winId()))

    def set_auto_hide_ms(self, ms: int) -> None:
        self._auto_hide_ms = max(1000, ms)

    @property
    def anchor_physical_pos(self) -> tuple[int, int]:
        return self._anchor_phys

    def show_right_of_selection(
        self,
        anchor_right_x: int,
        anchor_bottom_y: int,
        anchor_left_x: int | None = None,
        anchor_top_y: int | None = None,
    ) -> None:
        """Show badge 3dp right of selected text, top border aligned with text bottom."""
        self._hovered = False
        self._pressed = False

        metrics = get_monitor_metrics(anchor_right_x, anchor_bottom_y)
        tx, ty, phys_w, phys_h = compute_right_of_selection_pos(
            anchor_right_x=anchor_right_x,
            anchor_bottom_y=anchor_bottom_y,
            logical_width=self.CANVAS_SIZE_DP,
            logical_height=self.CANVAS_SIZE_DP,
            metrics=metrics,
            gap_dp_x=self.SELECTION_GAP_DP,
            margin_dp=8,
            anchor_left_x=anchor_left_x,
            anchor_top_y=anchor_top_y,
            shadow_pad_dp=self.SHADOW_PAD_DP,
        )
        self._anchor_phys = (tx, ty + phys_h)

        hwnd = int(self.winId())
        apply_non_activating_topmost_style(hwnd)
        set_window_physical_position(hwnd, tx, ty, no_activate=True)
        self.show()
        apply_non_activating_topmost_style(hwnd)
        set_window_physical_position(hwnd, tx, ty, no_activate=True)
        self.update()

        self._hide_timer.start(self._auto_hide_ms)

    def show_near_physical_point(self, phys_x: int, phys_y: int) -> None:
        self.show_right_of_selection(phys_x, phys_y)

    def dismiss(self) -> None:
        self._hide_timer.stop()
        if self.isVisible():
            self.hide()

    def contains_physical_point(self, phys_x: int, phys_y: int) -> bool:
        if not self.isVisible():
            return False
        rect = _RECT()
        if user32.GetWindowRect(ctypes.c_void_p(int(self.winId())), ctypes.byref(rect)):
            return rect.left <= phys_x <= rect.right and rect.top <= phys_y <= rect.bottom
        return False

    def _on_timeout(self) -> None:
        if not self._hovered and self.isVisible():
            self.hide()
            self.auto_hidden.emit()

    def enterEvent(self, event) -> None:
        self._hovered = True
        self._hide_timer.stop()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovered = False
        self._pressed = False
        if self.isVisible():
            self._hide_timer.start(self._auto_hide_ms)
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._pressed = True
            self.update()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.LeftButton and self._pressed:
            self._pressed = False
            self._hide_timer.stop()
            self.hide()
            self.activated.emit()
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        pad = float(self.SHADOW_PAD_DP)
        badge = QRectF(pad, pad, float(self.width()) - 2.0 * pad, float(self.height()) - 2.0 * pad)
        paint_brand_badge(
            p,
            badge,
            state="idle",
            hovered=self._hovered,
            pressed=self._pressed,
            with_shadow=True,
        )
        p.end()
