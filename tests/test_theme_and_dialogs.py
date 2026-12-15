"""Exercise both palettes and modal choices without displaying native windows."""

import ctypes
import threading
from dataclasses import FrozenInstanceError
from unittest.mock import MagicMock, Mock, call

import pytest
from PyQt5.QtCore import Qt
from PyQt5.QtTest import QSignalSpy, QTest
from PyQt5.QtWidgets import QDialog, QLabel

from global_rewriter import win32_dpi as dpi
from global_rewriter.diff_view import render_inline_diff_html
from global_rewriter.ui import dialogs, theme, tray
from global_rewriter.ui.dialogs import DialogButton, ThemedMessageDialog
from global_rewriter.ui.status_pill import StatusPillWidget
from global_rewriter.ui.theme import DARK_PALETTE, LIGHT_PALETTE, current_palette, set_theme, theme_events
from global_rewriter.ui.update_dialog import UpdateDialog
from global_rewriter.update_checker import UpdateInfo


@pytest.fixture(autouse=True)
def restore_theme(qt_application, monkeypatch):
    previous = theme_events.preference
    set_theme("dark")
    yield
    monkeypatch.setattr(theme, "winreg", None)
    set_theme(previous)
    qt_application.processEvents()


@pytest.mark.parametrize("value, expected", [(0, "dark"), (1, "light"), (2, "dark"), (None, "dark")])
def test_windows_personalization(monkeypatch, value, expected):
    reg = MagicMock()
    monkeypatch.setattr(theme, "winreg", reg)
    if value is None:
        reg.QueryValueEx.side_effect = OSError
    else:
        reg.QueryValueEx.return_value = (value, reg.REG_DWORD)
    assert theme.detect_system_theme() == expected
    reg.OpenKey.assert_called_once_with(
        reg.HKEY_CURRENT_USER, r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    )
    reg.QueryValueEx.assert_called_once_with(reg.OpenKey.return_value.__enter__.return_value, "AppsUseLightTheme")


def test_resolve_and_refresh_auto(monkeypatch, qt_application):
    assert theme.detect_system_theme() == "dark"  # no winreg
    detected = Mock(return_value="light")
    monkeypatch.setattr(theme, "detect_system_theme", detected)
    assert theme.resolve_theme("dark") == "dark"
    assert theme.get_palette("light") is LIGHT_PALETTE
    detected.assert_not_called()
    assert theme.resolve_theme("invalid") == "light"
    spy = QSignalSpy(theme_events.changed)
    set_theme("invalid")
    assert theme_events.preference == "auto"
    assert theme.resolve_theme() == theme_events.resolved == "light"
    assert current_palette() is theme_events.palette is LIGHT_PALETTE
    set_theme("auto")
    detected.return_value = "dark"
    qt_application.paletteChanged.emit(qt_application.palette())
    assert theme_events.resolved == "dark"
    set_theme("light")
    qt_application.paletteChanged.emit(qt_application.palette())
    assert theme.get_palette() is current_palette() is LIGHT_PALETTE
    assert list(spy) == [["light"], ["dark"], ["light"]]


def test_worker_preference_is_dispatched_on_gui_thread(qt_application):
    spy = QSignalSpy(theme_events.changed)
    thread = threading.Thread(target=set_theme, args=("light",))
    thread.start()
    thread.join()
    assert len(spy) == 0
    qt_application.processEvents()
    assert list(spy) == [["light"]]


def _luminance(color):
    def linear(value):
        value /= 255
        return value / 12.92 if value <= 0.04045 else ((value + 0.055) / 1.055) ** 2.4

    r, g, b = map(linear, bytes.fromhex(color[1:]))
    return 0.2126 * r + 0.7152 * g + 0.0722 * b


