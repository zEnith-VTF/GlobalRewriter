"""HiDPI vector icons and custom popup controls."""

from __future__ import annotations

import math

from PyQt5.QtCore import QPoint, QPointF, QRectF, QSize, Qt, QTimer
from PyQt5.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import QComboBox, QWidget


# --- Crisp Programmatic Vector Icons (HiDPI 2x pixmaps, zero external image assets) ---

def _make_vector_icon(draw_fn, size: int = 16, color: str = "#E8EAED") -> QIcon:
    scale = 2
    px = size * scale
    pm = QPixmap(px, px)
    pm.fill(Qt.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.Antialiasing, True)
    p.scale(scale, scale)
    draw_fn(p, size, QColor(color))
    p.end()
    pm.setDevicePixelRatio(scale)
    return QIcon(pm)


def _draw_translate_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    # Stylized '文' on top-left
    p.drawLine(QPointF(2.0, 4.2), QPointF(8.6, 4.2))
    p.drawLine(QPointF(5.3, 2.2), QPointF(5.3, 4.2))
    p.drawLine(QPointF(7.4, 4.2), QPointF(3.0, 9.8))
    p.drawLine(QPointF(3.8, 5.8), QPointF(7.6, 9.6))
    # Stylized 'A' on bottom-right
    p.drawLine(QPointF(9.0, 13.6), QPointF(11.4, 7.2))
    p.drawLine(QPointF(11.4, 7.2), QPointF(13.8, 13.6))
    p.drawLine(QPointF(9.8, 11.6), QPointF(13.0, 11.6))


def _draw_write_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    # Sleek diagonal pencil/wand
    p.drawLine(QPointF(3.2, 12.8), QPointF(10.8, 5.2))
    p.drawLine(QPointF(9.4, 3.8), QPointF(12.2, 6.6))
    # Two micro sparkles top-left
    p.setPen(Qt.NoPen)
    p.setBrush(c)
    for cx, cy, r in ((4.5, 4.4, 2.0), (12.6, 11.4, 1.6)):
        path = QPainterPath()
        path.moveTo(cx, cy - r)
        path.lineTo(cx + r * 0.35, cy - r * 0.35)
        path.lineTo(cx + r, cy)
        path.lineTo(cx + r * 0.35, cy + r * 0.35)
        path.lineTo(cx, cy + r)
        path.lineTo(cx - r * 0.35, cy + r * 0.35)
        path.lineTo(cx - r, cy)
        path.lineTo(cx - r * 0.35, cy - r * 0.35)
        path.closeSubpath()
        p.drawPath(path)


def _draw_gear_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    cx, cy = s / 2.0, s / 2.0
    p.drawEllipse(QPointF(cx, cy), 2.3, 2.3)
    p.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
    for i in range(8):
        ang = i * (math.pi / 4.0)
        p.drawLine(
            QPointF(cx + math.cos(ang) * 5.0, cy + math.sin(ang) * 5.0),
            QPointF(cx + math.cos(ang) * 6.5, cy + math.sin(ang) * 6.5),
        )


def _draw_close_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.5, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    p.drawLine(QPointF(4.0, 4.0), QPointF(12.0, 12.0))
    p.drawLine(QPointF(12.0, 4.0), QPointF(4.0, 12.0))


def _draw_copy_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    p.drawRoundedRect(QRectF(5.5, 5.0, 7.5, 8.5), 1.4, 1.4)
    path = QPainterPath()
    path.moveTo(5.5, 10.8)
    path.lineTo(4.0, 10.8)
    path.quadTo(3.0, 10.8, 3.0, 9.8)
    path.lineTo(3.0, 3.5)
    path.quadTo(3.0, 2.5, 4.0, 2.5)
    path.lineTo(9.5, 2.5)
    path.quadTo(10.5, 2.5, 10.5, 3.5)
    path.lineTo(10.5, 5.0)
    p.drawPath(path)


def _draw_regen_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    rect = QRectF(3.0, 3.0, 10.0, 10.0)
    p.drawArc(rect, 35 * 16, 290 * 16)
    # Arrow head top-right
    p.drawLine(QPointF(11.6, 3.0), QPointF(12.3, 5.7))
    p.drawLine(QPointF(9.5, 5.4), QPointF(12.3, 5.7))


def _draw_replace_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    # Open right box + arrow entering
    path = QPainterPath()
    path.moveTo(6.2, 3.0)
    path.lineTo(11.8, 3.0)
    path.quadTo(13.0, 3.0, 13.0, 4.2)
    path.lineTo(13.0, 11.8)
    path.quadTo(13.0, 13.0, 11.8, 13.0)
    path.lineTo(6.2, 13.0)
    p.drawPath(path)
    p.drawLine(QPointF(2.5, 8.0), QPointF(9.6, 8.0))
    p.drawLine(QPointF(7.2, 5.6), QPointF(9.6, 8.0))
    p.drawLine(QPointF(7.2, 10.4), QPointF(9.6, 8.0))


