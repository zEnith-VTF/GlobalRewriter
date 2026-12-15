"""Five-page settings dialog. Editing a widget only changes the draft."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace

from PyQt5.QtCore import QSize, Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QButtonGroup, QCheckBox, QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton,
    QScrollArea, QStackedWidget, QVBoxLayout, QWidget,
)

from global_rewriter import APP_NAME, __version__
from global_rewriter.config import (
    DEFAULT_TARGET_LANGUAGES, ApiConfig, DictionaryConfig, FloatingIconConfig, HotkeyConfig, OcrConfig, UiConfig,
)
from global_rewriter.ecdict_store import ECDictStore
from global_rewriter.i18n import Message, language_events, render, set_language, tr
from global_rewriter.llm_client import is_loopback_url
from global_rewriter.ui.dialogs import ThemedDialog
from global_rewriter.ui.icons import render_brand_pixmap
from global_rewriter.ui.settings.page_about import AboutPage
from global_rewriter.ui.settings.page_dictionary import DictionaryPage
from global_rewriter.ui.settings.page_general import GeneralPage
from global_rewriter.ui.settings.page_model import ModelPage
from global_rewriter.ui.settings.page_ocr import OcrPage
from global_rewriter.ui.settings.widgets import HotkeyEdit, button, label, nav_icon, row
from global_rewriter.ui.theme import build_settings_qss, set_theme, theme_events

PAGES = ("model", "dictionary", "ocr", "general", "about")


@dataclass(frozen=True)
class SettingsDraft:
    api: ApiConfig
    ui: UiConfig
    ocr: OcrConfig
    hotkeys: HotkeyConfig
    floating_icon: FloatingIconConfig
    offline_enabled: bool
    autostart_enabled: bool
    credential: str = field(repr=False)
    clear_key: bool = False


class SettingsDialog(ThemedDialog, ModelPage, DictionaryPage, OcrPage, GeneralPage, AboutPage):
    _sig_models_loaded = pyqtSignal(list, object)
    _sig_test_done = pyqtSignal(bool, object)
    open_config_file_requested = pyqtSignal()
    check_updates_requested = pyqtSignal()
    export_vocab_requested = pyqtSignal()
    export_diagnostics_requested = pyqtSignal()
    reload_config_requested = pyqtSignal()

    def __init__(
        self, api_config: ApiConfig, parent=None, *, ui_config: UiConfig | None = None,
        local_api_key: str | None = None, dictionary_config: DictionaryConfig | None = None,
        offline_store: ECDictStore | None = None, ocr_config: OcrConfig | None = None,
        ocr_shortcut: str | None = None, hotkeys: HotkeyConfig | None = None,
        floating_icon: FloatingIconConfig | None = None, floating_enabled: bool | None = None,
        alt_only: bool | None = None, double_click_auto_translate: bool | None = None,
        autostart_enabled: bool = False, vocab_count: int = 0, initial_page: str = "model",
        target_languages: tuple[str, ...] = DEFAULT_TARGET_LANGUAGES,
        save_handler: Callable[[SettingsDialog], None] | None = None,
    ):
        super().__init__(parent, qss=build_settings_qss)
        self.setMinimumSize(700, 500)
        self.resize(760, 540)
        self._save_handler = save_handler
        self._original_theme = theme_events.preference
        self._original_language = self._last_ui_preference = language_events.preference
        self._previewing = self._closing = False
        self._status_message = self._update_message = ""
        self._initial_cfg = api_config
        self._vocab_count = vocab_count
        self._target_languages = target_languages
        self._dictionary_config = dictionary_config or DictionaryConfig()
        self._offline_store = offline_store or ECDictStore()
        self._local_initial = local_api_key if is_loopback_url(api_config.base_url) else None
        keys = hotkeys or HotkeyConfig()
        if ocr_shortcut is not None:
            keys = replace(keys, screenshot_ocr=ocr_shortcut)
        overrides = dict(
            enabled=floating_enabled, alt_only=alt_only, double_click_auto_translate=double_click_auto_translate,
        )
        floating = replace(
            floating_icon or FloatingIconConfig(), **{k: v for k, v in overrides.items() if v is not None}
        )
        self._publish(SettingsDraft(
            api_config, ui_config or UiConfig(ui_language=self._original_language, theme=self._original_theme),
            ocr_config or OcrConfig(), keys, floating, self._dictionary_config.offline_enabled,
            autostart_enabled, self._local_initial or "",
        ))
        self._build_ui(initial_page)
        self.retranslate()
        self._initial = self._draft()
        self._watch_form()
        language_events.changed.connect(self.retranslate)
        theme_events.changed.connect(self._refresh_icons)

    def _build_ui(self, initial_page):
        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        self._sidebar = QFrame()
        self._sidebar.setObjectName("Sidebar")
        self._sidebar.setFixedWidth(180)
        nav = QVBoxLayout(self._sidebar)
        nav.setContentsMargins(8, 20, 8, 16)
        nav.setSpacing(4)
        brand = label()
        brand.setPixmap(render_brand_pixmap(22))
        name = label(name="Brand")
        name.setText(APP_NAME)
        version = label(name="SubHint")
        version.setText(f"v{__version__}")
        identity = QVBoxLayout()
        identity.setSpacing(1)
        identity.addWidget(name)
        identity.addWidget(version)
        header = row(brand)
        header.setContentsMargins(8, 0, 0, 0)
        header.addLayout(identity, 1)
        nav.addLayout(header)
        nav.addSpacing(15)
        root.addWidget(self._sidebar)
        right = QVBoxLayout()
        right.setSpacing(0)
        root.addLayout(right, 1)
        self._title = label(name="PageTitle")
        right.addWidget(self._title)
        self._stack = QStackedWidget()
        right.addWidget(self._stack, 1)
        self._nav_group = QButtonGroup(self)
        self._nav_buttons = {}
        self._pages = {}
        for index, key in enumerate(PAGES):
            item = QPushButton()
            item.setAutoDefault(False)
            item.setObjectName("NavBtn")
            item.setCursor(Qt.PointingHandCursor)
            item.setIconSize(QSize(16, 16))
            item.setCheckable(True)
            self._nav_buttons[key] = item
            self._nav_group.addButton(item, index)
            nav.addWidget(item)
            scroll = QScrollArea()
            scroll.setFrameShape(QFrame.NoFrame)
            scroll.setWidgetResizable(True)
            body = QWidget()
            body.setObjectName("SettingsBody")
            layout = QVBoxLayout(body)
            layout.setContentsMargins(20, 1, 20, 14)
            layout.setSpacing(12)
            getattr(self, "build_" + key)(layout)
            layout.addStretch()
            scroll.setWidget(body)
            self._pages[key] = scroll
            self._stack.addWidget(scroll)
        nav.addStretch()
        self._nav_group.idClicked.connect(self._select_index)
        self.select_page(initial_page)

        footer = QFrame()
        footer.setObjectName("SettingsFooter")
        actions = QHBoxLayout(footer)
        actions.setContentsMargins(22, 12, 20, 12)
        actions.setSpacing(10)
        self._dirty_label = label("unsaved", "Dirty")
        self._dirty_label.hide()
        actions.addWidget(self._dirty_label)
        actions.addStretch()
        self._cancel_btn = button("cancel")
        self._cancel_btn.clicked.connect(self.reject)
        self._save_btn = button("apply", "PrimaryBtn")
        self._save_btn.setDefault(True)
        self._save_btn.clicked.connect(self._on_save)
        actions.addWidget(self._cancel_btn)
        actions.addWidget(self._save_btn)
        right.addWidget(footer)
        self._dictionary_panel.busy_changed.connect(self._pack_busy_changed)

    @property
    def current_page(self):
        return PAGES[self._stack.currentIndex()]

    def _select_index(self, index: int):
        self.select_page(PAGES[index])

    def select_page(self, page: str):
        if page not in PAGES:
            page = "model"
        self._scroll = self._pages[page]
        self._stack.setCurrentWidget(self._scroll)
        self._nav_buttons[page].setChecked(True)
        self._title.setText(tr("page_" + page))
        self._refresh_icons()

    def _refresh_icons(self):
        for key, item in self._nav_buttons.items():
            item.setIcon(nav_icon(key, item.isChecked()))

    def retranslate(self):
        self.setWindowTitle(f"{APP_NAME} — {tr('settings_center')}")
        self._title.setText(tr("page_" + self.current_page))
        for key, item in self._nav_buttons.items():
            item.setText(tr("page_" + key).replace("&", "&&"))
        for widget in self.findChildren((QLabel, QPushButton, QCheckBox)):
            if key := widget.property("copyKey"):
                widget.setText(tr(key))
        self.translate_model()
        self.translate_dictionary()
        self.translate_ocr()
        self.translate_general()
        self._update_status.setText(render(self._update_message))
        if not self._hotkey_error.isHidden():
            self._hotkey_error.setText(self._check_hotkeys())

    def _watch_form(self):
        for widget in self.findChildren(QComboBox):
            widget.currentIndexChanged.connect(self._update_dirty)
        for widget in self.findChildren(QLineEdit):
            widget.textChanged.connect(self._update_dirty)
        for widget in self.findChildren(QCheckBox):
            widget.toggled.connect(self._update_dirty)
        for widget in self.findChildren(HotkeyEdit):
            widget.changed.connect(self._update_dirty)
        self._blacklist_edit.textChanged.connect(self._update_dirty)

    def _draft(self) -> SettingsDraft:
        return SettingsDraft(
            api=replace(
                self._initial_cfg, base_url=self._base_url_edit.text().strip().rstrip("/"),
                model=self._model_combo.currentText().strip(), proxy=self._proxy_edit.text().strip(),
                online_pronunciation=self._online_pronunciation.isChecked(),
            ),
            ui=UiConfig(self._ui_language_combo.currentData(), self._dictionary_language_combo.currentData(),
                        self._theme_combo.currentData()),
            ocr=OcrConfig(
                self._ocr_enabled.isChecked(), self._ocr_engine.currentData(), self._ocr_language.currentData(),
                self._ocr_model.text().strip(), self._ocr_fallback.isChecked(),
            ),
            hotkeys=HotkeyConfig(
                **{name: edit.text() for name, edit in self._hotkey_edits.items()},
                screenshot_ocr=self._ocr_shortcut.text(), output_language=self._output_language.currentData(),
            ),
            floating_icon=replace(
                self.result_floating_icon, enabled=self._floating_enabled.isChecked(),
                alt_only=self._alt_only.isChecked(), double_click_auto_translate=self._double_click.isChecked(),
                blacklist_processes=self._process_names(),
            ),
            offline_enabled=self._dictionary_panel.enabled.isChecked(),
            autostart_enabled=self._autostart.isChecked(),
            credential=self._key_edit.text().strip(), clear_key=self._pending_clear,
        )

    def _update_dirty(self):
        self._dirty_label.setVisible(self._draft() != self._initial)
        if not self._hotkey_error.isHidden():
            error = self._check_hotkeys()
            self._hotkey_error.setText(error)
            self._hotkey_error.setVisible(bool(error))

    def _publish(self, draft: SettingsDraft):
        # Keep the existing result attributes for older callers.
        self.result_base_url = draft.api.base_url
        self.result_proxy = draft.api.proxy
        self.result_model = draft.api.model
        self.result_online_pronunciation = draft.api.online_pronunciation
        self.result_offline_enabled = draft.offline_enabled
        self.result_ui_language = draft.ui.ui_language
        self.result_dictionary_language = draft.ui.dictionary_language
        self.result_theme = draft.ui.theme
        self.result_ocr = draft.ocr
        self.result_hotkeys = draft.hotkeys
        self.result_floating_icon = draft.floating_icon
        self.result_autostart_enabled = draft.autostart_enabled
        local = is_loopback_url(draft.api.base_url)
        self.result_local_api_key = (draft.credential or None) if local else None
        self.api_key_changed = (
            self.result_local_api_key != self._local_initial if local else bool(draft.credential or draft.clear_key)
        )

    def _rollback_preview(self):
        if self._previewing:
            set_theme(self._original_theme)
            set_language(self._original_language)

    def capture_registered_hotkey(self, shortcut: str) -> bool:
        # RegisterHotKey consumes these combinations before Qt can send a QKeyEvent.
        for edit in (*self._hotkey_edits.values(), self._ocr_shortcut):
            if edit.recording and edit.isVisible():
                edit.setText(shortcut)
                return True
        return False

    def _pack_busy_changed(self, busy):
        self._save_btn.setEnabled(not busy)
        self._reload_btn.setEnabled(not busy)
        if self._closing and not busy:
            super().reject()

    def reject(self):
        self._rollback_preview()
        if self._dictionary_panel.busy:
            self._closing = True
            self._dictionary_panel.cancel()
            return
        super().reject()

    def _on_save(self):
        if self._dictionary_panel.busy:
            return
        draft = self._draft()
        if not draft.api.base_url or not draft.api.model:
            self._rollback_preview()
            self.select_page("model")
            self._set_status(Message("need_url" if not draft.api.base_url else "need_model"), "err")
            self._scroll.ensureWidgetVisible(self._status_label)
            return
        if self._check_hotkeys():
            self._rollback_preview()
            self.select_page("general")
            self._hotkey_error.setText(self._check_hotkeys())
            self._hotkey_error.show()
            self._scroll.widget().layout().activate()
            self._scroll.ensureWidgetVisible(self._hotkey_error)
            return
        self._publish(draft)
        try:
            if self._save_handler:
                self._save_handler(self)
            else:
                self.commit_credential()
        except Exception as exc:
            self._rollback_preview()
            self.select_page("model")
            error = exc.args[0] if exc.args and isinstance(exc.args[0], Message) else Message("settings_save_error")
            self._set_status(error, "err")
            self._scroll.ensureWidgetVisible(self._status_label)
            return
        self._previewing = False
        set_theme(draft.ui.theme)
        set_language(draft.ui.ui_language)
        self.accept()
