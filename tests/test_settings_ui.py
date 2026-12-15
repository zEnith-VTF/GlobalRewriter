"""Exercise real Qt settings pages against offline fixtures, including fractional scale."""

from unittest.mock import Mock

import pytest
from PyQt5.QtCore import QCoreApplication, QEvent, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton, QStyle, QStyleOptionComboBox

from global_rewriter import i18n, secrets_store
from global_rewriter.config import ApiConfig, HotkeyConfig, OcrConfig, UiConfig
from global_rewriter.ui.settings import SettingsDialog, page_model, page_ocr
from global_rewriter.ui.settings.dialog import PAGES
from global_rewriter.ui.settings.widgets import SettingsCard
from global_rewriter.ui.theme import current_palette, set_theme, theme_events
from global_rewriter.ui.settings_dialog import SettingsDialog as LegacySettings

URL = ApiConfig.base_url


def settle(app):
    for _ in range(4):
        app.processEvents()


@pytest.fixture(autouse=True)
def isolate(qt_application, monkeypatch):
    saved = i18n.language_events.preference, theme_events.preference
    monkeypatch.setattr(page_ocr.WindowsOcrEngine, "available_languages", lambda: ("zh-Hans-CN", "en-US"))
    i18n.set_language("zh-CN")
    set_theme("dark")
    yield
    i18n.set_language(saved[0])
    set_theme(saved[1])
    settle(qt_application)


@pytest.fixture
def create(qt_application):
    dialogs = []

    def factory(**options):
        dialog = SettingsDialog(ApiConfig(), **options)
        dialogs.append(dialog)
        dialog.show()
        settle(qt_application)
        return dialog

    yield factory
    for dialog in dialogs:
        dialog.close()
        dialog.deleteLater()
    QCoreApplication.sendPostedEvents(None, QEvent.DeferredDelete)
    settle(qt_application)


def choose(combo, value):
    index = combo.findData(value)
    assert index >= 0
    combo.setCurrentIndex(index)


def check_geometry(dialog):
    scroll = dialog._scroll
    assert scroll.horizontalScrollBar().maximum() == 0
    assert scroll.widget().width() == scroll.viewport().width()
    assert dialog._stack.geometry().bottom() < dialog._save_btn.mapTo(dialog, dialog._save_btn.rect().topLeft()).y()
    assert dialog._cancel_btn.geometry().right() < dialog._save_btn.geometry().left()
    for card in scroll.widget().findChildren(SettingsCard):
        assert scroll.widget().rect().contains(card.geometry())
    for item in dialog.findChildren((QPushButton, QLabel, QCheckBox, QComboBox, QLineEdit)):
        if not item.isVisible() or item.isWindow():
            continue
        parent = item.parentWidget()
        assert parent.rect().contains(item.geometry()), (item.objectName(), item.geometry(), parent.rect())
        if isinstance(item, QComboBox):
            option = QStyleOptionComboBox()
            item.initStyleOption(option)
            field = item.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, item)
            assert field.width() >= item.fontMetrics().horizontalAdvance(item.currentText()), item.currentText()
        elif isinstance(item, QLabel) and item.wordWrap():
            assert item.height() >= item.heightForWidth(item.width()), item.text()
        elif not isinstance(item, QLineEdit) and item.text():
            assert item.width() >= item.sizeHint().width(), item.text()
            assert item.height() >= item.sizeHint().height(), item.text()


