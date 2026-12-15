"""System tray icon, themed context menu, notifications, and API Key dialog."""

from __future__ import annotations

import logging

from PyQt5.QtCore import QObject, Qt, pyqtSignal
from PyQt5.QtGui import QCursor
from PyQt5.QtWidgets import (
    QAction,
    QActionGroup,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QMenu,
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
from global_rewriter.ui.dialogs import ThemedDialog, ask_plaintext_action as ask_plaintext_action, show_notice
from global_rewriter.ui.icons import build_tray_icon
from global_rewriter.ui.theme import build_menu_qss, current_palette, theme_events


class ApiKeyDialog(ThemedDialog):
    """Modal dialog for saving or clearing the API Key in Windows Credential Manager."""

    def __init__(self, parent=None, *, base_url: str = ApiConfig.base_url) -> None:
        super().__init__(parent)
        self._base_url = base_url
        self.setWindowTitle(f"{APP_NAME} — {tr('set_key')}")
        self.setMinimumWidth(480)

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
            show_notice(self, APP_NAME, tr("key_required"), kind="warning")
            return
        try:
            set_api_key(val, self._base_url)
        except Exception:
            show_notice(self, APP_NAME, tr("key_save_error"), kind="error")
            return
        self.accept()

    def _on_clear(self) -> None:
        try:
            delete_api_key(self._base_url)
        except Exception:
            show_notice(self, APP_NAME, tr("key_clear_error"), kind="error")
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
    language_requested = pyqtSignal(str)
    open_settings_requested = pyqtSignal()
    quick_input_requested = pyqtSignal()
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

        self._tray.activated.connect(self._on_activated)
        self._menu = QMenu()
        self._quick_input_action = self._menu.addAction("")
        self._quick_input_action.triggered.connect(self.quick_input_requested.emit)
        self._ocr_shortcut = ""
        self._ocr_enabled = True
        self._ocr_action = self._menu.addAction("")
        self._ocr_action.triggered.connect(self.screenshot_ocr_requested.emit)
        self._pause_action = self._menu.addAction("")
        self._pause_action.setCheckable(True)
        self._pause_action.toggled.connect(self._on_pause_toggled)
        self._menu.addSeparator()

        self._trigger_menu = self._menu.addMenu("")
        self._floating_action = self._trigger_menu.addAction("")
        self._alt_only_action = self._trigger_menu.addAction("")
        self._dbl_translate_action = self._trigger_menu.addAction("")
        for action, initial, signal in (
            (self._floating_action, floating_enabled, self.floating_toggled),
            (self._alt_only_action, alt_only, self.alt_only_toggled),
            (self._dbl_translate_action, double_click_translate, self.double_click_translate_toggled),
        ):
            action.setCheckable(True)
            action.setChecked(initial)
            action.toggled.connect(signal.emit)
        self.autostart_enabled = autostart_enabled

        self._mode_menu = self._menu.addMenu(tr("mode"))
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

        self._menu.addSeparator()
        self._open_settings = self._menu.addAction("")
        self._open_settings.triggered.connect(self.open_settings_requested.emit)
        self._export_vocab_action = self._menu.addAction("")
        self._export_vocab_action.triggered.connect(self.export_vocab_requested.emit)
        self._update_action = self._menu.addAction("")
        self._update_action.triggered.connect(self.check_updates_requested.emit)
        self._menu.addSeparator()
        self._quit_act = self._menu.addAction("")
        self._quit_act.triggered.connect(self.quit_requested.emit)

        self._status = "idle"
        self._vocab_count = 0
        self.retranslate()
        language_events.changed.connect(self.retranslate)
        self._apply_theme()
        theme_events.changed.connect(self._apply_theme)
        self._tray.setContextMenu(self._menu)
        if show_tray:
            self._tray.show()
        else:
            logging.getLogger(__name__).info("Tray initialized visible=%s", self._tray.isVisible())

    def _on_activated(self, reason) -> None:
        if reason == QSystemTrayIcon.Trigger and self._menu.isEnabled():
            self.quick_input_requested.emit()

    def _apply_theme(self) -> None:
        style = build_menu_qss(current_palette())
        for menu in (self._menu, self._trigger_menu, self._mode_menu, self._language_menu):
            menu.setStyleSheet(style)

    def set_ocr(self, enabled: bool, shortcut: str) -> None:
        self._ocr_enabled = enabled
        self._ocr_shortcut = shortcut
        self._ocr_action.setEnabled(enabled and not self._pause_action.isChecked())
        self._ocr_action.setText(tr("ocr_menu") + ("\t" + shortcut.replace("&", "&&") if shortcut else ""))

    def set_hotkey_language(self, language: str) -> None:
        self._hotkey_language = language
        self.retranslate()

    def retranslate(self) -> None:
        self._quick_input_action.setText(tr("quick_menu"))
        self._trigger_menu.setTitle(tr("trigger_menu"))
        self._language_menu.setTitle(tr("interface"))
        for code, action in self._language_actions.items():
            # Keep each language recognizable even in the other locale.
            action.setText(tr("system") if code == "auto" else STRINGS[code][code])
            action.setChecked(code == language_events.preference)
        english = self._hotkey_language == "en"
        target = write_language_label(self._hotkey_language).replace("&", "&&")
        self._mode_menu.setTitle(tr("mode") if english else f"{tr('mode')} · {target}")
        for mode, action in self._mode_actions.items():
            action.setText(tr(MODE_LABELS[mode] if english else f"tone_{mode}"))
        self._floating_action.setText(tr("show_floating"))
        self.set_ocr(self._ocr_enabled, self._ocr_shortcut)
        self._alt_only_action.setText(tr("alt"))
        self._dbl_translate_action.setText(tr("browser_double"))
        self._pause_action.setText(tr("resume" if self._pause_action.isChecked() else "pause"))
        self._open_settings.setText(tr("settings_menu"))
        self.set_update_busy(not self._update_action.isEnabled())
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

        self.autostart_enabled = autostart_enabled
        pairs = [
            (self._floating_action, floating_enabled),
            (self._alt_only_action, alt_only),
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
        self._export_vocab_action.setText(tr("export_count", count=count))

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
