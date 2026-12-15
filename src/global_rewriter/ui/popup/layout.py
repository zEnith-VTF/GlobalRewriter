"""Stable popup rows. Mode changes only toggle visibility, never reparent buttons."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (
    QComboBox, QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QSizePolicy,
    QTextEdit, QVBoxLayout, QWidget,
)

from global_rewriter.i18n import tr
from global_rewriter.prompts import WRITE_TONES
from global_rewriter.ui.theme import current_palette

from .widgets import (
    SourceEdit, _ChevronComboBox, _DotSpinnerWidget, _draw_close_icon, _draw_copy_icon, _draw_diff_icon,
    _draw_gear_icon, _draw_pin_icon, _draw_regen_icon, _draw_replace_icon, _draw_return_icon, _draw_spark_icon,
    _draw_speaker_icon, _draw_star_icon, _draw_translate_icon, _draw_write_icon, _make_vector_icon,
)

if TYPE_CHECKING:
    from .window import PopupWindow


def _button(parent, name, callback=None, *, checkable=False, size=15):
    button = QPushButton(parent)
    button.setObjectName(name)
    button.setCheckable(checkable)
    button.setCursor(Qt.PointingHandCursor)
    button.setIconSize(QSize(size, size))
    button.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)
    if callback:
        button.clicked.connect(callback)
    return button


def _label(parent, name):
    label = QLabel(parent)
    label.setObjectName(name)
    label.setTextFormat(Qt.PlainText)
    return label


def _row(parent=None, spacing=6):
    layout = QHBoxLayout(parent)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(spacing)
    return layout


def add_header(window: PopupWindow, root: QVBoxLayout) -> None:
    window._header = QWidget(window)
    header = _row(window._header, 2)
    tabs = QFrame(window._header)
    tabs.setObjectName("TabContainer")
    group = _row(tabs, 2)
    group.setContentsMargins(2, 2, 2, 2)
    window._tab_translate_btn = _button(tabs, "SegTabBtn", lambda: window._switch_tab("translate"))
    window._tab_write_btn = _button(tabs, "SegTabBtn", lambda: window._switch_tab("write"))
    group.addWidget(window._tab_translate_btn)
    group.addWidget(window._tab_write_btn)
    header.addWidget(tabs)
    header.addStretch(1)
    window._context_badge = _label(window._header, "ContextBadge")
    window._context_badge.setSizePolicy(QSizePolicy.Preferred, QSizePolicy.Fixed)
    window._source_toggle = _button(window._header, "SourceToggle", checkable=True)
    window._source_toggle.toggled.connect(window._toggle_source)
    window._pin_btn = _button(window._header, "PinBtn", checkable=True, size=16)
    window._pin_btn.toggled.connect(window._pin_changed)
    window._settings_btn = _button(window._header, "SettingsBtn", window.open_settings_requested.emit, size=16)
    window._close_btn = _button(window._header, "CloseBtn", window.close_popup, size=16)
    for control in (window._context_badge, window._source_toggle, window._pin_btn, window._settings_btn,
                    window._close_btn):
        header.addWidget(control)
    root.addWidget(window._header)


def add_options(
    window: PopupWindow, root: QVBoxLayout, target_languages: tuple[str, ...], initial_target_lang: str,
    initial_tone: str, initial_write_lang: str,
) -> None:
    toolbar = window._options_layout = _row(spacing=4)
    window._target_lang_combo = _ChevronComboBox(window)
    window._populate_target_languages(target_languages, initial_target_lang)
    window._tone_combo = _ChevronComboBox(window)
    for key in WRITE_TONES:
        window._tone_combo.addItem(tr(f"tone_{key}"), key)
    window.set_write_tone(initial_tone, trigger=False)
    window._write_lang_combo = _ChevronComboBox(window)
    window._populate_write_languages(target_languages, initial_write_lang)
    for combo in (window._target_lang_combo, window._tone_combo, window._write_lang_combo):
        combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        combo.setSizePolicy(QSizePolicy.Minimum, QSizePolicy.Fixed)
        combo.currentIndexChanged.connect(window._on_option_changed)
        toolbar.addWidget(combo)
    toolbar.addStretch(1)
    window._us_audio_btn = _button(window, "MiniPillBtn", lambda: window.pronounce_requested.emit("us"), size=14)
    window._uk_audio_btn = _button(window, "MiniPillBtn", lambda: window.pronounce_requested.emit("uk"), size=14)
    window._star_btn = _button(window, "StarBtn", window._on_star_clicked)
    window._deep_dive_btn = _button(window, "DeepDiveBtn", window.deep_dive_requested.emit, size=14)
    window._diff_btn = _button(window, "DiffBtn", checkable=True, size=14)
    window._diff_btn.toggled.connect(window._on_diff_toggled)
    for btn in (window._us_audio_btn, window._uk_audio_btn, window._star_btn, window._deep_dive_btn, window._diff_btn):
        toolbar.addWidget(btn)
    root.addLayout(toolbar)

    window._instruction_bar = QWidget(window)
    instructions = _row(window._instruction_bar)
    window._custom_instruction_edit = QLineEdit(window._instruction_bar)
    window._custom_instruction_edit.setObjectName("CustomInstructionInput")
    window._custom_instruction_edit.setClearButtonEnabled(True)
    window._custom_instruction_edit.returnPressed.connect(window._on_custom_instruction_submit)
    window._instruction_run_btn = _button(
        window._instruction_bar, "InstructionRunBtn", window._on_custom_instruction_submit, size=16,
    )
    instructions.addWidget(window._custom_instruction_edit, 1)
    instructions.addWidget(window._instruction_run_btn)
    root.addWidget(window._instruction_bar)


def add_source(window: PopupWindow, root: QVBoxLayout) -> None:
    panel = window._source_panel = QFrame(window)
    panel.setObjectName("SourcePanel")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(10, 5, 8, 6)
    layout.setSpacing(3)
    actions = _row(spacing=4)
    window._source_title = _label(panel, "SourceTitle")
    actions.addWidget(window._source_title)
    actions.addStretch(1)
    window._ocr_copy_btn = _button(panel, "SourceAction", window._copy_source)
    window._ocr_vision_btn = _button(panel, "SourceAction", window.vision_ocr_requested.emit)
    window._source_run_btn = _button(panel, "SourceRunBtn", window._submit_source)
    for control in (window._ocr_copy_btn, window._ocr_vision_btn, window._source_run_btn):
        actions.addWidget(control)
    layout.addLayout(actions)
    edit = window._source_edit = SourceEdit(panel)
    edit.setObjectName("SourceEdit")
    edit.setFrameShape(QFrame.NoFrame)
    edit.document().setDocumentMargin(1)
    edit.submitted.connect(window._submit_source)
    edit.textChanged.connect(window._source_changed)
    layout.addWidget(edit)
    panel.hide()
    root.addWidget(panel)


def add_output(window: PopupWindow, root: QVBoxLayout) -> None:
    banner = window._error_banner = QFrame(window)
    banner.setObjectName("ErrorBanner")
    error_row = _row(banner)
    error_row.setContentsMargins(9, 6, 8, 6)
    window._error_label = _label(banner, "ErrorText")
    window._error_label.setWordWrap(True)
    window._error_key_btn = _button(banner, "InlineActionBtn", window._on_error_key_clicked)
    error_row.addWidget(window._error_label, 1)
    error_row.addWidget(window._error_key_btn)
    banner.hide()
    root.addWidget(banner)

    view = window._output_view = QTextEdit(window)
    view.setObjectName("OutputView")
    view.setReadOnly(True)
    view.document().setDocumentMargin(1)
    root.addWidget(view, 1)
    window._spinner = _DotSpinnerWidget(view)
    window._spinner.hide()


def add_footer(window: PopupWindow, root: QVBoxLayout) -> None:
    footer = _row()
    footer.setContentsMargins(0, 0, 7, 0)
    window._status_label = _label(window, "StatusHint")
    window._regen_btn = _button(window, "RegenBtn", window._on_regenerate_clicked)
    window._copy_btn = _button(window, "CopyBtn", window._on_copy_clicked)
    window._replace_btn = _button(window, "PrimaryBtn", window._on_replace_clicked)
    footer.addWidget(window._status_label)
    footer.addWidget(window._regen_btn)
    footer.addStretch(1)
    footer.addWidget(window._copy_btn)
    footer.addWidget(window._replace_btn)
    root.addLayout(footer)


def refresh_icons(window: PopupWindow) -> None:
    palette = current_palette()
    muted = palette.text_secondary
    accent = palette.text_on_accent
    translating = window.active_tab == "translate"
    for button, draw, color in (
        (window._tab_translate_btn, _draw_translate_icon, accent if translating else muted),
        (window._tab_write_btn, _draw_write_icon, muted if translating else accent),
        (window._pin_btn, _draw_pin_icon, palette.pos_fg if window.is_pinned else muted),
        (window._settings_btn, _draw_gear_icon, muted),
        (window._close_btn, _draw_close_icon, muted),
        (window._us_audio_btn, _draw_speaker_icon, muted),
        (window._uk_audio_btn, _draw_speaker_icon, muted),
        (window._diff_btn, _draw_diff_icon, palette.pos_fg if window._diff_enabled else muted),
        (window._deep_dive_btn, _draw_spark_icon, palette.pos_fg),
        (window._instruction_run_btn, _draw_return_icon, palette.pos_fg),
        (window._regen_btn, _draw_regen_icon, muted),
        (window._replace_btn, _draw_replace_icon, accent),
    ):
        button.setIcon(_make_vector_icon(draw, button.iconSize().width(), color))
    window._star_icon_off = _make_vector_icon(_draw_star_icon(False), 15, palette.text_muted)
    window._star_icon_on = _make_vector_icon(_draw_star_icon(True), 15, palette.star_active)
    window._copy_icon_normal = _make_vector_icon(_draw_copy_icon, 15, muted)
    window._copy_icon_primary = _make_vector_icon(_draw_copy_icon, 15, accent)
    window.set_favorite_state(window._is_favorite)
    window._copy_btn.setIcon(window._copy_icon_normal if window.can_replace else window._copy_icon_primary)
