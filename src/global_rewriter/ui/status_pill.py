"""Compact non-activating progress pill displayed near cursor during hotkey replacement."""

from __future__ import annotations

from PyQt5.QtCore import QRectF, Qt, QTimer
from PyQt5.QtGui import QColor, QFont, QPainter, QPen
from PyQt5.QtWidgets import QWidget

from global_rewriter.i18n import language_events, render, tr
from global_rewriter.win32_dpi import (
    apply_non_activating_topmost_style,
    compute_clamped_physical_pos,
    get_monitor_metrics,
    set_window_physical_position,
)


class StatusPillWidget(QWidget):
    """Dark rounded status pill that shows progress without stealing focus."""

    WIDTH_DP = 124
    HEIGHT_DP = 30

    def __init__(self) -> None:
        super().__init__(None)
        self._base_text = ""
        language_events.changed.connect(self.update)
        self._dots = 1

        self.setWindowFlags(
            Qt.FramelessWindowHint
            | Qt.WindowStaysOnTopHint
            | Qt.Tool
            | Qt.WindowDoesNotAcceptFocus
        )
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WA_ShowWithoutActivating, True)
        self.setFixedSize(self.WIDTH_DP, self.HEIGHT_DP)

        self._anim_timer = QTimer(self)
        self._anim_timer.setInterval(350)
        self._anim_timer.timeout.connect(self._tick)

        self.winId()
        apply_non_activating_topmost_style(int(self.winId()))

    def show_busy(self, phys_x: int, phys_y: int, label: str = "") -> None:
        self._base_text = label
        self._dots = 1
        metrics = get_monitor_metrics(phys_x, phys_y)
        tx, ty, _, _ = compute_clamped_physical_pos(
            anchor_x=phys_x,
            anchor_y=phys_y,
            logical_width=self.WIDTH_DP,
            logical_height=self.HEIGHT_DP,
            metrics=metrics,
            offset_dp_x=14,
            offset_dp_y=14,
        )
        hwnd = int(self.winId())
        apply_non_activating_topmost_style(hwnd)
        set_window_physical_position(hwnd, tx, ty, no_activate=True)
        self.show()
        apply_non_activating_topmost_style(hwnd)
        set_window_physical_position(hwnd, tx, ty, no_activate=True)
        self._anim_timer.start()
        self.update()

    def dismiss(self) -> None:
        self._anim_timer.stop()
        if self.isVisible():
            self.hide()

    def _tick(self) -> None:
        self._dots = (self._dots % 3) + 1
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.TextAntialiasing, True)

        rect = QRectF(1.0, 1.0, self.width() - 2.0, self.height() - 2.0)
        radius = rect.height() / 2.0

        p.setBrush(QColor(33, 34, 36, 245))
        p.setPen(QPen(QColor("#43454C"), 1.0))
        p.drawRoundedRect(rect, radius, radius)

        # Clean soft white/blue active dot on left
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#1262D6"))
        p.drawEllipse(QRectF(12.0, (self.height() - 7.0) / 2.0, 7.0, 7.0))

        font = QFont("Microsoft YaHei UI", 9)
        p.setFont(font)
        p.setPen(QColor("#F1F5F9"))
        text = f"{render(self._base_text) or tr('busy')}{'.' * self._dots}"
        p.drawText(rect.adjusted(24.0, 0.0, -8.0, 0.0), Qt.AlignVCenter | Qt.AlignLeft, text)
        p.end()
