"""Non-modal, one-time guide to the application's four entry points."""

from __future__ import annotations

from PyQt5.QtCore import QRectF, Qt, pyqtSignal
from PyQt5.QtGui import QPen
from PyQt5.QtWidgets import QFrame, QGridLayout, QHBoxLayout, QLabel, QPushButton, QVBoxLayout

from global_rewriter import APP_NAME
from global_rewriter.config import HotkeyConfig
from global_rewriter.i18n import language_events, tr
from global_rewriter.ui.dialogs import ThemedDialog
from global_rewriter.ui.icons import render_brand_pixmap
from global_rewriter.ui.popup.widgets import _draw_translate_icon, _draw_write_icon, _make_vector_icon
from global_rewriter.ui.settings.widgets import nav_icon
from global_rewriter.ui.theme import ThemePalette, build_dialog_qss, current_palette, theme_events


def _welcome_qss(p: ThemePalette) -> str:
    return build_dialog_qss(p) + f"""
    QLabel#WelcomeTitle {{ color: {p.text_primary}; font-size: 21px; font-weight: 600; }}
    QLabel#GuideHeading {{ color: {p.text_primary}; font-size: 14px; font-weight: 600; }}
    QLabel#GuideIcon {{ background: {p.accent_subtle}; border-radius: 7px; }}
    QLabel#GuideText {{ color: {p.text_secondary}; font-size: 13px; }}
    QPushButton#PrimaryBtn {{ padding: 7px 16px; }}
    """


def _keyboard(painter, size, color):
    painter.setPen(QPen(color, 1.25, Qt.SolidLine, Qt.RoundCap))
    painter.drawRoundedRect(QRectF(1, 3, size - 2, 10), 2, 2)
    for x in (4, 7, 10, 12):
        for y in (6, 8):
            painter.drawPoint(x, y)
    painter.drawLine(5, 10, 11, 10)


def _label(name="", *, wrap=False):
    label = QLabel()
    label.setTextFormat(Qt.PlainText)
    label.setObjectName(name)
    label.setWordWrap(wrap)
    return label


class WelcomeDialog(ThemedDialog):
    dismissed = pyqtSignal()
    configure_requested = pyqtSignal()

    def __init__(self, parent=None, *, hotkeys: HotkeyConfig | None = None, ocr_enabled: bool = True):
        super().__init__(parent, qss=_welcome_qss)
        self._hotkeys = hotkeys or HotkeyConfig()
        self._ocr_enabled = ocr_enabled
        self._reported = False
        self.setModal(False)
        self.resize(540, 410)
        self.setMinimumWidth(540)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)

        header = QHBoxLayout()
        header.setSpacing(12)
        brand = _label()
        brand.setPixmap(render_brand_pixmap(36))
        header.addWidget(brand, 0, Qt.AlignTop)
        text = QVBoxLayout()
        text.setSpacing(4)
        self._title = _label("WelcomeTitle")
        self._subtitle = _label("GuideText", wrap=True)
        text.addWidget(self._title)
        text.addWidget(self._subtitle)
        header.addLayout(text, 1)
        layout.addLayout(header)

        grid = QGridLayout()
        grid.setSpacing(10)
        self._cards = {}
        for i, key in enumerate(("selection", "quick", "ocr", "write")):
            card = QFrame()
            card.setObjectName("Card")
            body = QVBoxLayout(card)
            body.setContentsMargins(13, 12, 13, 10)
            body.setSpacing(8)
            heading = QHBoxLayout()
            heading.setSpacing(8)
            icon = _label("GuideIcon")
            icon.setAlignment(Qt.AlignCenter)
            icon.setFixedSize(26, 26)
            title = _label("GuideHeading")
            heading.addWidget(icon)
            heading.addWidget(title, 1)
            body.addLayout(heading)
            detail = _label("GuideText", wrap=True)
            body.addWidget(detail, 1, Qt.AlignTop)
            self._cards[key] = (icon, title, detail)
            grid.addWidget(card, i // 2, i % 2)
        for i in range(2):
            grid.setColumnStretch(i, 1)
            grid.setRowStretch(i, 1)
        layout.addLayout(grid, 1)

        actions = QHBoxLayout()
        actions.addStretch()
        actions.setSpacing(10)
        self._try_btn = QPushButton()
        self._try_btn.clicked.connect(self.reject)
        self._configure_btn = QPushButton()
        self._configure_btn.setObjectName("PrimaryBtn")
        self._configure_btn.clicked.connect(self.accept)
        for button in (self._try_btn, self._configure_btn):
            button.setCursor(Qt.PointingHandCursor)
            button.setAutoDefault(False)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.retranslate()
        self._refresh_icons()
        self.finished.connect(self._finished)
        language_events.changed.connect(self.retranslate)
        theme_events.changed.connect(self._refresh_icons)

    def _refresh_icons(self):
        color = current_palette().pos_fg
        for key, draw in (("selection", _draw_translate_icon), ("quick", _draw_write_icon), ("write", _keyboard)):
            self._cards[key][0].setPixmap(_make_vector_icon(draw, 16, color).pixmap(16))
        self._cards["ocr"][0].setPixmap(nav_icon("ocr", True).pixmap(16))

    def retranslate(self):
        self.setWindowTitle(APP_NAME)
        self._title.setText(tr("welcome_title", app=APP_NAME))
        self._subtitle.setText(tr("welcome_tray"))
        keys = self._hotkeys
        for key, (_, title, detail) in self._cards.items():
            title.setText(tr("welcome_" + key))
            if key == "ocr" and not self._ocr_enabled:
                text = tr("welcome_ocr_off")
            elif key == "ocr" and not keys.screenshot_ocr:
                text = tr("welcome_ocr_menu")
            elif key == "ocr":
                text = tr("welcome_ocr_hint", shortcut=keys.screenshot_ocr)
            elif key == "write":
                shortcuts = (keys.idiomatic, keys.formal, keys.polish)
                prefix = keys.idiomatic.rpartition("+")[0] + "+"
                if all(value.startswith(prefix) for value in shortcuts):
                    modes = prefix + "/".join(value[len(prefix):] for value in shortcuts)
                else:
                    modes = " / ".join(shortcuts)
                text = tr("welcome_write_hint", modes=modes, undo=keys.undo)
            else:
                text = tr("welcome_" + key + "_hint")
            detail.setText(text)
            # Preserve wrapped custom shortcut descriptions when changing language live.
            detail.ensurePolished()
            detail.setMinimumHeight(detail.heightForWidth(215))
        self._try_btn.setText(tr("welcome_try"))
        self._configure_btn.setText(tr("welcome_configure"))

    def _finished(self, result: int):
        if self._reported:
            return
        self._reported = True
        self.dismissed.emit()
        if result == self.Accepted:
            self.configure_requested.emit()
