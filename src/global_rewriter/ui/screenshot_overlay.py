"""Freeze the physical virtual desktop and select a rectangle without writing an image."""

from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes
from dataclasses import dataclass

from PyQt5.QtCore import QPoint, QPointF, QRect, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QFontMetrics, QImage, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QWidget

from global_rewriter.i18n import language_events, tr
from global_rewriter.ocr_engine import OcrError, image_to_png
from global_rewriter.ui.theme import DARK_PALETTE
from global_rewriter.win32_dpi import HWND_TOPMOST, SWP_NOACTIVATE, user32
from global_rewriter.win32_input import get_cursor_physical_pos

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000
MIN_SELECTION_SIZE = 8

_CORNER_HANDLES = ("nw", "ne", "sw", "se")
_EDGE_HANDLES = ("n", "s", "w", "e")
_ALL_HANDLES = _CORNER_HANDLES + _EDGE_HANDLES
_HANDLE_CURSORS = {
    "nw": Qt.SizeFDiagCursor,
    "se": Qt.SizeFDiagCursor,
    "ne": Qt.SizeBDiagCursor,
    "sw": Qt.SizeBDiagCursor,
    "n": Qt.SizeVerCursor,
    "s": Qt.SizeVerCursor,
    "w": Qt.SizeHorCursor,
    "e": Qt.SizeHorCursor,
}


@dataclass(frozen=True)
class ToolbarButton:
    action: str
    rect: QRect
    label: str
    primary: bool = False


def physical_screen(logical: QRect, scale: float) -> QRect:
    """On Windows Qt scales screen sizes but keeps the native monitor origins."""
    return QRect(logical.x(), logical.y(), round(logical.width() * scale), round(logical.height() * scale))


def selection_rect(bounds: QRect, start: QPoint, end: QPoint) -> QRect:
    """Half-open physical pixel bounds, independent of Qt's per-monitor logical gaps."""
    left, right = sorted((start.x(), end.x()))
    top, bottom = sorted((start.y(), end.y()))
    return QRect(left, top, right - left, bottom - top).intersected(bounds)


def adjust_selection_rect(
    bounds: QRect,
    rect: QRect,
    mode: str,
    delta: QPoint,
    min_size: int = MIN_SELECTION_SIZE,
) -> QRect:
    """Resize or move a selection rectangle while clamping to virtual desktop bounds."""
    if bounds.width() < min_size or bounds.height() < min_size:
        return QRect()
    left, top = rect.left(), rect.top()
    right, bottom = left + rect.width(), top + rect.height()
    b_left, b_top = bounds.left(), bounds.top()
    b_right, b_bottom = b_left + bounds.width(), b_top + bounds.height()
    dx, dy = delta.x(), delta.y()

    if mode == "move":
        width, height = right - left, bottom - top
        new_left = max(b_left, min(left + dx, b_right - width))
        new_top = max(b_top, min(top + dy, b_bottom - height))
        return QRect(new_left, new_top, width, height)

    if "w" in mode:
        left = max(b_left, min(left + dx, right - min_size))
    if "e" in mode:
        right = min(b_right, max(right + dx, left + min_size))
    if "n" in mode:
        top = max(b_top, min(top + dy, bottom - min_size))
    if "s" in mode:
        bottom = min(b_bottom, max(bottom + dy, top + min_size))
    return QRect(left, top, right - left, bottom - top)


def handle_centers(rect: QRect) -> dict[str, QPoint]:
    """Return physical pixel centers for the 4 corner and 4 edge midpoint handles."""
    left, top = rect.left(), rect.top()
    right, bottom = left + rect.width(), top + rect.height()
    cx, cy = left + rect.width() // 2, top + rect.height() // 2
    return {
        "nw": QPoint(left, top),
        "n": QPoint(cx, top),
        "ne": QPoint(right, top),
        "e": QPoint(right, cy),
        "se": QPoint(right, bottom),
        "s": QPoint(cx, bottom),
        "sw": QPoint(left, bottom),
        "w": QPoint(left, cy),
    }


def crop_selection(image: QImage, bounds: QRect, selection: QRect) -> QImage:
    rect = bounds.intersected(selection)
    if rect.width() < MIN_SELECTION_SIZE or rect.height() < MIN_SELECTION_SIZE:
        return QImage()
    return image.copy(rect.translated(-bounds.topLeft()))


