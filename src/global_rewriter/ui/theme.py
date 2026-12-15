"""Shared Fluent colors and live appearance preferences for Qt widgets."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Literal

from PyQt5.QtCore import QObject, QRectF, Qt, pyqtSignal, pyqtSlot
from PyQt5.QtGui import QColor, QGuiApplication, QPainter, QPainterPath, QPen
from PyQt5.QtWidgets import QApplication, QProxyStyle, QStyle

try:
    import winreg
except ImportError:
    winreg = None


THEMES = ("auto", "dark", "light")


@dataclass(frozen=True)
class ThemePalette:
    name: Literal["dark", "light"]
    is_dark: bool
    bg_base: str
    bg_surface: str
    bg_elevated: str
    bg_card: str
    bg_input: str
    bg_hover: str
    bg_pressed: str
    bg_sidebar: str
    bg_nav_active: str
    border_subtle: str
    border_default: str
    border_strong: str
    border_focus: str
    window_border_rgb: tuple[int, int, int]
    text_primary: str
    text_secondary: str
    text_muted: str
    text_disabled: str
    text_on_accent: str
    accent: str
    accent_hover: str
    accent_pressed: str
    accent_subtle: str
    accent_border: str
    success: str
    success_bg: str
    warning: str
    warning_bg: str
    warning_border: str
    danger: str
    danger_bg: str
    danger_hover: str
    danger_border: str
    star_active: str
    headword_fg: str
    ipa_fg: str
    pos_fg: str
    example_fg: str
    example_sub_fg: str
    example_bg: str
    diff_del_bg: str
    diff_del_fg: str
    diff_ins_bg: str
    diff_ins_fg: str
    scrollbar_handle: str
    scrollbar_hover: str


DARK_PALETTE = ThemePalette(
    name="dark", is_dark=True,
    bg_base="#1C1D21", bg_surface="#24262B", bg_elevated="#2B2E36", bg_card="#26282F",
    bg_input="#191B20", bg_hover="#333741", bg_pressed="#3C414D",
    bg_sidebar="#202227", bg_nav_active="#233B60",
    border_subtle="#343741", border_default="#454A55", border_strong="#676F80",
    border_focus="#619BFF", window_border_rgb=(55, 58, 67),
    text_primary="#F4F5F7", text_secondary="#CDD2DD", text_muted="#A6AEBD",
    text_disabled="#808796", text_on_accent="#FFFFFF",
    accent="#2563EB", accent_hover="#2F6FEB", accent_pressed="#1D56D1",
    accent_subtle="#203656", accent_border="#3B82F6",
    success="#69DE9E", success_bg="#163B2D",
    warning="#FFD18A", warning_bg="#422F1E", warning_border="#946431",
    danger="#FFABB0", danger_bg="#41232B", danger_hover="#552D35", danger_border="#86404D",
    star_active="#FFC658", headword_fg="#F8FAFC", ipa_fg="#B0BBCE", pos_fg="#99C2FF",
    example_fg="#E4E8F0", example_sub_fg="#A9B3C5", example_bg="#242B37",
    diff_del_bg="#462226", diff_del_fg="#F87171", diff_ins_bg="#1D3B2A", diff_ins_fg="#4ADE80",
    scrollbar_handle="#555D6C", scrollbar_hover="#81899A",
)

LIGHT_PALETTE = ThemePalette(
    name="light", is_dark=False,
    bg_base="#F5F6F9", bg_surface="#FAFBFD", bg_elevated="#FFFFFF", bg_card="#FFFFFF",
    bg_input="#FFFFFF", bg_hover="#EEF1F6", bg_pressed="#DFE5EF",
    bg_sidebar="#EFF2F7", bg_nav_active="#DDEAFF",
    border_subtle="#E3E7EF", border_default="#CBD2DF", border_strong="#8895A9",
    border_focus="#1A66E5", window_border_rgb=(207, 213, 223),
    text_primary="#171F2E", text_secondary="#39455A", text_muted="#566279",
    text_disabled="#8390A5", text_on_accent="#FFFFFF",
    accent="#1A66E5", accent_hover="#1358CB", accent_pressed="#104BB2",
    accent_subtle="#E7F0FF", accent_border="#9CBFF8",
    success="#116537", success_bg="#DEF6E8",
    warning="#794000", warning_bg="#FFF4DC", warning_border="#E6B865",
    danger="#A21D30", danger_bg="#FFEAED", danger_hover="#FFDBE1", danger_border="#E9A1AB",
    star_active="#995900", headword_fg="#111B2D", ipa_fg="#52617A", pos_fg="#124FAF",
    example_fg="#303E56", example_sub_fg="#515F78", example_bg="#EDF2FA",
    diff_del_bg="#FFE2E6", diff_del_fg="#A4162C", diff_ins_bg="#D8F4E5", diff_ins_fg="#095E35",
    scrollbar_handle="#BBC4D2", scrollbar_hover="#8795A9",
)


def detect_system_theme() -> str:
    if winreg is None:
        return "dark"
    path = r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, path) as key:
            value, _ = winreg.QueryValueEx(key, "AppsUseLightTheme")
            return "light" if value == 1 else "dark"
    except OSError:
        return "dark"


def resolve_theme(preference: str | None = None) -> str:
    """Use the active preference when omitted. Explicit auto always rechecks Windows."""
    if preference is None:
        preference = theme_events.preference
    return preference if preference in ("dark", "light") else detect_system_theme()


def get_palette(preference: str | None = None) -> ThemePalette:
    return LIGHT_PALETTE if resolve_theme(preference) == "light" else DARK_PALETTE


class ThemeEvents(QObject):
    changed = pyqtSignal(str)
    _requested = pyqtSignal(str)

    def __init__(self) -> None:
        super().__init__()
        self._preference = "auto"
        self._palette: ThemePalette | None = None
        self._requested.connect(self._apply)

    @property
    def preference(self) -> str:
        return self._preference

    @property
    def resolved(self) -> str:
        return self.palette.name

    @property
    def palette(self) -> ThemePalette:
        # Importing the configuration module must not query Windows.
        if self._palette is None:
            self._palette = get_palette(self.preference)
        return self._palette

    @pyqtSlot()
    def _refresh_system(self) -> None:
        if self.preference == "auto":
            self._apply("auto")

    @pyqtSlot(str)
    def _apply(self, preference: str) -> None:
        app = QGuiApplication.instance()
        if isinstance(app, QGuiApplication) and not hasattr(app, "_theme_listener"):
            app.paletteChanged.connect(self._refresh_system)
            app._theme_listener = self
        palette = get_palette(preference)
        if self._preference == preference and self._palette is palette:
            return
        self._preference, self._palette = preference, palette
        self.changed.emit(palette.name)

    def set_theme(self, preference: str) -> None:
        self._requested.emit(preference if preference in THEMES else "auto")


theme_events = ThemeEvents()


def set_theme(preference: str) -> None:
    """Dispatch preference changes on the theme object's GUI thread."""
    theme_events.set_theme(preference)


