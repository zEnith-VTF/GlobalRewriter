"""System tray icon, dark context menu, notifications, and API Key dialog."""

from __future__ import annotations

from PyQt5.QtCore import QObject, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QAction,
    QActionGroup,
    QDialog,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
    QMessageBox,
    QPushButton,
    QSystemTrayIcon,
    QVBoxLayout,
)

from global_rewriter import APP_NAME
from global_rewriter.prompts import MODE_LABELS
from global_rewriter.secrets_store import (
    ENV_VAR_NAME,
    delete_api_key,
    get_api_key,
    mask_api_key,
    set_api_key,
)
from global_rewriter.ui.icons import build_tray_icon
from global_rewriter.win32_dpi import apply_win11_dark_rounded

DARK_MENU_STYLESHEET = """
QMenu {
    background-color: #1B1E27;
    color: #E2E8F0;
    border: 1px solid #2F3547;
    border-radius: 8px;
    padding: 4px;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QMenu::item {
    padding: 6px 24px 6px 26px;
    border-radius: 5px;
}
QMenu::item:selected {
    background-color: #2563EB;
    color: #FFFFFF;
}
QMenu::separator {
    height: 1px;
    background-color: #2C3142;
    margin: 4px 8px;
}
"""

DARK_DIALOG_STYLESHEET = """
QDialog {
    background-color: #181A22;
    color: #E2E8F0;
    font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif;
    font-size: 13px;
}
QLabel {
    color: #CBD5E1;
}
QLabel#HintLabel {
    color: #94A3B8;
    font-size: 12px;
}
QLineEdit {
    background-color: #111319;
    color: #F8FAFC;
    border: 1px solid #333A4E;
    border-radius: 6px;
    padding: 7px 10px;
    font-size: 13px;
}
QLineEdit:focus {
    border-color: #3B82F6;
}
QPushButton {
    background-color: #232734;
    color: #E2E8F0;
    border: 1px solid #343B4E;
    border-radius: 6px;
    padding: 6px 14px;
}
QPushButton:hover {
    background-color: #2E3446;
}
QPushButton#SaveBtn {
    background-color: #2563EB;
    color: #FFFFFF;
    border: 1px solid #3B82F6;
    font-weight: 600;
}
QPushButton#SaveBtn:hover {
    background-color: #3B82F6;
}
QPushButton#DangerBtn {
    background-color: #3B1B20;
    color: #FCA5A5;
    border: 1px solid #7F1D1D;
}
QPushButton#DangerBtn:hover {
    background-color: #56212A;
}
"""


