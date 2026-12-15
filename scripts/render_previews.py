r"""Render the README from live PyQt5 widgets and synthetic, offline examples.

Windows, from the project root (keep Pillow out of the packaging environment):
    python -m venv build\preview-venv
    .\build\preview-venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock --only-binary=:all:
    .\build\preview-venv\Scripts\python.exe -m pip install --only-binary=:all: Pillow==13.0.0
    .\build\preview-venv\Scripts\python.exe scripts/render_previews.py

No screenshot of the desktop, system clipboard, credentials or provider is used.
"""

from __future__ import annotations

import argparse
import ctypes
import os
import sys
from itertools import pairwise
from pathlib import Path
from unittest.mock import Mock, patch

# Use one logical pixel per GIF pixel regardless of the display scale.
os.environ["QT_SCALE_FACTOR"] = "1"
os.environ["QT_AUTO_SCREEN_SCALE_FACTOR"] = "0"
os.environ["QT_QPA_PLATFORM"] = "windows:fontengine=freetype"
ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "docs" / "images"
sys.path.insert(0, str(ROOT / "src"))

from PIL import Image
from PyQt5.QtCore import QPoint, QPointF, QRect, QRectF, Qt
from PyQt5.QtGui import QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen
from PyQt5.QtTest import QTest
from PyQt5.QtWidgets import QApplication, QWidget

from global_rewriter import APP_NAME, __version__
from global_rewriter.config import DEFAULT_TARGET_LANGUAGES, ApiConfig, UiConfig
from global_rewriter.ecdict_store import PackInfo
from global_rewriter.i18n import Message, set_language
from global_rewriter.ui import screenshot_overlay, settings_dialog
from global_rewriter.ui.floating_icon import FloatingIconWidget
from global_rewriter.ui.icons import paint_brand_badge
from global_rewriter.ui.popup import window as popup_mod
from global_rewriter.ui.popup_window import PopupWindow
from global_rewriter.ui.settings import page_model, page_ocr
from global_rewriter.ui.theme import install_fluent_style, set_theme

SIZE = (864, 540)
STEP_MS = 80
FRAME_COUNT = 250
SOURCE = "更新后，应用会记住你的语言和主题偏好，无需重启。"
TRANSLATION = "The app now remembers your language and theme preferences. Changes take effect immediately."
ORIGINAL = "I think we should probably add a test for this change before we merge it."
REVISED = "Please add a regression test for this change before merging."
INSTRUCTION = "More concise for a GitHub PR comment"
DICT_CARD_ZH = (
    "serendipity   /ˌserənˈdɪpəti/\n"
    "n. 机缘巧合；意外发现美好事物的能力\n"
    "例：We found this little café by pure serendipity.\n"
    "我们纯属偶然发现了这家小咖啡馆。"
)
DICT_CARD_EN = (
    "serendipity   /ˌserənˈdɪpəti/\n"
    "n. The luck of finding something valuable or agreeable by chance.\n"
    "e.g. We found this little café by pure serendipity."
)
_USER32 = ctypes.windll.user32
_USER32.GetForegroundWindow.restype = ctypes.c_void_p


def settle() -> None:
    for _ in range(4):
        QApplication.processEvents()


def guard_hidden(widget: QWidget) -> None:
    widget.setAttribute(Qt.WA_DontShowOnScreen)
    widget.setAttribute(Qt.WA_ShowWithoutActivating)
    widget.raise_ = Mock(side_effect=AssertionError("Unexpected window raise"))
    widget.activateWindow = Mock(side_effect=AssertionError("Unexpected window activation"))


def hidden(widget: QWidget) -> None:
    guard_hidden(widget)
    widget.show()
    settle()


def _assert_not_visible_natively(widget: QWidget) -> None:
    hwnd = int(widget.winId())
    assert not _USER32.IsWindowVisible(ctypes.c_void_p(hwnd)), f"Native window became visible: {type(widget).__name__}"
    assert _USER32.GetForegroundWindow() != hwnd, f"Widget stole foreground: {type(widget).__name__}"


def capture(widget: QWidget, scale: int = 1) -> QImage:
    settle()
    _assert_not_visible_natively(widget)
    if scale == 1:
        return widget.grab().toImage()
    # Render the font outlines again at publication resolution.
    result = QImage(widget.size() * scale, QImage.Format_ARGB32_Premultiplied)
    result.fill(Qt.transparent)
    painter = QPainter(result)
    painter.scale(scale, scale)
    painter.setRenderHint(QPainter.SmoothPixmapTransform)
    widget.render(painter)
    painter.end()
    return result


