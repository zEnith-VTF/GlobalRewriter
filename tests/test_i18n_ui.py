"""Real Qt widgets, local configuration and simulated LLM responses only."""

import json
import threading
import time
from unittest.mock import MagicMock

import pytest
from PyQt5.QtCore import QPoint, QRect, Qt, QTimer
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QLabel, QPushButton, QStyle, QStyleOptionComboBox,
)

from global_rewriter import controller, i18n
from global_rewriter.config import ApiConfig, load_config, update_ui_settings_in_config
from global_rewriter.controller import AppController, SelectionContext
from global_rewriter.ui import dialogs, dictionary_panel, tray
from global_rewriter.ui.settings import page_model, page_ocr
from global_rewriter.ui.settings_dialog import SettingsDialog


@pytest.fixture(scope="module")
def app():
    return QApplication.instance() or QApplication([])


@pytest.fixture(autouse=True)
def isolate(app, monkeypatch):
    previous = i18n.language_events.preference
    monkeypatch.setattr(controller, "is_autostart_enabled", lambda: False)
    monkeypatch.setattr(controller.TrayManager, "notify", MagicMock())
    for module in (controller, page_model, tray):
        monkeypatch.setattr(module, "get_api_key", lambda url: (None, "none"))
    i18n.set_language("zh-CN")
    yield
    i18n.set_language(previous)
    app.processEvents()


