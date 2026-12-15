"""Exercise real Qt settings pages against offline fixtures, including fractional scale."""

import json
import tomllib
from unittest.mock import Mock, call

import pytest
from PyQt5.QtCore import QCoreApplication, QEvent, Qt
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QCheckBox, QComboBox, QLabel, QLineEdit, QPushButton, QStyle, QStyleOptionComboBox

from global_rewriter import controller, i18n, secrets_store
from global_rewriter.config import (
    ApiConfig, HotkeyConfig, OcrConfig, UiConfig, load_config, update_ui_settings_in_config,
)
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


def test_stale_model_and_connection_results_do_not_replace_edited_draft(create, monkeypatch):
    dialog = create()
    thread = Mock()
    monkeypatch.setattr(page_model, "threading", thread)
    dialog._fetch_btn.click()
    dialog._test_btn.click()
    assert thread.Thread.return_value.start.call_count == 2
    dialog._base_url_edit.setText("https://example.test/v1")
    dialog._model_combo.setCurrentText("new-model")
    dialog._on_models_loaded(["previous-model"], "")
    dialog._on_test_done(True, "old status")
    assert dialog._model_combo.currentText() == "new-model"
    assert not dialog._status_label.text()
    assert dialog._fetch_btn.isEnabled() and dialog._test_btn.isEnabled()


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


@pytest.fixture
def ctrl(tmp_path, monkeypatch):
    monkeypatch.setattr(controller, "is_autostart_enabled", Mock(return_value=False))
    monkeypatch.setattr(controller, "set_autostart_enabled", Mock(side_effect=lambda enabled: enabled))
    config = tmp_path / "config.toml"
    state = tmp_path / "state.json"
    update_ui_settings_in_config("zh-CN", config_path=config, theme="dark")
    state.write_text(json.dumps({
        "schema_version": 2, "floating_enabled": True, "alt_only": False, "double_click_auto_translate": True,
        "legacy_key_slot": "done", "extension": 17,
    }), encoding="utf8")
    secrets_store.set_api_key("fixture-original", URL)
    instance = controller.AppController(
        config, state, llm_client=Mock(), uia_worker=Mock(), clipboard=Mock(), start_hooks=False, show_tray=False,
    )
    instance._tray.notify = Mock()
    instance._hooks.reload_hotkeys = Mock(return_value=[])
    try:
        yield instance
    finally:
        instance.shutdown()


def test_single_save_updates_all_live_services(ctrl, monkeypatch):
    update = Mock(wraps=controller.update_api_settings_in_config)
    monkeypatch.setattr(controller, "update_api_settings_in_config", update)
    ctrl._dict_store.favorite_count = Mock(return_value=53)
    ctrl._hooks.icon_visible = True
    ctrl._floating_icon.dismiss = Mock()
    ctrl._hooks.reload_hotkeys.return_value = [i18n.Message("shortcut_taken", shortcut="Alt+7")]

    def edit(dialog):
        assert dialog.current_page == "general"
        assert "53" in dialog._vocab_label.text()
        assert dialog._floating_enabled.isChecked() and not dialog._alt_only.isChecked()
        assert dialog._double_click.isChecked() and not dialog._autostart.isChecked()
        dialog._floating_enabled.click()
        dialog._alt_only.click()
        dialog._double_click.click()
        dialog._autostart.click()
        dialog._blacklist_edit.setPlainText(" GAME.exe, game.exe\nAPP.EXE， Test.exe, \n")
        dialog._hotkey_edits["idiomatic"].setText("Alt+7")
        dialog._ocr_shortcut.setText("Ctrl+Alt+9")
        choose(dialog._output_language, "ja")
        choose(dialog._theme_combo, "light")
        choose(dialog._ui_language_combo, "en")
        dialog._dictionary_panel.enabled.click()
        dialog._key_clear_btn.click()
        assert secrets_store.get_api_key(URL)[0] == "fixture-original"
        update.assert_not_called()
        controller.set_autostart_enabled.assert_not_called()
        dialog._save_btn.click()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", edit)
    ctrl._on_open_settings("general")
    update.assert_called_once()
    controller.set_autostart_enabled.assert_called_once_with(True)
    assert ctrl._config == load_config(ctrl._config_path)[0]
    assert ctrl._config.ui == UiConfig("en", "auto", "light")
    assert not ctrl._config.dictionary.offline_enabled
    assert secrets_store.get_api_key(URL)[0] is None
    assert theme_events.preference == "light" and i18n.language_events.preference == "en"
    raw = tomllib.loads(ctrl._config_path.read_text(encoding="utf8"))
    assert raw["floating_icon"]["blacklist_processes"] == ["app.exe", "game.exe", "test.exe"]
    assert ctrl._config.floating_icon.blacklist_processes == frozenset({"app.exe", "game.exe", "test.exe"})
    state = json.loads(ctrl._state_path.read_bytes())
    assert state["extension"] == 17 and state["alt_only"] and not state["double_click_auto_translate"]
    assert not state["floating_enabled"] and not ctrl.floating_enabled
    assert ctrl.alt_only and not ctrl.double_click_auto_translate
    assert not ctrl._hooks.selection_enabled and not ctrl._hooks.icon_visible
    ctrl._floating_icon.dismiss.assert_called_once()
    ctrl._hooks.reload_hotkeys.assert_called_once_with(ctrl._hotkey_map())
    assert ctrl._hotkey_map()["idiomatic"] == "Alt+7"
    assert ctrl._hotkey_map()["screenshot_ocr"] == "Ctrl+Alt+9"
    tray = ctrl._tray
    assert not tray._floating_action.isChecked() and tray._alt_only_action.isChecked()
    assert not tray._dbl_translate_action.isChecked() and tray._autostart_action.isChecked()
    assert tray._hotkey_language == "ja" and tray._ocr_action.text().endswith("Ctrl+Alt+9")
    assert tray.notify.call_args.args[0] == i18n.tr("hotkey_conflict")