def font(size: int, weight=QFont.Normal, family="Segoe UI") -> QFont:
    f = QFont(family)
    f.setPixelSize(size)
    f.setWeight(weight)
    f.setStyleStrategy(QFont.PreferAntialias | QFont.PreferQuality)
    return f


def canvas(width: int, height: int, color: str, scale: int = 1):
    image = QImage(width * scale, height * scale, QImage.Format_ARGB32_Premultiplied)
    image.fill(QColor(color))
    painter = QPainter(image)
    painter.scale(scale, scale)
    painter.setRenderHints(QPainter.Antialiasing | QPainter.TextAntialiasing)
    return image, painter


def box(p, x, y, w, h, color, radius=0):
    p.setPen(Qt.NoPen)
    p.setBrush(QColor(color))
    p.drawRoundedRect(QRectF(x, y, w, h), radius, radius)


def label(p, x, y, text, f, color):
    p.setFont(f)
    p.setPen(QColor(color))
    p.drawText(QPointF(x, y), text)


def width(text, f):
    return round(QFontMetricsF(f).horizontalAdvance(text))


def badge_preview(icon, zh):
    text = "在任意应用中划词，即可翻译或改写" if zh else "Select text in any app to translate or rewrite"
    f = font(16, family="Microsoft YaHei UI" if zh else "Segoe UI")
    length = width(text, f) + 10
    x = (460 - length - 37) // 2
    image, p = canvas(460, 176, "#ffffff", 2)
    box(p, 0, 88, 460, 88, "#1c2027")
    badge = capture(icon, 2)
    for i, (selection, ink) in enumerate((("#c2dcff", "#162338"), ("#244975", "#f3f7ff"))):
        y = 17 + 88 * i
        box(p, x, y, length, 25, selection, 3)
        label(p, x + 5, y + 18, text, f, ink)
        left = x + length + icon.SELECTION_GAP_DP - icon.SHADOW_PAD_DP
        p.drawImage(QRectF(left, y + 25 - icon.SHADOW_PAD_DP, 38, 38), badge)
    p.end()
    return image


def popup(source, *, writable=True, tab="translate", height=306):
    view = PopupWindow(
        DEFAULT_TARGET_LANGUAGES,
        initial_tab=tab,
        initial_tone="formal",
        initial_write_lang="en",
        initial_width=538,
        initial_height=height,
    )
    guard_hidden(view)
    view.open_for_selection(source, writable, 100, 100)
    if tab != "translate":
        view.set_active_tab(tab, trigger=False)
    settle()
    return view


def dictionary_card(zh=False, starred=True, height=306):
    language = "zh-CN" if zh else "en"
    view = popup("serendipity", writable=False, height=height)
    view.set_context_badges(translate_direction=("dictionary", language))
    view.set_favorite_state(starred)
    view.set_offline_card(True)
    view.show_cached_result(DICT_CARD_ZH if zh else DICT_CARD_EN, True, Message("dict_hit"))
    settle()
    assert view._deep_dive_btn.isVisible() and not view._output_view.verticalScrollBar().maximum()
    assert view._copy_btn.property("primary") is True
    return view


def settings(zh: bool, *, mode: str = "dark", page: str = "model"):
    set_theme(mode)
    config = ApiConfig(base_url="https://api.deepseek.com/v1", model="deepseek-chat")
    ui = UiConfig("zh-CN" if zh else "en", "auto", theme=mode)
    # Never consult the user's installed dictionary, credentials or network.
    store = Mock()
    store.info.return_value = PackInfo("standard", 59_137, "1", 13_606_912)
    store.path.is_file.return_value = True
    with (
        patch.object(page_model, "get_api_key", return_value=(None, "keyring")),
        patch.object(page_model, "mask_api_key", return_value="••••••••"),
        patch.object(page_ocr.WindowsOcrEngine, "available_languages", return_value=("en-US", "zh-Hans-CN")),
    ):
        dialog = settings_dialog.SettingsDialog(
            config, initial_page=page, ui_config=ui, offline_store=store, autostart_enabled=False
        )
    if page == "model":
        dialog._on_test_done(True, Message("tested", model=config.model, ms=182))
    hidden(dialog)
    assert dialog._version_label.text() == f"{APP_NAME} v{__version__}"
    assert not dialog._scroll.horizontalScrollBar().maximum()
    controls = (
        (dialog._fetch_btn, dialog._test_btn, dialog._key_toggle_btn, dialog._save_btn)
        if page == "model"
        else (dialog._theme_combo, dialog._ui_language_combo, dialog._save_btn)
    )
    for control in controls:
        assert control.isVisible() and control.visibleRegion().boundingRect() == control.rect()
        assert control.width() >= control.sizeHint().width()
    return dialog


