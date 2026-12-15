"""Dictionary preferences and immediate local vocabulary operations."""

from PyQt5.QtCore import QSignalBlocker

from global_rewriter.i18n import LANGUAGES, tr
from global_rewriter.ui.dictionary_panel import OfflineDictionarySection
from global_rewriter.ui.settings.widgets import Combo, SettingsCard, button, check, label, row


class DictionaryPage:
    def build_dictionary(self, page):
        packs = SettingsCard("card_dictionary", badge="instant")
        self._dictionary_panel = OfflineDictionarySection(self._offline_store, self._dictionary_config, Combo())
        self._dictionary_panel.download.clicked.connect(self._download_dictionary)
        packs.body.addWidget(self._dictionary_panel)
        packs.body.addWidget(label("pack_notice", "SubHint", wrap=True))
        page.addWidget(packs)

        audio = SettingsCard("card_audio")
        self._dictionary_language_combo = Combo(LANGUAGES, self.result_dictionary_language)
        audio.field("definitions", self._dictionary_language_combo)
        self._online_pronunciation = check("online_audio", self.result_online_pronunciation)
        audio.body.addWidget(self._online_pronunciation)
        audio.body.addWidget(label("audio_notice", "SubHint", wrap=True))
        self._vocab_label = label()
        self._export_vocab_btn = button("export_vocab_btn")
        self._export_vocab_btn.clicked.connect(self.export_vocab_requested.emit)
        actions = row(self._vocab_label, self._export_vocab_btn)
        actions.insertStretch(1)
        audio.body.addLayout(actions)
        page.addWidget(audio)

    def _download_dictionary(self):
        self._dictionary_panel.start(proxy=self._proxy_edit.text().strip())

    def translate_dictionary(self):
        self._dictionary_panel.retranslate()
        with QSignalBlocker(self._dictionary_language_combo):
            for index, key in enumerate(("follow", "definitions_zh", "definitions_en")):
                self._dictionary_language_combo.setItemText(index, tr(key))
        self._online_pronunciation.setToolTip(tr("online_tip"))
        self._vocab_label.setText(tr("vocab_count", count=self._vocab_count))
