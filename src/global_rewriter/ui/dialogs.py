"""Themed dialogs with explicit actions and safe defaults on dismissal."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Literal

from PyQt5.QtCore import Qt
from PyQt5.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout, QWidget

from global_rewriter import APP_NAME
from global_rewriter.i18n import tr
from global_rewriter.secrets_store import endpoint_origin
from global_rewriter.ui.theme import ThemePalette, build_dialog_qss, current_palette, install_fluent_style, theme_events
from global_rewriter.win32_dpi import apply_win11_window_style


class ThemedDialog(QDialog):
    """Keep the native caption and client area in sync, including while modal."""

    def __init__(self, parent=None, *, qss: Callable[[ThemePalette], str] = build_dialog_qss) -> None:
        install_fluent_style()
        super().__init__(parent)
        self.setWindowFlags((self.windowFlags() & ~Qt.WindowContextHelpButtonHint) | Qt.WindowStaysOnTopHint)
        self._build_qss = qss
        self._apply_theme()
        theme_events.changed.connect(self._apply_theme)

    def _apply_theme(self) -> None:
        palette = current_palette()
        self.setStyleSheet(self._build_qss(palette))
        apply_win11_window_style(int(self.winId()), dark=palette.is_dark, border_rgb=palette.window_border_rgb)


@dataclass(frozen=True)
class DialogButton:
    action: str
    text: str
    role: Literal["primary", "secondary", "danger"] = "secondary"


Kind = Literal["info", "warning", "error"]


class ThemedMessageDialog(ThemedDialog):
    def __init__(
        self, parent: QWidget | None, title: str, message: str, *,
        kind: Kind = "info", detail: str = "", buttons: tuple[DialogButton, ...] = (),
        default: str = "ok", escape: str = "ok",
    ) -> None:
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.setMinimumWidth(420)
        self._escape = self.choice = escape
        layout = QVBoxLayout(self)
        layout.setContentsMargins(22, 20, 22, 18)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(10)
        self.badge = QLabel(self)
        self.badge.setTextFormat(Qt.PlainText)
        self.badge.setText({"info": "i", "warning": "!", "error": "×"}[kind])
        self.badge.setObjectName("Badge")
        self.badge.setProperty("kind", kind)
        self.badge.setAccessibleName(tr(kind))
        self.badge.setAlignment(Qt.AlignCenter)
        self.badge.setFixedSize(28, 28)
        header.addWidget(self.badge, 0, Qt.AlignTop)
        self.message = self._plain_label(message, "TitleLabel")
        header.addWidget(self.message, 1)
        layout.addLayout(header)
        self.detail = self._plain_label(detail, "Detail")
        self.detail.setVisible(bool(detail))
        layout.addWidget(self.detail)
        layout.addSpacing(4)

        row = QHBoxLayout()
        row.setSpacing(8)
        row.addStretch()
        self.buttons: dict[str, QPushButton] = {}
        for spec in buttons or (DialogButton("ok", tr("ok"), "primary"),):
            button = QPushButton(spec.text, self)
            button.setObjectName(f"{spec.role.title()}Btn")
            button.setProperty("action", spec.action)
            button.setCursor(Qt.PointingHandCursor)
            button.setAutoDefault(False)
            button.setDefault(spec.action == default)
            button.clicked.connect(self._choose)
            self.buttons[spec.action] = button
            row.addWidget(button)
        if default not in self.buttons or escape not in self.buttons or len(self.buttons) != (len(buttons) or 1):
            raise ValueError("Button actions must be unique and include default and escape")
        layout.addLayout(row)
        self.buttons[default].setFocus()

    def _plain_label(self, text: str, name: str) -> QLabel:
        label = QLabel(self)
        label.setObjectName(name)
        label.setTextFormat(Qt.PlainText)
        label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        label.setWordWrap(True)
        label.setText(text)
        return label

    def _choose(self) -> None:
        self.choice = self.sender().property("action")
        if self.choice == self._escape and len(self.buttons) > 1:
            self.reject()
        else:
            self.accept()

    def reject(self) -> None:
        self.choice = self._escape
        super().reject()

    def run(self) -> str:
        try:
            self.exec_()
            return self.choice
        finally:
            self.deleteLater()


def show_notice(
    parent: QWidget | None, title: str, message: str, *, kind: Kind = "info", detail: str = "",
) -> None:
    ThemedMessageDialog(parent, title, message, kind=kind, detail=detail).run()


def ask_confirm(
    parent: QWidget | None, title: str, message: str, *,
    confirm_text: str = "", danger: bool = False, detail: str = "",
) -> bool:
    buttons = (
        DialogButton("cancel", tr("cancel")),
        DialogButton("confirm", confirm_text or tr("confirm"), "danger" if danger else "primary"),
    )
    return ThemedMessageDialog(
        parent, title, message, kind="warning" if danger else "info", detail=detail,
        buttons=buttons, default="cancel", escape="cancel",
    ).run() == "confirm"


def ask_plaintext_action(can_move: bool, base_url: str) -> str:
    """Enter, Esc and closing the dialog all leave the configuration untouched."""
    detail = tr("plaintext_destination", origin=endpoint_origin(base_url)) if can_move else ""
    buttons = [
        DialogButton("remove", tr("plaintext_only" if can_move else "plaintext_remove"), "danger"),
        DialogButton("keep", tr("plaintext_keep")),
    ]
    if can_move:
        buttons.insert(0, DialogButton("move", tr("plaintext_move"), "primary"))
    return ThemedMessageDialog(
        None, APP_NAME, tr("plaintext_question"), kind="warning", detail=detail,
        buttons=tuple(buttons), default="keep", escape="keep",
    ).run()
