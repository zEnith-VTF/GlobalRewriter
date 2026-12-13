"""DeepL-inspired neutral dark draggable & resizable Translate/Write popup window."""

from __future__ import annotations

import ctypes
import html
import math
import re
from ctypes import wintypes

from PyQt5.QtCore import QSignalBlocker, QPoint, QPointF, QRectF, QSize, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QColor, QFont, QIcon, QKeySequence, QPainter, QPainterPath, QPen, QPixmap
from PyQt5.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QShortcut,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from global_rewriter.i18n import Message, language_events, render, tr
from global_rewriter.language import target_id, target_label
from global_rewriter.diff_view import render_inline_diff_html
from global_rewriter.prompts import WRITE_TONES
from global_rewriter.win32_dpi import (
    apply_win11_dark_rounded,
    compute_clamped_physical_pos,
    get_monitor_metrics,
    set_window_physical_position,
)

user32 = ctypes.windll.user32
_RECT = wintypes.RECT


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
    # Open right box + arrow entering (matches DeepL's Replace icon!)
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
    """DeepL-style neutral dark dropdown with crisp anti-aliased chevron."""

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
    """DeepL-style 8-dot circular loading indicator centered inside the output box."""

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
    """Subtle bottom-right diagonal 6-dot resize handle (matches DeepL popup corner)."""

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


_HEADWORD_IPA_RE = re.compile(r"^([A-Za-z][A-Za-z'’\-]{0,34})\s+(.+)$")
_POS_LINE_RE = re.compile(r"^([a-zA-Z]{1,6}\.)\s*(.+)$")
_EXAMPLE_PREFIX_RE = re.compile(r"^(例[：:]|e\.g\.[：:]?)\s*(.*)$", re.IGNORECASE)


def format_output_html(raw_text: str, is_word_lookup: bool = False) -> str:
    """Format plain LLM output into clean, high-legibility dark-mode HTML.

    In dictionary word-lookup mode, highlights the headword (21px bold) and core Chinese
    definitions (17px bright medium) while keeping phonetics and examples understated.
    In regular translation/writing mode, renders crisp 15px body text with airy line height.
    """
    font_stack = "'Segoe UI', 'Microsoft YaHei UI', sans-serif"
    if not raw_text:
        return ""

    if not is_word_lookup:
        safe = html.escape(raw_text).replace("\r\n", "\n").replace("\r", "\n")
        paragraphs = safe.split("\n")
        body = "<br/>".join(paragraphs)
        return (
            f'<div style="font-family: {font_stack}; font-size: 15px; '
            f'line-height: 145%; color: #F4F5F7;">{body}</div>'
        )

    lines = raw_text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    blocks: list[str] = []
    in_examples = False
    headword_done = False

    for raw_line in lines:
        stripped = raw_line.strip()
        if not stripped:
            continue

        # 1. Headword + phonetics on one clean baseline (saves vertical space so examples fit without scrolling!)
        if not headword_done:
            headword_done = True
            m_hw = _HEADWORD_IPA_RE.match(stripped)
            if m_hw:
                word = html.escape(m_hw.group(1))
                ipa = html.escape(m_hw.group(2))
                blocks.append(
                    f'<p style="margin: 0 0 8px 0;">'
                    f'<span style="font-size: 20px; font-weight: 700; color: #FFFFFF;">{word}</span>'
                    f'&nbsp;&nbsp;&nbsp;'
                    f'<span style="font-size: 12px; color: #9BA0AA;">{ipa}</span></p>'
                )
            else:
                blocks.append(
                    f'<p style="margin: 0 0 8px 0; font-size: 20px; font-weight: 700; '
                    f'color: #FFFFFF;">{html.escape(stripped)}</p>'
                )
            continue

        # 2. Example sentence block (muted secondary styling with compact top gap)
        m_ex = _EXAMPLE_PREFIX_RE.match(stripped)
        if m_ex:
            in_examples = True
            prefix = html.escape(m_ex.group(1))
            rest = html.escape(m_ex.group(2))
            blocks.append(
                f'<p style="margin: 10px 0 2px 0; font-size: 13px; line-height: 135%; color: #BCC1CB;">'
                f'<span style="color: #7E8490;">{prefix}</span>{rest}</p>'
            )
            continue

        if in_examples:
            blocks.append(
                f'<p style="margin: 0 0 2px 0; font-size: 12.5px; line-height: 135%; '
                f'color: #9197A3;">{html.escape(stripped)}</p>'
            )
            continue

        # 3. Core definition lines (hero content: 17px bright + blue italic POS tag)
        m_pos = _POS_LINE_RE.match(stripped)
        if m_pos:
            pos = html.escape(m_pos.group(1))
            meaning = html.escape(m_pos.group(2))
            blocks.append(
                f'<p style="margin: 0 0 4px 0; font-size: 17px; line-height: 138%; color: #F8FAFC;">'
                f'<span style="font-size: 14.5px; color: #6EA1FF; font-weight: 600; '
                f'font-style: italic;">{pos}</span>&nbsp;&nbsp;'
                f'<span style="font-weight: 500;">{meaning}</span></p>'
            )
        else:
            blocks.append(
                f'<p style="margin: 0 0 4px 0; font-size: 16.5px; line-height: 138%; '
                f'color: #F8FAFC; font-weight: 500;">{html.escape(stripped)}</p>'
            )

    return f'<div style="font-family: {font_stack};">{"".join(blocks)}</div>'