def _bitblt(bounds: QRect) -> QImage:
    return _read_pixels(bounds, user32, ctypes.windll.gdi32)


def _read_pixels(bounds: QRect, user, gdi) -> QImage:
    """Read top-down BGRX pixels into Qt-owned memory and release every GDI handle."""
    handle, integer = wintypes.HANDLE, ctypes.c_int
    user.GetDC.argtypes, user.GetDC.restype = [handle], handle
    user.ReleaseDC.argtypes = [handle, handle]
    gdi.CreateCompatibleDC.argtypes, gdi.CreateCompatibleDC.restype = [handle], handle
    gdi.CreateCompatibleBitmap.argtypes, gdi.CreateCompatibleBitmap.restype = [handle, integer, integer], handle
    gdi.SelectObject.argtypes, gdi.SelectObject.restype = [handle, handle], handle
    gdi.DeleteDC.argtypes = gdi.DeleteObject.argtypes = [handle]
    gdi.BitBlt.argtypes = [handle, integer, integer, integer, integer, handle, integer, integer, wintypes.DWORD]
    gdi.GetDIBits.argtypes = [handle, handle, integer, integer, ctypes.c_void_p, ctypes.c_void_p, integer]

    x, y, width, height = bounds.getRect()
    result = QImage(width, height, QImage.Format_RGB32)
    if result.isNull():
        raise OSError("Invalid desktop dimensions")
    dc = user.GetDC(None)
    memory = bitmap = None
    try:
        memory = gdi.CreateCompatibleDC(dc) if dc else None
        bitmap = gdi.CreateCompatibleBitmap(dc, width, height) if memory else None
        previous = gdi.SelectObject(memory, bitmap) if bitmap else None
        if not previous:
            raise OSError("Desktop capture unavailable")
        try:
            if not gdi.BitBlt(memory, 0, 0, width, height, dc, x, y, SRCCOPY | CAPTUREBLT):
                raise OSError("Desktop copy failed")
        finally:
            gdi.SelectObject(memory, previous)
        # BITMAPINFOHEADER with negative height for row zero at the top.
        header = ctypes.create_string_buffer(struct.pack("<IiiHH", 40, width, -height, 1, 32), 44)
        if gdi.GetDIBits(memory, bitmap, 0, height, int(result.bits()), header, 0) != height:
            raise OSError("Incomplete desktop copy")
        return result
    finally:
        if bitmap:
            gdi.DeleteObject(bitmap)
        if memory:
            gdi.DeleteDC(memory)
        if dc:
            user.ReleaseDC(None, dc)


def capture_desktop() -> tuple[QImage, QRect]:
    bounds = QRect(*(user32.GetSystemMetrics(key) for key in (
        SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN
    )))
    return _bitblt(bounds), bounds


def _place_overlay(hwnd: int, bounds: QRect) -> None:
    if not user32.SetWindowPos(hwnd, HWND_TOPMOST, *bounds.getRect(), SWP_NOACTIVATE):
        raise OSError("Cannot position capture surface")


def _toolbar_font(scale: float, *, primary: bool = False) -> QFont:
    font = QFont("Microsoft YaHei UI")
    font.setPixelSize(max(11, round(12.5 * scale)))
    font.setWeight(QFont.DemiBold if primary else QFont.Normal)
    font.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
    return font


