"""DeepL-styled dark Settings & Model Switcher dialog (provider presets, /models fetch, ping test)."""

from __future__ import annotations

import threading
from dataclasses import dataclass

from PyQt5.QtCore import QPointF, Qt, pyqtSignal
from PyQt5.QtGui import QColor, QPainter, QPen
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFormLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMessageBox,
    QPushButton,
    QVBoxLayout,
)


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

from global_rewriter import APP_NAME
from global_rewriter.config import ApiConfig
from global_rewriter.llm_client import LLMClient, LLMError
from global_rewriter.secrets_store import (
    ENV_VAR_NAME,
    delete_api_key,
    get_api_key,
    mask_api_key,
    set_api_key,
)
from global_rewriter.win32_dpi import apply_win11_dark_rounded


@dataclass(frozen=True)
class ProviderPreset:
    name: str
    base_url: str
    models: tuple[str, ...]


PROVIDER_PRESETS: tuple[ProviderPreset, ...] = (
    ProviderPreset("DeepSeek", "https://api.deepseek.com/v1", ("deepseek-chat", "deepseek-reasoner")),
    ProviderPreset("OpenAI", "https://api.openai.com/v1", ("gpt-4o-mini", "gpt-4.1-mini", "gpt-4o")),
    ProviderPreset(
        "Google Gemini (OpenAI 兼容)",
        "https://generativelanguage.googleapis.com/v1beta/openai",
        ("gemini-2.5-flash", "gemini-2.5-pro", "gemini-2.0-flash"),
    ),
    ProviderPreset(
        "OpenRouter",
        "https://openrouter.ai/api/v1",
        ("openai/gpt-4o-mini", "anthropic/claude-3.5-haiku", "google/gemini-2.5-flash"),
    ),
    ProviderPreset("本地 Ollama", "http://127.0.0.1:11434/v1", ("qwen2.5:7b", "llama3.1:8b")),
    ProviderPreset("自定义 (OpenAI 兼容)", "", ()),
)

