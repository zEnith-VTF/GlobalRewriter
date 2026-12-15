"""Manage optional dictionary packs without blocking the Qt event loop."""

from __future__ import annotations

import threading
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QHBoxLayout, QLabel, QProgressBar, QPushButton, QVBoxLayout, QWidget,
)

from global_rewriter import APP_NAME
from global_rewriter.config import DictionaryConfig
from global_rewriter.ecdict_store import ECDictStore, PackError
from global_rewriter.i18n import Message, render, tr
from global_rewriter.ui.dialogs import ask_confirm
from global_rewriter.ui.theme import current_palette, theme_events


class OfflineDictionarySection(QWidget):
    busy_changed = pyqtSignal(bool)
    _progress = pyqtSignal(int, int)
    _finished = pyqtSignal(str)

    def __init__(self, store: ECDictStore, config: DictionaryConfig, tier: QComboBox, parent=None):
        super().__init__(parent)
        self.store = store
        self.manifest_url = config.pack_manifest_url
        self._cancel: threading.Event | None = None
        self._message = ""
        self.enabled = QCheckBox(self)
        self.enabled.setChecked(config.offline_enabled)
        self.status = QLabel(self)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        self.status.setObjectName("SubHint")
        self.tier = tier
        self.tier.addItem("", "standard")
        self.tier.addItem("", "full")
        self.download = QPushButton(self)
        self.import_file = QPushButton(self)
        self.remove = QPushButton(self)
        self.remove.setObjectName("DangerBtn")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(10)
        layout.setContentsMargins(0, 0, 0, 0)
        header = QHBoxLayout()
        header.addWidget(self.enabled)
        header.addWidget(self.status, 1)
        layout.addLayout(header)
        tools = QHBoxLayout()
        tools.addWidget(tier, 1)
        for button in (self.download, self.import_file, self.remove):
            button.setAutoDefault(False)
            button.setCursor(Qt.PointingHandCursor)
            tools.addWidget(button)
        layout.addLayout(tools)
        self.progress = QProgressBar(self)
        self.progress.setFixedHeight(5)
        self.progress.setTextVisible(False)
        self.progress.hide()
        layout.addWidget(self.progress)
        self.import_file.clicked.connect(self._choose_file)
        self.remove.clicked.connect(self._remove)
        self._progress.connect(self._on_progress)
        self._finished.connect(self._on_finished)
        self._apply_theme()
        theme_events.changed.connect(self._apply_theme)
        self.retranslate()

    def _apply_theme(self):
        palette = current_palette()
        self.progress.setStyleSheet(
            f"QProgressBar {{background: {palette.bg_pressed}; border: none; border-radius: 2px;}}"
            f"QProgressBar::chunk {{background: {palette.accent}; border-radius: 2px;}}"
        )

    @property
    def busy(self) -> bool:
        return self._cancel is not None

    def retranslate(self) -> None:
        self.enabled.setText(tr("dict_offline"))
        self.tier.setItemText(0, tr("dict_standard"))
        self.tier.setItemText(1, tr("dict_full"))
        self.download.setText(tr("cancel" if self.busy else "dict_download"))
        self.import_file.setText(tr("dict_import"))
        self.remove.setText(tr("dict_remove"))
        self._refresh()

    def _refresh(self) -> None:
        info = self.store.info()
        self.remove.setEnabled(not self.busy and self.store.path.is_file())
        if self._message:
            self.status.setText(render(self._message))
        elif info:
            self.status.setText(tr(
                "dict_installed", tier=tr(f"dict_{info.tier}"), count=info.entry_count, size=info.size / 1024**2
            ))
        else:
            self.status.setText(tr("dict_missing"))

    def _choose_file(self) -> None:
        name, _ = QFileDialog.getOpenFileName(self, tr("dict_import"), "", tr("dict_file"))
        if name:
            self.start(source=Path(name))

    def _remove(self) -> None:
        if not ask_confirm(self, APP_NAME, tr("dict_remove_confirm"), confirm_text=tr("dict_remove"), danger=True):
            return
        try:
            self.store.remove()
            self._message = ""
        except OSError:
            self._message = Message("dict_failed")
        self._refresh()

    def cancel(self) -> None:
        if self._cancel:
            self._cancel.set()

    def start(self, *, proxy: str = "", source: Path | None = None) -> None:
        if self.busy:
            self.cancel()
            return
        cancel = self._cancel = threading.Event()
        tier = self.tier.currentData()
        self._message = Message("dict_progress", size=0)
        self.progress.setRange(0, 0)
        self.progress.show()
        self.tier.setEnabled(False)
        self.import_file.setEnabled(False)
        self.busy_changed.emit(True)
        self.retranslate()

        def worker() -> None:
            try:
                if source:
                    self.store.import_file(source, cancel=cancel, progress=self._progress.emit)
                else:
                    self.store.download(
                        tier, manifest_url=self.manifest_url, proxy=proxy, cancel=cancel, progress=self._progress.emit
                    )
            except PackError as error:
                self._finished.emit(error.key)
            except Exception:
                self._finished.emit("dict_failed")
            else:
                self._finished.emit("")

        threading.Thread(target=worker, name="GlobalRewriter-Dictionary", daemon=True).start()

    def _on_progress(self, done: int, total: int) -> None:
        self.progress.setRange(0, 100 if total else 0)
        if total:
            self.progress.setValue(min(100, done * 100 // total))
        if total and done >= total:
            self._message = Message("dict_check")
        elif total:
            self._message = Message("dict_percent", percent=done * 100 // total)
        else:
            self._message = Message("dict_progress", size=done / 1024**2)
        self.status.setText(render(self._message))

    def _on_finished(self, error: str) -> None:
        self._cancel = None
        self.progress.hide()
        self._message = Message(error) if error else ""
        self.tier.setEnabled(True)
        self.import_file.setEnabled(True)
        self.retranslate()
        self.busy_changed.emit(False)


DictionaryPanel = OfflineDictionarySection