@pytest.mark.parametrize("p", [DARK_PALETTE, LIGHT_PALETTE], ids=["dark", "light"])
def test_palette_contrast_and_shared_controls(p):
    with pytest.raises(FrozenInstanceError):
        p.accent = "#FFFFFF"
    pairs = [
        (text, bg) for text in (p.text_primary, p.text_secondary, p.text_muted)
        for bg in (p.bg_base, p.bg_card, p.bg_surface, p.bg_input, p.bg_elevated, p.bg_hover)
    ]
    pairs.extend((p.text_on_accent, bg) for bg in (p.accent, p.accent_hover, p.accent_pressed))
    pairs.extend([
        (p.success, p.success_bg), (p.warning, p.warning_bg), (p.danger, p.danger_bg),
        (p.danger, p.danger_hover), (p.pos_fg, p.bg_nav_active), (p.example_fg, p.example_bg),
        (p.example_sub_fg, p.example_bg), (p.diff_del_fg, p.diff_del_bg), (p.diff_ins_fg, p.diff_ins_bg),
    ])
    for fg, bg in pairs:
        low, high = sorted((_luminance(fg), _luminance(bg)))
        assert (high + 0.05) / (low + 0.05) >= 4.5, (fg, bg)
    assert p.bg_elevated in theme.build_menu_qss(p)
    for build in (theme.build_dialog_qss, theme.build_popup_qss, theme.build_settings_qss):
        qss = build(p)
        for token in ("QFrame#Card", "#PrimaryBtn", "#DangerBtn", "#GhostBtn", "#NavBtn",
                      "QScrollBar", "QComboBox", "QCheckBox", "QLineEdit", p.text_primary, p.border_focus):
            assert token in qss


@pytest.mark.parametrize("dark", [True, False])
@pytest.mark.parametrize("border", [None, (1, 23, 45)])
def test_window_attributes(monkeypatch, dark, border):
    attributes = []

    def record(hwnd, key, ptr, size):
        attributes.append((hwnd.value, key, ctypes.cast(ptr, ctypes.POINTER(ctypes.c_uint32)).contents.value, size))

    dwm = Mock()
    dwm.DwmSetWindowAttribute.side_effect = record
    monkeypatch.setattr(dpi, "dwmapi", dwm)
    dpi.apply_win11_window_style(123, dark=dark, border_rgb=border)
    expected = [(123, 20, int(dark), 4), (123, 33, 2, 4)]
    if border:
        expected.append((123, 34, 0x2D1701, 4))
    assert attributes == expected


def test_dwm_graceful_degradation_and_legacy_wrapper(monkeypatch):
    dwm = Mock()
    dwm.DwmSetWindowAttribute.side_effect = OSError
    monkeypatch.setattr(dpi, "dwmapi", dwm)
    dpi.apply_win11_window_style(0)
    dwm.DwmSetWindowAttribute.assert_not_called()
    dpi.apply_win11_dark_rounded(1, (0, 0, 0))
    assert dwm.DwmSetWindowAttribute.call_count == 3
    style = Mock()
    monkeypatch.setattr(dpi, "apply_win11_window_style", style)
    dpi.apply_win11_dark_rounded(42, (1, 2, 3))
    style.assert_called_once_with(42, dark=True, border_rgb=(1, 2, 3))


@pytest.mark.parametrize("kind", ["info", "warning", "error"])
def test_dialog_plain_text_and_live_caption(monkeypatch, kind):
    style = Mock()
    monkeypatch.setattr(dialogs, "apply_win11_window_style", style)
    markup = '<img src="file:///example"><b>&"</b>'
    box = ThemedMessageDialog(None, markup, markup, kind=kind, detail=markup)
    assert all(label.textFormat() == Qt.PlainText for label in box.findChildren(QLabel))
    assert box.message.text() == box.detail.text() == box.windowTitle() == markup
    assert box.badge.property("kind") == kind
    assert box.isModal() and box.buttons["ok"].isDefault()
    assert DARK_PALETTE.bg_base in box.styleSheet()
    set_theme("light")
    assert LIGHT_PALETTE.bg_base in box.styleSheet()
    assert style.call_args_list == [
        call(int(box.winId()), dark=p.is_dark, border_rgb=p.window_border_rgb)
        for p in (DARK_PALETTE, LIGHT_PALETTE)
    ]
    box.buttons["ok"].click()
    assert box.result() == QDialog.Accepted


