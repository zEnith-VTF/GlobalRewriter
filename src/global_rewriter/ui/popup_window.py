"""Compatibility imports for the original popup_window module."""

from .popup import POPUP_DARK_STYLESHEET, PopupWindow, format_output_html
from .popup.formatter import (
    _EXAMPLE_PREFIX_RE,
    _HEADWORD_IPA_RE,
    _POS_LINE_RE,
    render_inline_diff_html,
)
from .popup.widgets import (
    _make_vector_icon,
    _draw_translate_icon,
    _draw_write_icon,
    _draw_gear_icon,
    _draw_pin_icon,
    _draw_close_icon,
    _draw_copy_icon,
    _draw_regen_icon,
    _draw_replace_icon,
    _draw_speaker_icon,
    _draw_star_icon,
    _draw_diff_icon,
    _ChevronComboBox,
    _DotSpinnerWidget,
    _DotResizeGrip,
)
from .popup.window import _RECT, user32

__all__ = [
    "PopupWindow",
    "format_output_html",
    "render_inline_diff_html",
    "POPUP_DARK_STYLESHEET",
    "_EXAMPLE_PREFIX_RE",
    "_HEADWORD_IPA_RE",
    "_POS_LINE_RE",
    "_RECT",
    "user32",
    "_make_vector_icon",
    "_draw_translate_icon",
    "_draw_write_icon",
    "_draw_gear_icon",
    "_draw_pin_icon",
    "_draw_close_icon",
    "_draw_copy_icon",
    "_draw_regen_icon",
    "_draw_replace_icon",
    "_draw_speaker_icon",
    "_draw_star_icon",
    "_draw_diff_icon",
    "_ChevronComboBox",
    "_DotSpinnerWidget",
    "_DotResizeGrip",
]
