"""Build each popup row in display order, using the window as the Qt parent."""

from __future__ import annotations

from typing import TYPE_CHECKING

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (
    QComboBox,
    QFrame,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QTextEdit,
    QVBoxLayout,
    QWidget,
)

from global_rewriter.i18n import tr
from global_rewriter.prompts import WRITE_TONES

from .widgets import (
    _ChevronComboBox,
    _DotSpinnerWidget,
    _draw_close_icon,
    _draw_copy_icon,
    _draw_diff_icon,
    _draw_gear_icon,
    _draw_regen_icon,
    _draw_replace_icon,
    _draw_speaker_icon,
    _draw_star_icon,
    _draw_translate_icon,
    _draw_write_icon,
    _make_vector_icon,
)

if TYPE_CHECKING:
    from .window import PopupWindow


def add_header(window: PopupWindow, root_layout: QVBoxLayout) -> None:
    # --- Row 1: segmented pill switcher + gear & close buttons ---
    window._header = QWidget(window)
    header_layout = QHBoxLayout(window._header)
    header_layout.setContentsMargins(0, 0, 0, 0)
    header_layout.setSpacing(6)

    tab_box = QFrame(window._header)
    tab_box.setObjectName("TabContainer")
    tab_box_layout = QHBoxLayout(tab_box)
    tab_box_layout.setContentsMargins(3, 3, 3, 3)
    tab_box_layout.setSpacing(3)

    window._tab_translate_btn = QPushButton("", tab_box)
    window._tab_translate_btn.setObjectName("SegTabBtn")
    window._tab_translate_btn.setIcon(_make_vector_icon(_draw_translate_icon, 15, "#F2F3F5"))
    window._tab_translate_btn.setIconSize(QSize(15, 15))
    window._tab_translate_btn.setCursor(Qt.PointingHandCursor)
    window._tab_translate_btn.clicked.connect(lambda: window._switch_tab("translate"))

    window._tab_write_btn = QPushButton("", tab_box)
    window._tab_write_btn.setObjectName("SegTabBtn")
    window._tab_write_btn.setIcon(_make_vector_icon(_draw_write_icon, 15, "#F2F3F5"))
    window._tab_write_btn.setIconSize(QSize(15, 15))
    window._tab_write_btn.setCursor(Qt.PointingHandCursor)
    window._tab_write_btn.clicked.connect(lambda: window._switch_tab("write"))

    tab_box_layout.addWidget(window._tab_translate_btn)
    tab_box_layout.addWidget(window._tab_write_btn)

    window._settings_btn = QPushButton(window._header)
    window._settings_btn.setObjectName("HeaderIconBtn")
    window._settings_btn.setIcon(_make_vector_icon(_draw_gear_icon, 16, "#B8BCC4"))
    window._settings_btn.setIconSize(QSize(16, 16))
    window._settings_btn.setCursor(Qt.PointingHandCursor)
    window._settings_btn.clicked.connect(window.open_settings_requested.emit)

    window._close_btn = QPushButton(window._header)
    window._close_btn.setObjectName("HeaderIconBtn")
    window._close_btn.setIcon(_make_vector_icon(_draw_close_icon, 15, "#B8BCC4"))
    window._close_btn.setIconSize(QSize(15, 15))
    window._close_btn.setCursor(Qt.PointingHandCursor)
    window._close_btn.clicked.connect(window.close_popup)

    window._write_hint_badge = QLabel("", window._header)
    window._write_hint_badge.setObjectName("DirectionHint")
    header_layout.addWidget(tab_box)
    header_layout.addWidget(window._write_hint_badge)
    header_layout.addStretch(1)
    header_layout.addWidget(window._settings_btn)
    header_layout.addWidget(window._close_btn)
    root_layout.addWidget(window._header)