@pytest.mark.parametrize("action", ["enter", "esc", "close", "cancel", "remove", "save"])
def test_default_escape_and_button_roles(action):
    box = ThemedMessageDialog(
        None, "Title", "Text",
        buttons=(DialogButton("save", "Save", "primary"), DialogButton("cancel", "Cancel"),
                 DialogButton("remove", "Remove", "danger")),
        default="save", escape="cancel",
    )
    assert [btn.objectName() for btn in box.buttons.values()] == ["PrimaryBtn", "SecondaryBtn", "DangerBtn"]
    box.show()
    if action in ("enter", "esc"):
        QTest.keyClick(box, Qt.Key_Escape if action == "esc" else Qt.Key_Return)
    elif action == "close":
        box.close()
    else:
        box.buttons[action].click()
    assert not box.isVisible()
    expected = {"enter": "save", "esc": "cancel", "close": "cancel"}.get(action, action)
    assert box.choice == expected
    assert box.result() == (QDialog.Rejected if expected == "cancel" else QDialog.Accepted)


@pytest.mark.parametrize("can_move", [True, False])
@pytest.mark.parametrize("action", ["remove", "keep", "esc", "close", "enter"])
def test_plaintext_safe_paths(monkeypatch, can_move, action):
    def choose(box):
        assert ("move" in box.buttons) == can_move
        assert ("example.test" in box.detail.text()) == can_move
        assert "private" not in box.detail.text()
        assert box.buttons["keep"].isDefault()
        box.show()
        if action == "close":
            box.close()
        elif action in ("esc", "enter"):
            QTest.keyClick(box, Qt.Key_Escape if action == "esc" else Qt.Key_Return)
        else:
            box.buttons[action].click()
        return box.result()

    monkeypatch.setattr(ThemedMessageDialog, "exec_", choose)
    assert tray.ask_plaintext_action is dialogs.ask_plaintext_action
    result = tray.ask_plaintext_action(can_move, "https://example.test/private")
    assert result == ("remove" if action == "remove" else "keep")


def test_plaintext_transfer_requires_explicit_click(monkeypatch):
    monkeypatch.setattr(ThemedMessageDialog, "exec_", lambda box: box.buttons["move"].click())
    assert dialogs.ask_plaintext_action(True, "https://example.test") == "move"


def test_notice_and_confirmation(monkeypatch):
    monkeypatch.setattr(ThemedMessageDialog, "exec_", lambda box: box.buttons["ok"].click())
    dialogs.show_notice(None, "Title", "Text")
    monkeypatch.setattr(ThemedMessageDialog, "exec_", lambda box: box.reject())
    assert not dialogs.ask_confirm(None, "Title", "Text")

    def choose(box):
        assert box.buttons["cancel"].isDefault()
        assert box.buttons["confirm"].objectName() == "DangerBtn"
        box.buttons["confirm"].click()

    monkeypatch.setattr(ThemedMessageDialog, "exec_", choose)
    assert dialogs.ask_confirm(None, "Title", "Text", danger=True)


@pytest.mark.parametrize("palette", [DARK_PALETTE, LIGHT_PALETTE], ids=["dark", "light"])
def test_diff_colors_and_escaping(palette):
    set_theme(palette.name)
    html = render_inline_diff_html("<old>", "<new>")
    assert "&lt;" in html and "line-through" in html
    assert palette.diff_del_fg in html and palette.diff_del_bg in html
    assert palette.diff_ins_fg in html and palette.diff_ins_bg in html
    assert palette.text_primary in html
    assert palette.diff_del_fg not in render_inline_diff_html("", "add")
    assert palette.diff_ins_fg not in render_inline_diff_html("remove", "")


def test_update_dialog_status_pill_and_tray_repaint(monkeypatch):
    update = UpdateDialog(UpdateInfo("1.0", "2.0", True, "", "", "<note>"), Mock())
    pill = StatusPillWidget()
    manager = tray.TrayManager("formal", True, False, False, show_tray=False)
    repaint = Mock()
    monkeypatch.setattr(pill, "update", repaint)
    for palette in (LIGHT_PALETTE, DARK_PALETTE):
        set_theme(palette.name)
        assert palette.bg_base in update.styleSheet()
        assert update._notes.toPlainText() == "<note>"
        assert manager._menu.styleSheet() == manager._language_menu.styleSheet() == theme.build_menu_qss(palette)
        color = pill.grab().toImage().pixelColor(11, 15)
        assert color.name().upper() == palette.bg_elevated
    assert repaint.call_count == 2
    assert pill.testAttribute(Qt.WA_ShowWithoutActivating)
