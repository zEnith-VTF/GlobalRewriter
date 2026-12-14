"""System tray icon, dark context menu, notifications, and API Key dialog."""

from __future__ import annotations

import logging

from PyQt5.QtCore import QObject, Qt, pyqtSignal
from PyQt5.QtGui import QCursor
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

from global_rewriter.i18n import LANGUAGES, STRINGS, Message, language_events, render, tr
from global_rewriter import APP_NAME
from global_rewriter.config import ApiConfig
from global_rewriter.language import write_language_label
from global_rewriter.prompts import MODE_LABELS
from global_rewriter.secrets_store import (
    ENV_VAR_NAME,
    delete_api_key,
    endpoint_origin,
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

    def __init__(self, parent=None, *, base_url: str = ApiConfig.base_url) -> None:
        super().__init__(parent)
        self._base_url = base_url
        self.setWindowTitle(f"{APP_NAME} — {tr('set_key')}")
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint | Qt.WindowStaysOnTopHint)
        self.setMinimumWidth(480)
        self.setStyleSheet(DARK_DIALOG_STYLESHEET)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(18, 16, 18, 16)
        layout.setSpacing(10)

        self._provider_label = QLabel(endpoint_origin(base_url), self)
        self._provider_label.setTextFormat(Qt.PlainText)
        self._provider_label.setWordWrap(True)
        layout.addWidget(self._provider_label)
        current_key, source = get_api_key(base_url)
        if source == "env":
            status_text = Message("key_env", name=ENV_VAR_NAME, mask=mask_api_key(current_key))
        elif source == "keyring":
            status_text = Message("key_store", mask=mask_api_key(current_key))
        else:
            status_text = Message("key_empty")

        self._key_status = status_text
        self._status_label = QLabel(status_text, self)
        self._status_label.setTextFormat(Qt.PlainText)
        self._status_label.setWordWrap(True)
        layout.addWidget(self._status_label)

        self._hint = QLabel(
            tr("key_info"),
            self,
        )
        self._hint.setObjectName("HintLabel")
        self._hint.setWordWrap(True)
        layout.addWidget(self._hint)

        input_row = QHBoxLayout()
        input_row.setSpacing(6)
        self._input = QLineEdit(self)
        self._input.setEchoMode(QLineEdit.Password)
        self._input.setPlaceholderText(tr("key_placeholder"))
        self._toggle_btn = QPushButton(tr("show"), self)
        self._toggle_btn.setCheckable(True)
        self._toggle_btn.toggled.connect(self._toggle_visibility)
        input_row.addWidget(self._input, 1)
        input_row.addWidget(self._toggle_btn)
        layout.addLayout(input_row)

        btn_row = QHBoxLayout()
        btn_row.setSpacing(8)
        self._clear_btn = QPushButton(tr("clear_saved"), self)
        self._clear_btn.setObjectName("DangerBtn")
        self._clear_btn.clicked.connect(self._on_clear)

        self._cancel_btn = QPushButton(tr("cancel"), self)
        self._cancel_btn.clicked.connect(self.reject)

        self._save_btn = QPushButton(tr("save"), self)
        self._save_btn.setObjectName("SaveBtn")
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self._on_save)

        btn_row.addWidget(self._clear_btn)
        btn_row.addStretch(1)
        btn_row.addWidget(self._cancel_btn)
        btn_row.addWidget(self._save_btn)
        layout.addLayout(btn_row)

        language_events.changed.connect(self.retranslate)
        self.winId()
        apply_win11_dark_rounded(int(self.winId()))

    def retranslate(self) -> None:
        self.setWindowTitle(f"{APP_NAME} — {tr('set_key')}")
        self._status_label.setText(render(self._key_status))
        self._hint.setText(tr("key_info"))
        self._input.setPlaceholderText(tr("key_placeholder"))
        self._toggle_btn.setText(tr("hide" if self._toggle_btn.isChecked() else "show"))
        self._clear_btn.setText(tr("clear_saved"))
        self._cancel_btn.setText(tr("cancel"))
        self._save_btn.setText(tr("save"))

    def _toggle_visibility(self, checked: bool) -> None:
        self._input.setEchoMode(QLineEdit.Normal if checked else QLineEdit.Password)
        self._toggle_btn.setText(tr("hide" if checked else "show"))

    def _on_save(self) -> None:
        val = self._input.text().strip()
        if not val:
            QMessageBox.warning(self, APP_NAME, tr("key_required"))
            return
        try:
            set_api_key(val, self._base_url)
        except Exception:
            QMessageBox.critical(self, APP_NAME, tr("key_save_error"))
            return
        self.accept()

    def _on_clear(self) -> None:
        try:
            delete_api_key(self._base_url)
        except Exception:
            QMessageBox.critical(self, APP_NAME, tr("key_clear_error"))
            return
        self.accept()


