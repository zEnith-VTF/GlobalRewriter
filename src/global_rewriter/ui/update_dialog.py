"""Manual update results. Opening a release and copying a command are separate user actions."""

from __future__ import annotations

from PyQt5.QtCore import Qt, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton, QVBoxLayout

from global_rewriter import APP_NAME
from global_rewriter.clipboard_win import ClipboardManager
from global_rewriter.i18n import Message, language_events, render, tr
from global_rewriter.ui.settings_dialog import SETTINGS_DARK_QSS
from global_rewriter.update_checker import RELEASES_PAGE_URL, SCOOP_UPDATE_CMD, UpdateInfo, is_release_url
from global_rewriter.win32_dpi import apply_win11_dark_rounded


class UpdateDialog(QDialog):
    def __init__(self, result: UpdateInfo | Message, clipboard: ClipboardManager, parent=None):
        super().__init__(parent)
        self._clipboard = clipboard
        self._info = result if isinstance(result, UpdateInfo) else None
        self._status = "" if self._info else result
        self.setWindowFlags((self.windowFlags() & ~Qt.WindowContextHelpButtonHint) | Qt.WindowStaysOnTopHint)
        self.setStyleSheet(SETTINGS_DARK_QSS + """
            QLabel#Version { color: #91BDFF; font-size: 21px; font-weight: 600; }
            QPlainTextEdit { background: #191B1F; color: #ECEEF0; border: 1px solid #393D45;
                             border-radius: 8px; padding: 10px; font-size: 13px; }
        """)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        self._title = QLabel(self)
        self._title.setObjectName("TitleLabel")
        layout.addWidget(self._title)
        if self._info:
            self._version = QLabel(f"v{self._info.current_version}  →  v{self._info.latest_version}", self)
            self._version.setTextFormat(Qt.PlainText)
            self._version.setObjectName("Version")
            layout.addWidget(self._version)
            self._date = QLabel(self)
            self._date.setTextFormat(Qt.PlainText)
            self._date.setObjectName("SubHint")
            self._date.setVisible(bool(self._info.published_at))
            layout.addWidget(self._date)
            self._notes = QPlainTextEdit(self)
            self._notes.setReadOnly(True)
            self._notes.setPlainText(self._info.notes)
            layout.addWidget(self._notes, 1)
        self._feedback = QLabel(self)
        self._feedback.setTextFormat(Qt.PlainText)
        self._feedback.setWordWrap(True)
        layout.addWidget(self._feedback)
        row = QHBoxLayout()
        row.setSpacing(8)
        self._later = QPushButton(self)
        self._later.clicked.connect(self.reject)
        self._copy = QPushButton(self)
        self._copy.setVisible(self._info is not None)
        self._copy.setToolTip(SCOOP_UPDATE_CMD)
        self._copy.clicked.connect(self._copy_command)
        self._open = QPushButton(self)
        self._open.setObjectName("PrimaryBtn")
        self._open.clicked.connect(self._open_releases)
        row.addWidget(self._later)
        row.addStretch(1)
        row.addWidget(self._copy)
        row.addWidget(self._open)
        for button in (self._later, self._copy, self._open):
            button.setCursor(Qt.PointingHandCursor)
            button.setAutoDefault(False)
        layout.addLayout(row)
        self.retranslate()
        language_events.changed.connect(self.retranslate)
        self.resize(520, 370 if self._info else 165)
        self.winId()
        apply_win11_dark_rounded(int(self.winId()), border_rgb=(55, 57, 62))

    def retranslate(self) -> None:
        self._title.setText(tr("update_available" if self._info else "update_check"))
        self.setWindowTitle(f"{APP_NAME} — {self._title.text()}")
        if self._info:
            self._date.setText(tr("update_published", date=self._info.published_at[:10]))
            self._notes.setPlaceholderText(tr("update_empty"))
        self._feedback.setVisible(bool(self._status))
        self._feedback.setText(render(self._status))
        self._open.setText(tr("update_open" if self._info else "update_browser"))
        self._copy.setText(tr("update_scoop"))
        self._later.setText(tr("update_later"))

    def _open_releases(self) -> None:
        url = RELEASES_PAGE_URL
        if self._info and is_release_url(self._info.release_url, self._info.latest_version):
            url = self._info.release_url
        if QDesktopServices.openUrl(QUrl(url)):
            self.accept()
        else:
            self._status = Message("update_open_failed")
            self.retranslate()

    def _copy_command(self) -> None:
        try:
            self._clipboard.write_text(SCOOP_UPDATE_CMD, exclude_from_history=False)
            self._status = Message("copied")
        except Exception:
            self._status = Message("copy_error")
        self.retranslate()