DEEPL_DARK_STYLESHEET = """
QWidget#PopupRoot {
    background-color: #212224;
    border: 1px solid #37393E;
    border-radius: 10px;
}
QWidget {
    color: #ECEEF0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QToolTip {
    background-color: #2B2D31;
    color: #E2E4E8;
    border: 1px solid #454850;
    border-radius: 5px;
    padding: 4px 8px;
    font-size: 12px;
}
QFrame#TabContainer {
    background-color: #212224;
    border: 1px solid #3E4046;
    border-radius: 8px;
}
QPushButton#SegTabBtn {
    background-color: transparent;
    color: #D9DCE1;
    border: none;
    border-radius: 6px;
    padding: 6px 13px;
    font-size: 13px;
    font-weight: 500;
}
QPushButton#SegTabBtn:hover {
    background-color: #2D2F34;
    color: #FFFFFF;
}
QPushButton#SegTabBtn[active="true"] {
    background-color: #1262D6;
    color: #FFFFFF;
    font-weight: 600;
}
QPushButton#HeaderIconBtn {
    background-color: transparent;
    border: none;
    border-radius: 6px;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
}
QPushButton#HeaderIconBtn:hover {
    background-color: #2E3035;
}
QComboBox {
    background-color: #242528;
    color: #F2F3F5;
    border: 1px solid #404248;
    border-radius: 7px;
    padding: 5px 4px 5px 10px;
    min-height: 24px;
    font-size: 13px;
    font-weight: 500;
}
QComboBox:hover {
    background-color: #2B2D31;
    border-color: #54575F;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
}
QComboBox::down-arrow {
    image: none;
    border: none;
}
QComboBox QAbstractItemView {
    background-color: #25262A;
    color: #ECEEF0;
    border: 1px solid #42444B;
    border-radius: 6px;
    padding: 3px;
    selection-background-color: #1262D6;
    selection-color: #FFFFFF;
    outline: none;
}
QLabel#DirectionHint {
    color: #8E929A;
    font-size: 12px;
    padding-left: 2px;
}
QPushButton#MiniPillBtn {
    background-color: #26272B;
    color: #CFD3DA;
    border: 1px solid #3A3C42;
    border-radius: 6px;
    padding: 4px 7px;
    font-size: 12px;
}
QPushButton#MiniPillBtn:hover {
    background-color: #32343A;
    color: #FFFFFF;
    border-color: #4D5058;
}
QPushButton#MiniPillBtn:checked {
    background-color: #1262D6;
    color: #FFFFFF;
    border-color: #2575EA;
}
QPushButton#StarBtn {
    background-color: #26272B;
    border: 1px solid #3A3C42;
    border-radius: 6px;
    min-width: 28px;
    max-width: 28px;
    min-height: 26px;
    max-height: 26px;
}
QPushButton#StarBtn:hover {
    background-color: #32343A;
    border-color: #4D5058;
}
QLineEdit#CustomInstructionInput {
    background-color: #242528;
    color: #ECEEF0;
    border: 1px solid #3A3C42;
    border-radius: 7px;
    padding: 5px 10px;
    font-size: 12.5px;
}
QLineEdit#CustomInstructionInput:focus {
    border-color: #1262D6;
}
QTextEdit#OutputView {
    background-color: #26272A;
    color: #F4F5F7;
    border: 1px solid #3E4046;
    border-radius: 8px;
    padding: 8px 12px;
    font-size: 15px;
    selection-background-color: #1262D6;
    selection-color: #FFFFFF;
}
QTextEdit#OutputView:focus {
    border-color: #53565E;
}
QScrollBar:vertical {
    background: transparent;
    width: 6px;
    margin: 4px 1px;
}
QScrollBar::handle:vertical {
    background: #44474E;
    border-radius: 3px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #5B5E67;
}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {
    height: 0px;
    background: none;
}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {
    background: none;
}
QFrame#ErrorBanner {
    background-color: #332022;
    border: 1px solid #6E3036;
    border-radius: 7px;
}
QLabel#ErrorText {
    color: #F4B0B6;
    font-size: 12px;
}
QPushButton#InlineActionBtn {
    background-color: #6E3036;
    color: #FDE8EA;
    border: none;
    border-radius: 5px;
    padding: 4px 9px;
    font-size: 12px;
}
QPushButton#InlineActionBtn:hover {
    background-color: #863B42;
}
QPushButton#FooterBtn {
    background-color: #2B2C30;
    color: #E2E4E8;
    border: 1px solid #3A3C42;
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 12.5px;
}
QPushButton#FooterBtn:hover {
    background-color: #34363B;
    color: #FFFFFF;
    border-color: #4D5058;
}
QPushButton#FooterBtn:pressed {
    background-color: #242529;
}
QPushButton#FooterBtn:disabled {
    background-color: #252629;
    color: #65686F;
    border-color: #313338;
}
QPushButton#ReplaceBtn {
    background-color: #2D2F34;
    color: #EAECEF;
    border: 1px solid #42454C;
    border-radius: 7px;
    padding: 6px 14px;
    font-size: 12.5px;
    font-weight: 500;
}
QPushButton#ReplaceBtn:hover {
    background-color: #1262D6;
    color: #FFFFFF;
    border-color: #2575EA;
}
QPushButton#ReplaceBtn:pressed {
    background-color: #0E50B0;
}
QPushButton#ReplaceBtn:disabled {
    background-color: #252629;
    color: #62656C;
    border-color: #313338;
}
QLabel#StatusHint {
    color: #7E828A;
    font-size: 11.5px;
}
"""