class ApiKeyDialog(QDialog):
    """Modal dark dialog for saving or clearing the API Key in Windows Credential Manager."""

    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self.setWindowTitle(f"{APP_NAME} — 设置 API Key")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint | Qt.WindowStaysOnTopHint)
        self.setMinimumWidth(420)
        self.setStyleSheet(DARK_DIALOG_STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        current_key, source = get_api_key()
        if source == "env":
            status_text = f"当前生效来源：环境变量 {ENV_VAR_NAME}（{mask_api_key(current_key)}，优先级高于凭据管理器）"
        elif source == "keyring":
            status_text = f"当前生效来源：Windows 凭据管理器（{mask_api_key(current_key)}）"
        else:
            status_text = "当前尚未配置 API Key。"

        self._status_label = QLabel(status_text, self)
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        hint = QLabel(
            "API Key 将加密保存在 Windows 凭据管理器中，绝不会明文写入 config.toml 或日志文件。",
            self,
        )
        hint.setObjectName("HintLabel")
        hint.setWordWrap(True)
        layout.addWidget(hint)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self._input = QLineEdit(self)
        self._input.setEchoMode(QLineEdit.Password)
        self._input.setPlaceholderText("粘贴你的 OpenAI / Gemini / DeepSeek API Key…")
        self._toggle_btn = QPushButton("显示", self)
        self._toggle_btn.setCheckable(True)
        self._toggle_btn.toggled.connect(self._toggle_visibility)
        input_row.addWidget(self._input, 1)
        input_row.addWidget(self._toggle_btn)
        layout.addLayout(input_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._clear_btn = QPushButton("清除已保存 Key", self)
        self._clear_btn.setObjectName("DangerBtn")
        self._clear_btn.clicked.connect(self._on_clear)

        cancel_btn = QPushButton("取消", self)
        cancel_btn.clicked.connect(self.reject)

        save_btn = QPushButton("保存", self)
        save_btn.setObjectName("SaveBtn")
        save_btn.setDefault(True)
        save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(self._clear_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(save_btn)
        layout.addLayout(btn_row)

        self.winId()
        apply_win11_dark_rounded(int(self.winId()))

    def _toggle_visibility(self, checked: bool) -> None:
        self._input.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._toggle_btn.setText("隐藏" if checked else "显示")

    def _on_save(self) -> None:
        val = self._input.text().strip()
        if not val:
            QMessageBox.warning(self, APP_NAME, "请输入有效的 API Key。")
            return
        try:
            set_api_key(val)
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"保存到凭据管理器失败：{exc}")
            return
        self.accept()

    def _on_clear(self) -> None:
        try:
            delete_api_key()
        except Exception as exc:
            QMessageBox.critical(self, APP_NAME, f"清除失败：{exc}")
            return
        self.accept()


class TrayManager(QObject):
    """System tray icon and menu exposing all required controls."""

    mode_changed = pyqtSignal(str)
    floating_toggled = pyqtSignal(bool)
    alt_only_toggled = pyqtSignal(bool)
    double_click_translate_toggled = pyqtSignal(bool)
    paused_toggled = pyqtSignal(bool)
    open_config_requested = pyqtSignal()
    reload_config_requested = pyqtSignal()
    open_settings_requested = pyqtSignal()
    set_api_key_requested = pyqtSignal()
    export_vocab_requested = pyqtSignal()
    autostart_toggled = pyqtSignal(bool)
    quit_requested = pyqtSignal()

    def __init__(
        self,
        active_mode: str,
        floating_enabled: bool,
        alt_only: bool,
        autostart_enabled: bool,
        double_click_translate: bool = True,
    ) -> None:
        super().__init__()
        self._icons = {
            "idle": build_tray_icon("idle"),
            "busy": build_tray_icon("busy"),
            "paused": build_tray_icon("paused"),
        }

        self._tray = QSystemTrayIcon(self._icons["idle"], self)
        self._tray.setToolTip(f"{APP_NAME} — 运行中")

        self._menu = QMenu()
        self._menu.setStyleSheet(DARK_MENU_STYLESHEET)

        # 1. Current Mode (Radio submenu)
        self._mode_menu = self._menu.addMenu("当前模式")
        self._mode_menu.setStyleSheet(DARK_MENU_STYLESHEET)
        self._mode_group = QActionGroup(self._menu)
        self._mode_group.setExclusive(True)
        self._mode_actions: dict[str, QAction] = {}
        for mode_key, label in MODE_LABELS.items():
            act = QAction(label, self._menu)
            act.setCheckable(True)
            act.setChecked(mode_key == active_mode)
            act.triggered.connect(lambda checked, m=mode_key: checked and self.mode_changed.emit(m))
            self._mode_group.addAction(act)
            self._mode_menu.addAction(act)
            self._mode_actions[mode_key] = act

        # 2. Floating Icon toggles
        self._floating_action = QAction("浮动图标", self._menu)
        self._floating_action.setCheckable(True)
        self._floating_action.setChecked(floating_enabled)
        self._floating_action.toggled.connect(self.floating_toggled.emit)
        self._menu.addAction(self._floating_action)

        self._alt_only_action = QAction("仅按住 Alt 时显示图标", self._menu)
        self._alt_only_action.setCheckable(True)
        self._alt_only_action.setChecked(alt_only)
        self._alt_only_action.toggled.connect(self.alt_only_toggled.emit)
        self._menu.addAction(self._alt_only_action)

        self._dbl_translate_action = QAction("网页双击自动翻译", self._menu)
        self._dbl_translate_action.setCheckable(True)
        self._dbl_translate_action.setChecked(double_click_translate)
        self._dbl_translate_action.toggled.connect(self.double_click_translate_toggled.emit)
        self._menu.addAction(self._dbl_translate_action)

        # 3. Pause / Resume
        self._pause_action = QAction("暂停", self._menu)
        self._pause_action.setCheckable(True)
        self._pause_action.setChecked(False)
        self._pause_action.toggled.connect(self._on_pause_toggled)
        self._menu.addAction(self._pause_action)

        self._menu.addSeparator()

        # 4. Configuration, model settings & vocabulary export
        open_settings = QAction("设置与切换模型…", self._menu)
        open_settings.triggered.connect(self.open_settings_requested.emit)
        self._menu.addAction(open_settings)

        set_key = QAction("设置 API Key…", self._menu)
        set_key.triggered.connect(self.set_api_key_requested.emit)
        self._menu.addAction(set_key)

        self._export_vocab_action = QAction("导出单词本…", self._menu)
        self._export_vocab_action.triggered.connect(self.export_vocab_requested.emit)
        self._menu.addAction(self._export_vocab_action)

        open_cfg = QAction("打开配置文件", self._menu)
        open_cfg.triggered.connect(self.open_config_requested.emit)
        self._menu.addAction(open_cfg)

        reload_cfg = QAction("重新加载配置", self._menu)
        reload_cfg.triggered.connect(self.reload_config_requested.emit)
        self._menu.addAction(reload_cfg)

        self._autostart_action = QAction("开机自启", self._menu)
        self._autostart_action.setCheckable(True)
        self._autostart_action.setChecked(autostart_enabled)
        self._autostart_action.toggled.connect(self.autostart_toggled.emit)
        self._menu.addAction(self._autostart_action)

        self._menu.addSeparator()

        quit_act = QAction("退出", self._menu)
        quit_act.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(quit_act)

        self._tray.setContextMenu(self._menu)
        self._tray.show()

    def _on_pause_toggled(self, paused: bool) -> None:
        self._pause_action.setText("已暂停（点击启用）" if paused else "暂停")
        self.set_status("paused" if paused else "idle")
        self.paused_toggled.emit(paused)

    def set_status(self, status: str) -> None:
        """Update tray icon appearance: 'idle' | 'busy' | 'paused'."""
        icon = self._icons.get(status, self._icons["idle"])
        self._tray.setIcon(icon)
        tooltip_map = {
            "idle": f"{APP_NAME} — 运行中",
            "busy": f"{APP_NAME} — 改写中…",
            "paused": f"{APP_NAME} — 已暂停",
        }
        self._tray.setToolTip(tooltip_map.get(status, APP_NAME))

    def sync_toggles(
        self,
        active_mode: str,
        floating_enabled: bool,
        alt_only: bool,
        autostart_enabled: bool,
        double_click_translate: bool | None = None,
    ) -> None:
        act = self._mode_actions.get(active_mode)
        if act:
            act.blockSignals(True)
            act.setChecked(True)
            act.blockSignals(False)

        pairs = [
            (self._floating_action, floating_enabled),
            (self._alt_only_action, alt_only),
            (self._autostart_action, autostart_enabled),
        ]
        if double_click_translate is not None:
            pairs.append((self._dbl_translate_action, double_click_translate))
        for action, val in pairs:
            action.blockSignals(True)
            action.setChecked(val)
            action.blockSignals(False)

    def set_vocab_count(self, count: int) -> None:
        self._export_vocab_action.setText(
            f"导出单词本 ({count})…" if count > 0 else "导出单词本…"
        )

    def notify(self, title: str, message: str, is_error: bool = False) -> None:
        icon = QSystemTrayIcon.Warning if is_error else QSystemTrayIcon.Information
        self._tray.showMessage(title, message, icon, 3500)

    def hide(self) -> None:
        self._tray.hide()