def screenshot_ocr_canvas(zh: bool, w: int = 960, h: int = 560) -> QImage:
    """Synthetic document window for showcasing the two-stage ScreenshotOverlay."""
    img = QImage(w, h, QImage.Format_RGB32)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.Antialiasing, True)
    painter.setRenderHint(QPainter.TextAntialiasing, True)

    grad = QLinearGradient(0, 0, w, h)
    grad.setColorAt(0.0, QColor("#E8EFFC"))
    grad.setColorAt(0.55, QColor("#F4F7FB"))
    grad.setColorAt(1.0, QColor("#EDE7F8"))
    painter.fillRect(0, 0, w, h, grad)

    painter.fillRect(0, 0, w, 54, QColor("#1E2430"))
    for i, col in enumerate(("#FF5F56", "#FFBD2E", "#27C93F")):
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(col))
        painter.drawEllipse(22 + i * 20, 21, 12, 12)
    painter.setBrush(QColor("#2C3445"))
    painter.drawRoundedRect(QRectF(110, 12, 470, 30), 8, 8)
    painter.setFont(font(13))
    painter.setPen(QColor("#CBD5E1"))
    painter.drawText(
        QRect(126, 12, 440, 30),
        Qt.AlignVCenter | Qt.AlignLeft,
        "https://docs.example.dev/guides/mixed-dpi-ocr",
    )

    painter.setPen(QPen(QColor("#DCE3F0"), 1))
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawRoundedRect(QRectF(28, 78, 178, 444), 12, 12)
    nav_items = (
        [("概览", False), ("截屏识别", True), ("排版与对比", False), ("双主题适配", False), ("本地隐私", False)]
        if zh
        else [
            ("Overview", False),
            ("Screenshot OCR", True),
            ("Typography", False),
            ("Light & Dark", False),
            ("Privacy", False),
        ]
    )
    ui_family = "Microsoft YaHei UI" if zh else "Segoe UI"
    for idx, (text_item, active) in enumerate(nav_items):
        y = 100 + idx * 42
        painter.setPen(Qt.NoPen)
        if active:
            painter.setBrush(QColor("#DBEAFE"))
            painter.drawRoundedRect(QRectF(40, y, 154, 32), 7, 7)
            painter.setPen(QColor("#1D4ED8"))
        else:
            painter.setPen(QColor("#475569"))
        painter.setFont(font(13, QFont.DemiBold if active else QFont.Normal, ui_family))
        painter.drawText(QRect(54, y, 130, 32), Qt.AlignVCenter | Qt.AlignLeft, text_item)

    painter.setPen(QPen(QColor("#D8E0EE"), 1))
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawRoundedRect(QRectF(228, 78, 704, 444), 14, 14)

    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#E0E7FF"))
    painter.drawRoundedRect(QRectF(264, 108, 148, 26), 13, 13)
    painter.setFont(font(12, QFont.DemiBold))
    painter.setPen(QColor("#3730A3"))
    painter.drawText(QRect(264, 108, 148, 26), Qt.AlignCenter, "FLUENT OCR")

    heading = "Readable Interfaces Across Mixed DPI Displays"
    body = (
        "Clear visual hierarchy reduces reading friction across high-density laptop panels "
        "and external monitors. Adjust the capture frame before running offline Windows OCR "
        "or a vision model."
    )
    note = (
        "提示：框选后可拖拽八向手柄微调范围，按 Enter 识别翻译、按 C 仅离线复制文字、按 V 改用视觉模型。"
        if zh
        else (
            "Tip: Fine-tune edges with 8 handles, press Enter to translate, "
            "C to copy text offline, or V for Vision OCR."
        )
    )
    painter.setFont(font(24, QFont.Bold))
    painter.setPen(QColor("#0F172A"))
    painter.drawText(QRect(264, 148, 632, 36), Qt.AlignVCenter | Qt.AlignLeft, heading)

    painter.setFont(font(15))
    painter.setPen(QColor("#334155"))
    painter.drawText(QRect(264, 194, 628, 86), Qt.TextWordWrap, body)

    painter.setPen(QPen(QColor("#93C5FD"), 1.2))
    painter.setBrush(QColor("#EFF6FF"))
    painter.drawRoundedRect(QRectF(264, 294, 628, 76), 10, 10)
    painter.setPen(Qt.NoPen)
    painter.setBrush(QColor("#2563EB"))
    painter.drawRoundedRect(QRectF(264, 294, 5, 76), 2, 2)
    painter.setFont(font(14, family="Microsoft YaHei UI" if zh else "Segoe UI"))
    painter.setPen(QColor("#1E3A8A"))
    painter.drawText(QRect(284, 306, 594, 54), Qt.TextWordWrap, note)

    chips = (
        [
            ("Windows 离线 OCR", "#DCFCE7", "#166534"),
            ("逐屏混合 DPI", "#FEF3C7", "#92400E"),
            ("截图仅驻内存", "#F3E8FF", "#6B21A8"),
        ]
        if zh
        else [
            ("Windows OCR · Offline", "#DCFCE7", "#166534"),
            ("Per-Monitor DPI v2", "#FEF3C7", "#92400E"),
            ("Zero Disk Cache", "#F3E8FF", "#6B21A8"),
        ]
    )
    for idx, (chip, bg, fg) in enumerate(chips):
        cx = 264 + idx * 176
        painter.setPen(Qt.NoPen)
        painter.setBrush(QColor(bg))
        painter.drawRoundedRect(QRectF(cx, 412, 162, 32), 8, 8)
        painter.setFont(font(12, QFont.DemiBold, "Microsoft YaHei UI" if zh else "Segoe UI"))
        painter.setPen(QColor(fg))
        painter.drawText(QRect(cx, 412, 162, 32), Qt.AlignCenter, chip)

    painter.end()
    return img