@pytest.fixture
def ctrl(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(
        '[ui]\nui_language = "zh-CN"\n[translation]\n'
        'target_languages = ["自动检测", "简体中文", "English", "Latin (classical)"]',
        encoding="utf-8",
    )
    state = tmp_path / "state.json"
    state.write_text(json.dumps({"last_target_lang": "自动检测"}), encoding="utf-8")
    controller = AppController(
        config_path=path, state_path=state, llm_client=MagicMock(),
        clipboard=MagicMock(), uia_worker=MagicMock(), start_hooks=False,
    )
    controller._active_selection = SelectionContext(
        "apple", 1, 1, "msedge.exe", False, 0, 0, gesture="double_click"
    )
    controller._popup.setAttribute(Qt.WA_DontShowOnScreen)
    controller._popup.open_for_selection("apple", False, 80, 100)
    try:
        yield controller
    finally:
        controller.shutdown()


def settle(app):
    # QSS changes post layout requests for both parent and child layouts.
    for _ in range(3):
        app.processEvents()


def wait_until(app, predicate):
    deadline = time.monotonic() + 3
    while not predicate() and time.monotonic() < deadline:
        app.processEvents()
        time.sleep(0.01)
    assert predicate()


def check_widths(widget):
    for control in widget.findChildren((QPushButton, QCheckBox, QLabel, QComboBox)):
        if not control.isVisible():
            continue
        if isinstance(control, QComboBox):
            opt = QStyleOptionComboBox()
            control.initStyleOption(opt)
            rect = control.style().subControlRect(
                QStyle.CC_ComboBox, opt, QStyle.SC_ComboBoxEditField, control
            )
            text = control.currentText()
            assert rect.width() >= control.fontMetrics().horizontalAdvance(text), text
        elif isinstance(control, QLabel) and control.wordWrap():
            assert control.height() >= control.heightForWidth(control.width()), control.objectName()
        elif control.text():
            assert control.width() >= control.sizeHint().width(), control.text()


@pytest.mark.parametrize("url, warn", [
    ("http://api.example.com/v1", True),
    ("HTTP://localhost.example.com/v1", True),
    ("http://localhost@api.example.com/v1", True),
    ("http://192.168.1.11:8080/v1", True),
    ("https://api.example.com/v1", False),
    ("http://127.0.0.1:11434/v1", False),
    ("http://localhost:11434/v1", False),
    ("http://[::1]:11434/v1", False),
])
def test_http_warning_is_localized_and_nonblocking(app, url, warn):
    dialog = SettingsDialog(ApiConfig())
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    try:
        dialog._base_url_edit.setText(url)
        settle(app)
        warning = dialog._http_warning
        assert warning.isVisible() is warn
        assert "明文 HTTP" in warning.text()
        i18n.set_language("en")
        settle(app)
        assert warning.isVisible() is warn
        assert "API key and selected text" in warning.text()
        assert all(word in warning.text() for word in ("unencrypted HTTP", "HTTPS", "Ollama"))
        check_widths(dialog)
        dialog._save_btn.click()
        assert dialog.result() == dialog.Accepted
        assert dialog.result_base_url == url.rstrip("/")
    finally:
        dialog.close()


def test_language_changes_are_queued_to_gui_thread(app):
    changes = []

    def record():
        changes.append(threading.current_thread())

    i18n.language_events.changed.connect(record)
    try:
        worker = threading.Thread(target=i18n.set_language, args=("en",))
        worker.start()
        worker.join(timeout=2)
        assert not changes
        wait_until(app, lambda: bool(changes))
        assert changes == [threading.current_thread()]
    finally:
        i18n.language_events.changed.disconnect(record)


def test_tray_switch_preserves_completed_popup_and_open_dialogs(ctrl, app):
    popup, menu = ctrl._popup, ctrl._tray
    menu.set_vocab_count(2)
    menu._pause_action.setChecked(True)
    popup.set_active_tab("write")
    popup.set_write_tone("formal")
    popup._custom_instruction_edit.setText("Make it shorter")
    popup._diff_btn.setChecked(True)
    text = "\n".join(f"Sentence {i}" for i in range(200))
    popup.finish_streaming(text, 0.5)
    settings = SettingsDialog(ctrl._config.api, ui_config=ctrl._config.ui)
    keys = tray.ApiKeyDialog()
    for window in (settings, keys):
        window.setAttribute(Qt.WA_DontShowOnScreen)
        window.show()
    settings._base_url_edit.setText("http://api.example.com/v1")
    settings._model_combo.setCurrentText("custom-model")
    settings._online_pronunciation.setChecked(False)
    settings._dictionary_language_combo.setCurrentIndex(2)
    settings._set_status(i18n.Message("tested", model="fixture", ms=17), "ok")
    settle(app)
    sb = popup._output_view.verticalScrollBar()
    sb.setValue(40)
    assert sb.value() == 40
    before = popup._output_view.toHtml()
    try:
        for code, tab in (("en", "Write"), ("zh-CN", "写作"), ("en", "Write")):
            menu._language_actions[code].trigger()
            settle(app)
            assert load_config(ctrl._config_path)[0].ui.ui_language == code
            assert menu._language_group.checkedAction().data() == code
            assert menu._pause_action.isChecked()
            assert "(2)" in menu._export_vocab_action.text()
            assert popup._tab_write_btn.text().strip() == tab
            assert popup._source_text == "apple" and popup._current_output == text
            assert popup._output_view.toHtml() == before and sb.value() == 40
            assert popup.current_write_tone == "formal"
            assert popup.current_custom_instruction == "Make it shorter"
            assert popup._diff_enabled and not popup._replace_btn.isEnabled()
            assert popup.current_target_language == "auto"
            assert popup._target_lang_combo.itemData(3) == "Latin (classical)"
            assert settings._model_combo.currentText() == "custom-model"
            assert settings._base_url_edit.text() == "http://api.example.com/v1"
            assert settings._dictionary_language_combo.currentData() == "en"
            assert not settings._online_pronunciation.isChecked()
            ctrl._llm.stream_completion.assert_not_called()
            ctrl._llm.complete_once.assert_not_called()
        assert menu._pause_action.text() == "Resume selection"
        assert menu._mode_actions["formal"].text() == "Formal English"
        assert "Paused" in menu._tray.toolTip()
        assert popup._status_label.text() == "Read-only"
        assert settings._save_btn.text() == "Save and apply"
        assert "Connected to fixture in 17 ms" in settings._status_label.text()
        assert keys._clear_btn.text() == "Clear saved key"
        for widget in (popup, keys, settings):
            check_widths(widget)
    finally:
        settings.close()
        keys.close()


def test_settings_persist_language_changes_without_retrying_auth(ctrl, app, monkeypatch):
    popup = ctrl._popup
    ctrl._last_popup_had_key_error = True
    popup.show_error(i18n.Message("missing_key"), show_key_button=True)

    def choose(dialog):
        dialog._ui_language_combo.setCurrentIndex(2)
        dialog._dictionary_language_combo.setCurrentIndex(1)
        dialog._save_btn.click()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", choose)
    ctrl._on_open_settings()
    settle(app)
    cfg, warnings = load_config(ctrl._config_path)
    assert not warnings
    assert cfg.ui.ui_language == "en" and cfg.ui.dictionary_language == "zh-CN"
    assert "No API key" in popup._error_label.text()
    assert popup._error_key_btn.text() == "Set API key"
    assert ctrl._tray._language_actions["en"].isChecked()
    update_ui_settings_in_config("zh-CN", "en", ctrl._config_path)
    ctrl._tray.reload_config_requested.emit()
    assert "尚未配置" in popup._error_label.text()
    ctrl._tray._language_actions["en"].trigger()
    assert load_config(ctrl._config_path)[0].ui.dictionary_language == "en"
    ctrl._llm.stream_completion.assert_not_called()
    ctrl._llm.update_config.assert_not_called()


def test_stream_switch_and_cache_are_bound_to_request_language(ctrl, app):
    popup = ctrl._popup
    release = threading.Event()

    def respond(**kwargs):
        if kwargs["system_prompt"] == ctrl._config.prompts.word_lookup:
            kwargs["on_chunk"]("apple")
            release.wait(timeout=3)
            return "apple\nn. 苹果"
        return "apple\nn. A fruit\ne.g. Eat an apple."

    ctrl._llm.stream_completion.side_effect = respond

    def lookup():
        ctrl._start_popup_generation("translate", "auto", "idiomatic", False)

    lookup()
    try:
        wait_until(app, lambda: popup._current_output == "apple")
        popup.set_favorite_state(True)
        ctrl._tray._language_actions["en"].trigger()
        settle(app)
        assert popup._current_output == "apple" and popup._is_streaming
        assert popup._is_word_lookup and popup._is_favorite
        assert popup._star_btn.toolTip() == "Remove from vocabulary"
        assert popup._context_badge.text() == "EN → ZH"
        assert ctrl._llm.stream_completion.call_count == 1
    finally:
        release.set()
    wait_until(app, lambda: not popup._is_streaming)
    assert ctrl._dict_store.get_cached("apple", "en") is None
    assert "苹果" in ctrl._dict_store.get_cached("apple", "zh-CN")
    lookup()
    wait_until(app, lambda: not popup._is_streaming)
    assert "A fruit" in ctrl._dict_store.get_cached("apple", "en")
    assert popup._context_badge.text() == "EN → EN"
    assert "e.g. Eat an apple." in popup._output_view.toPlainText()
    settle(app)
    check_widths(popup)
    ctrl._tray._language_actions["zh-CN"].trigger()
    assert "A fruit" in popup._current_output
    lookup()
    assert "苹果" in popup._current_output
    assert ctrl._llm.stream_completion.call_count == 2


def test_tray_hit_keeps_popup_but_regular_outside_click_closes(ctrl, monkeypatch):
    ctrl._hooks.popup_visible = True
    monkeypatch.setattr(tray.QCursor, "pos", lambda: QPoint(500, 500))
    bounds = QRect(490, 490, 20, 20)
    monkeypatch.setattr(ctrl._tray._tray, "geometry", lambda: bounds)
    ctrl._on_popup_outside_click_main()
    assert ctrl._popup.isVisible() and ctrl._hooks.popup_visible
    monkeypatch.setattr(ctrl._tray._tray, "geometry", QRect)
    ctrl._on_popup_outside_click_main()
    assert not ctrl._popup.isVisible() and not ctrl._hooks.popup_visible


def test_dictionary_inflections_share_one_model_request(ctrl, app):
    ctrl._llm.stream_completion.return_value = "run\nv. 跑步"
    for index, form in enumerate(("running", "ran", "runs")):
        ctx = SelectionContext(form, 1, 1, "msedge.exe", False, 90, 130, gesture="double_click")
        ctrl._on_probe_ready_main(ctrl._probe_seq, ctx)
        wait_until(app, lambda: not ctrl._popup._is_streaming)
        assert f"run ← {form}" in ctrl._popup._output_view.toPlainText()
        if index == 0:
            ctrl._popup._star_btn.click()
        assert ctrl._popup._is_favorite
    ctrl._llm.stream_completion.assert_called_once()
    assert ctrl._llm.stream_completion.call_args.kwargs["user_text"] == "run"
    assert ctrl._dict_store.get_cached("run") == "run\nv. 跑步"


@pytest.mark.parametrize("language", ["en", "zh-CN"])
def test_write_toolbar_fits_default_width_with_all_languages(app, language):
    from global_rewriter.config import DEFAULT_TARGET_LANGUAGES
    from global_rewriter.ui.popup import PopupWindow

    i18n.set_language(language)
    popup = PopupWindow(
        (*DEFAULT_TARGET_LANGUAGES, "日本語", "Latin (classical)"), initial_tab="write",
        initial_width=420, initial_height=300,
    )
    popup.show()
    try:
        combo = popup._write_lang_combo
        assert combo.accessibleName() == combo.toolTip() == i18n.tr("output_language")
        assert combo.isVisible() and not popup._target_lang_combo.isVisible()
        assert [combo.itemData(i) for i in range(combo.count())] == [
            "same", "en", "zh-CN", "zh-TW", "ja", "ko", "fr", "de", "es", "pt", "it", "ru", "Latin (classical)",
        ]
        for i in range(combo.count()):
            combo.setCurrentIndex(i)
            for tone in range(popup._tone_combo.count()):
                popup._tone_combo.setCurrentIndex(tone)
                hint = "write_same" if not i else "rewrite" if i == 1 else "write_target"
                popup.set_context_badges(write_hint=i18n.Message("custom" if tone == 1 else hint))
                settle(app)
                check_widths(popup)
                assert popup._tone_combo.geometry().right() < combo.geometry().left()
                assert combo.geometry().right() < popup._diff_btn.geometry().left()
                assert popup.width() <= 430 and popup.minimumWidth() <= 430
                assert popup.height() <= 320
        popup.set_active_tab("translate")
        assert not combo.isVisible() and popup._context_badge.isVisible()
        target = popup._target_lang_combo
        for code in ("pt", "it", "ru"):
            target.setCurrentIndex(target.findData(code))
            settle(app)
            assert target.isVisible() and target.currentData() == code
            assert target.currentText() == combo.itemText(combo.findData(code)) == i18n.tr(code)
            check_widths(popup)
    finally:
        popup.close()


def test_write_language_switch_translates_labels_without_resending(ctrl, app):
    popup = ctrl._popup
    ctrl._llm.stream_completion.return_value = "Edited."
    popup._tab_write_btn.click()
    wait_until(app, lambda: not popup._is_streaming)
    combo = popup._write_lang_combo
    assert combo.currentText() == "同语言润色"
    i18n.set_language("en")
    settle(app)
    assert combo.currentText() == "Match source" and popup._context_badge.text() == i18n.tr("write_same")
    assert popup.current_write_language == "same"
    ctrl._llm.stream_completion.assert_called_once()
    combo.setCurrentIndex(combo.findData("zh-CN"))
    wait_until(app, lambda: not popup._is_streaming)
    assert combo.currentText() == "Simplified Chinese" and popup._context_badge.text() == i18n.tr("write_target")
    i18n.set_language("zh-CN")
    settle(app)
    assert combo.currentText() == "简体中文" and popup._context_badge.text() == i18n.tr("write_target")
    assert popup._current_output == "Edited." and ctrl._llm.stream_completion.call_count == 2
    assert popup.current_target_language == "auto" and popup.current_write_language == "zh-CN"
    check_widths(popup)


def test_reload_removing_selected_language_discards_pending_write(ctrl, app, monkeypatch):
    popup = ctrl._popup
    pending = threading.Event()
    completed = threading.Event()

    def delayed(**kwargs):
        kwargs["on_chunk"]("partial")
        pending.wait(timeout=3)
        completed.set()
        return "late"

    ctrl._llm.stream_completion.side_effect = delayed
    popup.set_active_tab("write")
    combo = popup._write_lang_combo
    combo.setCurrentIndex(combo.findData("Latin (classical)"))
    wait_until(app, lambda: popup._current_output == "partial")
    cancel, seq = ctrl._stream_cancel_event, ctrl._popup_req_id
    monkeypatch.setattr(ctrl._hooks, "reload_hotkeys", lambda mapping: [])
    try:
        ctrl._config_path.write_text(
            '[hotkeys]\noutput_language="ja"\n[translation]\ntarget_languages=["auto","ja"]\n', encoding="utf8"
        )
        ctrl._on_reload_config()
        assert cancel.is_set() and ctrl._popup_req_id > seq
        assert combo.currentData() == "same" and not popup._is_streaming
        assert i18n.tr("ja") in ctrl._tray._mode_menu.title()
        assert not popup._current_output and not popup._copy_btn.isEnabled()
    finally:
        pending.set()
    wait_until(app, completed.is_set)
    settle(app)
    assert not popup._current_output and not ctrl._popup_cache
    ctrl._llm.stream_completion.assert_called_once()


def test_modal_save_then_pinned_dictionary_cache_on_tray_switch(ctrl, app, monkeypatch):
    class HiddenSettings(SettingsDialog):
        def exec_(self):
            self.setAttribute(Qt.WA_DontShowOnScreen)
            self._ui_language_combo.setCurrentIndex(2)
            self._dictionary_language_combo.setCurrentIndex(1)
            QTimer.singleShot(0, self._save_btn.click)
            QTimer.singleShot(2000, self.reject)
            return super().exec_()

    monkeypatch.setattr(controller, "SettingsDialog", HiddenSettings)
    ctrl._tray._open_settings.trigger()
    assert ctrl._config.ui.ui_language == "en"
    assert ctrl._config.ui.dictionary_language == "zh-CN"
    ctrl._dict_store.put_cached("apple", "苹果", "zh-CN")
    ctrl._dict_store.put_cached("apple", "fruit", "en")
    popup = ctrl._popup
    ctrl._start_popup_generation("translate", "auto", "idiomatic", False)
    assert popup._current_output == "苹果"
    assert popup._status_label.text() == "Cached"
    for lang in ("zh-CN", "en"):
        ctrl._tray._language_actions[lang].trigger()
        settle(app)
        assert popup._current_output == "苹果"
        assert popup._is_word_lookup and popup._us_audio_btn.isVisible()
        assert popup._target_lang_combo.itemData(1) == "zh-CN"
        check_widths(popup)
    assert popup._target_lang_combo.itemText(1) == "Simplified Chinese"
    popup._target_lang_combo.setCurrentIndex(1)
    settle(app)
    check_widths(popup)
    ctrl._llm.stream_completion.assert_not_called()


@pytest.mark.parametrize("source", ["env", "keyring"])
def test_ollama_preset_does_not_reuse_or_overwrite_cloud_key(ctrl, app, monkeypatch, source):
    cloud = MagicMock(return_value=("cloud-fixture", source))
    stored = MagicMock()
    removed = MagicMock()
    models = MagicMock(return_value=["qwen2.5:7b"])
    ping = MagicMock(return_value=(True, "OK"))
    monkeypatch.setattr(page_model, "get_api_key", cloud)
    monkeypatch.setattr(controller, "get_api_key", cloud)
    monkeypatch.setattr(page_model, "set_api_key", stored)
    monkeypatch.setattr(page_model, "delete_api_key", removed)
    monkeypatch.setattr(page_model.LLMClient, "list_models", models)
    monkeypatch.setattr(page_model.LLMClient, "test_connection", ping)

    def choose(dialog):
        dialog._key_edit.setText("unsaved-fixture")
        dialog._preset_combo.setCurrentIndex(next(
            i for i, p in enumerate(page_model.PROVIDER_PRESETS) if p.name == "ollama"
        ))
        assert not dialog._key_edit.text()
        cloud.reset_mock()
        dialog._key_clear_btn.click()
        dialog._fetch_btn.click()
        wait_until(app, lambda: dialog._fetch_btn.isEnabled())
        dialog._test_btn.click()
        wait_until(app, lambda: dialog._test_btn.isEnabled())
        dialog._save_btn.click()
        return dialog.result()

    monkeypatch.setattr(SettingsDialog, "exec_", choose)
    ctrl._on_open_settings()
    url = "http://127.0.0.1:11434/v1"
    models.assert_called_once_with(url, None, proxy="")
    ping.assert_called_once_with(base_url=url, model="qwen2.5:7b", api_key=None, proxy="")
    assert ctrl._request_credentials() == (url, None)
    ctrl._llm.stream_completion.return_value = "OK"
    for tab in ("translate", "write"):
        ctrl._start_popup_generation(tab, "auto", "formal", True)
        wait_until(app, lambda: not ctrl._popup._is_streaming)
        assert ctrl._llm.stream_completion.call_args.kwargs["api_key"] is None
    cloud.assert_not_called()
    stored.assert_not_called()
    removed.assert_not_called()


def test_local_startup_and_explicit_key_stay_local(tmp_path, app, monkeypatch):
    path = tmp_path / "config.toml"
    url = "http://[::1]:11434/v1"
    path.write_text(f'[api]\nbase_url = "{url}"\n', encoding="utf-8")
    cloud = MagicMock(return_value=("cloud-fixture", "env"))
    store = MagicMock()
    monkeypatch.setattr(controller, "get_api_key", cloud)
    monkeypatch.setattr(page_model, "get_api_key", cloud)
    monkeypatch.setattr(page_model, "set_api_key", store)
    ctrl = AppController(config_path=path, state_path=tmp_path / "state.json",
                         uia_worker=MagicMock(), clipboard=MagicMock(), start_hooks=False)

    def enter_local_key(dialog):
        dialog._key_edit.setText("local-fixture")
        assert dialog._effective_api_key_for_probe() == "local-fixture"
        dialog._save_btn.click()
        return dialog.result()

    try:
        ctrl._tray.notify.assert_not_called()
        monkeypatch.setattr(SettingsDialog, "exec_", enter_local_key)
        ctrl._on_set_api_key()
        assert ctrl._request_credentials() == (url, "local-fixture")
        assert "fixture" not in path.read_text(encoding="utf-8")
        cloud.assert_not_called()
        store.assert_not_called()
        path.write_text('[api]\nbase_url = "http://localhost:9000/v1"\n', encoding="utf-8")
        ctrl._on_reload_config()
        assert ctrl._request_credentials() == ("http://localhost:9000/v1", None)
    finally:
        ctrl.shutdown()


@pytest.mark.parametrize("language", ["en", "zh-CN"])
@pytest.mark.parametrize("can_move", [True, False])
def test_plaintext_dialog_default_and_button_widths(app, monkeypatch, language, can_move):
    i18n.set_language(language)

    def inspect(box):
        box.setAttribute(Qt.WA_DontShowOnScreen)
        box.show()
        settle(app)
        assert box.buttons["keep"].isDefault()
        assert box.buttons["keep"].text() == i18n.tr("plaintext_keep")
        assert len(box.buttons) == (3 if can_move else 2)
        assert ("example.test" in box.detail.text()) == can_move
        assert "private" not in box.detail.text()
        check_widths(box)
        box.close()

    monkeypatch.setattr(dialogs.ThemedMessageDialog, "exec_", inspect)
    assert tray.ask_plaintext_action(can_move, "https://example.test/private") == "keep"


@pytest.mark.parametrize("language", ["en", "zh-CN"])
@pytest.mark.parametrize("gesture", ["double_click", "drag"])
def test_offline_card_needs_no_cloud_key_then_explicit_deep_dive(
    ctrl, app, ecdict_packs, language, gesture, monkeypatch
):
    i18n.set_language(language)
    ctrl._offline_dict.import_file(ecdict_packs / "ecdict-standard.sqlite.gz")
    ctrl._request_credentials = MagicMock(return_value=("https://api.example.test/v1", None))
    ctrl._active_selection = SelectionContext("running", 1, 1, "msedge.exe", False, 30, 60, gesture=gesture)
    popup = ctrl._popup
    ctrl._start_popup_generation("translate", "auto", "formal", False)
    settle(app)
    assert "run ← running" in popup._output_view.toPlainText()
    assert ("move quickly" if language == "en" else "跑步") in popup._current_output
    assert popup._status_label.text() == i18n.tr("dict_hit")
    assert popup._deep_dive_btn.isVisible()
    assert popup._deep_dive_btn.text() == i18n.tr("dict_ai")
    ctrl._request_credentials.assert_not_called()
    ctrl._llm.stream_completion.assert_not_called()
    check_widths(popup)
    popup._deep_dive_btn.click()
    settle(app)
    assert popup._error_key_btn.isVisible()
    assert popup._error_label.text() == i18n.tr("missing_key")
    ctrl._llm.stream_completion.assert_not_called()
    check_widths(popup)
    ctrl._request_credentials.return_value = ("http://127.0.0.1:11434/v1", None)
    ctrl._llm.stream_completion.return_value = "run\nv. to move\ne.g. Run a mile."
    popup._deep_dive_btn.click()
    wait_until(app, lambda: not popup._is_streaming)
    ctrl._llm.stream_completion.assert_called_once()
    args = ctrl._llm.stream_completion.call_args.kwargs
    assert args["user_text"] == "run" and "collocations" in args["system_prompt"]
    assert args["api_key"] is None and args["expected_base_url"].startswith("http://127.")
    assert not popup._deep_dive_btn.isVisible() and "mile" in popup._current_output
    assert ctrl._dict_store.get_cached("run", language) is None
    popup._star_btn.click()
    saved, = ctrl._dict_store.list_favorites()
    assert (saved.lemma, saved.source, saved.lang) == ("run", "ai", language)
    assert saved.example == "Run a mile." and saved.surface_forms == ["running"]


def test_offline_favorite_to_tray_anki_export(ctrl, app, ecdict_packs, tmp_path, monkeypatch):
    from PyQt5.QtWidgets import QFileDialog

    from global_rewriter.dict_store import DictionaryStore

    ctrl._offline_dict.import_file(ecdict_packs / "ecdict-full.sqlite.gz")
    for form in ("running", "ran", "run"):
        ctx = SelectionContext(form, 1, 1, "msedge.exe", False, 90, 130, gesture="double_click")
        ctrl._on_probe_ready_main(ctrl._probe_seq, ctx)
        settle(app)
        if form == "running":
            ctrl._popup._star_btn.click()
        assert ctrl._popup._is_favorite
        assert ctrl._dict_store.is_favorite(form)
    ctrl._llm.stream_completion.assert_not_called()
    saved, = DictionaryStore(tmp_path).list_favorites()
    assert (saved.lemma, saved.source, saved.lang) == ("run", "ecdict", "zh-CN")
    assert saved.phonetic == "/rʌn/" and saved.pos == "v. n."
    assert saved.definition == "v. 跑步\nn. 赛跑"
    assert saved.surface_forms == ["running", "ran"]
    assert {"cet4", "ielts", "collins-5", "oxford"} <= set(saved.tags)
    assert "cet4" in saved.raw_text
    assert "(1)" in ctrl._tray._export_vocab_action.text()
    monkeypatch.setattr(QFileDialog, "getSaveFileName", lambda *args: (str(tmp_path / "notes"), "Anki (*.tsv)"))
    ctrl._tray._export_vocab_action.trigger()
    rows = (tmp_path / "notes.tsv").read_text(encoding="utf8").splitlines()
    assert len(rows) == 5 and rows[3] == "#tags column:6"
    assert rows[4].split("\t") == ["run", "/rʌn/", "v. n.", "v. 跑步<br>n. 赛跑", "", " ".join(saved.tags)]
    assert ctrl._tray.notify.call_args.args[1] == i18n.tr("exported", count=1, name="notes.tsv")


def test_offline_disabled_or_miss_uses_normal_cache(ctrl, ecdict_packs):
    from dataclasses import replace

    ctrl._offline_dict.import_file(ecdict_packs / "ecdict-standard.sqlite.gz")
    ctrl._dict_store.put_cached("banana", "banana\nn. 香蕉")
    ctrl._active_selection = SelectionContext("banana", 1, 1, "msedge.exe", False, 30, 60, gesture="double_click")
    ctrl._start_popup_generation("translate", "auto", "formal", False)
    assert "香蕉" in ctrl._popup._current_output
    ctrl._config = replace(ctrl._config, dictionary=replace(ctrl._config.dictionary, offline_enabled=False))
    ctrl._popup_cache.clear()
    ctrl._dict_store.put_cached("apple", "cached result")
    ctrl._active_selection = replace(ctrl._active_selection, text="apple")
    ctrl._start_popup_generation("translate", "auto", "formal", False)
    assert ctrl._popup._current_output == "cached result" and not ctrl._popup._deep_dive_btn.isVisible()
    ctrl._llm.stream_completion.assert_not_called()


def test_pack_management_import_and_remove_is_localized_and_fits(app, ctrl, ecdict_packs, monkeypatch):
    from PyQt5.QtWidgets import QFileDialog

    dialog = SettingsDialog(ApiConfig(), offline_store=ctrl._offline_dict, initial_page="dictionary")
    dialog.setAttribute(Qt.WA_DontShowOnScreen)
    dialog.show()
    panel = dialog._dictionary_panel
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *args: (str(ecdict_packs / "ecdict-full.sqlite.gz"), ""))
    monkeypatch.setattr(dictionary_panel, "ask_confirm", lambda *a, **kw: True)
    try:
        panel.import_file.click()
        wait_until(app, lambda: not panel.busy)
        assert panel.store.info().tier == "full"
        for lang in ("en", "zh-CN"):
            i18n.set_language(lang)
            settle(app)
            assert dialog.height() <= 640 and dialog.width() <= 900
            assert dialog._scroll.horizontalScrollBar().maximum() == 0
            assert panel.enabled.text() == i18n.tr("dict_offline")
            assert i18n.tr("dict_full") in panel.status.text()
            assert panel.download.text() == i18n.tr("dict_download")
            check_widths(dialog)
        panel.remove.click()
        assert panel.store.info() is None and panel.status.text() == i18n.tr("dict_missing")
        panel.enabled.setChecked(False)
        dialog._save_btn.click()
        assert not dialog.result_offline_enabled
    finally:
        dialog.close()