@pytest.mark.parametrize("failure", ["toml", "state", "startup", "key", "silent", "after_write", "after_delete"])
def test_failed_save_restores_every_store_and_preview(ctrl, monkeypatch, failure):
    original = ctrl._config, ctrl._config_path.read_bytes(), ctrl._state_path.read_bytes()
    if failure == "toml":
        monkeypatch.setattr(controller, "update_api_settings_in_config", Mock(side_effect=OSError))
    if failure == "state":
        monkeypatch.setattr(controller, "save_state", Mock(return_value=False))
    if failure == "startup":
        controller.set_autostart_enabled.side_effect = None
        controller.set_autostart_enabled.return_value = False

    def fault(*args):
        if failure == "silent":
            return
        if failure == "after_write":
            secrets_store.set_api_key(*args)
        elif failure == "after_delete":
            secrets_store.delete_api_key(*args)
        raise OSError

    change = Mock(side_effect=fault)
    monkeypatch.setattr(page_model, "set_api_key", change)
    monkeypatch.setattr(page_model, "delete_api_key", change)

    def edit(dialog):
        dialog.show()
        choose(dialog._theme_combo, "light")
        choose(dialog._ui_language_combo, "en")
        dialog._autostart.click()
        dialog._floating_enabled.click()
        dialog._model_combo.setCurrentText("new-model")
        if failure == "after_delete":
            dialog._key_clear_btn.click()
        else:
            dialog._key_edit.setText("fixture-new")
        dialog._save_btn.click()
        assert dialog.isVisible() and dialog.result() == dialog.Rejected
        assert dialog._status_label.property("kind") == "err"
        assert theme_events.preference == "dark" and i18n.language_events.preference == "zh-CN"
        dialog.reject()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", edit)
    ctrl._on_open_settings()
    assert original == (ctrl._config, ctrl._config_path.read_bytes(), ctrl._state_path.read_bytes())
    assert secrets_store.get_api_key(URL)[0] == "fixture-original"
    if failure in ("toml", "state", "startup"):
        change.assert_not_called()
    else:
        change.assert_called_once()
        assert controller.set_autostart_enabled.call_args_list == [call(True), call(False)]
    assert ctrl._state.floating_enabled and not ctrl._tray._autostart_action.isChecked()
    ctrl._hooks.reload_hotkeys.assert_not_called()
    ctrl._llm.update_config.assert_not_called()


def test_invalid_draft_rolls_back_preview_then_can_retry(ctrl, monkeypatch):
    update = Mock(wraps=controller.update_api_settings_in_config)
    monkeypatch.setattr(controller, "update_api_settings_in_config", update)

    def edit(dialog):
        dialog.show()
        choose(dialog._theme_combo, "light")
        choose(dialog._ui_language_combo, "en")
        dialog._base_url_edit.clear()
        dialog._save_btn.click()
        assert dialog.isVisible() and dialog.current_page == "model"
        assert theme_events.preference == "dark" and i18n.language_events.preference == "zh-CN"
        dialog._base_url_edit.setText(URL)
        dialog._key_edit.setText("fixture-new")
        dialog._hotkey_edits["formal"].setText("Alt+Ctrl+Q")
        dialog._save_btn.click()
        assert dialog.current_page == "general" and dialog._hotkey_error.isVisible()
        update.assert_not_called()
        dialog._reset_hotkeys.click()
        dialog._save_btn.click()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", edit)
    ctrl._on_open_settings()
    update.assert_called_once()
    assert theme_events.preference == "light" and i18n.language_events.preference == "en"
    assert secrets_store.get_api_key(URL)[0] == "fixture-new"
    assert b"fixture-new" not in ctrl._config_path.read_bytes()
    controller.set_autostart_enabled.assert_not_called()


def test_controller_tools_and_reload_discard_draft_once(ctrl, monkeypatch):
    ctrl._on_export_vocab = Mock()
    ctrl._on_export_diagnostics = Mock()
    ctrl._on_reload_config = Mock(wraps=ctrl._on_reload_config)
    update = Mock()
    monkeypatch.setattr(controller, "update_api_settings_in_config", update)

    def edit(dialog):
        dialog.show()
        dialog._export_vocab_btn.click()
        dialog._diagnostics_btn.click()
        dialog._key_clear_btn.click()
        choose(dialog._theme_combo, "light")
        ctrl._on_open_settings("general")
        assert dialog.current_page == "general"
        shortcut = dialog._hotkey_edits["formal"]
        shortcut.button.click()
        ctrl._on_hotkey_main("idiomatic")
        assert not shortcut.recording and shortcut.text() == HotkeyConfig.idiomatic
        update_ui_settings_in_config("en", config_path=ctrl._config_path, theme="auto")
        dialog._reload_btn.click()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", edit)
    ctrl._on_open_settings("about")
    ctrl._on_export_vocab.assert_called_once_with()
    ctrl._on_export_diagnostics.assert_called_once_with()
    ctrl._on_reload_config.assert_called_once_with()
    update.assert_not_called()
    assert theme_events.preference == "auto" and i18n.language_events.preference == "en"
    assert secrets_store.get_api_key(URL)[0] == "fixture-original"
