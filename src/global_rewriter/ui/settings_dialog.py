"""Dark Settings & Model Switcher dialog (provider presets, /models fetch, ping test)."""

from __future__ import annotations

import threading
from dataclasses import dataclass, replace

from PyQt5.QtCore import QSignalBlocker, QPointF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (
    QApplication,
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)


from global_rewriter import APP_NAME, __version__
from global_rewriter.config import ApiConfig, DictionaryConfig, OcrConfig, UiConfig
from global_rewriter.ecdict_store import ECDictStore
from global_rewriter.i18n import LANGUAGES, STRINGS, Message, language_events, render, tr
from global_rewriter.llm_client import LLMClient, LLMError, is_loopback_url
from global_rewriter.ocr_engine import WindowsOcrEngine
from global_rewriter.secrets_store import (
    ENV_VAR_NAME,
    delete_api_key,
    get_api_key,
    mask_api_key,
    provider_slot_for_url,
    set_api_key,
)
from global_rewriter.ui.dictionary_panel import DictionaryPanel
from global_rewriter.win32_dpi import apply_win11_dark_rounded


def needs_http_warning(base_url: str) -> bool:
    return base_url.strip().lower().startswith("http://") and not is_loopback_url(base_url)


class _DarkChevronCombo(QComboBox):
    """Flat dark QComboBox with clean anti-aliased chevron matching PopupWindow."""

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setPen(QPen(QColor("#C8CCD4"), 1.5, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        cx = self.width() - 14.0
        cy = self.height() / 2.0 + 0.5
        p.drawLine(QPointF(cx - 4.0, cy - 2.0), QPointF(cx, cy + 2.0))
        p.drawLine(QPointF(cx, cy + 2.0), QPointF(cx + 4.0, cy - 2.0))
        p.end()

@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    models: tuple[str, ...]


PROVIDER_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset("DeepSeek", "https://api.deepseek.com/v1", ("deepseek-chat", "deepseek-reasoner")),
    ProviderPreset("OpenAI", "https://api.openai.com/v1", ("gpt-4o-mini", "gpt-4.1-mini", "gpt-4o")),
    ProviderPreset(
        "gemini",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    ),
    ProviderPreset(
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        ("openai/gpt-4o-mini", "anthropic/claude-3.5-haiku", "google/gemini-2.5-flash"),
    ),
    ProviderPreset("ollama", "http://127.0.0.1:11434/v1", ("qwen2.5:7b", "llama3.1:8b")),
    ProviderPreset("custom_provider", "", ()),
)

SETTINGS_DARK_QSS = """
QDialog, QWidget#SettingsBody, QScrollArea {
    background-color: #212224;
    color: #ECEEF0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel, QCheckBox {
    color: #D2D5DC;
}
QLabel#HttpWarning {
    color: #FFD18A;
    background-color: #412E1B;
    border: 1px solid #AC712D;
    border-radius: 6px;
    padding: 8px;
    font-size: 13px;
}
QLabel#TitleLabel {
    color: #FFFFFF;
    font-size: 15px;
    font-weight: 600;
}
QLabel#SubHint {
    color: #8D929B;
    font-size: 12px;
}
QLabel#TestStatus[kind="ok"] {
    color: #4ADE80;
    font-size: 12.5px;
}
QLabel#TestStatus[kind="err"] {
    color: #F87171;
    font-size: 12.5px;
}
QLabel#TestStatus[kind="info"] {
    color: #9BA0AA;
    font-size: 12.5px;
}
QLineEdit, QComboBox {
    background-color: #26272A;
    color: #F4F5F7;
    border: 1px solid #3E4046;
    border-radius: 7px;
    padding: 6px 10px;
    min-height: 22px;
    font-size: 13px;
}
QLineEdit:focus, QComboBox:focus {
    border-color: #1262D6;
}
QComboBox {
    padding-right: 28px;
}
QComboBox::drop-down {
    border: none;
    width: 24px;
    background: transparent;
}
QComboBox::down-arrow {
    image: none;
    border: none;
}
QComboBox QAbstractItemView {
    background-color: #25262A;
    color: #ECEEF0;
    border: 1px solid #42444B;
    selection-background-color: #1262D6;
    selection-color: #FFFFFF;
    outline: none;
}
QPushButton {
    background-color: #2B2C30;
    color: #E2E4E8;
    border: 1px solid #3C3E44;
    border-radius: 7px;
    padding: 6px 12px;
    font-size: 12.5px;
}
QPushButton:hover {
    background-color: #35373C;
    color: #FFFFFF;
    border-color: #4F525A;
}
QPushButton:disabled {
    background-color: #252629;
    color: #65686F;
    border-color: #313338;
}
QPushButton#PrimaryBtn {
    background-color: #1262D6;
    color: #FFFFFF;
    border: 1px solid #2675EA;
    font-weight: 600;
    padding: 6px 16px;
}
QPushButton#PrimaryBtn:hover {
    background-color: #1B70EA;
}
QPushButton#DangerBtn {
    background-color: #332022;
    color: #F4B0B6;
    border: 1px solid #6E3036;
}
QPushButton#DangerBtn:hover {
    background-color: #47262A;
}
"""


class SettingsDialog(QDialog):
    """Unified dark dialog for switching providers/models, managing API keys, and testing latency."""

    _sig_models_loaded = pyqtSignal(list, object)  # models, error_msg
    _sig_test_done = pyqtSignal(bool, object)
    open_config_file_requested = pyqtSignal()
    check_updates_requested = pyqtSignal()

    def __init__(
        self, api_config: ApiConfig, parent=None, *, ui_config: UiConfig | None = None,
        local_api_key: str | None = None,
        dictionary_config: DictionaryConfig | None = None, offline_store: ECDictStore | None = None,
        ocr_config: OcrConfig | None = None, ocr_shortcut: str = "Ctrl+Alt+Q",
    ) -> None:
        super().__init__(parent)
        self._initial_cfg = api_config
        self.result_ocr = ocr_config or OcrConfig()
        self._ocr_shortcut = ocr_shortcut
        self.result_local_api_key = local_api_key if is_loopback_url(api_config.base_url) else None
        self._initial_ui = ui_config or UiConfig(ui_language=language_events.preference)
        self.result_ui_language = self._initial_ui.ui_language
        self.result_dictionary_language = self._initial_ui.dictionary_language
        self._last_ui_preference = language_events.preference
        self._status_message = ""
        self._update_message = ""
        self._form_labels = {}
        self._suppress_preset_sync = False

        self.result_base_url = api_config.base_url
        self.result_model = api_config.model
        self.result_proxy = api_config.proxy
        self.result_online_pronunciation = api_config.online_pronunciation
        self._dictionary_config = dictionary_config or DictionaryConfig()
        self._offline_store = offline_store or ECDictStore()
        self.result_offline_enabled = self._dictionary_config.offline_enabled
        self._closing = False
        self.api_key_changed = False

        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowContextHelpButtonHint) | Qt.WindowStaysOnTopHint
        )
        self.setMinimumWidth(640)
        self.setStyleSheet(SETTINGS_DARK_QSS)

        self._sig_models_loaded.connect(self._on_models_loaded)
        self._sig_test_done.connect(self._on_test_done)

        self._build_ui()
        self._load_initial_values()
        self._base_url_edit.textChanged.connect(self._on_endpoint_changed)
        if self.result_local_api_key:
            self._key_edit.setText(self.result_local_api_key)
        self.retranslate()
        language_events.changed.connect(self.retranslate)

        height = QApplication.primaryScreen().availableGeometry().height()
        self.resize(700, min(620, max(380, height - 80)))
        self.winId()
        apply_win11_dark_rounded(int(self.winId()), border_rgb=(55, 57, 62))

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        self._title = QLabel("", self)
        self._title.setObjectName("TitleLabel")
        root.addWidget(self._title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        def add_row(key, field):
            label = QLabel(self)
            self._form_labels[key] = label
            form.addRow(label, field)

        # 1. Provider preset
        self._preset_combo = _DarkChevronCombo(self)
        for preset in PROVIDER_PRESETS:
            self._preset_combo.addItem(preset.name, preset)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        add_row("provider", self._preset_combo)

        # 2. Base URL
        self._base_url_edit = QLineEdit(self)
        self._base_url_edit.setPlaceholderText("https://api.deepseek.com/v1")
        add_row("url", self._base_url_edit)
        self._http_warning = QLabel(self)
        self._http_warning.setObjectName("HttpWarning")
        self._http_warning.setWordWrap(True)
        self._http_warning.hide()
        form.addRow(self._http_warning)
        self._base_url_edit.textChanged.connect(self._update_http_warning)

        # 3. Model combobox (editable) + Fetch /models button
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        self._model_combo = _DarkChevronCombo(self)
        self._model_combo.setEditable(True)
        self._model_combo.setInsertPolicy(QComboBox.NoInsert)
        self._fetch_btn = QPushButton("", self)
        self._fetch_btn.setCursor(Qt.PointingHandCursor)
        self._fetch_btn.clicked.connect(self._on_fetch_models)
        model_row.addWidget(self._model_combo, 1)
        model_row.addWidget(self._fetch_btn)
        add_row("model", model_row)

        # 4. API Key (Windows Credential Manager)
        key_col = QVBoxLayout()
        key_col.setSpacing(5)
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self._key_edit = QLineEdit(self)
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_toggle_btn = QPushButton("", self)
        self._key_toggle_btn.setCheckable(True)
        self._key_toggle_btn.setCursor(Qt.PointingHandCursor)
        self._key_toggle_btn.toggled.connect(self._toggle_key_visibility)
        self._key_clear_btn = QPushButton("", self)
        self._key_clear_btn.setObjectName("DangerBtn")
        self._key_clear_btn.setCursor(Qt.PointingHandCursor)
        self._key_clear_btn.clicked.connect(self._on_clear_key)
        key_row.addWidget(self._key_edit, 1)
        key_row.addWidget(self._key_toggle_btn)
        key_row.addWidget(self._key_clear_btn)

        self._key_status_label = QLabel("", self)
        self._key_status_label.setTextFormat(Qt.PlainText)
        self._key_status_label.setObjectName("SubHint")
        self._key_status_label.setWordWrap(True)
        key_col.addLayout(key_row)
        key_col.addWidget(self._key_status_label)
        add_row("key_label", key_col)

        # 5. Proxy
        self._proxy_edit = QLineEdit(self)
        add_row("proxy", self._proxy_edit)

        self._ui_language_combo = _DarkChevronCombo(self)
        self._dictionary_language_combo = _DarkChevronCombo(self)
        for code in LANGUAGES:
            self._ui_language_combo.addItem("", code)
            self._dictionary_language_combo.addItem("", code)
        add_row("interface", self._ui_language_combo)
        add_row("definitions", self._dictionary_language_combo)
        self._online_pronunciation = QCheckBox(self)
        form.addRow(self._online_pronunciation)

        self._ocr_enabled = QCheckBox(self)
        self._ocr_enabled.setChecked(self.result_ocr.enabled)
        form.addRow(self._ocr_enabled)
        self._ocr_engine = _DarkChevronCombo(self)
        for engine in ("windows", "vision"):
            self._ocr_engine.addItem("", engine)
        self._ocr_engine.setCurrentIndex(self._ocr_engine.findData(self.result_ocr.engine))
        add_row("ocr_engine", self._ocr_engine)
        self._ocr_language = _DarkChevronCombo(self)
        self._ocr_language.addItem("", "auto")
        for tag in dict.fromkeys((*WindowsOcrEngine.available_languages(), self.result_ocr.language)):
            if tag != "auto":
                self._ocr_language.addItem(tag, tag)
        self._ocr_language.setCurrentIndex(self._ocr_language.findData(self.result_ocr.language))
        add_row("ocr_language", self._ocr_language)
        self._ocr_model = QLineEdit(self.result_ocr.vision_model, self)
        add_row("ocr_model", self._ocr_model)
        self._ocr_fallback = QCheckBox(self)
        self._ocr_fallback.setChecked(self.result_ocr.auto_fallback_to_vision)
        form.addRow(self._ocr_fallback)
        self._ocr_privacy = QLabel(self)
        self._ocr_privacy.setWordWrap(True)
        self._ocr_privacy.setObjectName("SubHint")
        form.addRow(self._ocr_privacy)
        self._ocr_enabled.toggled.connect(self._sync_ocr)
        self._ocr_engine.currentIndexChanged.connect(self._sync_ocr)
        self._ocr_fallback.toggled.connect(self._sync_ocr)
        self._sync_ocr()

        self._scroll = QScrollArea(self)
        self._scroll.setWidgetResizable(True)
        self._scroll.setFrameShape(QFrame.NoFrame)
        body = QWidget()
        body.setObjectName("SettingsBody")
        body_layout = QVBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 8, 0)
        body_layout.addLayout(form)
        self._dictionary_panel = DictionaryPanel(
            self._offline_store, self._dictionary_config, _DarkChevronCombo(body), body
        )
        self._dictionary_panel.download.clicked.connect(
            lambda: self._dictionary_panel.start(proxy=self._proxy_edit.text().strip())
        )
        body_layout.addWidget(self._dictionary_panel)
        body_layout.addStretch()
        self._scroll.setWidget(body)
        root.addWidget(self._scroll, 1)

        # Test connection strip
        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self._test_btn = QPushButton("", self)
        self._test_btn.setCursor(Qt.PointingHandCursor)
        self._test_btn.clicked.connect(self._on_test_connection)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("TestStatus")
        self._status_label.setProperty("kind", "info")
        self._status_label.setWordWrap(True)

        test_row.addWidget(self._test_btn)
        test_row.addWidget(self._status_label, 1)
        root.addLayout(test_row)

        update_row = QHBoxLayout()
        self._version_label = QLabel(f"{APP_NAME} v{__version__}", self)
        self._version_label.setObjectName("SubHint")
        self._update_btn = QPushButton(self)
        self._update_btn.setCursor(Qt.PointingHandCursor)
        self._update_btn.setAutoDefault(False)
        self._update_btn.clicked.connect(self.check_updates_requested.emit)
        self._update_status = QLabel(self)
        self._update_status.setTextFormat(Qt.PlainText)
        self._update_status.setObjectName("TestStatus")
        self._update_status.setWordWrap(True)
        update_row.addWidget(self._version_label)
        update_row.addWidget(self._update_btn)
        update_row.addWidget(self._update_status, 1)
        root.addLayout(update_row)

        # Footer action bar
        footer = QHBoxLayout()
        footer.setSpacing(8)
        self._open_cfg_btn = QPushButton("", self)
        self._open_cfg_btn.setCursor(Qt.PointingHandCursor)
        self._open_cfg_btn.clicked.connect(self.open_config_file_requested.emit)

        self._cancel_btn = QPushButton("", self)
        self._cancel_btn.setCursor(Qt.PointingHandCursor)
        self._cancel_btn.clicked.connect(self.reject)

        self._save_btn = QPushButton("", self)
        self._save_btn.setObjectName("PrimaryBtn")
        self._save_btn.setCursor(Qt.PointingHandCursor)
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self._on_save)
        self._dictionary_panel.busy_changed.connect(self._pack_busy_changed)

        footer.addWidget(self._open_cfg_btn)
        footer.addStretch(1)
        footer.addWidget(self._cancel_btn)
        footer.addWidget(self._save_btn)
        root.addLayout(footer)

    def set_update_status(self, message: str = "", *, busy: bool = False, error: bool = False) -> None:
        self._update_btn.setEnabled(not busy)
        self._update_message = message
        self._update_status.setText(render(message))
        self._update_status.setProperty("kind", "info" if busy else "err" if error else "ok")
        self._update_status.style().unpolish(self._update_status)
        self._update_status.style().polish(self._update_status)

    def _sync_ocr(self) -> None:
        enabled = self._ocr_enabled.isChecked()
        vision = self._ocr_engine.currentData() == "vision"
        self._ocr_engine.setEnabled(enabled)
        self._ocr_model.setEnabled(enabled)
        self._ocr_language.setEnabled(enabled and not vision)
        self._ocr_fallback.setEnabled(enabled and not vision)
        self._ocr_privacy.setVisible(enabled and (vision or self._ocr_fallback.isChecked()))

    def _pack_busy_changed(self, busy: bool) -> None:
        self._save_btn.setEnabled(not busy)
        if self._closing and not busy:
            super().reject()

    def reject(self) -> None:
        if self._dictionary_panel.busy:
            self._closing = True
            self._dictionary_panel.cancel()
            return
        super().reject()

    def _load_initial_values(self) -> None:
        self._suppress_preset_sync = True
        try:
            cur_url = self._initial_cfg.base_url.rstrip("/")
            matched_idx = len(PROVIDER_PRESETS) - 1
            for idx, preset in enumerate(PROVIDER_PRESETS):
                if preset.base_url and preset.base_url.rstrip("/") == cur_url:
                    matched_idx = idx
                    break
            self._preset_combo.setCurrentIndex(matched_idx)
            self._base_url_edit.setText(cur_url)
            self._proxy_edit.setText(self._initial_cfg.proxy)
            self._online_pronunciation.setChecked(self._initial_cfg.online_pronunciation)
            self._ui_language_combo.setCurrentIndex(LANGUAGES.index(self.result_ui_language))
            self._dictionary_language_combo.setCurrentIndex(LANGUAGES.index(self.result_dictionary_language))

            self._populate_models(PROVIDER_PRESETS[matched_idx].models, self._initial_cfg.model)
        finally:
            self._suppress_preset_sync = False
        self._refresh_key_status()

    def _populate_models(self, models: tuple[str, ...] | list[str], selected: str) -> None:
        self._model_combo.clear()
        seen: list[str] = []
        if selected.strip():
            seen.append(selected.strip())
        for m in models:
            if m and m not in seen:
                seen.append(m)
        for m in seen:
            self._model_combo.addItem(m)
        self._model_combo.setCurrentText(selected.strip() or (seen[0] if seen else ""))

    def _update_http_warning(self, url: str) -> None:
        self._http_warning.setVisible(needs_http_warning(url))

    def retranslate(self) -> None:
        self._dictionary_panel.retranslate()
        self.setWindowTitle(f"{APP_NAME} — {tr('settings')}")
        self._title.setText(tr("settings"))
        for key, label in self._form_labels.items():
            label.setText(tr(key))
        with QSignalBlocker(self._preset_combo):
            for index, preset in enumerate(PROVIDER_PRESETS):
                name = tr(preset.name) if preset.name in ("gemini", "ollama", "custom_provider") else preset.name
                self._preset_combo.setItemText(index, name)
        with QSignalBlocker(self._ui_language_combo), QSignalBlocker(self._dictionary_language_combo):
            for i, code in enumerate(LANGUAGES):
                name = tr("system") if code == "auto" else STRINGS[code][code]
                self._ui_language_combo.setItemText(i, name)
                key = {"auto": "follow", "en": "definitions_en", "zh-CN": "definitions_zh"}[code]
                self._dictionary_language_combo.setItemText(i, tr(key))
            if self._ui_language_combo.currentData() == self._last_ui_preference:
                self._ui_language_combo.setCurrentIndex(LANGUAGES.index(language_events.preference))
            self._last_ui_preference = language_events.preference
        self._http_warning.setText(tr("http_warning"))
        self._http_warning.ensurePolished()
        content_width = self.minimumWidth() - self.layout().contentsMargins().left() * 2
        self._http_warning.setMinimumHeight(self._http_warning.heightForWidth(content_width))
        self._fetch_btn.setText(tr("fetch"))
        self._fetch_btn.setToolTip(tr("fetch_tip"))
        self._key_edit.setPlaceholderText(tr("key_optional" if self._local else "key_keep"))
        self._key_toggle_btn.setText(tr("hide" if self._key_toggle_btn.isChecked() else "show"))
        self._key_clear_btn.setText(tr("clear"))
        self._show_key_status()
        self._proxy_edit.setPlaceholderText(tr("proxy_hint"))
        self._online_pronunciation.setText(tr("online"))
        self._online_pronunciation.setToolTip(tr("online_tip"))
        shortcut = "   " + self._ocr_shortcut.replace("&", "&&") if self._ocr_shortcut else ""
        self._ocr_enabled.setText(tr("ocr_enabled") + shortcut)
        self._ocr_engine.setItemText(0, tr("ocr_local"))
        self._ocr_engine.setItemText(1, tr("ocr_remote"))
        self._ocr_language.setItemText(0, tr("ocr_auto"))
        self._ocr_model.setPlaceholderText(tr("ocr_placeholder"))
        self._ocr_fallback.setText(tr("ocr_fallback"))
        self._ocr_privacy.setText(tr("ocr_privacy"))
        self._test_btn.setText(tr("test"))
        self._update_btn.setText(tr("update_check"))
        self._update_status.setText(render(self._update_message))
        self._status_label.setText(render(self._status_message))
        self._open_cfg_btn.setText(tr("advanced"))
        self._cancel_btn.setText(tr("cancel"))
        self._save_btn.setText(tr("apply"))

    def _on_endpoint_changed(self, url: str) -> None:
        # Never carry an unsaved credential across endpoints.
        self._key_edit.clear()
        self._key_toggle_btn.setChecked(False)
        with QSignalBlocker(self._preset_combo):
            index = next(
                (i for i, preset in enumerate(PROVIDER_PRESETS) if preset.base_url == url.strip().rstrip("/")),
                len(PROVIDER_PRESETS) - 1,
            )
            self._preset_combo.setCurrentIndex(index)
        self._refresh_key_status()

    def _refresh_key_status(self) -> None:
        url = self._base_url_edit.text()
        self._local = is_loopback_url(url)
        self._key_clear_btn.setEnabled(self._local or bool(provider_slot_for_url(url)))
        self._key_edit.setPlaceholderText(tr("key_optional" if self._local else "key_keep"))
        key, source = (None, "local") if self._local else get_api_key(url)
        if source == "local":
            self._key_status = Message("key_local")
        elif source == "env":
            self._key_status = Message("key_env", name=ENV_VAR_NAME, mask=mask_api_key(key))
        elif source == "keyring":
            self._key_status = Message("key_store", mask=mask_api_key(key))
        else:
            self._key_status = Message("key_empty")
        self._show_key_status()

    def _show_key_status(self) -> None:
        label = self._key_status_label
        label.setText(render(self._key_status))
        label.ensurePolished()
        # The form may already be visible when a new locale or endpoint wraps the hint.
        label.setMinimumHeight(label.heightForWidth(max(360, label.width())))

    def _set_status(self, message: str, kind: str = "info") -> None:
        self._status_message = message
        self._status_label.setText(render(message))
        self._status_label.setProperty("kind", kind)
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)

    def _on_preset_changed(self, index: int) -> None:
        if self._suppress_preset_sync or index < 0:
            return
        preset: ProviderPreset = self._preset_combo.itemData(index)
        if not preset:
            return
        self._base_url_edit.setText(preset.base_url)
        if preset.models:
            self._populate_models(preset.models, preset.models[0])

    def _toggle_key_visibility(self, checked: bool) -> None:
        self._key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._key_toggle_btn.setText(tr("hide" if checked else "show"))

    def _effective_api_key_for_probe(self) -> str | None:
        typed = self._key_edit.text().strip()
        if self._local:
            return typed or None
        stored, source = get_api_key(self._base_url_edit.text())
        return stored if source == "env" else typed or stored

    def _on_clear_key(self) -> None:
        if self._local:
            self._key_edit.clear()
            return
        try:
            delete_api_key(self._base_url_edit.text())
            self._key_edit.clear()
            self.api_key_changed = True
            self._refresh_key_status()
            self._set_status(Message("key_cleared"), "info")
        except Exception:
            QMessageBox.critical(self, APP_NAME, tr("key_clear_error"))

    def _on_fetch_models(self) -> None:
        base_url = self._base_url_edit.text().strip()
        if not base_url:
            self._set_status(Message("need_url"), "err")
            return
        api_key = self._effective_api_key_for_probe()
        proxy = self._proxy_edit.text().strip()

        self._fetch_btn.setEnabled(False)
        self._set_status(Message("fetching"), "info")

        def _worker() -> None:
            try:
                models = LLMClient.list_models(base_url, api_key, proxy=proxy)
                self._sig_models_loaded.emit(models, "")
            except LLMError as exc:
                self._sig_models_loaded.emit([], exc.user_message)
            except Exception:
                self._sig_models_loaded.emit([], Message("fetch_error"))

        threading.Thread(target=_worker, name="GlobalRewriter-Models", daemon=True).start()

    def _on_models_loaded(self, models: list[str], error_msg: str) -> None:
        self._fetch_btn.setEnabled(True)
        if error_msg:
            self._set_status(error_msg, "err")
            return
        if not models:
            self._set_status(Message("no_models"), "info")
            return
        current = self._model_combo.currentText().strip()
        self._populate_models(models, current if current in models else models[0])
        self._set_status(Message("fetched", count=len(models)), "ok")

    def _on_test_connection(self) -> None:
        base_url = self._base_url_edit.text().strip()
        model = self._model_combo.currentText().strip()
        if not base_url or not model:
            self._set_status(Message("need_model"), "err")
            return
        api_key = self._effective_api_key_for_probe()
        proxy = self._proxy_edit.text().strip()

        self._test_btn.setEnabled(False)
        self._set_status(Message("testing"), "info")

        def _worker() -> None:
            try:
                ok, msg = LLMClient.test_connection(
                    base_url=base_url, model=model, api_key=api_key, proxy=proxy
                )
            except Exception:
                ok, msg = False, Message("test_error")
            self._sig_test_done.emit(ok, msg)

        threading.Thread(target=_worker, name="GlobalRewriter-Ping", daemon=True).start()

    def _on_test_done(self, ok: bool, msg: str) -> None:
        self._test_btn.setEnabled(True)
        self._set_status(msg, "ok" if ok else "err")

    def _on_save(self) -> None:
        base_url = self._base_url_edit.text().strip().rstrip("/")
        model = self._model_combo.currentText().strip()
        proxy = self._proxy_edit.text().strip()

        if not base_url:
            QMessageBox.warning(self, APP_NAME, tr("need_url"))
            return
        if not model:
            QMessageBox.warning(self, APP_NAME, tr("need_model"))
            return

        new_key = self._key_edit.text().strip()
        if is_loopback_url(base_url):
            self.api_key_changed = self.result_local_api_key != (new_key or None)
            self.result_local_api_key = new_key or None
        elif new_key:
            try:
                set_api_key(new_key, base_url)
                self.api_key_changed = True
            except Exception:
                QMessageBox.critical(self, APP_NAME, tr("key_save_error"))
                return

        self.result_base_url = base_url
        self.result_model = model
        self.result_proxy = proxy
        self.result_online_pronunciation = self._online_pronunciation.isChecked()
        self.result_offline_enabled = self._dictionary_panel.enabled.isChecked()
        self.result_ocr = replace(
            self.result_ocr,
            enabled=self._ocr_enabled.isChecked(),
            engine=self._ocr_engine.currentData(),
            language=self._ocr_language.currentData(),
            vision_model=self._ocr_model.text().strip(),
            auto_fallback_to_vision=self._ocr_fallback.isChecked(),
        )
        self.result_ui_language = self._ui_language_combo.currentData()
        self.result_dictionary_language = self._dictionary_language_combo.currentData()
        self.accept()