def add_options(
    window: PopupWindow,
    root_layout: QVBoxLayout,
    target_languages: tuple[str, ...],
    initial_target_lang: str,
    initial_tone: str,
    initial_write_lang: str,
) -> None:
    # Translation direction or Write tone and output language.
    toolbar_layout = window._options_layout = QHBoxLayout()
    toolbar_layout.setContentsMargins(0, 0, 0, 0)

    window._target_lang_combo = _ChevronComboBox(window)
    window._target_lang_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    window._target_lang_combo.setMinimumWidth(122)
    window._populate_target_languages(target_languages, initial_target_lang)
    window._target_lang_combo.currentIndexChanged.connect(window._on_option_changed)

    window._direction_badge = QLabel("", window)
    window._direction_badge.setObjectName("DirectionHint")

    window._tone_combo = _ChevronComboBox(window)
    window._tone_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    for tone_key in WRITE_TONES:
        window._tone_combo.addItem(tr(f"tone_{tone_key}"), tone_key)
    window.set_write_tone(initial_tone, trigger=False)
    window._tone_combo.currentIndexChanged.connect(window._on_option_changed)

    window._write_lang_combo = _ChevronComboBox(window)
    window._write_lang_combo.setSizeAdjustPolicy(QComboBox.AdjustToContents)
    window._populate_write_languages(target_languages, initial_write_lang)
    window._write_lang_combo.currentIndexChanged.connect(window._on_option_changed)

    # Dictionary-only micro controls (pronunciation + favorite star)
    window._speaker_icon = _make_vector_icon(_draw_speaker_icon, 14, "#CFD3DA")
    window._star_icon_off = _make_vector_icon(_draw_star_icon(False), 15, "#9BA0AA")
    window._star_icon_on = _make_vector_icon(_draw_star_icon(True), 15, "#F59E0B")
    window._diff_icon = _make_vector_icon(_draw_diff_icon, 14, "#CFD3DA")

    window._us_audio_btn = QPushButton("", window)
    window._us_audio_btn.setObjectName("MiniPillBtn")
    window._us_audio_btn.setIcon(window._speaker_icon)
    window._us_audio_btn.setIconSize(QSize(14, 14))
    window._us_audio_btn.setCursor(Qt.PointingHandCursor)
    window._us_audio_btn.clicked.connect(lambda: window.pronounce_requested.emit("us"))
    window._us_audio_btn.hide()

    window._uk_audio_btn = QPushButton("", window)
    window._uk_audio_btn.setObjectName("MiniPillBtn")
    window._uk_audio_btn.setIcon(window._speaker_icon)
    window._uk_audio_btn.setIconSize(QSize(14, 14))
    window._uk_audio_btn.setCursor(Qt.PointingHandCursor)
    window._uk_audio_btn.clicked.connect(lambda: window.pronounce_requested.emit("uk"))
    window._uk_audio_btn.hide()

    window._star_btn = QPushButton(window)
    window._star_btn.setObjectName("StarBtn")
    window._star_btn.setIcon(window._star_icon_off)
    window._star_btn.setIconSize(QSize(15, 15))
    window._star_btn.setCursor(Qt.PointingHandCursor)
    window._star_btn.clicked.connect(window._on_star_clicked)
    window._star_btn.hide()

    window._deep_dive_btn = QPushButton(window)
    window._deep_dive_btn.setObjectName("MiniPillBtn")
    window._deep_dive_btn.setCursor(Qt.PointingHandCursor)
    window._deep_dive_btn.clicked.connect(window.deep_dive_requested.emit)
    window._deep_dive_btn.hide()

    # Write-only Diff comparison toggle
    window._diff_btn = QPushButton("", window)
    window._diff_btn.setObjectName("MiniPillBtn")
    window._diff_btn.setIcon(window._diff_icon)
    window._diff_btn.setIconSize(QSize(14, 14))
    window._diff_btn.setCheckable(True)
    window._diff_btn.setCursor(Qt.PointingHandCursor)
    window._diff_btn.toggled.connect(window._on_diff_toggled)

    toolbar_layout.addWidget(window._target_lang_combo)
    toolbar_layout.addWidget(window._direction_badge)
    toolbar_layout.addWidget(window._tone_combo)
    toolbar_layout.addWidget(window._write_lang_combo)
    toolbar_layout.addStretch(1)
    toolbar_layout.addWidget(window._us_audio_btn)
    toolbar_layout.addWidget(window._uk_audio_btn)
    toolbar_layout.addWidget(window._star_btn)
    toolbar_layout.addWidget(window._deep_dive_btn)
    toolbar_layout.addWidget(window._diff_btn)
    root_layout.addLayout(toolbar_layout)

    # Write-tab optional temporary custom instruction input
    window._custom_instruction_edit = QLineEdit(window)
    window._custom_instruction_edit.setObjectName("CustomInstructionInput")
    window._custom_instruction_edit.setClearButtonEnabled(True)
    window._custom_instruction_edit.returnPressed.connect(window._on_custom_instruction_submit)
    root_layout.addWidget(window._custom_instruction_edit)

    # Keep source preview attribute for tooltip/diagnostics without visual clutter
    window._source_preview = QLabel("", window)
    window._source_preview.hide()