class PopupWindow(QWidget):
    """DeepL-styled neutral dark popup with segmented tabs, dot spinner, and icon buttons."""

    request_generation = pyqtSignal(str, str, str, bool)  # tab, target_lang, tone, force_refresh
    replace_requested = pyqtSignal(str)
    copy_requested = pyqtSignal(str)
    configure_key_requested = pyqtSignal()
    open_settings_requested = pyqtSignal()
    pronounce_requested = pyqtSignal(str)  # 'us' | 'uk'
    favorite_toggle_requested = pyqtSignal(str)  # current output text
    closed_signal = pyqtSignal()
    size_changed = pyqtSignal(int, int)

    def __init__(
        self,
        target_languages: tuple[str, ...],
        initial_tab: str = "translate",
        initial_target_lang: str = "auto",
        initial_tone: str = "idiomatic",
        initial_width: int = 430,
        initial_height: int = 320,
    ) -> None:
        super().__init__(None)
        self._active_tab = initial_tab if initial_tab in ("translate", "write") else "translate"
        self._is_editable = True
        self._is_streaming = False
        self._is_word_lookup = False
        self._diff_enabled = False
        self._is_favorite = False
        self._source_text = ""
        self._direction = ("zh", "en")
        self._write_hint = Message("rewrite")
        self._status_text = ""
        self._error_text = ""
        self._current_output = ""
        self._drag_offset: QPoint | None = None
        self._resize_edges: int = 0
        self._resize_start_pos: QPoint | None = None
        self._resize_start_geom = None
        self._suppress_option_events = False

        self.setObjectName("PopupRoot")
        self.setWindowTitle("GlobalRewriter")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setMinimumSize(360, 255)
        self.resize(max(360, initial_width), max(255, initial_height))
        self.setStyleSheet(DEEPL_DARK_STYLESHEET)
        self.setMouseTracking(True)

        self._build_ui(target_languages, initial_target_lang, initial_tone)
        self._setup_shortcuts()

        self._copy_feedback_timer = QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.timeout.connect(self._reset_copy_btn_label)
        self.retranslate()
        language_events.changed.connect(self.retranslate)

        self.winId()
        apply_win11_dark_rounded(int(self.winId()), border_rgb=(55, 57, 62))

    def _build_ui(
        self,
        target_languages: tuple[str, ...],
        initial_target_lang: str,
        initial_tone: str,
    ) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 12, 14, 12)
        root_layout.setSpacing(10)

        # --- Row 1: DeepL-style segmented pill switcher + gear & close buttons ---
        self._header = QWidget(self)
        header_layout = QHBoxLayout(self._header)
        header_layout.setContentsMargins(0, 0, 0, 0)
        header_layout.setSpacing(6)

        tab_box = QFrame(self._header)
        tab_box.setObjectName("TabContainer")
        tab_box_layout = QHBoxLayout(tab_box)
        tab_box_layout.setContentsMargins(3, 3, 3, 3)
        tab_box_layout.setSpacing(3)

        self._tab_translate_btn = QPushButton("", tab_box)
        self._tab_translate_btn.setObjectName("SegTabBtn")
        self._tab_translate_btn.setIcon(_make_vector_icon(_draw_translate_icon, 15, "#F2F3F5"))
        self._tab_translate_btn.setIconSize(QSize(15, 15))
        self._tab_translate_btn.setCursor(Qt.PointingHandCursor)
        self._tab_translate_btn.clicked.connect(lambda: self._switch_tab("translate"))

        self._tab_write_btn = QPushButton("", tab_box)
        self._tab_write_btn.setObjectName("SegTabBtn")
        self._tab_write_btn.setIcon(_make_vector_icon(_draw_write_icon, 15, "#F2F3F5"))
        self._tab_write_btn.setIconSize(QSize(15, 15))
        self._tab_write_btn.setCursor(Qt.PointingHandCursor)
        self._tab_write_btn.clicked.connect(lambda: self._switch_tab("write"))

        tab_box_layout.addWidget(self._tab_translate_btn)
        tab_box_layout.addWidget(self._tab_write_btn)

        self._settings_btn = QPushButton(self._header)
        self._settings_btn.setObjectName("HeaderIconBtn")
        self._settings_btn.setIcon(_make_vector_icon(_draw_gear_icon, 16, "#B8BCC4"))
        self._settings_btn.setIconSize(QSize(16, 16))
        self._settings_btn.setCursor(Qt.PointingHandCursor)
        self._settings_btn.clicked.connect(self.open_settings_requested.emit)

        self._close_btn = QPushButton(self._header)
        self._close_btn.setObjectName("HeaderIconBtn")
        self._close_btn.setIcon(_make_vector_icon(_draw_close_icon, 15, "#B8BCC4"))
        self._close_btn.setIconSize(QSize(15, 15))
        self._close_btn.setCursor(Qt.PointingHandCursor)
        self._close_btn.clicked.connect(self.close_popup)

        header_layout.addWidget(tab_box)
        header_layout.addStretch(1)
        header_layout.addWidget(self._settings_btn)
        header_layout.addWidget(self._close_btn)
        root_layout.addWidget(self._header)

        # --- Row 2: Clean single dropdown + quiet direction/mode hint ---
        toolbar_layout = QHBoxLayout()
        toolbar_layout.setContentsMargins(0, 0, 0, 0)
        toolbar_layout.setSpacing(10)

        self._target_lang_combo = _ChevronComboBox(self)
        self._target_lang_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        self._target_lang_combo.setMinimumWidth(122)
        self._populate_target_languages(target_languages, initial_target_lang)
        self._target_lang_combo.currentIndexChanged.connect(self._on_option_changed)

        self._direction_badge = QLabel("", self)
        self._direction_badge.setObjectName("DirectionHint")

        self._tone_combo = _ChevronComboBox(self)
        self._tone_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
        for tone_key in WRITE_TONES:
            self._tone_combo.addItem(tr(f"tone_{tone_key}"), tone_key)
        self.set_write_tone(initial_tone, trigger=False)
        self._tone_combo.currentIndexChanged.connect(self._on_option_changed)

        self._write_hint_badge = QLabel("", self)
        self._write_hint_badge.setObjectName("DirectionHint")

        # Dictionary-only micro controls (pronunciation + favorite star)
        self._speaker_icon = _make_vector_icon(_draw_speaker_icon, 14, "#CFD3DA")
        self._star_icon_off = _make_vector_icon(_draw_star_icon(False), 15, "#9BA0AA")
        self._star_icon_on = _make_vector_icon(_draw_star_icon(True), 15, "#F59E0B")
        self._diff_icon = _make_vector_icon(_draw_diff_icon, 14, "#CFD3DA")

        self._us_audio_btn = QPushButton("", self)
        self._us_audio_btn.setObjectName("MiniPillBtn")
        self._us_audio_btn.setIcon(self._speaker_icon)
        self._us_audio_btn.setIconSize(QSize(14, 14))
        self._us_audio_btn.setCursor(Qt.PointingHandCursor)
        self._us_audio_btn.clicked.connect(lambda: self.pronounce_requested.emit("us"))
        self._us_audio_btn.hide()

        self._uk_audio_btn = QPushButton("", self)
        self._uk_audio_btn.setObjectName("MiniPillBtn")
        self._uk_audio_btn.setIcon(self._speaker_icon)
        self._uk_audio_btn.setIconSize(QSize(14, 14))
        self._uk_audio_btn.setCursor(Qt.PointingHandCursor)
        self._uk_audio_btn.clicked.connect(lambda: self.pronounce_requested.emit("uk"))
        self._uk_audio_btn.hide()

        self._star_btn = QPushButton(self)
        self._star_btn.setObjectName("StarBtn")
        self._star_btn.setIcon(self._star_icon_off)
        self._star_btn.setIconSize(QSize(15, 15))
        self._star_btn.setCursor(Qt.PointingHandCursor)
        self._star_btn.clicked.connect(self._on_star_clicked)
        self._star_btn.hide()

        # Write-only Diff comparison toggle
        self._diff_btn = QPushButton("", self)
        self._diff_btn.setObjectName("MiniPillBtn")
        self._diff_btn.setIcon(self._diff_icon)
        self._diff_btn.setIconSize(QSize(14, 14))
        self._diff_btn.setCheckable(True)
        self._diff_btn.setCursor(Qt.PointingHandCursor)
        self._diff_btn.toggled.connect(self._on_diff_toggled)

        toolbar_layout.addWidget(self._target_lang_combo)
        toolbar_layout.addWidget(self._direction_badge)
        toolbar_layout.addWidget(self._tone_combo)
        toolbar_layout.addWidget(self._write_hint_badge)
        toolbar_layout.addStretch(1)
        toolbar_layout.addWidget(self._us_audio_btn)
        toolbar_layout.addWidget(self._uk_audio_btn)
        toolbar_layout.addWidget(self._star_btn)
        toolbar_layout.addWidget(self._diff_btn)
        root_layout.addLayout(toolbar_layout)

        # Write-tab optional temporary custom instruction input
        self._custom_instruction_edit = QLineEdit(self)
        self._custom_instruction_edit.setObjectName("CustomInstructionInput")
        self._custom_instruction_edit.setClearButtonEnabled(True)
        self._custom_instruction_edit.returnPressed.connect(self._on_custom_instruction_submit)
        root_layout.addWidget(self._custom_instruction_edit)

        # Keep source preview attribute for tooltip/diagnostics without visual clutter
        self._source_preview = QLabel("", self)
        self._source_preview.hide()

        # --- Error banner (hidden by default) ---
        self._error_banner = QFrame(self)
        self._error_banner.setObjectName("ErrorBanner")
        err_layout = QHBoxLayout(self._error_banner)
        err_layout.setContentsMargins(10, 7, 10, 7)
        err_layout.setSpacing(8)
        self._error_label = QLabel("", self._error_banner)
        self._error_label.setObjectName("ErrorText")
        self._error_label.setWordWrap(True)
        self._error_key_btn = QPushButton("", self._error_banner)
        self._error_key_btn.setObjectName("InlineActionBtn")
        self._error_key_btn.setCursor(Qt.PointingHandCursor)
        self._error_key_btn.clicked.connect(self.configure_key_requested.emit)
        err_layout.addWidget(self._error_label, 1)
        err_layout.addWidget(self._error_key_btn)
        self._error_banner.hide()
        root_layout.addWidget(self._error_banner)

        # --- Row 3: Recessed neutral output view + centered DeepL dot spinner ---
        self._output_view = QTextEdit(self)
        self._output_view.setObjectName("OutputView")
        self._output_view.setReadOnly(True)
        self._output_view.setAcceptRichText(True)
        self._output_view.setPlaceholderText("")
        out_font = QFont("Microsoft YaHei UI", 11)
        out_font.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
        out_font.setHintingPreference(QFont.PreferNoHinting)
        self._output_view.setFont(out_font)
        root_layout.addWidget(self._output_view, 1)

        self._spinner = _DotSpinnerWidget(self._output_view)
        self._spinner.hide()

        # --- Row 4: DeepL-style Footer (Left: Copy + Regenerate | Right: Replace) ---
        footer_layout = QHBoxLayout()
        footer_layout.setContentsMargins(0, 2, 0, 0)
        footer_layout.setSpacing(8)

        self._copy_icon_normal = _make_vector_icon(_draw_copy_icon, 15, "#DCDFE4")
        self._regen_icon = _make_vector_icon(_draw_regen_icon, 15, "#DCDFE4")
        self._replace_icon_on = _make_vector_icon(_draw_replace_icon, 15, "#EAECEF")
        self._replace_icon_off = _make_vector_icon(_draw_replace_icon, 15, "#62656C")

        self._copy_btn = QPushButton("", self)
        self._copy_btn.setObjectName("FooterBtn")
        self._copy_btn.setIcon(self._copy_icon_normal)
        self._copy_btn.setIconSize(QSize(15, 15))
        self._copy_btn.setCursor(Qt.PointingHandCursor)
        self._copy_btn.clicked.connect(self._on_copy_clicked)

        self._regen_btn = QPushButton("", self)
        self._regen_btn.setObjectName("FooterBtn")
        self._regen_btn.setIcon(self._regen_icon)
        self._regen_btn.setIconSize(QSize(15, 15))
        self._regen_btn.setCursor(Qt.PointingHandCursor)
        self._regen_btn.clicked.connect(self._on_regenerate_clicked)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("StatusHint")

        self._replace_btn = QPushButton("", self)
        self._replace_btn.setObjectName("ReplaceBtn")
        self._replace_btn.setIcon(self._replace_icon_on)
        self._replace_btn.setIconSize(QSize(15, 15))
        self._replace_btn.setCursor(Qt.PointingHandCursor)
        self._replace_btn.clicked.connect(self._on_replace_clicked)

        footer_layout.addWidget(self._copy_btn)
        footer_layout.addWidget(self._regen_btn)
        footer_layout.addWidget(self._status_label)
        footer_layout.addStretch(1)
        footer_layout.addWidget(self._replace_btn)
        root_layout.addLayout(footer_layout)

        # Floating subtle 6-dot resize grip pinned at bottom-right corner
        self._resize_grip = _DotResizeGrip(self)
        self._position_overlays()
        self._refresh_tab_visuals()

    def _position_overlays(self) -> None:
        if hasattr(self, "_resize_grip"):
            self._resize_grip.move(
                self.width() - self._resize_grip.width() - 2,
                self.height() - self._resize_grip.height() - 2,
            )
            self._resize_grip.raise_()
        if hasattr(self, "_spinner") and hasattr(self, "_output_view"):
            ow = self._output_view.width()
            oh = self._output_view.height()
            self._spinner.move(
                (ow - self._spinner.width()) // 2,
                (oh - self._spinner.height()) // 2,
            )

    def _setup_shortcuts(self) -> None:
        esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        esc.activated.connect(self.close_popup)

        ctrl_enter1 = QShortcut(QKeySequence("Ctrl+Return"), self)
        ctrl_enter1.activated.connect(self._on_replace_shortcut)

        ctrl_enter2 = QShortcut(QKeySequence("Ctrl+Enter"), self)
        ctrl_enter2.activated.connect(self._on_replace_shortcut)

    def _populate_target_languages(
        self, languages: tuple[str, ...], selected: str
    ) -> None:
        self._suppress_option_events = True
        try:
            self._target_lang_combo.clear()
            for code in dict.fromkeys(target_id(lang) for lang in languages):
                self._target_lang_combo.addItem(target_label(code), code)
            idx = self._target_lang_combo.findData(target_id(selected))
            if idx < 0:
                idx = 0
            self._target_lang_combo.setCurrentIndex(idx)
        finally:
            self._suppress_option_events = False

    def update_target_languages(self, languages: tuple[str, ...]) -> None:
        current = self.current_target_language
        self._populate_target_languages(languages, current)

    @property
    def active_tab(self) -> str:
        return self._active_tab

    @property
    def current_target_language(self) -> str:
        return str(self._target_lang_combo.currentData() or "auto")

    @property
    def current_write_tone(self) -> str:
        return str(self._tone_combo.currentData() or "idiomatic")

    @property
    def current_custom_instruction(self) -> str:
        return self._custom_instruction_edit.text().strip()

    def set_write_tone(self, tone: str, trigger: bool = False) -> None:
        self._suppress_option_events = not trigger
        try:
            idx = self._tone_combo.findData(tone)
            if idx >= 0:
                self._tone_combo.setCurrentIndex(idx)
        finally:
            self._suppress_option_events = False

    def set_favorite_state(self, is_favorite: bool) -> None:
        self._is_favorite = is_favorite
        self._star_btn.setIcon(self._star_icon_on if is_favorite else self._star_icon_off)
        self._star_btn.setToolTip(tr("unstar" if is_favorite else "star"))

    def _update_dict_controls_visibility(self) -> None:
        show_dict = self._active_tab == "translate" and self._is_word_lookup
        self._us_audio_btn.setVisible(show_dict)
        self._uk_audio_btn.setVisible(show_dict)
        self._star_btn.setVisible(show_dict)

    def _refresh_tab_visuals(self) -> None:
        is_tr = self._active_tab == "translate"
        self._tab_translate_btn.setProperty("active", "true" if is_tr else "false")
        self._tab_write_btn.setProperty("active", "false" if is_tr else "true")
        for btn in (self._tab_translate_btn, self._tab_write_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self._target_lang_combo.setVisible(is_tr)
        self._direction_badge.setVisible(is_tr)
        self._tone_combo.setVisible(not is_tr)
        self._write_hint_badge.setVisible(not is_tr)
        self._diff_btn.setVisible(not is_tr)
        self._custom_instruction_edit.setVisible(not is_tr)
        self._update_dict_controls_visibility()
        self._fit_controls()

    def _on_diff_toggled(self, checked: bool) -> None:
        self._diff_enabled = checked
        if self._current_output.strip():
            self._render_output_view(scroll_to_bottom=False)

    def _on_star_clicked(self) -> None:
        if self._current_output.strip():
            self.favorite_toggle_requested.emit(self._current_output.strip())

    def _on_custom_instruction_submit(self) -> None:
        if not self.isVisible() or self._active_tab != "write":
            return
        self.request_generation.emit(
            "write",
            self.current_target_language,
            self.current_write_tone,
            True,
        )

    def set_active_tab(self, tab: str, trigger: bool = False) -> None:
        """Programmatically set active tab ('translate' | 'write')."""
        if tab not in ("translate", "write"):
            return
        if tab == self._active_tab:
            self._refresh_tab_visuals()
            return
        self._active_tab = tab
        self._refresh_tab_visuals()
        if trigger:
            self.request_generation.emit(
                self._active_tab,
                self.current_target_language,
                self.current_write_tone,
                False,
            )

    def _switch_tab(self, tab: str) -> None:
        self.set_active_tab(tab, trigger=True)

    def _on_option_changed(self) -> None:
        if self._suppress_option_events or not self.isVisible():
            return
        self.request_generation.emit(
            self._active_tab,
            self.current_target_language,
            self.current_write_tone,
            False,
        )

    def _on_regenerate_clicked(self) -> None:
        self.request_generation.emit(
            self._active_tab,
            self.current_target_language,
            self.current_write_tone,
            True,
        )

    def _on_copy_clicked(self) -> None:
        text = self._current_output.strip()
        if not text:
            return
        self.copy_requested.emit(text)
        self._copy_btn.setText(" " + tr("copied"))
        self._copy_feedback_timer.start(1400)

    def _reset_copy_btn_label(self) -> None:
        self._copy_btn.setText(" " + tr("copy"))

    def _on_replace_clicked(self) -> None:
        if not self._is_editable or self._is_streaming:
            return
        text = self._current_output.strip()
        if not text:
            return
        self.replace_requested.emit(text)

    def _on_replace_shortcut(self) -> None:
        if self._replace_btn.isEnabled():
            self._on_replace_clicked()

    def _update_button_states(self) -> None:
        has_text = bool(self._current_output.strip())
        self._copy_btn.setEnabled(has_text)
        can_replace = self._is_editable and has_text and not self._is_streaming
        self._replace_btn.setEnabled(can_replace)
        self._replace_btn.setIcon(
            self._replace_icon_on if can_replace else self._replace_icon_off
        )
        if not self._is_editable:
            self._replace_btn.setToolTip(tr("readonly_tip"))
        else:
            self._replace_btn.setToolTip(tr("replace_tip"))

        self._fit_controls()

    def _fit_controls(self) -> None:
        # Reserve space for localized text as well as the custom combo chevrons.
        for combo in (self._target_lang_combo, self._tone_combo):
            metrics = combo.fontMetrics()
            longest = max(
                (metrics.horizontalAdvance(combo.itemText(i)) for i in range(combo.count())),
                default=0,
            )
            combo.setMinimumWidth(max(122, min(260, longest + 48)))
        self.layout().invalidate()
        self.layout().activate()
        self.setMinimumWidth(max(360, self.layout().minimumSize().width()))

    def open_for_selection(
        self,
        source_text: str,
        is_editable: bool,
        anchor_phys_x: int,
        anchor_phys_y: int,
    ) -> None:
        """Open DeepL-style popup neatly below/beside the selection anchor."""
        self._is_editable = is_editable
        self._is_streaming = False
        self._is_word_lookup = False
        self._source_text = source_text
        self._current_output = ""
        self._custom_instruction_edit.clear()
        self._error_banner.hide()
        self._output_view.clear()
        self._reset_copy_btn_label()
        self._set_status("")

        self._refresh_tab_visuals()
        self._update_button_states()

        metrics = get_monitor_metrics(anchor_phys_x, anchor_phys_y)
        tx, ty, _, _ = compute_clamped_physical_pos(
            anchor_x=anchor_phys_x,
            anchor_y=anchor_phys_y,
            logical_width=self.width(),
            logical_height=self.height(),
            metrics=metrics,
            offset_dp_x=0,
            offset_dp_y=6,
        )

        hwnd = int(self.winId())
        apply_win11_dark_rounded(hwnd, border_rgb=(55, 57, 62))
        set_window_physical_position(hwnd, tx, ty, no_activate=False)
        self.show()
        self._position_overlays()
        apply_win11_dark_rounded(hwnd, border_rgb=(55, 57, 62))
        set_window_physical_position(hwnd, tx, ty, no_activate=False)
        self.raise_()
        self.activateWindow()
        self._output_view.setFocus()

    def set_context_badges(
        self,
        translate_direction: tuple[str, str] | None = None,
        write_hint: str | None = None,
    ) -> None:
        if translate_direction is not None:
            self._direction = translate_direction
        if write_hint is not None:
            self._write_hint = write_hint
        source, target = self._direction
        if source == "dictionary":
            direction = tr("dictionary_en" if target == "en" else "dictionary_zh")
        else:
            direction = f"{target_label(source)} → {target_label(target)}"
        self._direction_badge.setText(direction)
        self._write_hint_badge.setText(render(self._write_hint))

    def retranslate(self) -> None:
        # Never reopen the selection or touch the document during a UI language change.
        scroll = self._output_view.verticalScrollBar()
        position = scroll.value()
        for button, key in (
            (self._tab_translate_btn, "translate"), (self._tab_write_btn, "write"),
            (self._us_audio_btn, "us"), (self._uk_audio_btn, "uk"),
            (self._diff_btn, "diff"), (self._regen_btn, "regen"),
            (self._copy_btn, "copied" if self._copy_feedback_timer.isActive() else "copy"),
            (self._replace_btn, "replace"),
        ):
            button.setText(" " + tr(key))
        self._settings_btn.setToolTip(tr("settings"))
        self._close_btn.setToolTip(tr("close"))
        self._us_audio_btn.setToolTip(tr("us_tip"))
        self._uk_audio_btn.setToolTip(tr("uk_tip"))
        self._diff_btn.setToolTip(tr("diff_tip"))
        self._custom_instruction_edit.setPlaceholderText(tr("instruction"))
        self._error_key_btn.setText(tr("set_key"))
        self._error_label.setText(render(self._error_text))
        self._status_label.setText(render(self._status_text))
        with QSignalBlocker(self._target_lang_combo), QSignalBlocker(self._tone_combo):
            for i in range(self._target_lang_combo.count()):
                code = self._target_lang_combo.itemData(i)
                self._target_lang_combo.setItemText(i, target_label(code))
            for i, tone in enumerate(WRITE_TONES):
                self._tone_combo.setItemText(i, tr(f"tone_{tone}"))
        self.set_context_badges()
        self.set_favorite_state(self._is_favorite)
        self._update_button_states()
        scroll.setValue(position)

    def _set_status(self, text: str) -> None:
        self._status_text = text
        self._status_label.setText(render(text))

    def _render_output_view(self, scroll_to_bottom: bool = False) -> None:
        sb = self._output_view.verticalScrollBar()
        prev_val = sb.value()
        at_bottom = prev_val >= sb.maximum() - 4
        if self._active_tab == "write" and self._diff_enabled and self._source_text:
            rendered = render_inline_diff_html(self._source_text, self._current_output)
        else:
            rendered = format_output_html(
                self._current_output, is_word_lookup=self._is_word_lookup
            )
        self._output_view.setHtml(rendered)
        if scroll_to_bottom and at_bottom:
            sb.setValue(sb.maximum())
        else:
            sb.setValue(min(prev_val, sb.maximum()))

    def begin_streaming(self, is_word_lookup: bool = False) -> None:
        self._is_streaming = True
        self._is_word_lookup = is_word_lookup
        self._current_output = ""
        self._error_banner.hide()
        self._output_view.clear()
        self._set_status("")
        self._update_dict_controls_visibility()
        self._position_overlays()
        self._spinner.start()
        self._update_button_states()

    def append_stream_chunk(self, chunk: str) -> None:
        if not chunk:
            return
        if self._spinner.isVisible():
            self._spinner.stop()
        self._current_output += chunk
        self._render_output_view(scroll_to_bottom=True)
        self._update_button_states()

    def finish_streaming(self, full_text: str, elapsed_s: float) -> None:
        self._spinner.stop()
        self._is_streaming = False
        self._current_output = full_text
        self._update_dict_controls_visibility()
        self._render_output_view(scroll_to_bottom=False)
        self._set_status(Message("readonly") if not self._is_editable else f"{elapsed_s:.1f}s")
        self._update_button_states()

    def show_cached_result(
        self,
        full_text: str,
        is_word_lookup: bool = False,
        status_text: str | None = None,
    ) -> None:
        self._spinner.stop()
        self._is_streaming = False
        self._is_word_lookup = is_word_lookup
        self._error_banner.hide()
        self._current_output = full_text
        self._update_dict_controls_visibility()
        self._render_output_view(scroll_to_bottom=False)
        if status_text is not None:
            self._set_status(status_text)
        else:
            self._set_status(Message("readonly") if not self._is_editable else "")
        self._update_button_states()

    def show_error(self, message: str, show_key_button: bool = False) -> None:
        self._spinner.stop()
        self._is_streaming = False
        self._error_text = message
        self._error_label.setText(render(message))
        self._error_key_btn.setVisible(show_key_button)
        self._error_banner.show()
        self._set_status("")
        self._update_button_states()

    def close_popup(self) -> None:
        self._spinner.stop()
        if self.isVisible():
            self.hide()
            self.closed_signal.emit()

    def contains_physical_point(self, phys_x: int, phys_y: int) -> bool:
        if not self.isVisible():
            return False
        rect = _RECT()
        if user32.GetWindowRect(ctypes.c_void_p(int(self.winId())), ctypes.byref(rect)):
            return rect.left <= phys_x <= rect.right and rect.top <= phys_y <= rect.bottom
        return False

    # --- Frameless dragging (top header area) and edge resizing ---

    _EDGE_MARGIN = 6

    def _hit_test_edges(self, pos: QPoint) -> int:
        edges = 0
        m = self._EDGE_MARGIN
        if pos.x() <= m:
            edges |= 1
        elif pos.x() >= self.width() - m:
            edges |= 2
        if pos.y() <= m:
            edges |= 4
        elif pos.y() >= self.height() - m:
            edges |= 8
        return edges

    def _update_cursor_for_edges(self, edges: int) -> None:
        if edges in (1 | 4, 2 | 8):
            self.setCursor(Qt.SizeFDiagCursor)
        elif edges in (2 | 4, 1 | 8):
            self.setCursor(Qt.SizeBDiagCursor)
        elif edges in (1, 2):
            self.setCursor(Qt.SizeHorCursor)
        elif edges in (4, 8):
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            edges = self._hit_test_edges(event.pos())
            if edges:
                self._resize_edges = edges
                self._resize_start_pos = event.globalPos()
                self._resize_start_geom = self.geometry()
                event.accept()
                return
            if event.pos().y() <= self._header.height() + 14:
                self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_edges and self._resize_start_pos is not None:
            delta = event.globalPos() - self._resize_start_pos
            g = self._resize_start_geom
            left, top, right, bottom = g.left(), g.top(), g.right(), g.bottom()
            if self._resize_edges & 1:
                left = min(right - self.minimumWidth() + 1, g.left() + delta.x())
            if self._resize_edges & 2:
                right = max(left + self.minimumWidth() - 1, g.right() + delta.x())
            if self._resize_edges & 4:
                top = min(bottom - self.minimumHeight() + 1, g.top() + delta.y())
            if self._resize_edges & 8:
                bottom = max(top + self.minimumHeight() - 1, g.bottom() + delta.y())
            self.setGeometry(left, top, right - left + 1, bottom - top + 1)
            event.accept()
            return
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPos() - self._drag_offset)
            event.accept()
            return
        self._update_cursor_for_edges(self._hit_test_edges(event.pos()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_edges:
            self._resize_edges = 0
            self._resize_start_pos = None
            self.size_changed.emit(self.width(), self.height())
            event.accept()
            return
        if self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_overlays()
        if self.isVisible() and not self._resize_edges:
            self.size_changed.emit(self.width(), self.height())
