"""Small themed controls shared by the settings pages."""

from __future__ import annotations

from PyQt5.QtCore import QEvent, QPointF, QRectF, QSize, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QIcon, QKeySequence, QPainter, QPen, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QFormLayout, QFrame, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QVBoxLayout, QWidget,
)

from global_rewriter.i18n import language_events, tr
from global_rewriter.ui.theme import current_palette
from global_rewriter.win32_input import parse_hotkey


def label(key="", name="", *, wrap=False):
    item = QLabel()
    item.setTextFormat(Qt.PlainText)
    item.setObjectName(name)
    item.setWordWrap(wrap)
    if key:
        item.setProperty("copyKey", key)
        item.setText(tr(key))
    return item


def button(key, name=""):
    item = QPushButton(tr(key))
    item.setProperty("copyKey", key)
    item.setObjectName(name)
    item.setAutoDefault(False)
    item.setCursor(Qt.PointingHandCursor)
    return item


def check(key, checked):
    item = QCheckBox(tr(key))
    item.setProperty("copyKey", key)
    item.setChecked(checked)
    item.setCursor(Qt.PointingHandCursor)
    return item


def row(*widgets):
    layout = QHBoxLayout()
    layout.setSpacing(8)
    for widget in widgets:
        layout.addWidget(widget)
    return layout


class SettingsCard(QFrame):
    def __init__(self, title: str, subtitle: str = "", *, badge: str = ""):
        super().__init__()
        self.setObjectName("Card")
        self.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Maximum)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(16, 12, 16, 14)
        self.body.setSpacing(9)
        self.title = label(title, "CardTitle")
        self.header = row(self.title)
        self.header.addStretch()
        if badge:
            self.header.addWidget(label(badge, "Instant"))
        self.body.addLayout(self.header)
        if subtitle:
            self.body.addWidget(label(subtitle, "SubHint", wrap=True))
        self.form = QFormLayout()
        self.form.setLabelAlignment(Qt.AlignLeft | Qt.AlignVCenter)
        self.form.setFieldGrowthPolicy(QFormLayout.AllNonFixedFieldsGrow)
        self.form.setVerticalSpacing(8)
        self.form.setHorizontalSpacing(12)

    def field(self, key, editor):
        if not self.form.rowCount():
            self.body.addLayout(self.form)
        caption = label(key)
        caption.setMinimumWidth(98)
        if isinstance(editor, QWidget):
            caption.setBuddy(editor)
        self.form.addRow(caption, editor)