def ask_plaintext_action(can_move: bool, base_url: str) -> str:
    """Default to leaving the file untouched, including when the window is dismissed."""
    box = QMessageBox(QMessageBox.Warning, APP_NAME, tr("plaintext_question"))
    box.setTextFormat(Qt.PlainText)
    if can_move:
        box.setInformativeText(tr("plaintext_destination", origin=endpoint_origin(base_url)))
    move = box.addButton(tr("plaintext_move"), QMessageBox.AcceptRole) if can_move else None
    remove = box.addButton(tr("plaintext_only" if can_move else "plaintext_remove"), QMessageBox.DestructiveRole)
    keep = box.addButton(tr("plaintext_keep"), QMessageBox.RejectRole)
    box.setDefaultButton(keep)
    box.setEscapeButton(keep)
    box.exec_()
    if move is not None and box.clickedButton() is move:
        return "move"
    return "remove" if box.clickedButton() is remove else "keep"


class TrayManager(QObject):
    """System tray icon and menu exposing all required controls."""

    mode_changed = pyqtSignal(str)
    floating_toggled = pyqtSignal(bool)
    alt_only_toggled = pyqtSignal(bool)
    double_click_translate_toggled = pyqtSignal(bool)
    paused_toggled = pyqtSignal(bool)
    open_config_requested = pyqtSignal()
    reload_config_requested = pyqtSignal()
    language_requested = pyqtSignal(str)
    open_settings_requested = pyqtSignal()
    screenshot_ocr_requested = pyqtSignal()
    set_api_key_requested = pyqtSignal()
    export_vocab_requested = pyqtSignal()
    export_diagnostics_requested = pyqtSignal()
    check_updates_requested = pyqtSignal()
    autostart_toggled = pyqtSignal(bool)
    quit_requested = pyqtSignal()

    def __init__(
        self,
        active_mode: str,
        floating_enabled: bool,
        alt_only: bool,
        autostart_enabled: bool,
        double_click_translate: bool = True,
        show_tray: bool = True,
        hotkey_language: str = "en",
    ) -> None:
        super().__init__()
        self._hotkey_language = hotkey_language
        self._icons = {
            "idle": build_tray_icon("idle"),
            "busy": build_tray_icon("busy"),
            "paused": build_tray_icon("paused"),
        }

        self._tray = QSystemTrayIcon(self._icons["idle"], self)
        self._tray.setToolTip(f"{APP_NAME} — {tr('idle')}")

        self._menu = QMenu()
        self._menu.setStyleSheet(DARK_MENU_STYLESHEET)

        # 1. Current Mode (Radio submenu)
        self._mode_menu = self._menu.addMenu(tr("mode"))
        self._mode_menu.setStyleSheet(DARK_MENU_STYLESHEET)
        self._mode_group = QActionGroup(self._menu)
        self._mode_group.setExclusive(True)
        self._mode_actions: dict[str, QAction] = {}
        for mode_key, label in MODE_LABELS.items():
            act = QAction(tr(label), self._menu)
            act.setCheckable(True)
            act.setChecked(mode_key == active_mode)
            act.triggered.connect(lambda checked, m=mode_key: checked and self.mode_changed.emit(m))
            self._mode_group.addAction(act)
            self._mode_menu.addAction(act)
            self._mode_actions[mode_key] = act

        self._language_menu = self._menu.addMenu(tr("language"))
        self._language_menu.setStyleSheet(DARK_MENU_STYLESHEET)
        self._language_group = QActionGroup(self._menu)
        self._language_group.setExclusive(True)
        self._language_actions: dict[str, QAction] = {}
        for code in LANGUAGES:
            action = self._language_menu.addAction("")
            action.setCheckable(True)
            action.setData(code)
            self._language_group.addAction(action)
            self._language_actions[code] = action
        self._language_group.triggered.connect(
            lambda action: self.language_requested.emit(action.data())
        )

        # 2. Floating Icon toggles
        self._ocr_shortcut = ""
        self._ocr_enabled = True
        self._ocr_action = self._menu.addAction("")
        self._ocr_action.triggered.connect(self.screenshot_ocr_requested.emit)
        self._floating_action = QAction(tr("float"), self._menu)
        self._floating_action.setCheckable(True)
        self._floating_action.setChecked(floating_enabled)
        self._floating_action.toggled.connect(self.floating_toggled.emit)
        self._menu.addAction(self._floating_action)

        self._alt_only_action = QAction(tr("alt"), self._menu)
        self._alt_only_action.setCheckable(True)
        self._alt_only_action.setChecked(alt_only)
        self._alt_only_action.toggled.connect(self.alt_only_toggled.emit)
        self._menu.addAction(self._alt_only_action)

        self._dbl_translate_action = QAction(tr("double"), self._menu)
        self._dbl_translate_action.setCheckable(True)
        self._dbl_translate_action.setChecked(double_click_translate)
        self._dbl_translate_action.toggled.connect(self.double_click_translate_toggled.emit)
        self._menu.addAction(self._dbl_translate_action)

        # 3. Pause / Resume
        self._pause_action = QAction(tr("pause"), self._menu)
        self._pause_action.setCheckable(True)
        self._pause_action.setChecked(False)
        self._pause_action.toggled.connect(self._on_pause_toggled)
        self._menu.addAction(self._pause_action)

        self._menu.addSeparator()

        # 4. Configuration, model settings & vocabulary export
        self._open_settings = QAction(tr("settings_menu"), self._menu)
        self._open_settings.triggered.connect(self.open_settings_requested.emit)
        self._menu.addAction(self._open_settings)

        self._set_key = QAction(tr("key_menu"), self._menu)
        self._set_key.triggered.connect(self.set_api_key_requested.emit)
        self._menu.addAction(self._set_key)

        self._export_vocab_action = QAction(tr("export"), self._menu)
        self._export_vocab_action.triggered.connect(self.export_vocab_requested.emit)
        self._menu.addAction(self._export_vocab_action)

        self._open_cfg = QAction(tr("open_config"), self._menu)
        self._open_cfg.triggered.connect(self.open_config_requested.emit)
        self._menu.addAction(self._open_cfg)

        self._reload_cfg = QAction(tr("reload"), self._menu)
        self._reload_cfg.triggered.connect(self.reload_config_requested.emit)
        self._menu.addAction(self._reload_cfg)

        self._export_diagnostics_action = QAction(tr("export_diagnostics"), self._menu)
        self._export_diagnostics_action.triggered.connect(self.export_diagnostics_requested.emit)
        self._menu.addAction(self._export_diagnostics_action)
        self._update_action = self._menu.addAction("")
        self._update_action.triggered.connect(self.check_updates_requested.emit)

        self._autostart_action = QAction(tr("startup"), self._menu)
        self._autostart_action.setCheckable(True)
        self._autostart_action.setChecked(autostart_enabled)
        self._autostart_action.toggled.connect(self.autostart_toggled.emit)
        self._menu.addAction(self._autostart_action)

        self._menu.addSeparator()

        self._quit_act = QAction(tr("quit"), self._menu)
        self._quit_act.triggered.connect(self.quit_requested.emit)
        self._menu.addAction(self._quit_act)

        self._status = "idle"
        self._vocab_count = 0
        self.retranslate()
        language_events.changed.connect(self.retranslate)
        self._tray.setContextMenu(self._menu)
        if show_tray:
            self._tray.show()
        else:
            logging.getLogger(__name__).info("Tray initialized visible=%s", self._tray.isVisible())

    def set_ocr(self, enabled: bool, shortcut: str) -> None:
        self._ocr_enabled = enabled
        self._ocr_shortcut = shortcut
        self._ocr_action.setEnabled(enabled and not self._pause_action.isChecked())
        self._ocr_action.setText(tr("ocr_menu") + ("\t" + shortcut.replace("&", "&&") if shortcut else ""))

    def set_hotkey_language(self, language: str) -> None:
        self._hotkey_language = language
        self.retranslate()

    def retranslate(self) -> None:
        self._language_menu.setTitle(tr("language"))
        for code, action in self._language_actions.items():
            # Keep each language recognizable even in the other locale.
            action.setText(tr("system") if code == "auto" else STRINGS[code][code])
            action.setChecked(code == language_events.preference)
        english = self._hotkey_language == "en"
        target = write_language_label(self._hotkey_language).replace("&", "&&")
        self._mode_menu.setTitle(tr("mode") if english else f"{tr('mode')} · {target}")
        for mode, action in self._mode_actions.items():
            action.setText(tr(MODE_LABELS[mode] if english else f"tone_{mode}"))
        self._floating_action.setText(tr("float"))
        self.set_ocr(self._ocr_enabled, self._ocr_shortcut)
        self._alt_only_action.setText(tr("alt"))
        self._dbl_translate_action.setText(tr("double"))
        self._pause_action.setText(tr("resume" if self._pause_action.isChecked() else "pause"))
        self._open_settings.setText(tr("settings_menu"))
        self._set_key.setText(tr("key_menu"))
        self._open_cfg.setText(tr("open_config"))
        self._reload_cfg.setText(tr("reload"))
        self._export_diagnostics_action.setText(tr("export_diagnostics"))
        self.set_update_busy(not self._update_action.isEnabled())
        self._autostart_action.setText(tr("startup"))
        self._quit_act.setText(tr("quit"))
        self.set_vocab_count(self._vocab_count)
        self.set_status(self._status)

    def set_update_busy(self, busy: bool) -> None:
        self._update_action.setEnabled(not busy)
        self._update_action.setText(tr("update_checking" if busy else "update_menu"))

    def _on_pause_toggled(self, paused: bool) -> None:
        self._ocr_action.setEnabled(self._ocr_enabled and not paused)
        self._pause_action.setText(tr("resume" if paused else "pause"))
        self.set_status("paused" if paused else "idle")
        self.paused_toggled.emit(paused)

    def set_status(self, status: str) -> None:
        """Update tray icon appearance: 'idle' | 'busy' | 'paused'."""
        icon = self._icons.get(status, self._icons["idle"])
        self._tray.setIcon(icon)
        self._status = status if status in self._icons else "idle"
        suffix = "…" if self._status == "busy" else ""
        self._tray.setToolTip(f"{APP_NAME} — {tr(self._status)}{suffix}")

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
        self._vocab_count = count
        self._export_vocab_action.setToolTip(tr("vocab_export_tip"))
        self._export_vocab_action.setText(
            tr("export_count", count=count) if count > 0 else tr("export")
        )

    def set_enabled(self, enabled: bool) -> None:
        self._menu.setEnabled(enabled)

    def is_tray_interaction(self) -> bool:
        """The shell hosts the icon outside our process. Check it on the GUI thread."""
        return self._menu.isVisible() or self._tray.geometry().contains(QCursor.pos())

    def notify(self, title: str, message: str, is_error: bool = False) -> None:
        icon = QSystemTrayIcon.Warning if is_error else QSystemTrayIcon.Information
        self._tray.showMessage(title, message, icon, 3500)

    def hide(self) -> None:
        self._tray.hide()