def add_ocr_actions(window: PopupWindow, root_layout: QVBoxLayout) -> None:
    window._ocr_row = QWidget(window)
    row = QHBoxLayout(window._ocr_row)
    row.setContentsMargins(0, 0, 0, 0)
    row.setSpacing(6)
    window._ocr_copy_btn = QPushButton(window._ocr_row)
    window._ocr_vision_btn = QPushButton(window._ocr_row)
    for button in (window._ocr_copy_btn, window._ocr_vision_btn):
        button.setObjectName("MiniPillBtn")
        button.setCursor(Qt.PointingHandCursor)
        row.addWidget(button)
    row.addStretch()
    window._ocr_copy_btn.clicked.connect(window.copy_ocr_requested.emit)
    window._ocr_vision_btn.clicked.connect(window.vision_ocr_requested.emit)
    window._ocr_row.hide()
    root_layout.addWidget(window._ocr_row)


def add_output(window: PopupWindow, root_layout: QVBoxLayout) -> None:
    # --- Error banner (hidden by default) ---
    window._error_banner = QFrame(window)
    window._error_banner.setObjectName("ErrorBanner")
    err_layout = QHBoxLayout(window._error_banner)
    err_layout.setContentsMargins(10, 7, 10, 7)
    err_layout.setSpacing(8)
    window._error_label = QLabel("", window._error_banner)
    window._error_label.setObjectName("ErrorText")
    window._error_label.setWordWrap(True)
    window._error_key_btn = QPushButton("", window._error_banner)
    window._error_key_btn.setObjectName("InlineActionBtn")
    window._error_key_btn.setCursor(Qt.PointingHandCursor)
    window._error_key_btn.clicked.connect(window._on_error_key_clicked)
    err_layout.addWidget(window._error_label, 1)
    err_layout.addWidget(window._error_key_btn)
    window._error_banner.hide()
    root_layout.addWidget(window._error_banner)

    # --- Row 3: Recessed neutral output view + centered dot spinner ---
    window._output_view = QTextEdit(window)
    window._output_view.setObjectName("OutputView")
    window._output_view.setReadOnly(True)
    window._output_view.setAcceptRichText(True)
    window._output_view.setPlaceholderText("")
    out_font = QFont("Microsoft YaHei UI", 11)
    out_font.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
    out_font.setHintingPreference(QFont.PreferNoHinting)
    window._output_view.setFont(out_font)
    root_layout.addWidget(window._output_view, 1)

    window._spinner = _DotSpinnerWidget(window._output_view)
    window._spinner.hide()


def add_footer(window: PopupWindow, root_layout: QVBoxLayout) -> None:
    # --- Row 4: Footer (Left: Copy + Regenerate | Right: Replace) ---
    footer_layout = QHBoxLayout()
    footer_layout.setContentsMargins(0, 2, 0, 0)
    footer_layout.setSpacing(8)

    window._copy_icon_normal = _make_vector_icon(_draw_copy_icon, 15, "#DCDFE4")
    window._regen_icon = _make_vector_icon(_draw_regen_icon, 15, "#DCDFE4")
    window._replace_icon_on = _make_vector_icon(_draw_replace_icon, 15, "#EAECEF")
    window._replace_icon_off = _make_vector_icon(_draw_replace_icon, 15, "#62656C")

    window._copy_btn = QPushButton("", window)
    window._copy_btn.setObjectName("FooterBtn")
    window._copy_btn.setIcon(window._copy_icon_normal)
    window._copy_btn.setIconSize(QSize(15, 15))
    window._copy_btn.setCursor(Qt.PointingHandCursor)
    window._copy_btn.clicked.connect(window._on_copy_clicked)

    window._regen_btn = QPushButton("", window)
    window._regen_btn.setObjectName("FooterBtn")
    window._regen_btn.setIcon(window._regen_icon)
    window._regen_btn.setIconSize(QSize(15, 15))
    window._regen_btn.setCursor(Qt.PointingHandCursor)
    window._regen_btn.clicked.connect(window._on_regenerate_clicked)

    window._status_label = QLabel("", window)
    window._status_label.setObjectName("StatusHint")

    window._replace_btn = QPushButton("", window)
    window._replace_btn.setObjectName("ReplaceBtn")
    window._replace_btn.setIcon(window._replace_icon_on)
    window._replace_btn.setIconSize(QSize(15, 15))
    window._replace_btn.setCursor(Qt.PointingHandCursor)
    window._replace_btn.clicked.connect(window._on_replace_clicked)

    footer_layout.addWidget(window._copy_btn)
    footer_layout.addWidget(window._regen_btn)
    footer_layout.addWidget(window._status_label)
    footer_layout.addStretch(1)
    footer_layout.addWidget(window._replace_btn)
    root_layout.addLayout(footer_layout)