def test_pack_download_can_cancel_without_installing(app, ctrl, monkeypatch):
    from global_rewriter.ecdict_store import PackCancelled

    operations = []

    def download(tier, *, manifest_url, proxy, progress, cancel):
        operations.append((tier, manifest_url, proxy))
        progress(50, 100)
        assert cancel.wait(4)
        raise PackCancelled()

    monkeypatch.setattr(ctrl._offline_dict, "download", download)
    dialog = SettingsDialog(ApiConfig(), offline_store=ctrl._offline_dict, initial_page="dictionary")
    panel = dialog._dictionary_panel
    panel.tier.setCurrentIndex(1)
    panel.download.click()
    wait_until(app, lambda: "50%" in panel.status.text())
    assert not dialog._save_btn.isEnabled() and not panel.import_file.isEnabled()
    panel.download.click()
    wait_until(app, lambda: not panel.busy)
    assert operations == [("full", "", "")]
    assert dialog._save_btn.isEnabled()
    assert not panel.store.path.exists()
    assert panel.status.text() == i18n.tr("cancelled")
    dialog.close()


def test_ocr_actions_and_settings_fit_default_windows_in_both_languages(ctrl, app, monkeypatch):
    monkeypatch.setattr(page_ocr.WindowsOcrEngine, "available_languages", lambda: ("en-US", "zh-Hans-CN"))
    settings = SettingsDialog(
        ctrl._config.api, ocr_config=ctrl._config.ocr, ocr_shortcut="Alt+Q", initial_page="ocr"
    )
    settings.show()
    popup = ctrl._popup
    try:
        settings._ocr_model.setText("qwen2.5vl")
        settings._ocr_language.setCurrentIndex(2)
        settings._ocr_engine.setCurrentIndex(1)
        popup.set_ocr_actions(copy=True, vision=True)
        popup.set_offline_card(True)
        popup.set_context_badges(translate_direction=("dictionary", "en"))
        popup.show_cached_result("dictionary", True, i18n.Message("dict_hit"))
        for lang in ("en", "zh-CN"):
            i18n.set_language(lang)
            settle(app)
            assert settings._ocr_language.currentData() == "zh-Hans-CN"
            assert settings._ocr_model.text() == "qwen2.5vl" and settings._ocr_privacy.isVisible()
            assert settings._ocr_engine.currentText() == i18n.tr("ocr_remote")
            assert settings._ocr_language.itemText(0) == i18n.tr("ocr_auto")
            assert settings._ocr_shortcut.text() == "Alt+Q" and settings._ocr_shortcut.isVisible()
            assert ctrl._tray._ocr_action.text() == i18n.tr("ocr_menu") + "\tCtrl+Alt+Q"
            assert popup._ocr_copy_btn.text() == i18n.tr("ocr_copy")
            assert popup._ocr_vision_btn.text() == i18n.tr("ocr_again")
            assert popup._ocr_copy_btn.geometry().right() < popup._ocr_vision_btn.geometry().left()
            assert settings._scroll.horizontalScrollBar().maximum() == 0
            assert settings.height() == 540 and settings.width() == 760
            check_widths(settings)
            for tab in ("write", "translate"):
                popup.set_active_tab(tab)
                settle(app)
                check_widths(popup)
                assert popup.width() <= 430 and popup.height() <= 320
            popup.set_ocr_actions(vision=True)
            popup.show_error(i18n.Message("ocr_no_language_pack"))
            settle(app)
            assert popup._ocr_vision_btn.text() == i18n.tr("ocr_retry")
            check_widths(popup)
            popup.set_ocr_actions(copy=True, vision=True)
            popup.show_cached_result("dictionary", True, i18n.Message("dict_hit"))
        settings._ocr_engine.setCurrentIndex(0)
        assert settings._ocr_language.isEnabled() and not settings._ocr_privacy.isVisible()
        settings._ocr_fallback.setChecked(True)
        assert settings._ocr_privacy.isVisible()
    finally:
        settings.close()


