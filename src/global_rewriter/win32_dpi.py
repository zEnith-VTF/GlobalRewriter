"""Per-Monitor DPI v2, multi-monitor work-area clamping, and Win11 DWM styling helpers."""

from __future__ import annotations

import ctypes
import logging
from ctypes import wintypes
from dataclasses import dataclass

logger = logging.getLogger("global_rewriter.dpi")

user32 = ctypes.windll.user32
shcore = getattr(ctypes.windll, "shcore", None)
dwmapi = getattr(ctypes.windll, "dwmapi", None)

DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2 = ctypes.c_void_p(-4)
MONITOR_DEFAULTTONEAREST = 2
MDT_EFFECTIVE_DPI = 0

GWL_EXSTYLE = -20
WS_EX_TOOLWINDOW = 0x00000080
WS_EX_TOPMOST = 0x00000008
WS_EX_NOACTIVATE = 0x08000000

HWND_TOPMOST = ctypes.c_void_p(-1)
SWP_NOSIZE = 0x0001
SWP_NOMOVE = 0x0002
SWP_NOZORDER = 0x0004
SWP_NOACTIVATE = 0x0010
SWP_FRAMECHANGED = 0x0020

DWMWA_USE_IMMERSIVE_DARK_MODE = 20
DWMWA_WINDOW_CORNER_PREFERENCE = 33
DWMWA_BORDER_COLOR = 34
DWMWCP_ROUND = 2


RECT = wintypes.RECT
POINT = wintypes.POINT


class MONITORINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("rcMonitor", RECT),
        ("rcWork", RECT),
        ("dwFlags", wintypes.DWORD),
    ]


# Explicit Win32 signatures for 64-bit safety
user32.MonitorFromPoint.argtypes = [POINT, wintypes.DWORD]
user32.MonitorFromPoint.restype = ctypes.c_void_p

user32.GetMonitorInfoW.argtypes = [ctypes.c_void_p, ctypes.POINTER(MONITORINFO)]
user32.GetMonitorInfoW.restype = wintypes.BOOL

user32.SetWindowPos.argtypes = [
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    wintypes.UINT,
]
user32.SetWindowPos.restype = wintypes.BOOL

_is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
_GetWindowLong = user32.GetWindowLongPtrW if _is_64bit else user32.GetWindowLongW
_SetWindowLong = user32.SetWindowLongPtrW if _is_64bit else user32.SetWindowLongW
_GetWindowLong.argtypes = [ctypes.c_void_p, ctypes.c_int]
_GetWindowLong.restype = ctypes.c_ssize_t
_SetWindowLong.argtypes = [ctypes.c_void_p, ctypes.c_int, ctypes.c_ssize_t]
_SetWindowLong.restype = ctypes.c_ssize_t

if shcore is not None:
    shcore.GetDpiForMonitor.argtypes = [
        ctypes.c_void_p,
        ctypes.c_int,
        ctypes.POINTER(wintypes.UINT),
        ctypes.POINTER(wintypes.UINT),
    ]
    shcore.GetDpiForMonitor.restype = ctypes.c_long

if dwmapi is not None:
    dwmapi.DwmSetWindowAttribute.argtypes = [
        ctypes.c_void_p,
        wintypes.DWORD,
        ctypes.c_void_p,
        wintypes.DWORD,
    ]
    dwmapi.DwmSetWindowAttribute.restype = ctypes.c_long


@dataclass(frozen=True)
class MonitorMetrics:
    work_left: int
    work_top: int
    work_right: int
    work_bottom: int
    dpi: int

    @property
    def scale(self) -> float:
        return max(1.0, self.dpi / 96.0)


def enable_per_monitor_dpi_v2() -> None:
    """Enable Per-Monitor DPI v2 before QApplication initialization."""
    try:
        fn = user32.SetProcessDpiAwarenessContext
        fn.argtypes = [ctypes.c_void_p]
        fn.restype = wintypes.BOOL
        if fn(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2):
            return
    except Exception:
        pass
    try:
        if shcore is not None:
            shcore.SetProcessDpiAwareness(2)
    except Exception:
        pass