class Combo(QComboBox):
    """Flat input with an antialiased chevron and room for editable text."""

    def __init__(self, data=(), current=None):
        super().__init__()
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)
        self.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.setMinimumContentsLength(4)
        for value in data:
            self.addItem(str(value), value)
        if current is not None:
            self.setCurrentIndex(self.findData(current))

    def paintEvent(self, event):
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        palette = current_palette()
        color = palette.text_secondary if self.isEnabled() else palette.text_disabled
        p.setPen(QPen(QColor(color), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = self.width() - 15.0, self.height() / 2.0
        p.drawLine(QPointF(x - 4, y - 2), QPointF(x, y + 2))
        p.drawLine(QPointF(x, y + 2), QPointF(x + 4, y - 2))
        p.end()


class HotkeyEdit(QWidget):
    """Capture a single Win32 combination. Escape aborts capture before it reaches QDialog."""

    changed = pyqtSignal(str)

    def __init__(self, value: str = "", parent=None, *, allow_clear: bool = False):
        super().__init__(parent)
        self._value = value
        self.recording = False
        self._invalid = False
        self.button = QPushButton(self)
        self.button.setObjectName("Shortcut")
        self.button.setAutoDefault(False)
        self.button.setCursor(Qt.PointingHandCursor)
        self.button.installEventFilter(self)
        self.button.clicked.connect(self.start_recording)
        self.setFocusProxy(self.button)
        self.clear_button = QPushButton("×", self)
        self.clear_button.setObjectName("GhostBtn")
        self.clear_button.setAutoDefault(False)
        self.clear_button.setFixedWidth(30)
        self.clear_button.setVisible(allow_clear)
        self.clear_button.clicked.connect(self.clear)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        layout.addWidget(self.button, 1)
        layout.addWidget(self.clear_button)
        language_events.changed.connect(self.retranslate)
        self.retranslate()

    def text(self) -> str:
        return self._value

    def clear(self):
        self.setText("")

    def setText(self, value: str) -> None:
        old, self._value = self._value, value.strip()
        self._finish()
        if self._value != old:
            self.changed.emit(self._value)

    def retranslate(self):
        if self.recording:
            self.button.setText(tr("shortcut_retry" if self._invalid else "shortcut_record"))
        else:
            self.button.setText(self._value.replace("&", "&&") or tr("shortcut_off"))
        self.button.setToolTip(tr("shortcut_tip"))
        self.clear_button.setToolTip(tr("shortcut_clear"))
        self.clear_button.setAccessibleName(tr("shortcut_clear"))

    def start_recording(self):
        self.button.setFocus()
        self.recording = True
        self._invalid = False
        self.button.setDown(True)
        self.retranslate()

    def _finish(self):
        self.recording = self._invalid = False
        self.button.setDown(False)
        self.retranslate()

    def eventFilter(self, obj, event):
        if self.recording and obj is self.button:
            if event.type() == QEvent.FocusOut:
                self._finish()
            elif event.type() == QEvent.ShortcutOverride:
                event.accept()
                return True
            elif event.type() == QEvent.KeyPress:
                self.keyPressEvent(event)
                return True
        return super().eventFilter(obj, event)

    def keyPressEvent(self, event):
        if not self.recording:
            return super().keyPressEvent(event)
        key = event.key()
        if key == Qt.Key_Escape:
            self._finish()
            return
        if key in (Qt.Key_Control, Qt.Key_Alt, Qt.Key_Meta, Qt.Key_Shift, Qt.Key_AltGr) or event.isAutoRepeat():
            return
        mods = ((Qt.ControlModifier, "Ctrl"), (Qt.AltModifier, "Alt"),
                (Qt.ShiftModifier, "Shift"), (Qt.MetaModifier, "Win"))
        parts = [name for mask, name in mods if event.modifiers() & mask]
        main = QKeySequence(key).toString(QKeySequence.PortableText)
        parts.append({"PgUp": "PageUp", "PgDown": "PageDown"}.get(main, main))
        value = "+".join(parts)
        try:
            parse_hotkey(value)
        except ValueError:
            self._invalid = True
            self.retranslate()
            return
        self.setText(value)


def nav_icon(page: str, active: bool) -> QIcon:
    """Draw at twice logical size to retain thin strokes at fractional scale factors."""
    palette = current_palette()
    canvas = QPixmap(QSize(32, 32))
    canvas.fill(Qt.transparent)
    canvas.setDevicePixelRatio(2)
    painter = QPainter(canvas)
    painter.setRenderHint(QPainter.Antialiasing)
    color = palette.pos_fg if active else palette.text_secondary
    painter.setPen(QPen(QColor(color), 1.35, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))

    def line(x, y, end_x, end_y):
        painter.drawLine(QPointF(x, y), QPointF(end_x, end_y))

    if page == "model":
        painter.drawRoundedRect(QRectF(3, 3, 10, 10), 2, 2)
        painter.drawRect(QRectF(6, 6, 4, 4))
        for a in (5, 8, 11):
            for b, c in ((1, 3), (13, 15)):
                line(a, b, a, c)
                line(b, a, c, a)
    elif page == "dictionary":
        painter.drawRoundedRect(QRectF(2.5, 1.5, 11, 13), 1.8, 1.8)
        line(3, 11.5, 13.5, 11.5)
        line(6, 2, 6, 7.5)
        line(6, 7.5, 7.5, 6)
        line(7.5, 6, 9, 7.5)
        line(9, 7.5, 9, 2)
    elif page == "ocr":
        for a, b in ((1.5, 5), (14.5, 11)):
            for c, d in ((1.5, 5), (14.5, 11)):
                line(a, c, b, c)
                line(a, c, a, d)
        line(5, 5.5, 11, 5.5)
        line(8, 5.5, 8, 11)
    elif page == "general":
        for x, y in ((5, 3), (11, 8), (6, 13)):
            line(1, y, x - 1.7, y)
            line(x + 1.7, y, 15, y)
            painter.drawEllipse(QPointF(x, y), 1.7, 1.7)
    else:
        painter.drawEllipse(QPointF(8, 8), 6.5, 6.5)
        line(8, 7.2, 8, 11.5)
        line(8, 4.5, 8, 4.8)
    painter.end()
    return QIcon(canvas)