def screenshot_ocr_preview(zh: bool) -> QImage:
    bounds = QRect(0, 0, 960, 560)
    overlay = screenshot_overlay.ScreenshotOverlay(screenshot_ocr_canvas(zh, 960, 560), bounds)
    guard_hidden(overlay)
    overlay.resize(bounds.size())
    overlay.present()
    overlay._state = "adjusting"
    overlay._selection = QRect(248, 138, 660, 248)
    overlay._hover_target = "btn:translate"
    overlay._cursor_pos = QPoint(580, 412)
    overlay.update()
    image = capture(overlay, 1)
    overlay.release()
    settle()
    return image


def save_png(image, path):
    if not image.save(str(path), "PNG"):
        raise OSError(f"Failed to save {path.name}")
    print(f"{path.name} {image.width()}x{image.height()} {path.stat().st_size} bytes")


def stills(zh):
    set_language("zh-CN" if zh else "en")
    set_theme("dark")
    target = OUTPUT / "zh" if zh else OUTPUT
    target.mkdir(parents=True, exist_ok=True)
    icon = FloatingIconWidget()
    guard_hidden(icon)
    save_png(badge_preview(icon, zh), target / "preview_floating_badge.png")
    icon.close()

    translation = popup(SOURCE, writable=True, height=296)
    translation.set_context_badges(translate_direction=("zh", "en"))
    translation.finish_streaming(TRANSLATION, 0.6)

    card = dictionary_card(zh, height=300)

    write = popup(ORIGINAL, writable=True, tab="write", height=344)
    write.set_context_badges(write_hint=Message("custom"))
    write._custom_instruction_edit.setText("精简为一句代码评审意见" if zh else INSTRUCTION)
    write._diff_btn.setChecked(True)
    write.finish_streaming(REVISED, 0.8)
    QTest.qWait(250)  # Let the input's native clear button finish fading in.

    dark_settings = settings(zh, mode="dark", page="model")
    for name, widget in (
        ("translate", translation),
        ("dictionary", card),
        ("write_diff", write),
        ("settings", dark_settings),
    ):
        image = capture(widget, 2)
        if isinstance(widget, PopupWindow):
            output = widget._output_view
            if output.horizontalScrollBar().maximum() or output.verticalScrollBar().maximum():
                raise RuntimeError(f"Clipped output in {name}")
        save_png(image, target / f"preview_{name}.png")
        widget.close()
        widget.deleteLater()
    settle()

    save_png(screenshot_ocr_preview(zh), target / "preview_screenshot_ocr.png")

    light_settings = settings(zh, mode="light", page="general")
    save_png(capture(light_settings, 2), target / "preview_light_mode.png")
    light_settings.close()
    light_settings.deleteLater()
    set_theme("dark")
    settle()


# The browser and editor are fictional canvases. Only the app widgets are captured.
def clamp(t):
    return min(1, max(0, t))


def ease(t):
    t = clamp(t)
    return t * t * (3 - 2 * t)