def _draw_action_icon(painter: QPainter, action: str, rect: QRectF, color: QColor) -> None:
    painter.save()
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.translate(rect.topLeft())
    painter.scale(rect.width() / 16.0, rect.height() / 16.0)
    painter.setBrush(Qt.NoBrush)
    if action == "translate":
        painter.setPen(QPen(color, 1.85, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        path = QPainterPath()
        path.moveTo(2.8, 8.4)
        path.lineTo(6.4, 12.0)
        path.lineTo(13.2, 4.5)
        painter.drawPath(path)
    elif action == "copy_only":
        painter.setPen(QPen(color, 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawRoundedRect(QRectF(2.5, 5.2, 7.6, 8.4), 1.5, 1.5)
        back = QPainterPath()
        back.moveTo(5.6, 5.2)
        back.lineTo(5.6, 3.4)
        back.quadTo(5.6, 2.2, 6.8, 2.2)
        back.lineTo(12.2, 2.2)
        back.quadTo(13.4, 2.2, 13.4, 3.4)
        back.lineTo(13.4, 9.6)
        back.quadTo(13.4, 10.8, 12.2, 10.8)
        back.lineTo(10.1, 10.8)
        painter.drawPath(back)
    elif action == "vision":
        painter.setPen(QPen(color, 1.45, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        eye = QPainterPath()
        eye.moveTo(1.6, 8.0)
        eye.quadTo(8.0, 2.6, 14.4, 8.0)
        eye.quadTo(8.0, 13.4, 1.6, 8.0)
        painter.drawPath(eye)
        painter.setBrush(color)
        painter.setPen(Qt.NoPen)
        painter.drawEllipse(QPointF(8.0, 8.0), 2.1, 2.1)
    elif action == "cancel":
        painter.setPen(QPen(color, 1.75, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        painter.drawLine(QPointF(4.2, 4.2), QPointF(11.8, 11.8))
        painter.drawLine(QPointF(11.8, 4.2), QPointF(4.2, 11.8))
    painter.restore()


class ScreenshotOverlay(QWidget):
    captured = pyqtSignal(bytes, int, int, str)
    cancelled = pyqtSignal()
    failed = pyqtSignal()

    def __init__(self, image: QImage, bounds: QRect) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setMouseTracking(True)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._image = image
        self._bounds = bounds
        self._state = "idle"
        self._cursor_pos: QPoint | None = None
        self._drag_origin: QPoint | None = None
        self._selection = QRect()
        self._drag_mode: str | None = None
        self._drag_start_pos: QPoint | None = None
        self._drag_start_rect = QRect()
        self._hover_target: str | None = None
        self._pressed_action: str | None = None
        language_events.changed.connect(self.update)

    @property
    def state(self) -> str:
        return self._state

    @property
    def selection(self) -> QRect:
        return QRect(self._selection)

    @property
    def cursor_pos(self) -> QPoint | None:
        return QPoint(self._cursor_pos) if self._cursor_pos is not None else None

    def present(self) -> None:
        # One HWND, one backing-store ratio. Native coordinates span the complete
        # virtual desktop, including positions left of or above the primary display.
        self._cursor_pos = QPoint(*get_cursor_physical_pos())
        offscreen = self.testAttribute(Qt.WA_DontShowOnScreen)
        if not offscreen:
            _place_overlay(int(self.winId()), self._bounds)
        self.show()
        if not offscreen:
            _place_overlay(int(self.winId()), self._bounds)
            self.raise_()
            self.activateWindow()
        self.setFocus()

    def release(self) -> None:
        self._image = QImage()
        self._state = "idle"
        self._cursor_pos = None
        self._drag_origin = None
        self._selection = QRect()
        self._drag_mode = None
        self._drag_start_pos = None
        self._drag_start_rect = QRect()
        self._hover_target = None
        self._pressed_action = None
        self.hide()
        self.deleteLater()

    def cancel(self) -> None:
        if not self._image.isNull():
            self.release()
            self.cancelled.emit()

    def _confirm(self, action: str) -> None:
        if self._state != "adjusting" or self._image.isNull():
            return
        rect = QRect(self._selection)
        cropped = crop_selection(self._image, self._bounds, rect)
        if cropped.isNull():
            self._state = "idle"
            self._selection = QRect()
            self._hover_target = None
            self.setCursor(Qt.CrossCursor)
            self.update()
            return
        self.release()
        try:
            png = image_to_png(cropped)
        except OcrError:
            self.failed.emit()
            return
        self.captured.emit(png, rect.left(), rect.bottom() + 1, action)

    def _monitor_areas(self) -> list[tuple[QRect, float]]:
        screens = [
            (physical_screen(screen.geometry(), float(screen.devicePixelRatio())), float(screen.devicePixelRatio()))
            for screen in QApplication.screens()
        ]
        tolerance = self._bounds.adjusted(-2, -2, 2, 2)
        if screens and all(tolerance.contains(area) for area, _ in screens):
            return [(area.intersected(self._bounds), scale) for area, scale in screens if area.intersects(self._bounds)]
        return [(self._bounds, float(self.devicePixelRatioF() or 1.0))]

    def _monitor_for_rect(self, rect: QRect) -> tuple[QRect, float]:
        monitors = self._monitor_areas()
        center = rect.center()
        for area, scale in monitors:
            if area.contains(center):
                return area, scale
        best = max(
            monitors,
            key=lambda item: (
                item[0].intersected(rect).width() * item[0].intersected(rect).height()
                if item[0].intersects(rect)
                else -1
            ),
        )
        return best

    def toolbar_layout(self) -> tuple[QRect, tuple[ToolbarButton, ...], float, int]:
        """Compute floating toolbar geometry in physical desktop coordinates."""
        if self._state != "adjusting" or self._selection.isEmpty():
            return QRect(), (), 1.0, 0
        screen_rect, scale = self._monitor_for_rect(self._selection)
        pad_x = round(6 * scale)
        pad_y = round(5 * scale)
        btn_h = round(30 * scale)
        gap = round(4 * scale)
        icon_sz = round(14 * scale)
        icon_gap = round(5 * scale)
        btn_px = round(10 * scale)
        div_pad = round(5 * scale)

        specs = (
            ("translate", tr("capture_translate"), True),
            ("copy_only", tr("capture_copy_only"), False),
            ("vision", tr("capture_vision"), False),
            ("cancel", "", False),
        )
        widths: list[int] = []
        for action, label, primary in specs:
            if action == "cancel":
                widths.append(btn_h)
            else:
                metrics = QFontMetrics(_toolbar_font(scale, primary=primary))
                widths.append(btn_px + icon_sz + icon_gap + metrics.horizontalAdvance(label) + btn_px)

        bar_w = pad_x * 2 + sum(widths) + gap * 2 + div_pad * 2 + 1
        bar_h = pad_y * 2 + btn_h
        margin = round(8 * scale)

        sel_left = self._selection.left()
        sel_top = self._selection.top()
        sel_right = sel_left + self._selection.width()
        sel_bottom = sel_top + self._selection.height()
        scr_left = screen_rect.left()
        scr_top = screen_rect.top()
        scr_right = scr_left + screen_rect.width()
        scr_bottom = scr_top + screen_rect.height()

        x = sel_right - bar_w
        max_x = scr_right - bar_w - margin
        if max_x >= scr_left + margin:
            x = max(scr_left + margin, min(x, max_x))
        else:
            x = scr_left

        below_y = sel_bottom + margin
        above_y = sel_top - bar_h - margin
        if below_y + bar_h <= scr_bottom - margin:
            y = below_y
        elif above_y >= scr_top + margin:
            y = above_y
        else:
            inside_y = sel_bottom - bar_h - margin
            y = max(scr_top + margin, min(inside_y, scr_bottom - bar_h - margin))

        bar_rect = QRect(x, y, bar_w, bar_h)
        buttons: list[ToolbarButton] = []
        cursor_x = x + pad_x
        divider_x = 0
        for index, ((action, label, primary), width) in enumerate(zip(specs, widths, strict=True)):
            if action == "cancel":
                divider_x = cursor_x + div_pad
                cursor_x = divider_x + 1 + div_pad
            btn_rect = QRect(cursor_x, y + pad_y, width, btn_h)
            buttons.append(ToolbarButton(action=action, rect=btn_rect, label=label, primary=primary))
            cursor_x += width
            if index < 2:
                cursor_x += gap
        return bar_rect, tuple(buttons), scale, divider_x

    def _hit_toolbar(self, pos: QPoint) -> ToolbarButton | None:
        bar_rect, buttons, _, _ = self.toolbar_layout()
        if bar_rect.isEmpty() or not bar_rect.contains(pos):
            return None
        for button in buttons:
            if button.rect.contains(pos):
                return button
        return None

    def _hit_handle(self, pos: QPoint) -> str | None:
        if self._state != "adjusting" or self._selection.isEmpty():
            return None
        _, scale = self._monitor_for_rect(self._selection)
        radius = max(7, round(7 * scale))
        centers = handle_centers(self._selection)
        for name in _ALL_HANDLES:
            center = centers[name]
            if abs(pos.x() - center.x()) <= radius and abs(pos.y() - center.y()) <= radius:
                return name
        return None

    def _hit_target(self, pos: QPoint) -> str | None:
        if self._state != "adjusting":
            return None
        button = self._hit_toolbar(pos)
        if button is not None:
            return f"btn:{button.action}"
        handle = self._hit_handle(pos)
        if handle is not None:
            return handle
        if self._selection.contains(pos):
            return "move"
        return None

    def _update_cursor(self, target: str | None = None) -> None:
        if self._state != "adjusting":
            self.setCursor(Qt.CrossCursor)
        elif target is not None and target.startswith("btn:"):
            self.setCursor(Qt.PointingHandCursor)
        elif target in _HANDLE_CURSORS:
            self.setCursor(_HANDLE_CURSORS[target])
        elif target == "move":
            self.setCursor(Qt.SizeAllCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def closeEvent(self, event) -> None:
        self.cancel()
        event.accept()

    def keyPressEvent(self, event) -> None:
        key = event.key()
        if key == Qt.Key_Escape:
            self.cancel()
            return
        if self._state == "adjusting":
            if key in (Qt.Key_Return, Qt.Key_Enter):
                self._confirm("translate")
                return
            if key == Qt.Key_C:
                self._confirm("copy_only")
                return
            if key == Qt.Key_V:
                self._confirm("vision")
                return
        super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if self._image.isNull():
            return
        if event.button() == Qt.RightButton:
            self.cancel()
            return
        if event.button() != Qt.LeftButton:
            return
        pos = QPoint(*get_cursor_physical_pos())
        self._cursor_pos = pos
        if self._state == "idle":
            self._state = "dragging"
            self._drag_origin = pos
            self._selection = QRect()
            self._hover_target = None
            self.setCursor(Qt.CrossCursor)
            self.update()
            return
        if self._state == "adjusting":
            button = self._hit_toolbar(pos)
            if button is not None:
                self._pressed_action = button.action
                self._hover_target = f"btn:{button.action}"
                self._drag_mode = None
                self._update_cursor(self._hover_target)
                self.update()
                return
            handle = self._hit_handle(pos)
            if handle is not None:
                self._drag_mode = handle
                self._drag_start_pos = pos
                self._drag_start_rect = QRect(self._selection)
                self._hover_target = handle
                self._update_cursor(handle)
                self.update()
                return
            if self._selection.contains(pos):
                self._drag_mode = "move"
                self._drag_start_pos = pos
                self._drag_start_rect = QRect(self._selection)
                self._hover_target = "move"
                self._update_cursor("move")
                self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._image.isNull():
            return
        pos = QPoint(*get_cursor_physical_pos())
        self._cursor_pos = pos
        if self._state == "dragging" and self._drag_origin is not None:
            self._selection = selection_rect(self._bounds, self._drag_origin, pos)
            self.update()
            return
        if self._state == "adjusting":
            if self._drag_mode is not None and self._drag_start_pos is not None:
                self._selection = adjust_selection_rect(
                    self._bounds, self._drag_start_rect, self._drag_mode, pos - self._drag_start_pos
                )
                self._hover_target = self._drag_mode
                self.update()
                return
            target = self._hit_target(pos)
            self._hover_target = target
            self._update_cursor(target)
            self.update()
            return
        self.setCursor(Qt.CrossCursor)
        self.update()

    def mouseReleaseEvent(self, event) -> None:
        if self._image.isNull() or event.button() != Qt.LeftButton:
            return
        pos = QPoint(*get_cursor_physical_pos())
        self._cursor_pos = pos
        if self._state == "dragging" and self._drag_origin is not None:
            rect = selection_rect(self._bounds, self._drag_origin, pos)
            self._drag_origin = None
            if rect.width() < MIN_SELECTION_SIZE or rect.height() < MIN_SELECTION_SIZE:
                self._state = "idle"
                self._selection = QRect()
                self._hover_target = None
                self.setCursor(Qt.CrossCursor)
                self.update()
                return
            self._state = "adjusting"
            self._selection = rect
            target = self._hit_target(pos)
            self._hover_target = target
            self._update_cursor(target)
            self.update()
            return
        if self._state == "adjusting":
            if self._pressed_action is not None:
                action = self._pressed_action
                self._pressed_action = None
                button = self._hit_toolbar(pos)
                if button is not None and button.action == action:
                    if action == "cancel":
                        self.cancel()
                    else:
                        self._confirm(action)
                    return
                self._hover_target = self._hit_target(pos)
                self._update_cursor(self._hover_target)
                self.update()
                return
            if self._drag_mode is not None:
                if self._drag_start_pos is not None:
                    self._selection = adjust_selection_rect(
                        self._bounds, self._drag_start_rect, self._drag_mode, pos - self._drag_start_pos
                    )
                self._drag_mode = None
                self._drag_start_pos = None
                target = self._hit_target(pos)
                self._hover_target = target
                self._update_cursor(target)
                self.update()

    def mouseDoubleClickEvent(self, event) -> None:
        if self._image.isNull() or event.button() != Qt.LeftButton or self._state != "adjusting":
            return
        pos = QPoint(*get_cursor_physical_pos())
        self._cursor_pos = pos
        if self._hit_toolbar(pos) is None and self._selection.contains(pos):
            self._confirm("translate")

    def paintEvent(self, event) -> None:
        if self._image.isNull():
            return
        painter = QPainter(self)
        # Cancel Qt's implicit DPR so one source pixel occupies one native pixel.
        ratio = self.devicePixelRatioF() or 1.0
        painter.scale(1 / ratio, 1 / ratio)
        painter.drawImage(0, 0, self._image)
        painter.fillRect(self._image.rect(), QColor(8, 14, 28, 132))
        painter.setRenderHint(QPainter.TextAntialiasing, True)

        origin = self._bounds.topLeft()
        p = DARK_PALETTE

        def draw_badge(
            text: str,
            area: QRect,
            scale: float,
            anchor: QPoint | None = None,
            avoid: QRect | None = None,
        ) -> None:
            font = QFont("Microsoft YaHei UI")
            font.setPixelSize(max(11, round(13 * scale)))
            font.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
            painter.setFont(font)
            width = painter.fontMetrics().horizontalAdvance(text) + round(24 * scale)
            height = round(30 * scale) if anchor else round(34 * scale)
            pad = round(8 * scale)
            x = anchor.x() if anchor else area.center().x() - width // 2
            y = anchor.y() - height - pad if anchor else area.top() + round(22 * scale)
            if y < area.top() + pad:
                y = (anchor.y() + pad) if anchor else (area.top() + pad)
            min_x = area.left() + pad
            max_x = area.left() + area.width() - width - pad
            clamped_x = max(min_x, min(x, max_x)) if max_x >= min_x else area.left()
            box = QRect(clamped_x, y, width, height)
            if anchor and avoid is not None and not avoid.isEmpty() and box.intersects(avoid):
                box.moveTop(min(anchor.y() + pad, area.top() + area.height() - height - pad))
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            painter.setPen(QPen(QColor(p.border_default), max(1.0, scale * 0.9)))
            painter.setBrush(QColor(24, 28, 38, 240))
            painter.drawRoundedRect(QRectF(box), 8 * scale, 8 * scale)
            painter.setPen(QColor(p.text_primary))
            painter.drawText(box, Qt.AlignCenter, text)
            painter.restore()

        if self._state == "idle" or self._selection.isEmpty():
            if self._cursor_pos is not None and self._bounds.contains(self._cursor_pos):
                local = self._cursor_pos - origin
                painter.save()
                painter.setRenderHint(QPainter.Antialiasing, False)
                painter.setPen(QPen(QColor(226, 232, 240, 128), 1))
                painter.drawLine(0, local.y(), self._image.width(), local.y())
                painter.drawLine(local.x(), 0, local.x(), self._image.height())
                painter.restore()
            for area, scale in self._monitor_areas():
                draw_badge(tr("ocr_drag"), area.translated(-origin), scale)
            painter.end()
            return

        rect = self._selection.translated(-origin)
        monitor_area, scale = self._monitor_for_rect(self._selection)
        local_monitor = monitor_area.translated(-origin)

        painter.drawImage(rect, self._image, rect)
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing, False)
        painter.setPen(QPen(QColor(p.accent_border), 2))
        painter.setBrush(Qt.NoBrush)
        painter.drawRect(rect.adjusted(1, 1, -1, -1))
        painter.restore()

        bar_rect = QRect()
        buttons: tuple[ToolbarButton, ...] = ()
        divider_x = 0
        if self._state == "adjusting":
            bar_rect, buttons, scale, divider_x = self.toolbar_layout()

        local_bar = bar_rect.translated(-origin) if not bar_rect.isEmpty() else QRect()
        draw_badge(f"{rect.width()} × {rect.height()}", local_monitor, scale, rect.topLeft(), avoid=local_bar)

        if self._state == "adjusting":
            painter.save()
            painter.setRenderHint(QPainter.Antialiasing, True)
            handle_size = max(7.0, 8.0 * scale)
            for name, center in handle_centers(rect).items():
                active = self._hover_target == name or self._drag_mode == name
                size = handle_size + (2.0 * scale if active else 0.0)
                box = QRectF(center.x() - size / 2.0, center.y() - size / 2.0, size, size)
                painter.setBrush(QColor("#FFFFFF"))
                painter.setPen(QPen(QColor(p.accent_hover if active else p.accent_border), max(1.5, 1.8 * scale)))
                painter.drawRoundedRect(box, 2.0 * scale, 2.0 * scale)

            if not local_bar.isEmpty():
                shadow = QRectF(local_bar).adjusted(-1, 2 * scale, 1, 4 * scale)
                painter.setPen(Qt.NoPen)
                painter.setBrush(QColor(0, 0, 0, 72))
                painter.drawRoundedRect(shadow, 10 * scale, 10 * scale)
                painter.setPen(QPen(QColor(p.border_default), max(1.0, scale)))
                painter.setBrush(QColor(28, 30, 36, 246))
                painter.drawRoundedRect(QRectF(local_bar), 9 * scale, 9 * scale)

                if divider_x:
                    dx = divider_x - origin.x()
                    painter.setPen(QPen(QColor(p.border_subtle), max(1.0, scale * 0.9)))
                    painter.drawLine(
                        QPointF(dx, local_bar.top() + 8 * scale),
                        QPointF(dx, local_bar.bottom() - 8 * scale),
                    )

                icon_sz = round(14 * scale)
                icon_gap = round(5 * scale)
                btn_px = round(10 * scale)
                for button in buttons:
                    btn_rect = button.rect.translated(-origin)
                    hovered = self._hover_target == f"btn:{button.action}"
                    pressed = self._pressed_action == button.action and hovered
                    if button.primary:
                        bg = QColor(p.accent_pressed if pressed else p.accent_hover if hovered else p.accent)
                        fg = QColor(p.text_on_accent)
                    elif button.action == "cancel":
                        bg = (
                            QColor(p.danger_hover if pressed else p.danger_bg)
                            if (hovered or pressed)
                            else Qt.transparent
                        )
                        fg = QColor(p.danger if (hovered or pressed) else p.text_secondary)
                    else:
                        bg = (
                            QColor(p.bg_pressed if pressed else p.bg_hover)
                            if (hovered or pressed)
                            else Qt.transparent
                        )
                        fg = QColor(p.text_primary)

                    painter.setPen(Qt.NoPen)
                    painter.setBrush(bg)
                    painter.drawRoundedRect(QRectF(btn_rect), 6 * scale, 6 * scale)

                    if button.action == "cancel":
                        icon_rect = QRectF(
                            btn_rect.center().x() - icon_sz / 2.0,
                            btn_rect.center().y() - icon_sz / 2.0,
                            icon_sz,
                            icon_sz,
                        )
                        _draw_action_icon(painter, "cancel", icon_rect, fg)
                    else:
                        icon_rect = QRectF(
                            btn_rect.left() + btn_px,
                            btn_rect.top() + (btn_rect.height() - icon_sz) / 2.0,
                            icon_sz,
                            icon_sz,
                        )
                        _draw_action_icon(painter, button.action, icon_rect, fg)
                        painter.setFont(_toolbar_font(scale, primary=button.primary))
                        painter.setPen(fg)
                        text_left = round(icon_rect.right()) + icon_gap
                        text_rect = QRect(
                            text_left,
                            btn_rect.top(),
                            (btn_rect.left() + btn_rect.width()) - text_left,
                            btn_rect.height(),
                        )
                        painter.drawText(text_rect, Qt.AlignVCenter | Qt.AlignLeft, button.label)
            painter.restore()
        painter.end()
