"""Current popup styling and legacy dark defaults for import compatibility."""

from global_rewriter.ui.theme import DARK_PALETTE, build_popup_qss, current_palette

OUTPUT_FONT_STACK = "'Segoe UI', 'Microsoft YaHei UI', sans-serif"
POPUP_DARK_STYLESHEET = build_popup_qss(DARK_PALETTE)
WINDOW_BORDER_RGB = DARK_PALETTE.window_border_rgb


def popup_stylesheet() -> str:
    return build_popup_qss(current_palette())