def polygon(p, points, fill, outline=None):
    path = QPainterPath(QPointF(*points[0]))
    for point in points[1:]:
        path.lineTo(*point)
    path.closeSubpath()
    p.setPen(QPen(QColor(outline), 1.4, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin) if outline else Qt.NoPen)
    p.setBrush(QColor(fill))
    p.drawPath(path)


def shadow(p, x, y, w, h, radius, alpha):
    for n in range(12, 0, -1):
        box(
            p,
            x - n,
            y + 4 - n * 0.65,
            w + 2 * n,
            h + n * 1.7,
            QColor(9, 17, 37, round(alpha * (13 - n) / 78)),
            radius + n,
        )


def lisbon(p):
    """A small travel-journal illustration drawn entirely with QPainter."""
    p.save()
    clip = QPainterPath()
    clip.addRoundedRect(QRectF(651, 129, 163, 348), 9, 9)
    p.setClipPath(clip)
    p.translate(651, 129)
    box(p, 0, 0, 163, 348, "#bedfe3")
    box(p, 66, 36, 69, 69, "#ffe3a2", 34.5)
    for x, y in [(22, 34), (50, 57), (105, 18)]:
        p.setBrush(Qt.NoBrush)
        p.setPen(QPen(QColor("#426578"), 1.4))
        path = QPainterPath(QPointF(x, y))
        path.quadTo(x + 5, y, x + 7, y + 4)
        path.quadTo(x + 10, y - 1, x + 16, y - 2)
        p.drawPath(path)
    polygon(p, [(-10, 116), (42, 92), (104, 122), (167, 93), (167, 360), (-10, 360)], "#78b2b1")
    box(p, 0, 129, 170, 235, "#4d929e")
    for x, y, w in [(9, 144, 18), (68, 155, 53), (115, 144, 33), (36, 158, 22)]:
        box(p, x, y, w, 2, "#92c6c4")
    for x, y, w, wall, roof in [
        (93, 181, 78, "#fff0cb", "#b85d40"),
        (42, 204, 68, "#f2be6e", "#cf7045"),
        (-20, 170, 69, "#e48965", "#aa4737"),
        (108, 241, 71, "#e88760", "#98483c"),
        (-4, 283, 96, "#ffe0a3", "#ce5940"),
    ]:
        box(p, x, y, w, 185, wall)
        polygon(p, [(x - 4, y), (x + w * 0.35, y - 23), (x + w + 5, y)], roof)
        for col in range(2):
            for row in range(4):
                wx, wy = x + 12 + col * (w - 37), y + 13 + row * 30
                box(p, wx, wy, 13, 19, "#255161", 1)
                box(p, wx + 6, wy, 1, 19, wall)
                box(p, wx - 2, wy + 18, 17, 3, "#ffedcd")
    for x, y in [(54, 313), (105, 290), (144, 322), (14, 328)]:
        box(p, x - 43, y, 86, 92, "#275a58", 43)
    p.restore()


def frame_shell(p, stage, index):
    dark = stage > 0
    fg = "#eff5ff" if dark else "#132840"
    subdued = "#bac8db" if dark else "#40607c"
    brand = "#76b4ff" if dark else "#1166d4"
    paint_brand_badge(p, QRectF(28, 16, 32, 32))
    label(p, 71, 39, "GlobalRewriter", font(18, QFont.DemiBold), fg)
    box(p, 219, 21, 1, 23, "#425777" if dark else "#c4cfde")
    titles = (
        "Double-click a word",
        "Select text to translate",
        "Review a rewrite",
        "Replace the selection",
    )
    label(p, 241, 40, titles[stage], font(22, QFont.DemiBold), fg)
    label(p, 559, 38, f"0{stage + 1} / 04", font(14, QFont.DemiBold), subdued)
    cuts = (0, 60, 120, 196, FRAME_COUNT)
    for j in range(4):
        x = 628 + 53 * j
        box(p, x, 30, 46, 5, "#344968" if dark else "#c8d4e3", 2.5)
        progress = clamp((index - cuts[j] + 1) / (cuts[j + 1] - cuts[j]))
        if progress:
            box(p, x, 30, progress * 46, 5, brand, 2.5)
    shadow(p, 26, 64, 812, 452, 14, 62)
    box(p, 26, 64, 812, 452, "#26364b" if dark else "#fffefb", 14)
    box(p, 26, 64, 812, 44, "#34465e" if dark else "#f1f4f9", 14)
    box(p, 26, 90, 812, 18, "#34465e" if dark else "#f1f4f9")
    box(p, 26, 108, 812, 1, "#455770" if dark else "#dce3eb")
    for x, w in [(763, 10), (789, 10)]:
        box(p, x, 85, w, 1.4, subdued)
    box(p, 789, 80, 10, 11, subdued, 1)
    box(p, 790.5, 81.5, 7, 8, "#34465e" if dark else "#f1f4f9")
    p.setPen(QPen(QColor(subdued), 1.3))
    p.drawLine(815, 81, 824, 90)
    p.drawLine(815, 90, 824, 81)


