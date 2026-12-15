"""Appearance previews, selection preferences and global hotkey validation."""

import re

from PyQt5.QtCore import QSignalBlocker
from PyQt5.QtWidgets import QGridLayout, QPlainTextEdit

from global_rewriter.config import HotkeyConfig
from global_rewriter.i18n import LANGUAGES, STRINGS, language_events, set_language, tr
from global_rewriter.language import write_language_label, write_language_options
from global_rewriter.ui.settings.widgets import Combo, HotkeyEdit, SettingsCard, button, check, label
from global_rewriter.ui.theme import THEMES, set_theme
from global_rewriter.win32_input import parse_hotkey

ACTIONS = ("idiomatic", "formal", "polish", "undo")


class GeneralPage:
    def build_general(self, page):
        appearance = SettingsCard("card_appearance")
        self._ui_language_combo = Combo(LANGUAGES, self.result_ui_language)
        self._theme_combo = Combo(THEMES, self.result_theme)
        appearance.field("interface", self._ui_language_combo)
        appearance.field("theme", self._theme_combo)
        self._ui_language_combo.currentIndexChanged.connect(self._preview_language)
        self._theme_combo.currentIndexChanged.connect(self._preview_theme)
        page.addWidget(appearance)

        startup = SettingsCard("card_startup")
        self._floating_enabled = check("show_floating", self.result_floating_icon.enabled)
        self._alt_only = check("hold_alt", self.result_floating_icon.alt_only)
        self._double_click = check("browser_double", self.result_floating_icon.double_click_auto_translate)
        self._autostart = check("startup", self.result_autostart_enabled)
        switches = QGridLayout()
        switches.setVerticalSpacing(10)
        switches.setHorizontalSpacing(12)
        switches.setColumnStretch(0, 1)
        switches.setColumnStretch(1, 1)
        switches.addWidget(self._floating_enabled, 0, 0)
        switches.addWidget(self._alt_only, 0, 1)
        switches.addWidget(self._double_click, 1, 0)
        switches.addWidget(self._autostart, 1, 1)
        startup.body.addLayout(switches)
        page.addWidget(startup)

        keys = SettingsCard("card_hotkeys")
        self._reset_hotkeys = button("reset_hotkeys", "GhostBtn")
        self._reset_hotkeys.clicked.connect(self._restore_hotkeys)
        keys.header.addWidget(self._reset_hotkeys)
        grid = QGridLayout()
        grid.setHorizontalSpacing(8)
        grid.setVerticalSpacing(6)
        self._hotkey_edits = {}
        for index, action in enumerate(ACTIONS):
            edit = HotkeyEdit(getattr(self.result_hotkeys, action))
            self._hotkey_edits[action] = edit
            col = (index % 2) * 2
            caption = label("hk_" + action)
            caption.setBuddy(edit)
            grid.addWidget(caption, index // 2, col)
            grid.addWidget(edit, index // 2, col + 1)
            grid.setColumnStretch(col + 1, 1)
        keys.body.addLayout(grid)
        output = self.result_hotkeys.output_language
        self._output_language = Combo(write_language_options((*self._target_languages, output)), output)
        keys.field("output_language", self._output_language)
        self._hotkey_error = label(name="Validation", wrap=True)
        self._hotkey_error.hide()
        keys.body.addWidget(self._hotkey_error)
        page.addWidget(keys)

        blacklist = SettingsCard("card_blacklist", "blacklist_hint")
        self._blacklist_edit = QPlainTextEdit()
        self._blacklist_edit.setPlainText(", ".join(sorted(self.result_floating_icon.blacklist_processes)))
        self._blacklist_edit.setFixedHeight(68)
        blacklist.body.addWidget(self._blacklist_edit)
        page.addWidget(blacklist)

    def _preview_language(self):
        self._previewing = True
        set_language(self._ui_language_combo.currentData())

    def _preview_theme(self):
        self._previewing = True
        set_theme(self._theme_combo.currentData())

    def translate_general(self):
        with QSignalBlocker(self._ui_language_combo), QSignalBlocker(self._theme_combo):
            for index, code in enumerate(LANGUAGES):
                self._ui_language_combo.setItemText(index, tr("system") if code == "auto" else STRINGS[code][code])
            if not self._previewing and self._ui_language_combo.currentData() == self._last_ui_preference:
                self._ui_language_combo.setCurrentIndex(LANGUAGES.index(language_events.preference))
            self._last_ui_preference = language_events.preference
            for index, mode in enumerate(THEMES):
                self._theme_combo.setItemText(index, tr("theme_" + mode))
        for index in range(self._output_language.count()):
            self._output_language.setItemText(index, write_language_label(self._output_language.itemData(index)))
        self._blacklist_edit.setAccessibleName(tr("card_blacklist"))

    def _restore_hotkeys(self):
        defaults = HotkeyConfig()
        for action, edit in self._hotkey_edits.items():
            edit.setText(getattr(defaults, action))
        self._ocr_shortcut.setText(defaults.screenshot_ocr)
        self._hotkey_error.hide()

    def _check_hotkeys(self):
        seen = {}
        for action, edit in {**self._hotkey_edits, "screenshot_ocr": self._ocr_shortcut}.items():
            raw = edit.text()
            if not raw and action == "screenshot_ocr":
                continue
            try:
                parsed = parse_hotkey(raw)
            except ValueError as exc:
                return tr("shortcut_config", action=tr("hk_" + action), error=str(exc))
            key = parsed.modifiers, parsed.vk
            if key in seen:
                return tr("duplicate_settings", shortcut=raw, first=seen[key], second=tr("hk_" + action))
            seen[key] = tr("hk_" + action)
        return ""

    def _process_names(self):
        items = re.split(r"[,\n，]+", self._blacklist_edit.toPlainText())
        return frozenset(item.strip().lower() for item in items if item.strip())
