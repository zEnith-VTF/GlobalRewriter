"""Hidden Qt rendering and interaction tests for the popup and shared controls."""

from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QEvent, QPoint, Qt
from PyQt5.QtGui import QImage, QPainter
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QCheckBox, QComboBox, QLabel, QPushButton, QStyle, QStyleOptionButton, QStyleOptionComboBox

from global_rewriter.config import DEFAULT_TARGET_LANGUAGES
from global_rewriter.i18n import Message, language_events, set_language, tr
from global_rewriter.ui.dialogs import ThemedDialog
from global_rewriter.ui.popup import PopupWindow, format_output_html, window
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


def settle(app):
    for _ in range(3):
        app.processEvents()


@pytest.fixture
def popup(qt_application):
    view = PopupWindow(DEFAULT_TARGET_LANGUAGES, initial_width=420, initial_height=300)
    view.setAttribute(Qt.WA_DontShowOnScreen)
    view.open_for_selection("Selected text", True, 20, 20)
    settle(qt_application)
    yield view
    view.close_popup()
    view.deleteLater()
    qt_application.sendPostedEvents(None, QEvent.DeferredDelete)


@pytest.mark.parametrize("word", [False, True])
def test_twenty_chunks_do_not_refit_or_persist_size(popup, qt_application, monkeypatch, word):
    sizes = QSignalSpy(popup.size_changed)
    popup.begin_streaming(is_word_lookup=word)
    fit = Mock(wraps=popup._fit_controls)
    monkeypatch.setattr(popup, "_fit_controls", fit)
    for i in range(20):
        popup.append_stream_chunk(f"word{i} ")
        qt_application.processEvents()
    fit.assert_not_called()
    assert len(sizes) == 0 and "word19" in popup._output_view.toPlainText()
    assert not popup._replace_btn.isEnabled() and popup._copy_btn.isEnabled()
    popup.finish_streaming(popup._current_output, 0.2)
    fit.assert_not_called()
    popup.resize(486, 380)
    set_language("en")
    set_theme("light")
    popup.update_target_languages(("en", "zh-CN"))
    settle(qt_application)
    assert len(sizes) == 0


@pytest.mark.parametrize("grip", [False, True])
def test_only_actual_manual_drag_release_remembers_size(popup, grip):
    target = popup._resize_grip if grip else popup
    event = Mock()
    event.pos.return_value = QPoint(popup.width() - 1, popup.height() - 1)
    event.globalPos.return_value = QPoint(100, 100)
    event.button.return_value = Qt.LeftButton
    sizes = QSignalSpy(popup.size_changed)
    target.mousePressEvent(event)
    target.mouseReleaseEvent(event)
    assert len(sizes) == 0
    target.mousePressEvent(event)
    event.globalPos.return_value = QPoint(160, 180)
    target.mouseMoveEvent(event)
    assert len(sizes) == 0
    target.mouseReleaseEvent(event)
    assert list(sizes) == [[480, 380]]
    popup.open_for_selection("next", False, 30, 30)
    assert (popup.width(), popup.height()) == (480, 380)


def test_hidden_popup_never_moves_or_activates_a_native_window(popup, monkeypatch):
    position = Mock()
    monkeypatch.setattr(window, "set_window_physical_position", position)
    monkeypatch.setattr(popup, "activateWindow", Mock())
    monkeypatch.setattr(popup, "raise_", Mock())
    popup.open_for_selection("hidden sample", False, 10, 10)
    position.assert_not_called()
    popup.activateWindow.assert_not_called()
    popup.raise_.assert_not_called()


def test_source_editor_and_instruction_entry_do_not_replace_selection(popup):
    assert not popup._source_panel.isVisible()
    submitted = QSignalSpy(popup.source_submitted)
    replaced = QSignalSpy(popup.replace_requested)
    requested = QSignalSpy(popup.request_generation)
    copied = QSignalSpy(popup.copy_requested)
    popup.show_cached_result("Result")
    popup._source_toggle.click()
    assert popup._source_panel.isVisible() and not popup._source_run_btn.isVisible()
    assert popup._source_edit.toPlainText() == "Selected text"
    popup._source_edit.setPlainText("Edited text")
    assert popup._source_run_btn.isVisible() and not popup._replace_btn.isEnabled()
    popup._ocr_copy_btn.click()
    assert list(copied) == [["Edited text"]] and popup._ocr_copy_btn.text() == tr("copied")
    QTest.keyClick(popup._source_edit, Qt.Key_Return, Qt.ControlModifier)
    assert list(submitted) == [["Edited text"]] and not replaced and not requested
    popup._source_toggle.click()
    popup.set_active_tab("write")
    popup._custom_instruction_edit.setText("Shorten")
    popup._instruction_run_btn.click()
    QTest.keyClick(popup._custom_instruction_edit, Qt.Key_Return)
    assert len(requested) == 2
    assert all(row[0] == "write" and row[3] for row in requested)