def browser(p, selected):
    box(p, 47, 73, 25, 25, "#257f78", 6)
    label(p, 53, 92, "F", font(18, QFont.Bold, "Georgia"), "#ffffff")
    label(p, 82, 91, "Field Notes", font(14, QFont.DemiBold), "#3c4e65")
    box(p, 182, 73, 550, 26, "#ffffff", 13)
    label(p, 205, 91, "fieldnotes.example   /   Lisbon", font(13), "#657994")
    lisbon(p)
    face = font(18, family="Georgia")
    label(p, 57, 151, "A morning in Lisbon", font(29, QFont.Bold, "Georgia"), "#172d39")
    prefix = "A little "
    word = "serendipity"
    x = 58 + width(prefix, face)
    w = width(word, face)
    if selected:
        box(p, x - 1, 166, w + 3, 25, "#b5d8ff", 3)
    label(p, 58, 185, prefix + word + " led us to a quiet café in the old town.", face, "#233e49")
    for i, line in enumerate((
        "We had missed the tram and taken a turn down a narrow",
        "street. Somewhere beyond the tiled walls, a radio played.",
        "The smell of fresh coffee drifted through an open door.",
        "",
        "We took a table by the window and unfolded our map.",
        "For once, neither of us was in a hurry to leave.",
    )):
        label(p, 58, 226 + 29 * i, line, face, "#526a72")
    box(p, 58, 421, 50, 2, "#43837e")
    label(p, 58, 451, "TRAVEL JOURNAL     /     PORTUGAL", font(12, QFont.DemiBold), "#397671")
    return x + w // 2, 181


def editor(p, index, writing):
    box(p, 48, 75, 18, 22, "#9cc9ff", 3)
    for dy in (81, 85, 89):
        box(p, 52, dy, 10 if dy < 89 else 6, 1.4, "#305b98")
    label(
        p,
        80,
        91,
        "Drafts   /   " + ("Code review" if writing else "Release notes"),
        font(15, QFont.DemiBold),
        "#e3eefe",
    )
    label(
        p,
        56,
        136,
        "Pull request feedback" if writing else "What's new",
        font(19, QFont.DemiBold),
        "#eef5ff",
    )
    face = font(17) if writing else font(18, family="Microsoft YaHei UI")
    text = ORIGINAL if writing else SOURCE
    left, top = 56, 149
    if index >= 212:
        text = REVISED
    length = width(text, face)
    fraction = 1 if writing else ease((index - 62) / 10)
    if index < 212:
        box(p, left - 3, top, round((length + 6) * fraction), 26, "#315e9d", 3)
    else:
        glow = QColor("#226353")
        glow.setAlpha(round(255 * (1 - ease((index - 224) / 17))))
        box(p, left - 3, top, length + 6, 26, glow, 3)
        if (index - 212) % 14 < 9:
            box(p, left + length + 1, top + 2, 1.5, 22, "#96c5ff")
    label(p, left, top + 20, text, face, "#f3f7ff")
    box(p, 56, 199, 745, 1, "#3c4f68")
    label(p, 56, 239, "Notes", font(16, QFont.DemiBold), "#b3c6df")
    for j, line in enumerate((
        "Check the wording against the latest changes.",
        "Keep the message short and specific.",
    )):
        box(p, 57, 260 + j * 30, 15, 15, "#93abc7", 3)
        box(p, 58.5, 261.5 + j * 30, 12, 12, "#26364b", 2)
        label(p, 84, 273 + j * 30, line, font(16), "#a9bdd5")
    return (left, top + 14), (left + length + 3, top + 26)


def pointer(p, frame, keys, clicks):
    x, y = keys[0][1]
    for (a, (x1, y1)), (b, (x2, y2)) in pairwise(keys):
        if frame < a:
            break
        t = ease((frame - a) / (b - a))
        x, y = x1 + (x2 - x1) * t, y1 + (y2 - y1) * t
    p.save()
    p.translate(round(x), round(y))
    for click in clicks:
        age = frame - click
        if 0 <= age < 6:
            p.setPen(QPen(QColor(65, 154, 255, 240 - 36 * age), 2.5))
            p.setBrush(Qt.NoBrush)
            radius = 5 + age * 3
            p.drawEllipse(QPointF(0, 0), radius, radius)
    polygon(
        p,
        [(0, 0), (1, 23), (7, 17), (12, 27), (17, 24), (12, 15), (20, 15)],
        "#ffffff",
        "#111b2d",
    )
    p.restore()