SETTINGS_DARK_QSS = """
QDialog {
    background-color: #212224;
    color: #ECEEF0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel, QCheckBox {
    color: #D2D5DC;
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

    _sig_models_loaded = pyqtSignal(list, str)  # models, error_msg
    _sig_test_done = pyqtSignal(bool, str)
    open_config_file_requested = pyqtSignal()

    def __init__(self, api_config: ApiConfig, parent=None) -> None:
        super().__init__(parent)
        self._initial_cfg = api_config
        self._suppress_preset_sync = False

        self.result_base_url = api_config.base_url
        self.result_model = api_config.model
        self.result_proxy = api_config.proxy
        self.result_online_pronunciation = api_config.online_pronunciation
        self.api_key_changed = False

        self.setWindowTitle(f"{APP_NAME} — 模型与接口设置")
        self.setWindowFlags(
            (self.windowFlags() & ~Qt.WindowContextHelpButtonHint) | Qt.WindowStaysOnTopHint
        )
        self.setMinimumWidth(490)
        self.setStyleSheet(SETTINGS_DARK_QSS)

        self._sig_models_loaded.connect(self._on_models_loaded)
        self._sig_test_done.connect(self._on_test_done)

        self._build_ui()
        self._load_initial_values()

        self.winId()
        apply_win11_dark_rounded(int(self.winId()), border_rgb=(55, 57, 62))

    def _build_ui(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(20, 18, 20, 16)
        root.setSpacing(12)

        title = QLabel("模型与 API 设置", self)
        title.setObjectName("TitleLabel")
        root.addWidget(title)

        form = QFormLayout()
        form.setLabelAlignment(Qt.AlignRight | Qt.AlignVCenter)
        form.setHorizontalSpacing(12)
        form.setVerticalSpacing(10)

        # 1. Provider preset
        self._preset_combo = _DarkChevronCombo(self)
        for preset in PROVIDER_PRESETS:
            self._preset_combo.addItem(preset.name, preset)
        self._preset_combo.currentIndexChanged.connect(self._on_preset_changed)
        form.addRow("服务商预设", self._preset_combo)

        # 2. Base URL
        self._base_url_edit = QLineEdit(self)
        self._base_url_edit.setPlaceholderText("https://api.deepseek.com/v1")
        form.addRow("接口地址", self._base_url_edit)

        # 3. Model combobox (editable) + Fetch /models button
        model_row = QHBoxLayout()
        model_row.setSpacing(8)
        self._model_combo = _DarkChevronCombo(self)
        self._model_combo.setEditable(True)
        self._model_combo.setInsertPolicy(QComboBox.NoInsert)
        self._fetch_btn = QPushButton("拉取列表", self)
        self._fetch_btn.setCursor(Qt.PointingHandCursor)
        self._fetch_btn.setToolTip("从当前接口的 /models 端点动态获取可用模型")
        self._fetch_btn.clicked.connect(self._on_fetch_models)
        model_row.addWidget(self._model_combo, 1)
        model_row.addWidget(self._fetch_btn)
        form.addRow("模型名称", model_row)

        # 4. API Key (Windows Credential Manager)
        key_col = QVBoxLayout()
        key_col.setSpacing(5)
        key_row = QHBoxLayout()
        key_row.setSpacing(6)
        self._key_edit = QLineEdit(self)
        self._key_edit.setEchoMode(QLineEdit.Password)
        self._key_edit.setPlaceholderText("留空保持现有 Key 不变；粘贴新 Key 将加密存入凭据管理器")
        self._key_toggle_btn = QPushButton("显示", self)
        self._key_toggle_btn.setCheckable(True)
        self._key_toggle_btn.setCursor(Qt.PointingHandCursor)
        self._key_toggle_btn.toggled.connect(self._toggle_key_visibility)
        self._key_clear_btn = QPushButton("清除", self)
        self._key_clear_btn.setObjectName("DangerBtn")
        self._key_clear_btn.setCursor(Qt.PointingHandCursor)
        self._key_clear_btn.clicked.connect(self._on_clear_key)
        key_row.addWidget(self._key_edit, 1)
        key_row.addWidget(self._key_toggle_btn)
        key_row.addWidget(self._key_clear_btn)

        self._key_status_label = QLabel("", self)
        self._key_status_label.setObjectName("SubHint")
        self._key_status_label.setWordWrap(True)
        key_col.addLayout(key_row)
        key_col.addWidget(self._key_status_label)
        form.addRow("API Key", key_col)

        # 5. Proxy
        self._proxy_edit = QLineEdit(self)
        self._proxy_edit.setPlaceholderText("留空自动跟随系统代理 / TUN，或填 http://127.0.0.1:10808")
        form.addRow("HTTP 代理", self._proxy_edit)

        self._online_pronunciation = QCheckBox(
            "启用在线词典发音（有道音频，关闭后仅用本机 SAPI）", self
        )
        self._online_pronunciation.setToolTip("在线发音会将单词发送至 dict.youdao.com")
        form.addRow(self._online_pronunciation)

        root.addLayout(form)

        # Test connection strip
        test_row = QHBoxLayout()
        test_row.setSpacing(10)
        self._test_btn = QPushButton("测试连接", self)
        self._test_btn.setCursor(Qt.PointingHandCursor)
        self._test_btn.clicked.connect(self._on_test_connection)

        self._status_label = QLabel("", self)
        self._status_label.setObjectName("TestStatus")
        self._status_label.setProperty("kind", "info")
        self._status_label.setWordWrap(True)

        test_row.addWidget(self._test_btn)
        test_row.addWidget(self._status_label, 1)
        root.addLayout(test_row)

        # Footer action bar
        footer = QHBoxLayout()
        footer.setSpacing(8)
        open_cfg_btn = QPushButton("高级配置 (config.toml)", self)
        open_cfg_btn.setCursor(Qt.PointingHandCursor)
        open_cfg_btn.clicked.connect(self.open_config_file_requested.emit)

        cancel_btn = QPushButton("取消", self)
        cancel_btn.setCursor(Qt.PointingHandCursor)
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("保存并生效", self)
        save_btn.setObjectName("PrimaryBtn")
        save_btn.setCursor(Qt.PointingHandCursor)
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)

        footer.addWidget(open_cfg_btn)
        footer.addStretch(1)
        footer.addWidget(cancel_btn)
        footer.addWidget(save_btn)
        root.addLayout(footer)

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

    def _refresh_key_status(self) -> None:
        key, source = get_api_key()
        if source == "env":
            self._key_status_label.setText(
                f"当前生效：环境变量 {ENV_VAR_NAME}（{mask_api_key(key)}，优先级高于凭据管理器）"
            )
        elif source == "keyring":
            self._key_status_label.setText(
                f"当前生效：Windows 凭据管理器（{mask_api_key(key)}）— 安全加密存储，绝不写进明文配置"
            )
        else:
            self._key_status_label.setText("当前尚未配置 API Key（本地 Ollama 可留空或填 ollama）")

    def _set_status(self, message: str, kind: str = "info") -> None:
        self._status_label.setText(message)
        self._status_label.setProperty("kind", kind)
        self._status_label.style().unpolish(self._status_label)
        self._status_label.style().polish(self._status_label)

    def _on_preset_changed(self, index: int) -> None:
        if self._suppress_preset_sync or index < 0:
            return
        preset: ProviderPreset = self._preset_combo.itemData(index)
        if not preset:
            return
        if preset.base_url:
            self._base_url_edit.setText(preset.base_url)
        if preset.models:
            self._populate_models(preset.models, preset.models[0])

    def _toggle_key_visibility(self, checked: bool) -> None:
        self._key_edit.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._key_toggle_btn.setText("隐藏" if checked else "显示")

    def _effective_api_key_for_probe(self) -> str | None:
        typed = self._key_edit.text().strip()
        if typed:
            return typed
        stored, _ = get_api_key()
        return stored

    def _on_clear_key(self) -> None:
        try:
            delete_api_key()
            self._key_edit.clear()
            self.api_key_changed = True
            self._refresh_key_status()
            self._set_status("已清除凭据管理器中保存的 API Key。", "info")
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"清除失败：{exc}")

    def _on_fetch_models(self) -> None:
        base_url = self._base_url_edit.text().strip()
        if not base_url:
            self._set_status("请先填写接口地址（Base URL）。", "err")
            return
        api_key = self._effective_api_key_for_probe()
        proxy = self._proxy_edit.text().strip()

        self._fetch_btn.setEnabled(False)
        self._set_status("正在拉取可用模型列表…", "info")

        def _worker() -> None:
            try:
                models = LLMClient.list_models(base_url, api_key, proxy=proxy)
                self._sig_models_loaded.emit(models, "")
            except LLMError as exc:
                self._sig_models_loaded.emit([], exc.user_message)
            except Exception:
                self._sig_models_loaded.emit([], "拉取模型列表失败，请检查地址与网络。")

        threading.Thread(target=_worker, name="GlobalRewriter-Models", daemon=True).start()

    def _on_models_loaded(self, models: list[str], error_msg: str) -> None:
        self._fetch_btn.setEnabled(True)
        if error_msg:
            self._set_status(error_msg, "err")
            return
        if not models:
            self._set_status("接口未返回模型列表，可直接手动输入模型名。", "info")
            return
        current = self._model_combo.currentText().strip()
        self._populate_models(models, current if current in models else models[0])
        self._set_status(f"已拉取 {len(models)} 个可用模型。", "ok")

    def _on_test_connection(self) -> None:
        base_url = self._base_url_edit.text().strip()
        model = self._model_combo.currentText().strip()
        if not base_url or not model:
            self._set_status("请先填写接口地址与模型名称。", "err")
            return
        api_key = self._effective_api_key_for_probe()
        proxy = self._proxy_edit.text().strip()

        self._test_btn.setEnabled(False)
        self._set_status("正在测试连接与延迟…", "info")

        def _worker() -> None:
            ok, msg = LLMClient.test_connection(
                base_url=base_url, model=model, api_key=api_key, proxy=proxy
            )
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
            QMessageBox.warning(self, APP_NAME, "请填写接口地址（Base URL）。")
            return
        if not model:
            QMessageBox.warning(self, APP_NAME, "请填写或选择模型名称。")
            return

        new_key = self._key_edit.text().strip()
        if new_key:
            try:
                set_api_key(new_key)
                self.api_key_changed = True
            except Exception as exc:
                QMessageBox.critical(self, APP_NAME, f"保存 API Key 失败：{exc}")
                return

        self.result_base_url = base_url
        self.result_model = model
        self.result_proxy = proxy
        self.result_online_pronunciation = self._online_pronunciation.isChecked()
        self.accept()
