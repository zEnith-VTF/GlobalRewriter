"""Themed draggable and resizable Translate/Write popup window."""

from __future__ import annotations

import ctypes
import html
from ctypes import wintypes

from PyQt5.QtCore import QPoint, QSignalBlocker, Qt, QTimer, pyqtSignal
from PyQt5.QtGui import QKeySequence
from PyQt5.QtWidgets import QShortcut, QVBoxLayout, QWidget

from global_rewriter.i18n import Message, language_events, render, tr
from global_rewriter.language import (
    target_id, target_label, write_language_id, write_language_label, write_language_options,
)
from global_rewriter.prompts import WRITE_TONES
from global_rewriter.ui.theme import current_palette, install_fluent_style, theme_events
from global_rewriter.win32_dpi import (
    apply_win11_window_style,
    compute_clamped_physical_pos,
    get_monitor_metrics,
    set_window_physical_position,
)

from .formatter import format_popup_html
from .layout import add_footer, add_header, add_options, add_output, add_source, refresh_icons
from .styles import popup_stylesheet
from .widgets import _DotResizeGrip

user32 = ctypes.windll.user32
_RECT = wintypes.RECT


class PopupWindow(QWidget):
    """Translate and write without losing the source, selection context or saved window size."""

    request_generation = pyqtSignal(str, str, str, bool)  # tab, target_lang, tone, force_refresh
    source_submitted = pyqtSignal(str)
    pin_toggled = pyqtSignal(bool)
    replace_requested = pyqtSignal(str)
    copy_requested = pyqtSignal(str)
    copy_ocr_requested = pyqtSignal()
    vision_ocr_requested = pyqtSignal()
    configure_key_requested = pyqtSignal()
    open_settings_requested = pyqtSignal()
    pronounce_requested = pyqtSignal(str)  # 'us' | 'uk'
    deep_dive_requested = pyqtSignal()
    favorite_toggle_requested = pyqtSignal(str)  # current output text
    closed_signal = pyqtSignal()
    size_changed = pyqtSignal(int, int)

    def __init__(
        self,
        target_languages: tuple[str, ...],
        initial_tab: str = "translate",
        initial_target_lang: str = "auto",
        initial_tone: str = "idiomatic",
        initial_width: int = 430,
        initial_height: int = 320,
        initial_write_lang: str = "same",
    ) -> None:
        install_fluent_style()
        super().__init__(None)
        self._active_tab = initial_tab if initial_tab in ("translate", "write") else "translate"
        self._is_editable = True
        self._is_streaming = False
        self._is_word_lookup = False
        self._word_hint = ""
        self._offline_card = False
        self._ocr_retry = False
        self._ocr = self._quick_input = self._vision_available = False
        self._source_dirty = False
        self._preferred_size = (initial_width, initial_height)
        self._auto_size = None
        self._diff_enabled = False
        self._is_favorite = False
        self._source_text = ""
        self._direction = ("zh", "en")
        self._write_hint = Message("write_same" if initial_write_lang == "same" else "write_target")
        self._status_text = ""
        self._error_text = ""
        self._current_output = ""
        self._drag_offset: QPoint | None = None
        self._resize_edges: int = 0
        self._resize_start_pos: QPoint | None = None
        self._resize_start_geom = None
        self._suppress_option_events = False

        self.setObjectName("PopupRoot")
        self.setWindowTitle("GlobalRewriter")
        self.setWindowFlags(
            Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool
        )
        self.setMinimumSize(360, 255)
        self.resize(max(360, initial_width), max(255, initial_height))
        self.setStyleSheet(popup_stylesheet())
        self.setMouseTracking(True)

        self._build_ui(target_languages, initial_target_lang, initial_tone, initial_write_lang)
        self._setup_shortcuts()

        self._copy_feedback_timer = QTimer(self)
        self._copy_feedback_timer.setSingleShot(True)
        self._copy_feedback_timer.timeout.connect(self._reset_copy_btn_label)
        self._ocr_feedback = QTimer(self)
        self._ocr_feedback.setSingleShot(True)
        self._ocr_feedback.timeout.connect(self._translate_ocr_controls)
        self.retranslate()
        language_events.changed.connect(self.retranslate)

        theme_events.changed.connect(self._apply_theme)
        self.size_changed.connect(self._remember_size)
        self._style_frame()

    def _style_frame(self):
        palette = current_palette()
        apply_win11_window_style(int(self.winId()), dark=palette.is_dark, border_rgb=palette.window_border_rgb)

    def _apply_theme(self):
        self.setStyleSheet(popup_stylesheet())
        self._style_frame()
        refresh_icons(self)
        self._fit_controls()
        if self._current_output:
            self._render_output_view()
        self._spinner.update()
        self._resize_grip.update()

    def _remember_size(self, width: int, height: int):
        self._preferred_size = width, height
        self._auto_size = None

    def _build_ui(
        self,
        target_languages: tuple[str, ...],
        initial_target_lang: str,
        initial_tone: str,
        initial_write_lang: str,
    ) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(12, 10, 12, 10)
        root_layout.setSpacing(7)

        add_header(self, root_layout)
        add_options(self, root_layout, target_languages, initial_target_lang, initial_tone, initial_write_lang)
        add_source(self, root_layout)
        add_output(self, root_layout)
        add_footer(self, root_layout)

        # Floating subtle 6-dot resize grip pinned at bottom-right corner
        self._resize_grip = _DotResizeGrip(self)
        self._position_overlays()
        self._refresh_tab_visuals()

    def _position_overlays(self) -> None:
        if hasattr(self, "_resize_grip"):
            self._resize_grip.move(
                self.width() - self._resize_grip.width() - 2,
                self.height() - self._resize_grip.height() - 2,
            )
            self._resize_grip.raise_()
        if hasattr(self, "_spinner") and hasattr(self, "_output_view"):
            ow = self._output_view.width()
            oh = self._output_view.height()
            self._spinner.move(
                (ow - self._spinner.width()) // 2,
                (oh - self._spinner.height()) // 2,
            )

    def _setup_shortcuts(self) -> None:
        esc = QShortcut(QKeySequence(Qt.Key_Escape), self)
        esc.activated.connect(self.close_popup)

        ctrl_enter1 = QShortcut(QKeySequence("Ctrl+Return"), self)
        ctrl_enter1.activated.connect(self._on_replace_shortcut)

        ctrl_enter2 = QShortcut(QKeySequence("Ctrl+Enter"), self)
        ctrl_enter2.activated.connect(self._on_replace_shortcut)

    def keyPressEvent(self, event):
        if event.key() == Qt.Key_Escape:
            self.close_popup()
            event.accept()
            return
        super().keyPressEvent(event)

    def _populate_target_languages(
        self, languages: tuple[str, ...], selected: str
    ) -> None:
        self._suppress_option_events = True
        try:
            self._target_lang_combo.clear()
            for code in dict.fromkeys(target_id(lang) for lang in languages):
                self._target_lang_combo.addItem(target_label(code), code)
            idx = self._target_lang_combo.findData(target_id(selected))
            if idx < 0:
                idx = 0
            self._target_lang_combo.setCurrentIndex(idx)
        finally:
            self._suppress_option_events = False

    def _populate_write_languages(self, languages: tuple[str, ...], selected: str) -> None:
        combo = self._write_lang_combo
        with QSignalBlocker(combo):
            combo.clear()
            for code in write_language_options(languages):
                combo.addItem(write_language_label(code), code)
            combo.setCurrentIndex(max(0, combo.findData(write_language_id(selected))))

    def update_target_languages(self, languages: tuple[str, ...]) -> None:
        self._populate_target_languages(languages, self.current_target_language)
        self._populate_write_languages(languages, self.current_write_language)
        self._fit_controls()

    @property
    def active_tab(self) -> str:
        return self._active_tab

    @property
    def current_target_language(self) -> str:
        return str(self._target_lang_combo.currentData() or "auto")

    @property
    def current_write_language(self) -> str:
        return str(self._write_lang_combo.currentData() or "same")

    @property
    def current_write_tone(self) -> str:
        return str(self._tone_combo.currentData() or "idiomatic")

    @property
    def current_custom_instruction(self) -> str:
        return self._custom_instruction_edit.text().strip()

    def set_write_tone(self, tone: str, trigger: bool = False) -> None:
        self._suppress_option_events = not trigger
        try:
            idx = self._tone_combo.findData(tone)
            if idx >= 0:
                self._tone_combo.setCurrentIndex(idx)
        finally:
            self._suppress_option_events = False

    def set_favorite_state(self, is_favorite: bool) -> None:
        self._is_favorite = is_favorite
        self._star_btn.setIcon(self._star_icon_on if is_favorite else self._star_icon_off)
        self._star_btn.setToolTip(tr("unstar" if is_favorite else "star"))

    def set_word_hint(self, lemma: str, surface: str) -> None:
        self._word_hint = f"{lemma} ← {surface}" if lemma.lower() != surface.lower() else ""

    @property
    def is_pinned(self) -> bool:
        return self._pin_btn.isChecked()

    def set_pinned(self, pinned: bool) -> None:
        self._pin_btn.setChecked(pinned)

    def _pin_changed(self, pinned: bool):
        self._pin_btn.setToolTip(tr("unpin" if pinned else "pin"))
        self._pin_btn.setAccessibleName(self._pin_btn.toolTip())
        refresh_icons(self)
        self._set_status(self._status_text)
        self.pin_toggled.emit(pinned)

    @property
    def can_replace(self) -> bool:
        return self._is_editable and not (self._is_word_lookup or self._ocr or self._quick_input)

    def set_offline_card(self, offline: bool) -> None:
        if self._offline_card != offline:
            self._offline_card = offline
            self._error_key_btn.setText(tr("configure_api" if offline else "set_key"))
            self._update_dict_controls_visibility()
            self._fit_controls()

    def _on_error_key_clicked(self) -> None:
        if self._offline_card:
            self.open_settings_requested.emit()
        else:
            self.configure_key_requested.emit()

    def _update_dict_controls_visibility(self) -> None:
        show_dict = self._active_tab == "translate" and self._is_word_lookup
        self.set_context_badges()
        self._us_audio_btn.setVisible(show_dict)
        self._uk_audio_btn.setVisible(show_dict)
        self._star_btn.setVisible(show_dict)
        self._deep_dive_btn.setVisible(show_dict and self._offline_card)

    def _refresh_tab_visuals(self) -> None:
        is_tr = self._active_tab == "translate"
        self._tab_translate_btn.setProperty("active", "true" if is_tr else "false")
        self._tab_write_btn.setProperty("active", "false" if is_tr else "true")
        for btn in (self._tab_translate_btn, self._tab_write_btn):
            btn.style().unpolish(btn)
            btn.style().polish(btn)

        self._target_lang_combo.setVisible(is_tr)
        self._tone_combo.setVisible(not is_tr)
        self._write_lang_combo.setVisible(not is_tr)
        self._diff_btn.setVisible(not is_tr)
        self._instruction_bar.setVisible(not is_tr)
        refresh_icons(self)
        self._update_dict_controls_visibility()
        self._fit_controls()

    def _on_diff_toggled(self, checked: bool) -> None:
        self._diff_enabled = checked
        refresh_icons(self)
        if self._current_output.strip():
            self._render_output_view(scroll_to_bottom=False)

    def _on_star_clicked(self) -> None:
        if self._current_output.strip():
            self.favorite_toggle_requested.emit(self._current_output.strip())

    def _on_custom_instruction_submit(self) -> None:
        if not self.isVisible() or self._active_tab != "write":
            return
        if self._source_dirty:
            self._submit_source()
            return
        if not self._source_text.strip():
            return
        self.request_generation.emit(
            "write",
            self.current_target_language,
            self.current_write_tone,
            True,
        )

    def set_active_tab(self, tab: str, trigger: bool = False) -> None:
        """Programmatically set active tab ('translate' | 'write')."""
        if tab not in ("translate", "write"):
            return
        if tab == self._active_tab:
            self._refresh_tab_visuals()
            return
        self._active_tab = tab
        self._refresh_tab_visuals()
        if trigger and self._source_text.strip() and not self._source_dirty:
            self.request_generation.emit(
                self._active_tab,
                self.current_target_language,
                self.current_write_tone,
                False,
            )

    def _switch_tab(self, tab: str) -> None:
        self.set_active_tab(tab, trigger=True)

    def _on_option_changed(self) -> None:
        if self._suppress_option_events or not self.isVisible() or self._source_dirty or not self._source_text.strip():
            return
        self.request_generation.emit(
            self._active_tab,
            self.current_target_language,
            self.current_write_tone,
            False,
        )

    def _on_regenerate_clicked(self) -> None:
        if not self._source_text.strip() or self._source_dirty:
            return
        self.request_generation.emit(
            self._active_tab,
            self.current_target_language,
            self.current_write_tone,
            True,
        )

    def _on_copy_clicked(self) -> None:
        text = self._current_output.strip()
        if not text:
            return
        self.copy_requested.emit(text)
        self._copy_btn.setText(" " + tr("copied"))
        self._copy_feedback_timer.start(1400)

    def _reset_copy_btn_label(self) -> None:
        self._copy_btn.setText(" " + tr("copy"))

    @property
    def source_text(self) -> str:
        return self._source_edit.toPlainText()

    def focus_source(self) -> None:
        if not self.testAttribute(Qt.WA_DontShowOnScreen):
            self.raise_()
            self.activateWindow()
        self._source_edit.setFocus()

    def _translate_ocr_controls(self) -> None:
        self._ocr_copy_btn.setText(tr("copied" if self._ocr_feedback.isActive() else "ocr_copy"))
        self._ocr_vision_btn.setText(tr("ocr_retry" if self._ocr_retry else "ocr_again"))
        self._ocr_vision_btn.setToolTip(tr("ocr_share"))
        self._source_run_btn.setText(tr("source_run"))
        self._source_run_btn.setToolTip(tr("source_run_tip"))
        self._source_title.setText(tr("quick_input" if self._quick_input else "source_ocr" if self._ocr else "source"))
        self._source_toggle.setText(tr("source") + (" ▴" if self._source_toggle.isChecked() else " ▾"))
        self._source_edit.setPlaceholderText(tr("quick_hint" if self._quick_input else "source_hint"))
        self._source_edit.setAccessibleName(self._source_title.text())
        self._output_view.setPlaceholderText(tr("quick_result") if self._quick_input else "")

    def _toggle_source(self, expanded: bool):
        if self._quick_input and not expanded:
            self._source_toggle.setChecked(True)
            return
        self._source_panel.setVisible(expanded)
        self._translate_ocr_controls()
        self._fit_controls()
        if expanded:
            self._source_edit.setFocus()

    def _source_changed(self):
        self._ocr_feedback.stop()
        self._ocr_copy_btn.setText(tr("ocr_copy"))
        text = self.source_text
        self._source_dirty = text != self._source_text.replace("\r\n", "\n").replace("\r", "\n")
        has_input = bool(text.strip())
        self._ocr_copy_btn.setVisible(has_input)
        self._source_run_btn.setVisible(self._quick_input or self._source_dirty)
        self._source_run_btn.setEnabled(has_input)
        self._instruction_run_btn.setEnabled(has_input)
        self._regen_btn.setEnabled(bool(self._source_text.strip()) and not self._source_dirty)
        self._update_button_states()

    def _submit_source(self):
        text = self.source_text
        if not text.strip():
            return
        self._source_text = text
        self._source_changed()
        self.source_submitted.emit(text)

    def _copy_source(self):
        if self._ocr:
            self.copy_ocr_requested.emit()
        elif self.source_text.strip():
            self.copy_requested.emit(self.source_text)
            self.show_ocr_copied()

    def set_ocr_actions(self, *, copy: bool = False, vision: bool = False) -> None:
        self._ocr = copy or vision
        self._vision_available = vision
        self._ocr_retry = not copy and vision
        self._set_source_mode()

    def _set_source_mode(self):
        self._ocr_feedback.stop()
        self._ocr_vision_btn.setVisible(self._ocr and self._vision_available)
        self._source_toggle.setEnabled(not self._quick_input)
        self._source_toggle.setChecked(self._ocr or self._quick_input)
        self._translate_ocr_controls()
        self._source_changed()
        self.set_context_badges()
        self._fit_controls()

    def show_ocr_copied(self) -> None:
        self._ocr_feedback.start(1400)
        self._translate_ocr_controls()

    def _on_replace_clicked(self) -> None:
        if self.can_replace and not self._source_dirty and not self._is_streaming and self._current_output.strip():
            self.replace_requested.emit(self._current_output.strip())

    def _on_replace_shortcut(self) -> None:
        if self._source_edit.isVisible() and self.focusWidget() is self._source_edit:
            self._submit_source()
        elif self._replace_btn.isEnabled():
            self._on_replace_clicked()

    def _update_button_states(self) -> None:
        has_text = bool(self._current_output.strip())
        self._copy_btn.setEnabled(has_text)
        ready = has_text and not self._is_streaming and not self._source_dirty
        self._replace_btn.setEnabled(self.can_replace and ready)
        self._replace_btn.setVisible(self.can_replace)
        primary = not self.can_replace
        if self._copy_btn.property("primary") != primary:
            self._copy_btn.setProperty("primary", primary)
            self._copy_btn.setIcon(self._copy_icon_primary if primary else self._copy_icon_normal)
            self._copy_btn.style().unpolish(self._copy_btn)
            self._copy_btn.style().polish(self._copy_btn)

    def _fit_controls(self) -> None:
        # Only structural transitions need text metrics. Streaming never enters this method.
        previous = self.size()
        for combo in (self._target_lang_combo, self._tone_combo, self._write_lang_combo):
            metrics = combo.fontMetrics()
            longest = max((metrics.horizontalAdvance(combo.itemText(i)) for i in range(combo.count())), default=0)
            combo.setMinimumWidth(max(98, min(200, longest + 40)))
        self.layout().invalidate()
        self.layout().activate()
        self._fit_error()
        minimum = self.layout().minimumSize()
        header_width = self._header.layout().sizeHint().width() + self.layout().contentsMargins().left() * 2
        self.setMinimumSize(max(360, minimum.width(), header_width), max(255, minimum.height()))
        if self._auto_size == previous or self.size() != previous:
            # A wrapped error or longer translation may briefly need more room.
            self.resize(*self._preferred_size)
            self._auto_size = self.size()
        self._position_overlays()

    def open_for_selection(
        self,
        source_text: str,
        is_editable: bool,
        anchor_phys_x: int,
        anchor_phys_y: int,
        *,
        ocr: bool = False,
        quick_input: bool = False,
    ) -> None:
        """Open popup neatly below/beside the selection anchor."""
        self._is_editable = is_editable and not (ocr or quick_input)
        self._is_streaming = False
        self._is_word_lookup = False
        self._offline_card = False
        self._word_hint = ""
        self._source_text = source_text
        self._ocr, self._quick_input = ocr, quick_input
        if not ocr:
            self._ocr_retry = self._vision_available = False
        self._spinner.stop()
        self._copy_feedback_timer.stop()
        self._current_output = ""
        self._error_text = ""
        self._direction = ("zh", "en")
        with QSignalBlocker(self._source_edit):
            self._source_edit.setPlainText(source_text)
        self._set_source_mode()
        self._custom_instruction_edit.clear()
        self._error_banner.hide()
        self._output_view.clear()
        self._reset_copy_btn_label()
        self._set_status("")

        self._refresh_tab_visuals()
        self._update_button_states()
        self.resize(*self._preferred_size)

        metrics = get_monitor_metrics(anchor_phys_x, anchor_phys_y)
        tx, ty, _, _ = compute_clamped_physical_pos(
            anchor_x=anchor_phys_x,
            anchor_y=anchor_phys_y,
            logical_width=self.width(),
            logical_height=self.height(),
            metrics=metrics,
            offset_dp_x=0,
            offset_dp_y=6,
        )

        hwnd = int(self.winId())
        self._style_frame()
        if not self.testAttribute(Qt.WA_DontShowOnScreen):
            set_window_physical_position(hwnd, tx, ty, no_activate=False)
        self.show()
        self._position_overlays()
        self._style_frame()
        if not self.testAttribute(Qt.WA_DontShowOnScreen):
            set_window_physical_position(hwnd, tx, ty, no_activate=False)
            self.raise_()
            self.activateWindow()
        (self._source_edit if quick_input else self._output_view).setFocus()

    def set_context_badges(
        self,
        translate_direction: tuple[str, str] | None = None,
        write_hint: str | None = None,
    ) -> None:
        if translate_direction is not None:
            self._direction = translate_direction
        if write_hint is not None:
            self._write_hint = write_hint
        source, target = self._direction
        if self._quick_input:
            text = tr("quick_input")
        elif self._active_tab == "write":
            text = render(self._write_hint)
        elif self._offline_card:
            text = tr("offline_badge")
        elif source == "dictionary":
            text = tr("dictionary_en" if target == "en" else "dictionary_zh")
        else:
            def compact(code):
                if code in ("zh", "zh-CN", "zh-TW", "en"):
                    return tr("badge_en" if code == "en" else "badge_zh")
                return target_label(code)

            text = f"{compact(source)} → {compact(target)}"
        self._context_badge.setToolTip(text)
        metrics = self._context_badge.fontMetrics()
        self._context_badge.setText(metrics.elidedText(text, Qt.ElideRight, 96))

    def retranslate(self) -> None:
        # Never reopen the selection or touch the document during a UI language change.
        scroll = self._output_view.verticalScrollBar()
        position = scroll.value()
        for button, key in (
            (self._tab_translate_btn, "translate"), (self._tab_write_btn, "write"),
            (self._us_audio_btn, "us"), (self._uk_audio_btn, "uk"),
            (self._diff_btn, "diff"), (self._regen_btn, "regen"),
            (self._copy_btn, "copied" if self._copy_feedback_timer.isActive() else "copy"),
            (self._replace_btn, "replace"),
        ):
            button.setText(tr(key) if key in ("translate", "write", "us", "uk") else " " + tr(key))
        self._settings_btn.setToolTip(tr("settings_center"))
        self._pin_btn.setToolTip(tr("unpin" if self.is_pinned else "pin"))
        self._instruction_run_btn.setToolTip(tr("instruction_run"))
        self._translate_ocr_controls()
        self._close_btn.setToolTip(tr("close"))
        for btn in (self._pin_btn, self._settings_btn, self._close_btn, self._instruction_run_btn):
            btn.setAccessibleName(btn.toolTip())
        self._replace_btn.setToolTip(tr("replace_tip"))
        self._us_audio_btn.setToolTip(tr("us_tip"))
        self._uk_audio_btn.setToolTip(tr("uk_tip"))
        self._diff_btn.setToolTip(tr("diff_tip"))
        self._tone_combo.setToolTip(tr("tone"))
        self._tone_combo.setAccessibleName(tr("tone"))
        self._write_lang_combo.setAccessibleName(tr("output_language"))
        self._write_lang_combo.setToolTip(tr("output_language"))
        self._custom_instruction_edit.setPlaceholderText(tr("instruction"))
        self._error_key_btn.setText(tr("configure_api" if self._offline_card else "set_key"))
        self._deep_dive_btn.setText(tr("dict_ai"))
        self._deep_dive_btn.setToolTip(tr("dict_ai_tip"))
        self._error_label.setText(render(self._error_text))
        self._fit_error()
        self._set_status(self._status_text)
        for combo, label in (
            (self._target_lang_combo, target_label), (self._write_lang_combo, write_language_label)
        ):
            with QSignalBlocker(combo):
                for i in range(combo.count()):
                    combo.setItemText(i, label(combo.itemData(i)))
        with QSignalBlocker(self._tone_combo):
            for i, tone in enumerate(WRITE_TONES):
                self._tone_combo.setItemText(i, tr(f"tone_{tone}"))
        self.set_context_badges()
        self.set_favorite_state(self._is_favorite)
        self._update_button_states()
        self._fit_controls()
        scroll.setValue(position)

    def _set_status(self, text: str) -> None:
        self._status_text = text
        self._status_label.setText(tr("pinned") if self.is_pinned else render(text))

    def _render_output_view(self, scroll_to_bottom: bool = False) -> None:
        sb = self._output_view.verticalScrollBar()
        prev_val = sb.value()
        at_bottom = prev_val >= sb.maximum() - 4
        rendered = format_popup_html(
            self._current_output,
            tab=self._active_tab,
            diff_enabled=self._diff_enabled,
            source=self._source_text,
            is_word_lookup=self._is_word_lookup,
        )
        if self._is_word_lookup and self._word_hint:
            muted = current_palette().text_muted
            rendered = f'<div style="color: {muted};">{html.escape(self._word_hint)}</div>' + rendered
        self._output_view.setHtml(rendered)
        if scroll_to_bottom and at_bottom:
            sb.setValue(sb.maximum())
        else:
            sb.setValue(min(prev_val, sb.maximum()))

    def begin_streaming(self, is_word_lookup: bool = False) -> None:
        self._is_streaming = True
        self._is_word_lookup = is_word_lookup
        self._current_output = ""
        self._error_banner.hide()
        self._output_view.clear()
        self._set_status("")
        self._update_dict_controls_visibility()
        self._update_button_states()
        self._fit_controls()
        self._spinner.start()

    def append_stream_chunk(self, chunk: str) -> None:
        if not chunk:
            return
        if self._spinner.isVisible():
            self._spinner.stop()
        self._current_output += chunk
        self._render_output_view(scroll_to_bottom=True)
        if not self._copy_btn.isEnabled() and chunk.strip():
            self._copy_btn.setEnabled(True)

    def finish_streaming(self, full_text: str, elapsed_s: float) -> None:
        self._spinner.stop()
        self._is_streaming = False
        self._current_output = full_text
        self._update_dict_controls_visibility()
        self._render_output_view(scroll_to_bottom=False)
        self._set_status(Message("readonly") if not self._is_editable else f"{elapsed_s:.1f}s")
        self._update_button_states()

    def show_cached_result(
        self,
        full_text: str,
        is_word_lookup: bool = False,
        status_text: str | None = None,
    ) -> None:
        self._spinner.stop()
        self._is_streaming = False
        self._is_word_lookup = is_word_lookup
        self._error_banner.hide()
        self._current_output = full_text
        self._update_dict_controls_visibility()
        self._render_output_view(scroll_to_bottom=False)
        if status_text is not None:
            self._set_status(status_text)
        else:
            self._set_status(Message("readonly") if not self._is_editable else "")
        self._update_button_states()
        self._fit_controls()

    def _fit_error(self) -> None:
        if not self._error_banner.isHidden():
            self._error_banner.layout().activate()
            label = self._error_label
            label.setMinimumHeight(label.heightForWidth(label.width()))

    def show_error(self, message: str, show_key_button: bool = False) -> None:
        self._spinner.stop()
        self._is_streaming = False
        self._error_text = message
        self._error_label.setText(render(message))
        self._error_key_btn.setText(tr("configure_api" if self._offline_card else "set_key"))
        self._error_key_btn.setVisible(show_key_button)
        self._error_banner.show()
        self._set_status("")
        self._update_button_states()
        self._fit_controls()

    def close_popup(self) -> None:
        self.set_pinned(False)
        self._spinner.stop()
        if self.isVisible():
            self.hide()
            self.closed_signal.emit()

    def closeEvent(self, event) -> None:
        self.close_popup()
        event.accept()

    def contains_physical_point(self, phys_x: int, phys_y: int) -> bool:
        if not self.isVisible():
            return False
        rect = _RECT()
        if user32.GetWindowRect(ctypes.c_void_p(int(self.winId())), ctypes.byref(rect)):
            return rect.left <= phys_x <= rect.right and rect.top <= phys_y <= rect.bottom
        return False

    # --- Frameless dragging (top header area) and edge resizing ---

    _EDGE_MARGIN = 6

    def _hit_test_edges(self, pos: QPoint) -> int:
        edges = 0
        m = self._EDGE_MARGIN
        if pos.x() <= m:
            edges |= 1
        elif pos.x() >= self.width() - m:
            edges |= 2
        if pos.y() <= m:
            edges |= 4
        elif pos.y() >= self.height() - m:
            edges |= 8
        return edges

    def _update_cursor_for_edges(self, edges: int) -> None:
        if edges in (1 | 4, 2 | 8):
            self.setCursor(Qt.SizeFDiagCursor)
        elif edges in (2 | 4, 1 | 8):
            self.setCursor(Qt.SizeBDiagCursor)
        elif edges in (1, 2):
            self.setCursor(Qt.SizeHorCursor)
        elif edges in (4, 8):
            self.setCursor(Qt.SizeVerCursor)
        else:
            self.setCursor(Qt.ArrowCursor)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.LeftButton:
            edges = self._hit_test_edges(event.pos())
            if edges:
                self._resize_edges = edges
                self._resize_start_pos = event.globalPos()
                self._resize_start_geom = self.geometry()
                event.accept()
                return
            if event.pos().y() <= self._header.height() + 14:
                self._drag_offset = event.globalPos() - self.frameGeometry().topLeft()
                event.accept()
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        if self._resize_edges and self._resize_start_pos is not None:
            delta = event.globalPos() - self._resize_start_pos
            g = self._resize_start_geom
            left, top, right, bottom = g.left(), g.top(), g.right(), g.bottom()
            if self._resize_edges & 1:
                left = min(right - self.minimumWidth() + 1, g.left() + delta.x())
            if self._resize_edges & 2:
                right = max(left + self.minimumWidth() - 1, g.right() + delta.x())
            if self._resize_edges & 4:
                top = min(bottom - self.minimumHeight() + 1, g.top() + delta.y())
            if self._resize_edges & 8:
                bottom = max(top + self.minimumHeight() - 1, g.bottom() + delta.y())
            self.setGeometry(left, top, right - left + 1, bottom - top + 1)
            event.accept()
            return
        if self._drag_offset is not None and (event.buttons() & Qt.LeftButton):
            self.move(event.globalPos() - self._drag_offset)
            event.accept()
            return
        self._update_cursor_for_edges(self._hit_test_edges(event.pos()))
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._resize_edges and event.button() == Qt.LeftButton:
            self._resize_edges = 0
            self._resize_start_pos = None
            if self.size() != self._resize_start_geom.size():
                self.size_changed.emit(self.width(), self.height())
            event.accept()
            return
        if self._drag_offset is not None:
            self._drag_offset = None
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_overlays()
        self._fit_error()