@pytest.mark.parametrize("editable,word,mode,replace", [
    (True, False, "selection", True), (False, False, "selection", False),
    (True, True, "selection", False), (True, False, "ocr", False), (True, False, "quick", False),
])
def test_footer_roles_and_source_defaults(popup, editable, word, mode, replace):
    popup.open_for_selection("apple", editable, 30, 30, ocr=mode == "ocr", quick_input=mode == "quick")
    popup.show_cached_result("fruit", is_word_lookup=word)
    assert popup._source_panel.isVisible() == (mode != "selection")
    assert popup._replace_btn.isVisible() == popup._replace_btn.isEnabled() == replace
    assert popup._copy_btn.property("primary") == (not replace)
    assert popup._copy_btn.isEnabled() and popup._replace_btn.objectName() == "PrimaryBtn"
    replaced = QSignalSpy(popup.replace_requested)
    popup._on_replace_clicked()
    assert len(replaced) == int(replace)


def test_live_palette_recolors_html_icons_and_native_frame(popup, monkeypatch, qt_application):
    style = Mock()
    monkeypatch.setattr(window, "apply_win11_window_style", style)
    request = QSignalSpy(popup.request_generation)
    entry = "apple /ˈæpəl/\nn. <fruit>\ne.g. Eat an apple.\n吃一个苹果。"
    popup.set_offline_card(True)
    popup.set_word_hint("apple", "apples")
    popup.show_cached_result(entry, True, Message("dict_hit"))
    for mode in ("light", "dark"):
        before = popup._settings_btn.icon().pixmap(16).toImage()
        set_theme(mode)
        settle(qt_application)
        palette = current_palette()
        assert popup._settings_btn.icon().pixmap(16).toImage() != before
        assert palette.bg_card in popup.styleSheet()
        assert popup._current_output == entry
        assert palette.pos_fg.lower() in popup._output_view.toHtml().lower()
        html = format_output_html(entry, True)
        assert "&lt;fruit&gt;" in html
        for value in (palette.headword_fg, palette.ipa_fg, palette.pos_fg, palette.example_bg,
                      palette.example_fg, palette.example_sub_fg):
            assert value in html
        style.assert_called_with(int(popup.winId()), dark=palette.is_dark, border_rgb=palette.window_border_rgb)
    popup.set_active_tab("write")
    popup._diff_btn.setChecked(True)
    popup.show_cached_result("Changed text")
    for mode in ("light", "dark"):
        set_theme(mode)
        html = popup._output_view.toHtml().lower()
        assert current_palette().diff_del_fg.lower() in html and current_palette().diff_ins_fg.lower() in html
    assert len(request) == 0


def check_popup_geometry(popup):
    for control in popup.findChildren((QLabel, QPushButton, QComboBox)):
        if not control.isVisible() or control.isWindow():
            continue
        parent = control.parentWidget()
        assert parent.rect().contains(control.geometry()), (control.objectName(), control.geometry(), parent.rect())
        if isinstance(control, QComboBox):
            opt = QStyleOptionComboBox()
            control.initStyleOption(opt)
            rect = control.style().subControlRect(QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, control)
            assert rect.width() >= control.fontMetrics().horizontalAdvance(control.currentText())
            assert rect.height() >= control.fontMetrics().height()
        elif isinstance(control, QLabel) and control.wordWrap():
            assert control.height() >= control.heightForWidth(control.width())
        else:
            assert control.width() >= control.sizeHint().width(), control.objectName()
            assert control.height() >= control.sizeHint().height(), control.objectName()
    assert popup._source_toggle.geometry().right() < popup._pin_btn.geometry().left()
    assert popup._context_badge.geometry().right() < popup._source_toggle.geometry().left()
    assert popup._output_view.geometry().bottom() < popup._copy_btn.geometry().top()
    if popup._source_panel.isVisible():
        assert popup._source_panel.geometry().bottom() < popup._output_view.geometry().top()
        assert popup._source_edit.height() >= popup._source_edit.fontMetrics().lineSpacing() * 2
    if popup._deep_dive_btn.isVisible():
        assert popup._options_layout.indexOf(popup._deep_dive_btn) >= 0
        assert popup._star_btn.geometry().right() < popup._deep_dive_btn.geometry().left()


@pytest.mark.parametrize("lang", ["en", "zh-CN"])
@pytest.mark.parametrize("mode", ["dark", "light"])
def test_all_popup_states_fit(popup, qt_application, lang, mode):
    set_language(lang)
    set_theme(mode)
    for state in ("translate", "write", "dictionary", "ocr", "ocr_write", "quick", "error"):
        ocr = state.startswith("ocr") or state == "error"
        popup.set_active_tab("write" if state.endswith("write") else "translate")
        if ocr:
            popup.set_ocr_actions(copy=state != "error", vision=True)
        popup.open_for_selection(
            "word" if state != "error" else "", True, 10, 10, ocr=ocr, quick_input=state == "quick",
        )
        if state in ("dictionary", "ocr"):
            popup.set_offline_card(True)
            popup.show_cached_result("word /word/\nn. a unit", True, Message("dict_hit"))
        elif state == "error":
            popup.show_error(Message("missing_key"), show_key_button=True)
        else:
            popup.show_cached_result("Result")
        if state in ("ocr", "ocr_write"):
            popup._source_edit.setPlainText("new source")
        settle(qt_application)
        check_popup_geometry(popup)
        assert popup.width() <= 430 and popup.height() <= 320, (state, popup.size())
        assert popup.grab().width() == round(popup.width() * popup.devicePixelRatioF())