def current_palette() -> ThemePalette:
    return theme_events.palette


class FluentCheckboxStyle(QProxyStyle):
    """Keep platform metrics and draw the checkbox indicator at the target DPI."""

    def drawPrimitive(self, element, option, painter, widget=None):
        if element != QStyle.PE_IndicatorCheckBox:
            return super().drawPrimitive(element, option, painter, widget)
        palette = current_palette()
        state = option.state
        enabled = bool(state & QStyle.State_Enabled)
        checked = bool(state & (QStyle.State_On | QStyle.State_NoChange))
        hover = bool(state & QStyle.State_MouseOver)
        if checked:
            fill = palette.accent_hover if hover else palette.accent
            if state & QStyle.State_Sunken:
                fill = palette.accent_pressed
            stroke = fill = fill if enabled else palette.text_disabled
        else:
            fill = palette.bg_hover if hover and enabled else palette.bg_input if enabled else palette.bg_surface
            stroke = palette.border_focus if hover else palette.border_strong
            if not enabled:
                stroke = palette.border_default
        painter.save()
        painter.setRenderHint(QPainter.Antialiasing)
        box = option.rect
        size = min(box.width(), box.height(), 16)
        painter.translate(box.x() + (box.width() - size) / 2, box.y() + (box.height() - size) / 2)
        painter.scale(size / 16, size / 16)
        painter.setBrush(QColor(fill))
        painter.setPen(QPen(QColor(stroke), 1.3))
        painter.drawRoundedRect(QRectF(1, 1, 14, 14), 3.2, 3.2)
        if checked:
            painter.setPen(QPen(QColor(palette.text_on_accent), 1.7, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
            painter.setBrush(Qt.NoBrush)
            path = QPainterPath()
            if state & QStyle.State_NoChange:
                path.moveTo(4.5, 8)
                path.lineTo(11.5, 8)
            else:
                path.moveTo(4, 8)
                path.lineTo(6.8, 10.7)
                path.lineTo(12, 5.4)
            painter.drawPath(path)
        painter.restore()


def install_fluent_style() -> None:
    """Also cover hosts that construct a dialog without running the application bootstrap."""
    app = QApplication.instance()
    if app is not None and not hasattr(app, "_fluent_checkbox_style"):
        app._fluent_checkbox_style = FluentCheckboxStyle()
        app.setStyle(app._fluent_checkbox_style)


def build_menu_qss(palette: ThemePalette) -> str:
    p = palette
    return f"""
    QMenu {{
        background: {p.bg_elevated}; color: {p.text_primary}; border: 1px solid {p.border_default};
        border-radius: 8px; padding: 5px; font: 13px "Microsoft YaHei UI", "Segoe UI";
    }}
    QMenu::item {{ padding: 6px 24px 6px 26px; border-radius: 5px; }}
    QMenu::item:non-exclusive {{ padding-left: 13px; }}
    QMenu::item:selected {{ background: {p.bg_nav_active}; }}
    QMenu::item:disabled {{ color: {p.text_disabled}; }}
    QMenu::separator {{ height: 1px; background: {p.border_subtle}; margin: 4px 8px; }}
    """


def build_dialog_qss(palette: ThemePalette) -> str:
    p = palette
    return f"""
    QDialog, QWidget#SettingsBody, QScrollArea, QWidget#PopupRoot {{
        background: {p.bg_base}; color: {p.text_primary};
    }}
    QWidget {{ font-family: "Microsoft YaHei UI", "Segoe UI", sans-serif; font-size: 13px; }}
    QFrame#Card {{ background: {p.bg_card}; border: 1px solid {p.border_subtle}; border-radius: 10px; }}
    QLabel, QCheckBox {{ color: {p.text_secondary}; }}
    QLabel#TitleLabel {{ color: {p.text_primary}; font-size: 16px; font-weight: 600; }}
    QLabel#Version {{ color: {p.pos_fg}; font-size: 21px; font-weight: 600; }}
    QLabel#SubHint, QLabel#HintLabel {{ color: {p.text_muted}; font-size: 12px; }}
    QLabel#Badge {{ background: {p.accent_subtle}; color: {p.pos_fg}; border-radius: 14px; font-weight: 600; }}
    QLabel#Badge[kind="warning"] {{ background: {p.warning_bg}; color: {p.warning}; }}
    QLabel#Badge[kind="error"] {{ background: {p.danger_bg}; color: {p.danger}; }}
    QLineEdit, QTextEdit, QPlainTextEdit, QComboBox {{
        background: {p.bg_input}; color: {p.text_primary}; border: 1px solid {p.border_default};
        selection-background-color: {p.accent}; selection-color: {p.text_on_accent};
        border-radius: 7px; padding: 6px 10px; min-height: 22px;
    }}
    QLineEdit:focus, QTextEdit:focus, QPlainTextEdit:focus, QComboBox:focus {{ border-color: {p.border_focus}; }}
    QComboBox {{ padding-right: 28px; }}
    QComboBox::drop-down {{ border: none; width: 24px; background: transparent; }}
    QComboBox QAbstractItemView {{
        background: {p.bg_elevated}; color: {p.text_primary}; border: 1px solid {p.border_default};
        selection-background-color: {p.bg_nav_active}; selection-color: {p.text_primary}; outline: none;
    }}
    QCheckBox {{ spacing: 7px; }}
    QCheckBox::indicator {{ width: 16px; height: 16px; }}
    QCheckBox:disabled, QLineEdit:disabled, QComboBox:disabled {{ color: {p.text_disabled}; }}
    QPushButton {{
        background: {p.bg_elevated}; color: {p.text_primary}; border: 1px solid {p.border_default};
        border-radius: 7px; padding: 6px 12px;
    }}
    QPushButton:hover {{ background: {p.bg_hover}; border-color: {p.border_strong}; }}
    QPushButton:pressed {{ background: {p.bg_pressed}; }}
    QPushButton:focus, QPushButton:default {{ border-color: {p.border_focus}; }}
    QPushButton#PrimaryBtn, QPushButton#SaveBtn {{
        background: {p.accent}; color: {p.text_on_accent}; border-color: {p.accent_border}; font-weight: 600;
    }}
    QPushButton#PrimaryBtn:hover, QPushButton#SaveBtn:hover {{ background: {p.accent_hover}; }}
    QPushButton#PrimaryBtn:pressed, QPushButton#SaveBtn:pressed {{ background: {p.accent_pressed}; }}
    QPushButton#DangerBtn {{ background: {p.danger_bg}; color: {p.danger}; border-color: {p.danger_border}; }}
    QPushButton#DangerBtn:hover {{ background: {p.danger_hover}; }}
    QPushButton#GhostBtn, QPushButton#NavBtn {{ background: transparent; border-color: transparent; }}
    QPushButton#GhostBtn:hover, QPushButton#NavBtn:hover {{ background: {p.bg_hover}; }}
    QPushButton#NavBtn {{ text-align: left; padding: 9px 12px; }}
    QPushButton#NavBtn:checked, QPushButton#NavBtn[active="true"] {{
        background: {p.bg_nav_active}; color: {p.pos_fg}; font-weight: 600;
    }}
    QPushButton:disabled, QPushButton#PrimaryBtn:disabled, QPushButton#DangerBtn:disabled {{
        background: {p.bg_surface}; color: {p.text_disabled}; border-color: {p.border_subtle};
    }}
    QScrollBar {{ background: transparent; border: none; }}
    QScrollBar:vertical {{ width: 10px; }}
    QScrollBar:horizontal {{ height: 10px; }}
    QScrollBar::handle {{ background: {p.scrollbar_handle}; margin: 2px; border-radius: 3px; }}
    QScrollBar::handle:vertical {{ min-height: 28px; }}
    QScrollBar::handle:horizontal {{ min-width: 28px; }}
    QScrollBar::handle:hover {{ background: {p.scrollbar_hover}; }}
    QScrollBar::add-line, QScrollBar::sub-line {{ width: 0; height: 0; }}
    QScrollBar::add-page, QScrollBar::sub-page {{ background: transparent; }}
    QToolTip {{
        background: {p.bg_elevated}; color: {p.text_primary}; border: 1px solid {p.border_default}; padding: 5px;
    }}
    """


def build_settings_qss(palette: ThemePalette) -> str:
    p = palette
    return build_dialog_qss(p) + f"""
    QFrame#Sidebar {{ background: {p.bg_sidebar}; border-right: 1px solid {p.border_subtle}; }}
    QLabel#Brand {{ font: 600 14px "Segoe UI"; color: {p.text_primary}; }}
    QLabel#Product {{ font: 600 18px "Segoe UI"; color: {p.text_primary}; }}
    QLabel#PageTitle {{ font-size: 21px; font-weight: 600; color: {p.text_primary}; padding: 16px 22px 12px; }}
    QLabel#CardTitle {{ font-size: 14px; font-weight: 600; color: {p.text_primary}; }}
    QLabel#Instant {{
        font-size: 11px; color: {p.pos_fg}; background: {p.accent_subtle}; padding: 3px 7px; border-radius: 5px;
    }}
    QLabel#Dirty {{ font-size: 12px; color: {p.warning}; }}
    QLabel#Validation {{ color: {p.danger}; }}
    QFrame#SettingsFooter {{ background: {p.bg_surface}; border-top: 1px solid {p.border_subtle}; }}
    QPushButton#NavBtn {{
        font-family: "Segoe UI", "Microsoft YaHei UI"; padding: 9px 5px 9px 8px; border-left: 3px solid transparent;
    }}
    QPushButton#NavBtn:checked {{ border-left-color: {p.accent}; }}
    QPushButton#Shortcut {{ padding: 5px 6px; background: {p.bg_input}; }}
    QPushButton#Shortcut:pressed {{ color: {p.pos_fg}; background: {p.accent_subtle}; }}
    QPushButton#GhostBtn {{ color: {p.pos_fg}; padding: 4px 8px; }}
    QPushButton#PrimaryBtn {{ padding: 6px 20px; }}
    QLineEdit, QComboBox, QPlainTextEdit {{ min-height: 20px; padding: 4px 9px; }}
    QComboBox {{ padding-right: 28px; }}
    QComboBox QLineEdit {{ padding: 0; border: none; }}
    QLineEdit:disabled, QComboBox:disabled {{ background: {p.bg_base}; border-color: {p.border_subtle}; }}
    QComboBox::down-arrow {{ image: none; border: none; }}
    QLabel#HttpWarning {{
        color: {p.warning}; background: {p.warning_bg}; border: 1px solid {p.warning_border};
        border-radius: 6px; padding: 8px;
    }}
    QLabel#TestStatus[kind="ok"] {{ color: {p.success}; }}
    QLabel#TestStatus[kind="err"] {{ color: {p.danger}; }}
    QLabel#TestStatus[kind="info"] {{ color: {p.text_muted}; }}
    """


def build_popup_qss(palette: ThemePalette) -> str:
    p = palette
    return build_dialog_qss(p) + f"""
    QWidget#PopupRoot {{ background: {p.bg_base}; border: 1px solid {p.border_subtle}; border-radius: 10px; }}
    QFrame#TabContainer {{ background: {p.bg_elevated}; border: 1px solid {p.border_subtle}; border-radius: 9px; }}
    QPushButton {{ font-size: 12px; padding: 5px 9px; min-height: 17px; }}
    QPushButton#SegTabBtn, QPushButton#SourceToggle, QPushButton#PinBtn, QPushButton#SettingsBtn,
    QPushButton#CloseBtn, QPushButton#StarBtn, QPushButton#RegenBtn {{
        background: transparent; border: 1px solid transparent; color: {p.text_secondary}; padding: 3px 6px;
    }}
    QPushButton#SegTabBtn:hover, QPushButton#SourceToggle:hover, QPushButton#PinBtn:hover,
    QPushButton#SettingsBtn:hover, QPushButton#StarBtn:hover, QPushButton#RegenBtn:hover {{
        background: {p.bg_hover}; color: {p.text_primary};
    }}
    QPushButton#PinBtn, QPushButton#SettingsBtn, QPushButton#CloseBtn, QPushButton#StarBtn {{
        padding: 3px; min-width: 18px; min-height: 18px;
    }}
    QPushButton#CloseBtn:hover {{ background: {p.danger_bg}; }}
    QPushButton#PinBtn:checked, QPushButton#DiffBtn:checked {{
        background: {p.accent_subtle}; color: {p.pos_fg}; border-color: {p.accent_border};
    }}
    QPushButton#SegTabBtn {{ padding: 3px 4px; }}
    QPushButton#SourceToggle {{ padding: 3px 1px; color: {p.text_muted}; }}
    QPushButton#SourceToggle:checked {{ color: {p.pos_fg}; }}
    QPushButton#SegTabBtn[active="true"] {{ background: {p.accent}; color: {p.text_on_accent}; }}
    QLabel#ContextBadge {{
        color: {p.pos_fg}; background: {p.accent_subtle}; border-radius: 5px; padding: 3px 6px; font-size: 11px;
    }}
    QLabel#StatusHint, QLabel#SourceTitle {{ color: {p.text_muted}; font-size: 11px; }}
    QComboBox, QLineEdit#CustomInstructionInput {{
        background: {p.bg_surface}; padding: 4px 8px; min-height: 18px; font-size: 12px;
    }}
    QComboBox {{ padding-right: 4px; }}
    QComboBox::down-arrow {{ image: none; border: none; }}
    QComboBox:hover, QLineEdit#CustomInstructionInput:focus {{ border-color: {p.border_focus}; }}
    QPushButton#MiniPillBtn, QPushButton#DeepDiveBtn {{ padding: 4px; }}
    QPushButton#DiffBtn {{ padding: 4px 7px; }}
    QPushButton#DeepDiveBtn, QPushButton#InstructionRunBtn {{
        color: {p.pos_fg}; background: {p.accent_subtle}; border-color: {p.accent_border};
    }}
    QPushButton#DeepDiveBtn:hover, QPushButton#InstructionRunBtn:hover {{ background: {p.bg_nav_active}; }}
    QPushButton#InstructionRunBtn {{ padding: 4px 8px; }}
    QFrame#SourcePanel {{ background: {p.bg_surface}; border: 1px solid {p.border_default}; border-radius: 8px; }}
    QPlainTextEdit#SourceEdit {{
        background: transparent; border: none; color: {p.text_primary}; padding: 0; font-size: 13px;
        min-height: 42px; max-height: 42px;
    }}
    QPushButton#SourceAction, QPushButton#SourceRunBtn {{ padding: 2px 6px; font-size: 11px; min-height: 16px; }}
    QPushButton#SourceAction {{ background: transparent; color: {p.pos_fg}; border-color: transparent; }}
    QPushButton#SourceAction:hover {{ background: {p.bg_hover}; }}
    QTextEdit#OutputView {{
        background: {p.bg_card}; border: 1px solid {p.border_subtle}; border-radius: 9px;
        padding: 8px 10px; font-size: 15px; min-height: 36px; color: {p.text_primary};
    }}
    QFrame#ErrorBanner {{ background: {p.danger_bg}; border: 1px solid {p.danger_border}; border-radius: 8px; }}
    QLabel#ErrorText {{ color: {p.danger}; }}
    QPushButton#CopyBtn[primary="true"], QPushButton#SourceRunBtn {{
        background: {p.accent}; color: {p.text_on_accent}; border-color: {p.accent_border}; font-weight: 600;
    }}
    QPushButton#CopyBtn[primary="true"]:hover, QPushButton#SourceRunBtn:hover {{ background: {p.accent_hover}; }}
    QPushButton#CopyBtn[primary="true"]:pressed, QPushButton#SourceRunBtn:pressed {{ background: {p.accent_pressed}; }}
    QPushButton#CopyBtn[primary="true"]:disabled, QPushButton#SourceRunBtn:disabled,
    QPushButton#InstructionRunBtn:disabled, QPushButton#RegenBtn:disabled {{
        background: {p.bg_surface}; color: {p.text_disabled}; border-color: {p.border_subtle};
    }}
    """
