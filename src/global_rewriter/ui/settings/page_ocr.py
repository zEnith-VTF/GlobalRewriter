"""Screenshot shortcuts and explicit, conditional image sharing."""

from global_rewriter.i18n import tr
from global_rewriter.ocr_engine import WindowsOcrEngine
from global_rewriter.ui.settings.widgets import Combo, HotkeyEdit, SettingsCard, check, label, row
from PyQt5.QtWidgets import QLineEdit


class OcrPage:
    def build_ocr(self, page):
        config = self.result_ocr
        trigger = SettingsCard("card_capture")
        self._ocr_enabled = check("ocr_enabled", config.enabled)
        self._ocr_shortcut = HotkeyEdit(self.result_hotkeys.screenshot_ocr, allow_clear=True)
        shortcut = row(self._ocr_enabled, self._ocr_shortcut)
        shortcut.insertStretch(1)
        self._ocr_shortcut.setMinimumWidth(190)
        trigger.body.addLayout(shortcut)
        page.addWidget(trigger)

        engine = SettingsCard("card_engine")
        self._ocr_engine = Combo(("windows", "vision"), config.engine)
        tags = dict.fromkeys(("auto", *WindowsOcrEngine.available_languages(),
                              "zh-Hans-CN", "en-US", "ja-JP", "ko-KR", "de-DE", "fr-FR", "es-ES", config.language))
        self._ocr_language = Combo(tags, config.language)
        engine.field("ocr_engine", self._ocr_engine)
        engine.field("ocr_language", self._ocr_language)
        page.addWidget(engine)

        vision = SettingsCard("card_vision")
        self._ocr_fallback = check("ocr_fallback", config.auto_fallback_to_vision)
        vision.body.addWidget(self._ocr_fallback)
        self._ocr_model = QLineEdit(config.vision_model)
        vision.field("ocr_model", self._ocr_model)
        self._ocr_privacy = label("ocr_privacy", "SubHint", wrap=True)
        self._ocr_local_hint = label(name="SubHint", wrap=True)
        vision.body.addWidget(self._ocr_privacy)
        vision.body.addWidget(self._ocr_local_hint)
        page.addWidget(vision)
        self._ocr_enabled.toggled.connect(self._sync_ocr)
        self._ocr_engine.currentIndexChanged.connect(self._sync_ocr)
        self._ocr_fallback.toggled.connect(self._sync_ocr)

    def translate_ocr(self):
        self._ocr_engine.setItemText(0, tr("ocr_local"))
        self._ocr_engine.setItemText(1, tr("ocr_remote"))
        self._ocr_language.setItemText(0, tr("ocr_auto"))
        self._ocr_model.setPlaceholderText(tr("ocr_placeholder"))
        self._ocr_shortcut.setAccessibleName(tr("ocr_shortcut"))
        self._sync_ocr()

    def _sync_ocr(self):
        enabled = self._ocr_enabled.isChecked()
        offline = self._ocr_engine.currentData() == "windows"
        use_vision = enabled and (not offline or self._ocr_fallback.isChecked())
        self._ocr_engine.setEnabled(enabled)
        self._ocr_shortcut.setEnabled(enabled)
        self._ocr_language.setEnabled(enabled and offline)
        self._ocr_fallback.setEnabled(enabled and offline)
        self._ocr_model.setEnabled(use_vision)
        self._ocr_privacy.setVisible(use_vision)
        self._ocr_local_hint.setVisible(not use_vision)
        self._ocr_local_hint.setText(tr("ocr_local_hint" if enabled else "ocr_disabled"))