@pytest.mark.parametrize("page", PAGES)
@pytest.mark.parametrize("size", [(760, 540), (700, 500)])
def test_pages_rescale_retranslate_and_scroll(create, qt_application, page, size):
    assert SettingsDialog is LegacySettings
    dialog = create(initial_page=page, vocab_count=135)
    assert dialog.current_page == page and dialog._sidebar.width() == 180
    assert (dialog.width(), dialog.height()) == (760, 540)
    assert (dialog.minimumWidth(), dialog.minimumHeight()) == (700, 500)
    assert dialog._stack.count() == 5 and dialog._nav_group.exclusive()
    dialog.resize(*size)
    assert not dialog._dirty_label.isVisible()
    for language, mode in (("zh-CN", "dark"), ("en", "light"), ("en", "dark"), ("zh-CN", "light")):
        choose(dialog._ui_language_combo, language)
        choose(dialog._theme_combo, mode)
        settle(qt_application)
        assert dialog._title.text() == i18n.tr("page_" + page)
        assert current_palette().name == mode and current_palette().bg_base in dialog.styleSheet()
        assert dialog._vocab_label.text() == i18n.tr("vocab_count", count=135)
        assert dialog._nav_buttons[page].isChecked()
        assert not dialog._nav_buttons[page].icon().isNull()
        assert dialog._dictionary_panel.progress.styleSheet().find(current_palette().accent) >= 0
        assert (dialog.width(), dialog.height()) == size
        assert dialog.grab().width() == round(size[0] * dialog.devicePixelRatioF())
        check_geometry(dialog)
        bar = dialog._scroll.verticalScrollBar()
        if page == "general":
            bar.setValue(bar.maximum())
            settle(qt_application)
            assert not dialog._blacklist_edit.visibleRegion().isEmpty()
            bar.setValue(0)
        elif size == (760, 540):
            assert not bar.maximum()
    for key in PAGES:
        dialog._nav_buttons[key].click()
        assert dialog.current_page == key and dialog._scroll is dialog._stack.currentWidget()


@pytest.mark.parametrize("dismiss", ["cancel", "esc", "close"])
def test_cancel_restores_exact_appearance_and_leaves_credentials_alone(create, dismiss, monkeypatch):
    i18n.set_language("auto")
    set_theme("auto")
    secrets_store.set_api_key("synthetic-value", URL)
    remove = Mock(wraps=secrets_store.delete_api_key)
    monkeypatch.setattr(page_model, "delete_api_key", remove)
    dialog = create(initial_page="unknown")
    assert dialog.current_page == "model"
    dialog._key_clear_btn.click()
    assert dialog._key_status_label.text() == i18n.tr("pending_clear")
    assert dialog._effective_api_key_for_probe() is None
    dialog._nav_buttons["general"].click()
    choose(dialog._theme_combo, "light")
    choose(dialog._ui_language_combo, "en")
    assert i18n.language_events.preference == "en" and theme_events.preference == "light"
    assert dialog._dirty_label.isVisible()
    if dismiss == "cancel":
        dialog._cancel_btn.click()
    elif dismiss == "esc":
        QTest.keyClick(dialog, Qt.Key_Escape)
    else:
        dialog.close()
    assert not dialog.isVisible()
    assert i18n.language_events.preference == theme_events.preference == "auto"
    remove.assert_not_called()
    assert secrets_store.get_api_key(URL)[0] == "synthetic-value"


@pytest.mark.parametrize("action", ["clear", "replace", "undo"])
def test_credential_is_committed_only_on_save(create, action):
    secrets_store.set_api_key("synthetic-old", URL)
    dialog = create()
    dialog._key_clear_btn.click()
    assert dialog._dirty_label.isVisible()
    if action == "replace":
        dialog._key_edit.setText("synthetic-new")
        assert not dialog._pending_clear
    elif action == "undo":
        dialog._key_clear_btn.click()
        assert not dialog._dirty_label.isVisible()
    assert secrets_store.get_api_key(URL)[0] == "synthetic-old"
    dialog._save_btn.click()
    assert dialog.result() == dialog.Accepted
    expected = {"clear": None, "replace": "synthetic-new", "undo": "synthetic-old"}
    assert secrets_store.get_api_key(URL)[0] == expected[action]


def test_probe_uses_draft_and_pending_clear(create, monkeypatch, qt_application):
    secrets_store.set_api_key("synthetic-old", URL)
    test = Mock(return_value=(True, "ok"))
    monkeypatch.setattr(page_model.LLMClient, "test_connection", test)
    dialog = create()
    dialog._base_url_edit.setText(URL + "/new")
    dialog._model_combo.setCurrentText("draft")
    dialog._proxy_edit.setText("http://proxy.test")
    dialog._key_clear_btn.click()
    dialog._test_btn.click()
    for _ in range(100):
        if dialog._test_btn.isEnabled():
            break
        QTest.qWait(5)
    test.assert_called_once_with(base_url=URL + "/new", model="draft", proxy="http://proxy.test", api_key=None)
    assert dialog._status_label.property("kind") == "ok"
    assert secrets_store.get_api_key(URL)[0] == "synthetic-old"