def _draw_speaker_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
    p.setPen(pen)
    body = QPainterPath()
    body.moveTo(2.6, 6.2)
    body.lineTo(5.2, 6.2)
    body.lineTo(8.4, 3.4)
    body.lineTo(8.4, 12.6)
    body.lineTo(5.2, 9.8)
    body.lineTo(2.6, 9.8)
    body.closeSubpath()
    p.drawPath(body)
    p.drawArc(QRectF(8.2, 5.2, 3.4, 5.6), -55 * 16, 110 * 16)
    p.drawArc(QRectF(9.5, 3.6, 4.4, 8.8), -55 * 16, 110 * 16)


def _draw_star_icon(filled: bool):
    def _draw(p: QPainter, s: int, c: QColor) -> None:
        cx, cy = s / 2.0, s / 2.0 + 0.3
        outer_r, inner_r = 5.8, 2.5
        path = QPainterPath()
        for i in range(10):
            ang = -math.pi / 2.0 + i * (math.pi / 5.0)
            r = outer_r if i % 2 == 0 else inner_r
            pt = QPointF(cx + math.cos(ang) * r, cy + math.sin(ang) * r)
            if i == 0:
                path.moveTo(pt)
            else:
                path.lineTo(pt)
        path.closeSubpath()
        if filled:
            p.setPen(Qt.NoPen)
            p.setBrush(c)
        else:
            p.setPen(QPen(c, 1.3, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            p.setBrush(Qt.NoBrush)
        p.drawPath(path)

    return _draw


def _draw_diff_icon(p: QPainter, s: int, c: QColor) -> None:
    pen = QPen(c, 1.35, Qt.SolidLine, Qt.RoundCap)
    p.setPen(pen)
    # Plus on top-left
    p.drawLine(QPointF(3.0, 5.2), QPointF(7.6, 5.2))
    p.drawLine(QPointF(5.3, 2.9), QPointF(5.3, 7.5))
    # Minus on bottom-right
    p.drawLine(QPointF(8.4, 11.0), QPointF(13.0, 11.0))
    # Diagonal separator
    p.drawLine(QPointF(11.4, 3.4), QPointF(4.6, 12.6))


class _ChevronComboBox(QComboBox):
    """Neutral dark dropdown with crisp anti-aliased chevron."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        pen = QPen(QColor("#D0D3D9"), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin)
        p.setPen(pen)
        cx = self.width() - 14.0
        cy = self.height() / 2.0 + 0.5
        p.drawLine(QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.2))
        p.drawLine(QPointF(cx, cy + 2.2), QPointF(cx + 4.0, cy - 2.0))
        p.end()


class _DotSpinnerWidget(QWidget):
    """8-dot circular loading indicator centered inside the output box."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._step = 0
        self.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WA_TranslucentBackground, True)
        self.setFixedSize(36, 36)
        self._timer = QTimer(self)
        self._timer.setInterval(95)
        self._timer.timeout.connect(self._advance)

    def start(self) -> None:
        self._step = 0
        self.show()
        self.raise_()
        self._timer.start()
        self.update()

    def stop(self) -> None:
        self._timer.stop()
        self.hide()

    def _advance(self) -> None:
        self._step = (self._step + 1) % 8
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        cx, cy = self.width() / 2.0, self.height() / 2.0
        orbit = 9.5
        for i in range(8):
            ang = (i / 8.0) * 2.0 * math.pi - math.pi / 2.0
            dist = (self._step - i) % 8
            alpha = max(40, 240 - dist * 28)
            radius = 1.9 if dist <= 1 else 1.5
            p.setBrush(QColor(235, 237, 240, alpha))
            p.drawEllipse(
                QPointF(cx + math.cos(ang) * orbit, cy + math.sin(ang) * orbit),
                radius,
                radius,
            )
        p.end()


class _DotResizeGrip(QWidget):
    """Subtle bottom-right diagonal 6-dot resize handle."""

    def __init__(self, target: QWidget) -> None:
        super().__init__(target)
        self._target = target
        self._dragging = False
        self._start_pos = QPoint()
        self._start_size = QSize()
        self.setFixedSize(16, 16)
        self.setCursor(Qt.SizeFDiagCursor)

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(Qt.NoPen)
        p.setBrush(QColor("#6E7178"))
        # 3-2-1 diagonal dots in bottom-right corner
        coords = (
            (12, 4),
            (8, 8), (12, 8),
            (4, 12), (8, 12), (12, 12),
        )
        for x, y in coords:
            p.drawEllipse(QPointF(float(x), float(y)), 1.05, 1.05)
        p.end()

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            self._dragging = True
            self._start_pos = event.globalPos()
            self._start_size = self._target.size()
            event.accept()

    def mouseMoveEvent(self, event) -> None:
        if self._dragging:
            delta = event.globalPos() - self._start_pos
            new_w = max(self._target.minimumWidth(), self._start_size.width() + delta.x())
            new_h = max(self._target.minimumHeight(), self._start_size.height() + delta.y())
            self._target.resize(new_w, new_h)
            event.accept()

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            self._dragging = False
            if hasattr(self._target, "size_changed"):
                self._target.size_changed.emit(self._target.width(), self._target.height())
            event.accept()