def draw_window(p, image, x, y, opacity=1.0):
    p.save()
    p.setOpacity(opacity)
    y += round((1 - opacity) * 8)
    w, h = image.width(), image.height()
    shadow(p, x, y, w, h, 12, 132)
    box(p, x - 1, y - 1, w + 2, h + 2, "#495568", 12)
    outline = QPainterPath()
    outline.addRoundedRect(QRectF(x, y, w, h), 11, 11)
    p.setClipPath(outline)
    p.drawImage(x, y, image)
    p.restore()


def button_center(widget, button, anchor):
    pos = button.mapTo(widget, button.rect().center())
    return anchor[0] + pos.x(), anchor[1] + pos.y()


def as_rgb(image):
    raw = image.convertToFormat(QImage.Format_RGBA8888)
    data = raw.constBits().asstring(raw.sizeInBytes())
    return Image.frombytes("RGBA", SIZE, data).convert("RGB")


def frames():
    """12.5 fps. The sequence uses real selection, streaming, diff and replace slots."""
    set_theme("dark")
    set_language("en")
    badge = FloatingIconWidget()
    guard_hidden(badge)
    badge_image = capture(badge)
    card = dictionary_card(zh=False, starred=False, height=300)
    card.favorite_toggle_requested.connect(lambda _: card.set_favorite_state(True))
    card_xy = (49, 204)
    star = button_center(card, card._star_btn, card_xy)
    translation = popup(SOURCE, writable=True, height=276)
    translation.set_context_badges(translate_direction=("zh", "en"))
    write = popup(ORIGINAL, writable=True, height=320)
    write.set_context_badges(translate_direction=("en", "zh-CN"), write_hint=Message("polish"))
    write_xy = (162, 186)
    tab = button_center(write, write._tab_write_btn, write_xy)
    diff = replace = None
    replacement = []
    write.replace_requested.connect(replacement.append)
    card_image = capture(card)
    write_image = capture(write)
    translated_image = capture(translation)
    words = TRANSLATION.split(" ")
    for i in range(FRAME_COUNT):
        stage = int(i >= 60) + int(i >= 120) + int(i >= 196)
        image, p = canvas(*SIZE, "#e1eaf6" if stage == 0 else "#172339")
        try:
            frame_shell(p, stage, i)
            if stage == 0:
                word = browser(p, i >= 8)
                if i == 37:
                    card._star_btn.click()
                    assert card._is_favorite
                    card_image = capture(card)
                if i >= 10:
                    draw_window(p, card_image, *card_xy, ease((i - 9) / 3))
                pointer(
                    p,
                    i,
                    [(0, (228, 153)), (5, word), (19, word), (34, star), (41, star), (50, (675, 320))],
                    (5, 8, 37),
                )
            elif stage == 1:
                start, end = editor(p, i, False)
                badge_xy = (end[0] + badge.SELECTION_GAP_DP, end[1])
                badge_center = (badge_xy[0] + 17, badge_xy[1] + 17)
                if 73 <= i <= 83:
                    pad = badge.SHADOW_PAD_DP
                    p.drawImage(badge_xy[0] - pad, badge_xy[1] - pad, badge_image)
                if i == 85:
                    translation.begin_streaming()
                if 85 <= i < 85 + len(words):
                    n = i - 85
                    translation.append_stream_chunk((" " if n else "") + words[n])
                    translated_image = capture(translation)
                if i == 85 + len(words):
                    translation.finish_streaming(TRANSLATION, 0.6)
                    translated_image = capture(translation)
                if i >= 84:
                    draw_window(p, translated_image, 162, 220, ease((i - 83) / 3))
                pointer(
                    p,
                    i,
                    [
                        (60, start),
                        (62, start),
                        (72, (end[0], start[1])),
                        (79, badge_center),
                        (84, badge_center),
                        (97, (736, 267)),
                    ],
                    (81,),
                )
            else:
                editor(p, i, True)
                if i == 129:
                    write._tab_write_btn.click()
                    write.finish_streaming("We should add a test for this change before merging.", 0.4)
                    write_image = capture(write)
                    diff = button_center(write, write._diff_btn, write_xy)
                    replace = button_center(write, write._replace_btn, write_xy)
                if 140 <= i <= 161:
                    count = round(len(INSTRUCTION) * (i - 139) / 22)
                    write._custom_instruction_edit.setText(INSTRUCTION[:count])
                    if i == 140:
                        QTest.qWait(250)
                    write_image = capture(write)
                if i == 162:
                    write._custom_instruction_edit.returnPressed.emit()
                    write.set_context_badges(write_hint=Message("custom"))
                    write.begin_streaming()
                if 162 <= i < 171:
                    write.append_stream_chunk(REVISED[(i - 162) * 7 : (i - 161) * 7])
                    write_image = capture(write)
                if i == 171:
                    write.finish_streaming(REVISED, 0.8)
                    write_image = capture(write)
                if i == 177:
                    write._diff_btn.click()
                    assert write._diff_enabled
                    write_image = capture(write)
                if i == 211:
                    write._replace_btn.click()
                    assert replacement == [REVISED]
                if i < 212:
                    draw_window(p, write_image, *write_xy)
                if 196 <= i < 212:
                    box(p, 713, 455, 112, 34, "#172339", 8)
                    label(p, 727, 477, "Ctrl + Enter", font(15, QFont.DemiBold), "#e1eeff")
                keys = [
                    (120, (496, 172)),
                    (127, tab),
                    (130, tab),
                    (138, (295, 312)),
                    (146, (705, 341)),
                    (162, (705, 341)),
                ]
                if diff and replace:
                    keys += [
                        (174, diff),
                        (179, diff),
                        (188, (714, 327)),
                        (195, (714, 327)),
                        (208, replace),
                        (212, replace),
                        (226, (745, 353)),
                    ]
                pointer(p, i, keys, (129, 138, 177, 211))
        finally:
            p.end()
        yield as_rgb(image)
    for win in (write, card, translation, badge):
        win.close()
        win.deleteLater()
    settle()


