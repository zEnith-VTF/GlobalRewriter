"""Hidden Qt rendering and interaction tests for the popup and shared controls."""

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPainter
from PyQt5.QtWidgets import QCheckBox, QStyle, QStyleOptionButton

from global_rewriter.i18n import language_events, set_language
from global_rewriter.ui.dialogs import ThemedDialog
from global_rewriter.ui.theme import current_palette, install_fluent_style, set_theme, theme_events


@pytest.fixture(autouse=True)
def restore_appearance(qt_application):
    previous = language_events.preference, theme_events.preference
    set_language("zh-CN")
    set_theme("dark")
    yield
    set_language(previous[0])
    set_theme(previous[1])
    qt_application.processEvents()


@pytest.mark.parametrize("mode", ["dark", "light"])
def test_fluent_indicators_are_painted_with_live_palette(qt_application, mode):
    dialog = ThemedDialog()
    box = QCheckBox(dialog)
    box.resize(32, 26)
    dialog.show()
    set_theme(mode)
    qt_application.processEvents()
    style = qt_application.style()
    install_fluent_style()
    assert qt_application.style() is style
    palette = current_palette()
    option = QStyleOptionButton()
    box.initStyleOption(option)
    rect = box.style().subElementRect(QStyle.SE_CheckBoxIndicator, option, box)
    box.setAttribute(Qt.WA_UnderMouse, False)
    snapshot = box.grab(rect).toImage()
    assert snapshot.pixelColor(snapshot.rect().center()).name().upper() == palette.bg_input
    for flags, expected in (
        (QStyle.State_Enabled | QStyle.State_MouseOver, palette.bg_hover),
        (QStyle.State_Enabled | QStyle.State_On, palette.accent),
        (QStyle.State_Enabled | QStyle.State_On | QStyle.State_MouseOver, palette.accent_hover),
        (QStyle.State_Enabled | QStyle.State_On | QStyle.State_Sunken, palette.accent_pressed),
        (QStyle.State_Enabled | QStyle.State_NoChange, palette.accent),
        (QStyle.State_On, palette.text_disabled),
        (QStyle.State_Off, palette.bg_surface),
    ):
        image = QImage(16, 16, QImage.Format_ARGB32)
        image.fill(Qt.transparent)
        option.rect = image.rect()
        option.state = flags
        painter = QPainter(image)
        style.drawPrimitive(QStyle.PE_IndicatorCheckBox, option, painter, box)
        painter.end()
        assert image.pixelColor(5, 4).name().upper() == expected
        if flags & QStyle.State_On:
            assert image.pixelColor(6, 10).lightness() > 216
    dialog.close()