@pytest.mark.parametrize("available", [True, False])
def test_update_dialog_labels_and_status_fit_after_retranslation(ctrl, app, available):
    from global_rewriter import __version__
    from global_rewriter.ui.update_dialog import UpdateDialog
    from global_rewriter.update_checker import RELEASES_PAGE_URL, UpdateInfo

    settings = SettingsDialog(ctrl._config.api, initial_page="about")
    settings.show()
    info = UpdateInfo(
        __version__, "1.10.0", True, RELEASES_PAGE_URL + "/tag/v1.10.0", "2026-12-10T03:00:00Z",
        "A very long release summary\n" * 40,
    )
    dialog = UpdateDialog(info if available else i18n.Message("update_rate_limited"), ctrl._clipboard)
    dialog.show()
    try:
        settings.set_update_status(i18n.Message("update_latest", version=__version__))
        for lang in ("en", "zh-CN", "en"):
            i18n.set_language(lang)
            settle(app)
            assert ctrl._tray._update_action.text() == i18n.tr("update_menu")
            assert settings._update_btn.text() == i18n.tr("update_check")
            assert settings._update_status.text() == i18n.tr("update_latest", version=__version__)
            assert settings._version_label.text().endswith("v" + __version__)
            assert dialog._open.text() == i18n.tr("update_open" if available else "update_browser")
            assert dialog._later.text() == i18n.tr("update_later")
            assert dialog._later.geometry().right() < dialog._open.geometry().left()
            assert dialog.width() <= 520 and dialog.height() <= 370
            if available:
                assert dialog._version.text().strip().endswith("v1.10.0")
                assert dialog._date.text() == i18n.tr("update_published", date="2026-12-10")
                assert dialog._notes.toPlainText() == info.notes
                assert dialog._copy.text() == i18n.tr("update_scoop")
                assert dialog._copy.geometry().right() < dialog._open.geometry().left()
                assert dialog._notes.verticalScrollBar().maximum() > 0
            else:
                assert dialog._feedback.text() == i18n.tr("update_rate_limited")
            check_widths(settings)
            check_widths(dialog)
    finally:
        settings.close()
        dialog.close()