def render_gif(target):
    # One palette for the entire sequence keeps small text and stationary regions stable.
    samples = (0, 16, 43, 76, 108, 121, 152, 181, 204, 218)
    swatches = Image.new("RGB", (SIZE[0], SIZE[1] * len(samples)))
    for i, frame in enumerate(frames()):
        if i in samples:
            swatches.paste(frame, (0, samples.index(i) * SIZE[1]))
    # Retain small but meaningful UI colors, especially the starred, Fluent accent and diff states.
    accents = (
        "FFC658",
        "F87171",
        "4ADE80",
        "462226",
        "1D3B2A",
        "2563EB",
        "2F6FEB",
        "99C2FF",
        "3B82F6",
        "1C1D21",
        "26282F",
        "255161",
    )
    palette = swatches.quantize(colors=255 - len(accents), method=Image.Quantize.MEDIANCUT)
    rgb = palette.getpalette()[: 3 * (255 - len(accents))]
    palette.putpalette(rgb + list(bytes.fromhex("".join(accents))))
    indexed = [frame.quantize(palette=palette, dither=Image.Dither.NONE) for frame in frames()]
    indexed[0].save(
        target,
        save_all=True,
        append_images=indexed[1:],
        duration=STEP_MS,
        loop=0,
        disposal=1,
        optimize=True,
    )
    with Image.open(target) as gif:
        duration = 0
        for i in range(gif.n_frames):
            gif.seek(i)
            duration += gif.info["duration"]
        print(target.name, gif.size, gif.n_frames, "frames", duration, "ms", target.stat().st_size, "bytes")
        assert gif.info["loop"] == 0 and duration == STEP_MS * FRAME_COUNT
        assert target.stat().st_size <= 2_500_000, "GIF exceeds the publication budget"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--only", choices=("png", "gif"))
    args = parser.parse_args()
    QApplication.setAttribute(Qt.AA_DisableHighDpiScaling)
    app = QApplication([])
    install_fluent_style()
    app.setQuitOnLastWindowClosed(False)
    app.setFont(QFont("Microsoft YaHei UI", 10))
    popup_mod.set_window_physical_position = Mock(side_effect=AssertionError("Unexpected native placement"))
    screenshot_overlay._place_overlay = Mock(side_effect=AssertionError("Unexpected overlay placement"))
    OUTPUT.mkdir(parents=True, exist_ok=True)
    if args.only != "gif":
        stills(False)
        stills(True)
    if args.only != "png":
        set_language("en")
        render_gif(OUTPUT / "demo.gif")


if __name__ == "__main__":
    main()
