"""Freeze the physical virtual desktop and select a rectangle without writing an image."""

from __future__ import annotations

import ctypes
import struct
from ctypes import wintypes

from PyQt5.QtCore import QPoint, QRect, QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QImage, QPainter, QPen
from PyQt5.QtWidgets import QApplication, QWidget

from global_rewriter.i18n import language_events, tr
from global_rewriter.ocr_engine import OcrError, image_to_png
from global_rewriter.win32_dpi import HWND_TOPMOST, SWP_NOACTIVATE, user32
from global_rewriter.win32_input import get_cursor_physical_pos

SM_XVIRTUALSCREEN, SM_YVIRTUALSCREEN, SM_CXVIRTUALSCREEN, SM_CYVIRTUALSCREEN = 76, 77, 78, 79
SRCCOPY = 0x00CC0020
CAPTUREBLT = 0x40000000


def physical_screen(logical: QRect, scale: float) -> QRect:
    """On Windows Qt scales screen sizes but keeps the native monitor origins."""
    return QRect(logical.x(), logical.y(), round(logical.width() * scale), round(logical.height() * scale))


def selection_rect(bounds: QRect, start: QPoint, end: QPoint) -> QRect:
    """Half-open physical pixel bounds, independent of Qt's per-monitor logical gaps."""
    left, right = sorted((start.x(), end.x()))
    top, bottom = sorted((start.y(), end.y()))
    return QRect(left, top, right - left, bottom - top).intersected(bounds)


def crop_selection(image: QImage, bounds: QRect, selection: QRect) -> QImage:
    rect = bounds.intersected(selection)
    if rect.width() < 8 or rect.height() < 8:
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


class ScreenshotOverlay(QWidget):
    captured = pyqtSignal(bytes, int, int)
    cancelled = pyqtSignal()
    failed = pyqtSignal()

    def __init__(self, image: QImage, bounds: QRect) -> None:
        super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        self.setAttribute(Qt.WA_OpaquePaintEvent)
        self.setCursor(Qt.CrossCursor)
        self.setFocusPolicy(Qt.StrongFocus)
        self._image = image
        self._bounds = bounds
        self._start: QPoint | None = None
        self._selection = QRect()
        language_events.changed.connect(self.update)

    def present(self) -> None:
        # One HWND, one backing-store ratio. Native coordinates span the complete
        # virtual desktop, including positions left of or above the primary display.
        _place_overlay(int(self.winId()), self._bounds)
        self.show()
        _place_overlay(int(self.winId()), self._bounds)
        self.raise_()
        self.activateWindow()
        self.setFocus()

    def release(self) -> None:
        self._image = QImage()
        self._start = None
        self.hide()
        self.deleteLater()

    def cancel(self) -> None:
        if not self._image.isNull():
            self.release()
            self.cancelled.emit()

    def closeEvent(self, event) -> None:
        self.cancel()
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_Escape:
            self.cancel()
        else:
            super().keyPressEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.RightButton:
            self.cancel()
        elif event.button() == Qt.LeftButton:
            self._start = QPoint(*get_cursor_physical_pos())
            self._selection = QRect()
            self.update()

    def mouseMoveEvent(self, event) -> None:
        if self._start is not None:
            self._selection = selection_rect(self._bounds, self._start, QPoint(*get_cursor_physical_pos()))
            self.update()

    def mouseReleaseEvent(self, event) -> None:
        if event.button() != Qt.LeftButton or self._start is None:
            return
        rect = selection_rect(self._bounds, self._start, QPoint(*get_cursor_physical_pos()))
        self._start = None
        self._selection = QRect()
        cropped = crop_selection(self._image, self._bounds, rect)
        if cropped.isNull():
            self.update()
            return
        self.release()
        try:
            png = image_to_png(cropped)
        except OcrError:
            self.failed.emit()
            return
        self.captured.emit(png, rect.left(), rect.bottom() + 1)

    def paintEvent(self, event) -> None:
        if self._image.isNull():
            return
        painter = QPainter(self)
        # Cancel Qt's implicit DPR so one source pixel occupies one native pixel.
        ratio = self.devicePixelRatioF()
        painter.scale(1 / ratio, 1 / ratio)
        painter.drawImage(0, 0, self._image)
        painter.fillRect(self._image.rect(), QColor(8, 14, 28, 124))
        painter.setRenderHint(QPainter.TextAntialiasing)

        def badge(text: str, area: QRect, scale: float, anchor: QPoint | None = None) -> None:
            font = painter.font()
            font.setPixelSize(round(13 * scale))
            painter.setFont(font)
            width = painter.fontMetrics().horizontalAdvance(text) + round(28 * scale)
            height = round(34 * scale)
            x = anchor.x() if anchor else area.center().x() - width // 2
            y = anchor.y() - height - 8 if anchor else area.top() + round(22 * scale)
            if y < area.top():
                y = area.top() + 8
            box = QRect(max(area.left(), min(x, area.right() - width)), y, width, height)
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(24, 28, 38, 240))
            painter.drawRoundedRect(QRectF(box), 8 * scale, 8 * scale)
            painter.setPen(Qt.white)
            painter.drawText(box, Qt.AlignCenter, text)

        origin = self._bounds.topLeft()
        if self._selection.isEmpty():
            for screen in QApplication.screens():
                scale = screen.devicePixelRatio()
                area = physical_screen(screen.geometry(), scale).translated(-origin)
                badge(tr("ocr_drag"), area, scale)
        else:
            rect = self._selection.translated(-origin)
            painter.drawImage(rect, self._image, rect)
            painter.setPen(QPen(QColor("#3B82F6"), 2))
            painter.setBrush(Qt.NoBrush)
            painter.drawRect(rect.adjusted(1, 1, -1, -1))
            badge(f"{rect.width()} × {rect.height()}", self._image.rect(), ratio, rect.topLeft())
        painter.end()