def test_ocr_progressive_disclosure_and_custom_language(create):
    dialog = create(initial_page="ocr", ocr_config=OcrConfig(language="es-419"))
    assert not dialog._ocr_model.isEnabled() and dialog._ocr_local_hint.isVisible()
    dialog._ocr_fallback.click()
    assert dialog._ocr_model.isEnabled() and dialog._ocr_privacy.isVisible()
    dialog._ocr_fallback.click()
    choose(dialog._ocr_engine, "vision")
    assert dialog._ocr_model.isEnabled() and not dialog._ocr_fallback.isEnabled()
    assert dialog._ocr_privacy.isVisible() and not dialog._ocr_language.isEnabled()
    dialog._ocr_enabled.click()
    assert not dialog._ocr_privacy.isVisible() and not dialog._ocr_model.isEnabled()
    dialog._ocr_enabled.click()
    choose(dialog._ocr_engine, "windows")
    dialog._ocr_shortcut.clear_button.click()
    dialog._save_btn.click()
    assert dialog.result_hotkeys.screenshot_ocr == ""
    assert dialog.result_ocr.language == "es-419"


def test_record_validate_escape_and_reset(create, qt_application):
    dialog = create(initial_page="general")
    edit = dialog._hotkey_edits["idiomatic"]
    edit.button.click()
    QTest.keyClick(edit.button, Qt.Key_Q)
    assert edit.recording and edit.text() == HotkeyConfig.idiomatic
    QTest.keyClick(edit.button, Qt.Key_Escape)
    assert not edit.recording and dialog.isVisible()
    edit.button.click()
    QTest.keyClick(edit.button, Qt.Key_Q, Qt.ControlModifier | Qt.AltModifier)
    assert edit.text() == "Ctrl+Alt+Q" and not edit.recording
    dialog._save_btn.click()
    settle(qt_application)
    assert dialog.isVisible() and dialog._hotkey_error.isVisible()
    assert "Ctrl+Alt+Q" in dialog._hotkey_error.text()
    edit.setText("ALT+Control+f")
    dialog._save_btn.click()
    assert dialog._hotkey_error.isVisible() and dialog.isVisible()
    edit.setText("Invalid")
    dialog._save_btn.click()
    assert dialog._hotkey_error.isVisible() and dialog.isVisible()
    dialog._reset_hotkeys.click()
    assert not dialog._hotkey_error.isVisible() and not dialog._dirty_label.isVisible()
    edit.button.click()
    QTest.keyClick(edit.button, Qt.Key_F11, Qt.ControlModifier | Qt.ShiftModifier)
    dialog._save_btn.click()
    assert dialog.result_hotkeys.idiomatic == "Ctrl+Shift+F11"


def test_immediate_operations_do_not_accept_draft(create):
    dialog = create(ui_config=UiConfig("zh-CN", theme="dark"))
    for name, control in (
        ("export_vocab_requested", dialog._export_vocab_btn),
        ("open_config_file_requested", dialog._open_cfg_btn),
        ("export_diagnostics_requested", dialog._diagnostics_btn),
        ("check_updates_requested", dialog._update_btn),
    ):
        received = Mock()
        getattr(dialog, name).connect(received)
        control.click()
        received.assert_called_once_with()
        assert not dialog._dirty_label.isVisible() and dialog.isVisible()
    dialog._dictionary_panel._on_progress(1, 4)
    assert dialog._dictionary_panel.progress.value() == 25
    dialog._dictionary_panel._on_progress(4, 4)
    assert dialog._dictionary_panel.progress.value() == 100
    choose(dialog._theme_combo, "light")
    reload_requested = Mock()
    dialog.reload_config_requested.connect(reload_requested)
    dialog._reload_btn.click()
    reload_requested.assert_called_once_with()
    assert not dialog.isVisible() and theme_events.preference == "dark"
