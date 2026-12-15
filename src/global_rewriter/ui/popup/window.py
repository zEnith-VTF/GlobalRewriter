"""Neutral dark draggable and resizable Translate/Write popup window."""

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
from global_rewriter.ui.theme import install_fluent_style
from global_rewriter.win32_dpi import (
    apply_win11_dark_rounded,
    compute_clamped_physical_pos,
    get_monitor_metrics,
    set_window_physical_position,
)

from .formatter import format_popup_html
from .layout import add_footer, add_header, add_ocr_actions, add_options, add_output
from .styles import POPUP_DARK_STYLESHEET, WINDOW_BORDER_RGB
from .widgets import _DotResizeGrip

user32 = ctypes.windll.user32
_RECT = wintypes.RECT


class PopupWindow(QWidget):
    """Neutral dark popup with segmented tabs, dot spinner, and icon buttons."""

    request_generation = pyqtSignal(str, str, str, bool)  # tab, target_lang, tone, force_refresh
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
        self.setStyleSheet(POPUP_DARK_STYLESHEET)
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

        self.winId()
        apply_win11_dark_rounded(int(self.winId()), border_rgb=WINDOW_BORDER_RGB)

    def _build_ui(
        self,
        target_languages: tuple[str, ...],
        initial_target_lang: str,
        initial_tone: str,
        initial_write_lang: str,
    ) -> None:
        root_layout = QVBoxLayout(self)
        root_layout.setContentsMargins(14, 12, 14, 12)
        root_layout.setSpacing(10)

        add_header(self, root_layout)
        add_options(self, root_layout, target_languages, initial_target_lang, initial_tone, initial_write_lang)
        add_ocr_actions(self, root_layout)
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

    def set_offline_card(self, offline: bool) -> None:
        self._offline_card = offline
        self._error_key_btn.setText(tr("settings" if offline else "set_key"))
        self._update_dict_controls_visibility()

    def _on_error_key_clicked(self) -> None:
        if self._offline_card:
            self.open_settings_requested.emit()
        else:
            self.configure_key_requested.emit()

    def _update_dict_controls_visibility(self) -> None:
        show_dict = self._active_tab == "translate" and self._is_word_lookup
        self._direction_badge.setVisible(
            self._active_tab == "translate" and not (show_dict and not self._ocr_row.isHidden())
        )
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

        self._options_layout.setSpacing(10 if is_tr else 7)
        self._target_lang_combo.setVisible(is_tr)
        self._direction_badge.setVisible(is_tr)
        self._tone_combo.setVisible(not is_tr)
        self._write_lang_combo.setVisible(not is_tr)
        self._write_hint_badge.setVisible(not is_tr)
        self._diff_btn.setVisible(not is_tr)
        self._custom_instruction_edit.setVisible(not is_tr)
        self._update_dict_controls_visibility()
        self._fit_controls()

    def _on_diff_toggled(self, checked: bool) -> None:
        self._diff_enabled = checked
        if self._current_output.strip():
            self._render_output_view(scroll_to_bottom=False)

    def _on_star_clicked(self) -> None:
        if self._current_output.strip():
            self.favorite_toggle_requested.emit(self._current_output.strip())

    def _on_custom_instruction_submit(self) -> None:
        if not self.isVisible() or self._active_tab != "write":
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
        if trigger:
            self.request_generation.emit(
                self._active_tab,
                self.current_target_language,
                self.current_write_tone,
                False,
            )

    def _switch_tab(self, tab: str) -> None:
        self.set_active_tab(tab, trigger=True)

    def _on_option_changed(self) -> None:
        if self._suppress_option_events or not self.isVisible():
            return
        self.request_generation.emit(
            self._active_tab,
            self.current_target_language,
            self.current_write_tone,
            False,
        )

    def _on_regenerate_clicked(self) -> None:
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

    def _translate_ocr_controls(self) -> None:
        self._ocr_copy_btn.setText(tr("copied" if self._ocr_feedback.isActive() else "ocr_copy"))
        self._ocr_vision_btn.setText(tr("ocr_retry" if self._ocr_retry else "ocr_again"))
        self._ocr_vision_btn.setToolTip(tr("ocr_share"))

    def set_ocr_actions(self, *, copy: bool = False, vision: bool = False) -> None:
        self._ocr_feedback.stop()
        self._ocr_retry = not copy and vision
        self._translate_ocr_controls()
        self._ocr_copy_btn.setVisible(copy)
        self._ocr_vision_btn.setVisible(vision)
        active = copy or vision
        if active == self._ocr_row.isHidden():
            if active:
                self._ocr_row.layout().addWidget(self._deep_dive_btn)
            else:
                self._options_layout.insertWidget(self._options_layout.indexOf(self._diff_btn), self._deep_dive_btn)
        self._replace_btn.setVisible(not active)
        self._output_view.setMinimumHeight(36 if active else 0)
        self._ocr_row.setVisible(active)
        self._update_dict_controls_visibility()
        self._fit_controls()

    def show_ocr_copied(self) -> None:
        self._ocr_feedback.start(1400)
        self._translate_ocr_controls()

    def _on_replace_clicked(self) -> None:
        if not self._is_editable or self._is_streaming:
            return
        text = self._current_output.strip()
        if not text:
            return
        self.replace_requested.emit(text)

    def _on_replace_shortcut(self) -> None:
        if self._replace_btn.isEnabled():
            self._on_replace_clicked()

    def _update_button_states(self) -> None:
        has_text = bool(self._current_output.strip())
        self._copy_btn.setEnabled(has_text)
        can_replace = self._is_editable and has_text and not self._is_streaming
        self._replace_btn.setEnabled(can_replace)
        self._replace_btn.setIcon(
            self._replace_icon_on if can_replace else self._replace_icon_off
        )
        if not self._is_editable:
            self._replace_btn.setToolTip(tr("readonly_tip"))
        else:
            self._replace_btn.setToolTip(tr("replace_tip"))

        self._fit_controls()

    def _fit_controls(self) -> None:
        # Reserve space for localized text as well as the custom combo chevrons.
        for combo in (self._target_lang_combo, self._tone_combo, self._write_lang_combo):
            metrics = combo.fontMetrics()
            longest = max(
                (metrics.horizontalAdvance(combo.itemText(i)) for i in range(combo.count())),
                default=0,
            )
            # The two Write selectors share the row. Their QSS frame and chevron consume 40 px.
            padding = 48 if combo is self._target_lang_combo else 42
            combo.setMinimumWidth(max(122, min(260, longest + padding)))
        self.layout().invalidate()
        self.layout().activate()
        self.setMinimumWidth(max(360, self.layout().minimumSize().width()))

    def open_for_selection(
        self,
        source_text: str,
        is_editable: bool,
        anchor_phys_x: int,
        anchor_phys_y: int,
        *,
        ocr: bool = False,
    ) -> None:
        """Open popup neatly below/beside the selection anchor."""
        self._is_editable = is_editable
        self._is_streaming = False
        self._is_word_lookup = False
        self._offline_card = False
        self._word_hint = ""
        self._source_text = source_text
        if not ocr:
            self.set_ocr_actions()
        for control in (self._tab_translate_btn, self._tab_write_btn, self._target_lang_combo, self._regen_btn):
            control.setEnabled(bool(source_text))
        self._current_output = ""
        self._custom_instruction_edit.clear()
        self._error_banner.hide()
        self._output_view.clear()
        self._reset_copy_btn_label()
        self._set_status("")

        self._refresh_tab_visuals()
        self._update_button_states()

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
        apply_win11_dark_rounded(hwnd, border_rgb=WINDOW_BORDER_RGB)
        set_window_physical_position(hwnd, tx, ty, no_activate=False)
        self.show()
        self._position_overlays()
        apply_win11_dark_rounded(hwnd, border_rgb=WINDOW_BORDER_RGB)
        set_window_physical_position(hwnd, tx, ty, no_activate=False)
        self.raise_()
        self.activateWindow()
        self._output_view.setFocus()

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
        if source == "dictionary":
            direction = tr("dictionary_en" if target == "en" else "dictionary_zh")
        else:
            direction = f"{target_label(source)} → {target_label(target)}"
        self._direction_badge.setText(direction)
        self._write_hint_badge.setText(render(self._write_hint))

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
            button.setText(" " + tr(key))
        self._settings_btn.setToolTip(tr("settings"))
        self._translate_ocr_controls()
        self._close_btn.setToolTip(tr("close"))
        self._us_audio_btn.setToolTip(tr("us_tip"))
        self._uk_audio_btn.setToolTip(tr("uk_tip"))
        self._diff_btn.setToolTip(tr("diff_tip"))
        self._tone_combo.setToolTip(tr("tone"))
        self._tone_combo.setAccessibleName(tr("tone"))
        self._write_lang_combo.setAccessibleName(tr("output_language"))
        self._write_lang_combo.setToolTip(tr("output_language"))
        self._custom_instruction_edit.setPlaceholderText(tr("instruction"))
        self._error_key_btn.setText(tr("settings" if self._offline_card else "set_key"))
        self._deep_dive_btn.setText(tr("dict_ai"))
        self._deep_dive_btn.setToolTip(tr("dict_ai_tip"))
        self._error_label.setText(render(self._error_text))
        self._fit_error()
        self._status_label.setText(render(self._status_text))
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
        scroll.setValue(position)

    def _set_status(self, text: str) -> None:
        self._status_text = text
        self._status_label.setText(render(text))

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
            rendered = f'<div style="color: #9BA0AA;">{html.escape(self._word_hint)}</div>' + rendered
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
        self._position_overlays()
        self._spinner.start()
        self._update_button_states()

    def append_stream_chunk(self, chunk: str) -> None:
        if not chunk:
            return
        if self._spinner.isVisible():
            self._spinner.stop()
        self._current_output += chunk
        self._render_output_view(scroll_to_bottom=True)
        self._update_button_states()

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
        self._error_key_btn.setVisible(show_key_button)
        self._error_banner.show()
        self._set_status("")
        self._update_button_states()
        self._fit_error()

    def close_popup(self) -> None:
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
        if self._resize_edges:
            self._resize_edges = 0
            self._resize_start_pos = None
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
        if self.isVisible() and not self._resize_edges:
            self.size_changed.emit(self.width(), self.height())