def get_monitor_metrics(phys_x: int, phys_y: int) -> MonitorMetrics:
    """Return physical work area and effective DPI for the monitor containing (phys_x, phys_y)."""
    hmon = user32.MonitorFromPoint(POINT(int(phys_x), int(phys_y)), MONITOR_DEFAULTTONEAREST)
    info = MONITORINFO()
    info.cbSize = ctypes.sizeof(MONITORINFO)
    dpi = 96

    if hmon and user32.GetMonitorInfoW(hmon, ctypes.byref(info)):
        if shcore is not None:
            dpi_x = wintypes.UINT(96)
            dpi_y = wintypes.UINT(96)
            hr = shcore.GetDpiForMonitor(
                hmon, MDT_EFFECTIVE_DPI, ctypes.byref(dpi_x), ctypes.byref(dpi_y)
            )
            if hr == 0 and dpi_x.value >= 96:
                dpi = int(dpi_x.value)
        return MonitorMetrics(
            work_left=info.rcWork.left,
            work_top=info.rcWork.top,
            work_right=info.rcWork.right,
            work_bottom=info.rcWork.bottom,
            dpi=dpi,
        )

    # Fallback primary screen metrics
    w = user32.GetSystemMetrics(0)
    h = user32.GetSystemMetrics(1)
    return MonitorMetrics(0, 0, w, h, 96)


def compute_clamped_physical_pos(
    anchor_x: int,
    anchor_y: int,
    logical_width: int,
    logical_height: int,
    metrics: MonitorMetrics,
    offset_dp_x: int = 12,
    offset_dp_y: int = 12,
    margin_dp: int = 8,
) -> tuple[int, int, int, int]:
    """Compute physical (x, y, w, h) near anchor, clamped inside monitor work area.

    Flips to left/above anchor when placing bottom-right would clip the work area.
    """
    scale = metrics.scale
    phys_w = max(1, round(logical_width * scale))
    phys_h = max(1, round(logical_height * scale))
    off_x = round(offset_dp_x * scale)
    off_y = round(offset_dp_y * scale)
    margin = round(margin_dp * scale)

    x = anchor_x + off_x
    y = anchor_y + off_y

    if x + phys_w > metrics.work_right - margin:
        flipped_x = anchor_x - off_x - phys_w
        if flipped_x >= metrics.work_left + margin:
            x = flipped_x
        else:
            x = metrics.work_right - margin - phys_w

    if y + phys_h > metrics.work_bottom - margin:
        flipped_y = anchor_y - off_y - phys_h
        if flipped_y >= metrics.work_top + margin:
            y = flipped_y
        else:
            y = metrics.work_bottom - margin - phys_h

    min_x = metrics.work_left + margin
    max_x = max(min_x, metrics.work_right - margin - phys_w)
    min_y = metrics.work_top + margin
    max_y = max(min_y, metrics.work_bottom - margin - phys_h)

    x = max(min_x, min(max_x, x))
    y = max(min_y, min(max_y, y))
    return int(x), int(y), int(phys_w), int(phys_h)


def compute_right_of_selection_pos(
    anchor_right_x: int,
    anchor_bottom_y: int,
    logical_width: int,
    logical_height: int,
    metrics: MonitorMetrics,
    gap_dp_x: int = 3,
    margin_dp: int = 8,
    anchor_left_x: int | None = None,
    anchor_top_y: int | None = None,
    shadow_pad_dp: int = 0,
) -> tuple[int, int, int, int]:
    """Compute physical (x, y, w, h) right of selection with badge top edge aligned to text bottom.

    gap_dp_x and vertical alignment target the visible badge frame (compensating for shadow_pad_dp).
    Flips horizontally/vertically if placing right-below would clip the monitor work area.
    """
    scale = metrics.scale
    phys_w = max(1, round(logical_width * scale))
    phys_h = max(1, round(logical_height * scale))
    pad_px = round(shadow_pad_dp * scale)
    gap_x = round((gap_dp_x - shadow_pad_dp) * scale)
    margin = round(margin_dp * scale)

    x = anchor_right_x + gap_x
    # Visible top edge of badge (y + pad_px) aligns exactly with anchor_bottom_y!
    y = anchor_bottom_y - pad_px

    if x + phys_w > metrics.work_right - margin:
        if anchor_left_x is not None and (anchor_left_x - gap_x - phys_w) >= (metrics.work_left + margin):
            x = anchor_left_x - gap_x - phys_w
        else:
            x = metrics.work_right - margin - phys_w

    if y + phys_h > metrics.work_bottom - margin:
        if anchor_top_y is not None:
            flipped_y = anchor_top_y - phys_h + pad_px
            if flipped_y >= metrics.work_top + margin:
                y = flipped_y
            else:
                y = metrics.work_bottom - margin - phys_h
        else:
            y = metrics.work_bottom - margin - phys_h

    min_x = metrics.work_left + margin
    max_x = max(min_x, metrics.work_right - margin - phys_w)
    min_y = metrics.work_top + margin
    max_y = max(min_y, metrics.work_bottom - margin - phys_h)

    x = max(min_x, min(max_x, x))
    y = max(min_y, min(max_y, y))
    return int(x), int(y), int(phys_w), int(phys_h)


def apply_non_activating_topmost_style(hwnd: int) -> None:
    """Enforce WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST on an overlay HWND."""
    if not hwnd:
        return
    h = ctypes.c_void_p(int(hwnd))
    ex_style = _GetWindowLong(h, GWL_EXSTYLE)
    new_style = ex_style | WS_EX_NOACTIVATE | WS_EX_TOOLWINDOW | WS_EX_TOPMOST
    if new_style != ex_style:
        _SetWindowLong(h, GWL_EXSTYLE, new_style)
        user32.SetWindowPos(
            h,
            HWND_TOPMOST,
            0,
            0,
            0,
            0,
            SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE | SWP_FRAMECHANGED,
        )


def set_window_physical_position(
    hwnd: int,
    phys_x: int,
    phys_y: int,
    no_activate: bool = True,
) -> None:
    """Move a top-level HWND to exact physical virtual-desktop coordinates."""
    if not hwnd:
        return
    flags = SWP_NOSIZE
    if no_activate:
        flags |= SWP_NOACTIVATE
    user32.SetWindowPos(
        ctypes.c_void_p(int(hwnd)),
        HWND_TOPMOST,
        int(phys_x),
        int(phys_y),
        0,
        0,
        flags,
    )


def apply_win11_window_style(
    hwnd: int, *, dark: bool = True, border_rgb: tuple[int, int, int] | None = None,
) -> None:
    """Set native caption appearance, rounded corners and an optional COLORREF border."""
    if not hwnd or dwmapi is None:
        return
    h = ctypes.c_void_p(int(hwnd))
    try:
        mode = wintypes.DWORD(int(dark))
        dwmapi.DwmSetWindowAttribute(
            h, DWMWA_USE_IMMERSIVE_DARK_MODE, ctypes.byref(mode), ctypes.sizeof(mode)
        )
    except Exception:
        pass
    try:
        pref = wintypes.DWORD(DWMWCP_ROUND)
        dwmapi.DwmSetWindowAttribute(
            h, DWMWA_WINDOW_CORNER_PREFERENCE, ctypes.byref(pref), ctypes.sizeof(pref)
        )
    except Exception:
        pass
    if border_rgb is not None:
        try:
            r, g, b = border_rgb
            colorref = wintypes.DWORD((b << 16) | (g << 8) | r)
            dwmapi.DwmSetWindowAttribute(
                h, DWMWA_BORDER_COLOR, ctypes.byref(colorref), ctypes.sizeof(colorref)
            )
        except Exception:
            pass


def apply_win11_dark_rounded(hwnd: int, border_rgb: tuple[int, int, int] | None = None) -> None:
    """Compatibility wrapper for windows that still use a fixed dark palette."""
    apply_win11_window_style(hwnd, dark=True, border_rgb=border_rgb)
