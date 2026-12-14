"""Dedicated Win32 input hook thread, RegisterHotKey manager, IME guard, and SendInput helpers."""

from __future__ import annotations

import ctypes
import logging
import math
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass

from global_rewriter.i18n import Message

logger = logging.getLogger("global_rewriter.input")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32
imm32 = getattr(ctypes.windll, "imm32", None)

# Hook & Message constants
WH_KEYBOARD_LL = 13
WH_MOUSE_LL = 14

WM_DESTROY = 0x0002
WM_QUIT = 0x0012
WM_NCHITTEST = 0x0084
WM_KEYDOWN = 0x0100
WM_KEYUP = 0x0101
WM_SYSKEYDOWN = 0x0104
WM_SYSKEYUP = 0x0105
WM_MOUSEMOVE = 0x0200
WM_LBUTTONDOWN = 0x0201
WM_LBUTTONUP = 0x0202
WM_RBUTTONDOWN = 0x0204
WM_MBUTTONDOWN = 0x0207
WM_MOUSEWHEEL = 0x020A
WM_MOUSEHWHEEL = 0x020E
WM_IME_CONTROL = 0x0283
WM_HOTKEY = 0x0312
WM_APP = 0x8000
WM_APP_RELOAD_HOTKEYS = WM_APP + 1
WM_APP_STOP = WM_APP + 2

HTCLIENT = 1
SM_CXDOUBLECLK = 36
SM_CYDOUBLECLK = 37
SMTO_ABORTIFHUNG = 0x0002

# Modifiers for RegisterHotKey
MOD_ALT = 0x0001
MOD_CONTROL = 0x0002
MOD_SHIFT = 0x0004
MOD_WIN = 0x0008
MOD_NOREPEAT = 0x4000

# Virtual keys
VK_SHIFT = 0x10
VK_ESCAPE = 0x1B
VK_CONTROL = 0x11
VK_MENU = 0x12
VK_LSHIFT = 0xA0
VK_RSHIFT = 0xA1
VK_LCONTROL = 0xA2
VK_RCONTROL = 0xA3
VK_LMENU = 0xA4
VK_RMENU = 0xA5
VK_LWIN = 0x5B
VK_RWIN = 0x5C

MODIFIER_VKS: frozenset[int] = frozenset(
    {
        VK_SHIFT,
        VK_CONTROL,
        VK_MENU,
        VK_LSHIFT,
        VK_RSHIFT,
        VK_LCONTROL,
        VK_RCONTROL,
        VK_LMENU,
        VK_RMENU,
        VK_LWIN,
        VK_RWIN,
    }
)

# SendInput structures & constants
INPUT_KEYBOARD = 1
KEYEVENTF_KEYUP = 0x0002
OUR_SYNTHETIC_EXTRA_INFO = 0x47525752  # "GRWR"

# IME control commands
IMC_GETOPENSTATUS = 0x0005

# Known IME candidate/composition window class names (Win11 MS Pinyin, Sogou, Rime/Weasel, QQ, Baidu)
IME_CANDIDATE_CLASS_PATTERNS: tuple[str, ...] = (
    "microsoft.ime.uimanager.candidatewindow",
    "candidatewindow",
    "weaselpanel",
    "sogou_candidate",
    "sgpy_candidate",
    "qqpinyin_candidate",
    "baidupinyin_candidate",
    "ime_candidate",
)

# Surfaces where mouse selection should never trigger clipboard fallback
NON_TEXT_WINDOW_CLASSES: frozenset[str] = frozenset(
    {
        "shell_traywnd",
        "shell_secondarytraywnd",
        "progman",
        "workerw",
        "notifyiconoverflowwindow",
        "topLevelwindowforoverflowxamlisland",
    }
)

LRESULT = ctypes.c_ssize_t
WPARAM = ctypes.c_size_t
LPARAM = ctypes.c_ssize_t
ULONG_PTR = ctypes.c_size_t
HOOKPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_int, WPARAM, LPARAM)
WNDPROC = ctypes.WINFUNCTYPE(LRESULT, ctypes.c_void_p, wintypes.UINT, WPARAM, LPARAM)
WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, ctypes.c_void_p, LPARAM)


POINT = wintypes.POINT
RECT = wintypes.RECT


class MSLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("pt", POINT),
        ("mouseData", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KBDLLHOOKSTRUCT(ctypes.Structure):
    _fields_ = [
        ("vkCode", wintypes.DWORD),
        ("scanCode", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class MOUSEINPUT(ctypes.Structure):
    _fields_ = [
        ("dx", wintypes.LONG),
        ("dy", wintypes.LONG),
        ("mouseData", wintypes.DWORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class KEYBDINPUT(ctypes.Structure):
    _fields_ = [
        ("wVk", wintypes.WORD),
        ("wScan", wintypes.WORD),
        ("dwFlags", wintypes.DWORD),
        ("time", wintypes.DWORD),
        ("dwExtraInfo", ULONG_PTR),
    ]


class HARDWAREINPUT(ctypes.Structure):
    _fields_ = [
        ("uMsg", wintypes.DWORD),
        ("wParamL", wintypes.WORD),
        ("wParamH", wintypes.WORD),
    ]


class _INPUT_UNION(ctypes.Union):
    _fields_ = [
        ("mi", MOUSEINPUT),
        ("ki", KEYBDINPUT),
        ("hi", HARDWAREINPUT),
    ]


class INPUT(ctypes.Structure):
    _fields_ = [
        ("type", wintypes.DWORD),
        ("union", _INPUT_UNION),
    ]


class MSG(ctypes.Structure):
    _fields_ = [
        ("hwnd", ctypes.c_void_p),
        ("message", wintypes.UINT),
        ("wParam", WPARAM),
        ("lParam", LPARAM),
        ("time", wintypes.DWORD),
        ("pt", POINT),
    ]


class WNDCLASSEXW(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.UINT),
        ("style", wintypes.UINT),
        ("lpfnWndProc", WNDPROC),
        ("cbClsExtra", ctypes.c_int),
        ("cbWndExtra", ctypes.c_int),
        ("hInstance", ctypes.c_void_p),
        ("hIcon", ctypes.c_void_p),
        ("hCursor", ctypes.c_void_p),
        ("hbrBackground", ctypes.c_void_p),
        ("lpszMenuName", wintypes.LPCWSTR),
        ("lpszClassName", wintypes.LPCWSTR),
        ("hIconSm", ctypes.c_void_p),
    ]


# Explicit Win32 signatures
user32.SetWindowsHookExW.argtypes = [ctypes.c_int, HOOKPROC, ctypes.c_void_p, wintypes.DWORD]
user32.SetWindowsHookExW.restype = ctypes.c_void_p

user32.UnhookWindowsHookEx.argtypes = [ctypes.c_void_p]
user32.UnhookWindowsHookEx.restype = wintypes.BOOL

user32.CallNextHookEx.argtypes = [ctypes.c_void_p, ctypes.c_int, WPARAM, LPARAM]
user32.CallNextHookEx.restype = LRESULT

user32.GetMessageW.argtypes = [ctypes.POINTER(MSG), ctypes.c_void_p, wintypes.UINT, wintypes.UINT]
user32.GetMessageW.restype = ctypes.c_int

user32.TranslateMessage.argtypes = [ctypes.POINTER(MSG)]
user32.TranslateMessage.restype = wintypes.BOOL

user32.DispatchMessageW.argtypes = [ctypes.POINTER(MSG)]
user32.DispatchMessageW.restype = LRESULT

user32.PostMessageW.argtypes = [ctypes.c_void_p, wintypes.UINT, WPARAM, LPARAM]
user32.PostMessageW.restype = wintypes.BOOL

user32.DefWindowProcW.argtypes = [ctypes.c_void_p, wintypes.UINT, WPARAM, LPARAM]
user32.DefWindowProcW.restype = LRESULT

user32.RegisterClassExW.argtypes = [ctypes.POINTER(WNDCLASSEXW)]
user32.RegisterClassExW.restype = wintypes.ATOM

user32.CreateWindowExW.argtypes = [
    wintypes.DWORD,
    wintypes.LPCWSTR,
    wintypes.LPCWSTR,
    wintypes.DWORD,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_int,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
    ctypes.c_void_p,
]
user32.CreateWindowExW.restype = ctypes.c_void_p

user32.DestroyWindow.argtypes = [ctypes.c_void_p]
user32.DestroyWindow.restype = wintypes.BOOL

user32.RegisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int, wintypes.UINT, wintypes.UINT]
user32.RegisterHotKey.restype = wintypes.BOOL

user32.UnregisterHotKey.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.UnregisterHotKey.restype = wintypes.BOOL

user32.GetAsyncKeyState.argtypes = [ctypes.c_int]
user32.GetAsyncKeyState.restype = ctypes.c_short

user32.GetDoubleClickTime.argtypes = []
user32.GetDoubleClickTime.restype = wintypes.UINT

user32.GetSystemMetrics.argtypes = [ctypes.c_int]
user32.GetSystemMetrics.restype = ctypes.c_int

user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = ctypes.c_void_p

user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL

user32.WindowFromPoint.argtypes = [POINT]
user32.WindowFromPoint.restype = ctypes.c_void_p

user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.IsWindowVisible.argtypes = [ctypes.c_void_p]
user32.IsWindowVisible.restype = wintypes.BOOL

user32.EnumWindows.argtypes = [WNDENUMPROC, LPARAM]
user32.EnumWindows.restype = wintypes.BOOL

user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
user32.SendInput.restype = wintypes.UINT

user32.SetForegroundWindow.argtypes = [ctypes.c_void_p]
user32.SetForegroundWindow.restype = wintypes.BOOL

user32.ShowWindow.argtypes = [ctypes.c_void_p, ctypes.c_int]
user32.ShowWindow.restype = wintypes.BOOL

user32.IsIconic.argtypes = [ctypes.c_void_p]
user32.IsIconic.restype = wintypes.BOOL

user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
user32.GetCursorPos.restype = wintypes.BOOL

user32.SendMessageTimeoutW.argtypes = [
    ctypes.c_void_p,
    wintypes.UINT,
    WPARAM,
    LPARAM,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ULONG_PTR),
]
user32.SendMessageTimeoutW.restype = LRESULT

kernel32.GetModuleHandleW.argtypes = [wintypes.LPCWSTR]
kernel32.GetModuleHandleW.restype = ctypes.c_void_p

kernel32.GetLastError.argtypes = []
kernel32.GetLastError.restype = wintypes.DWORD

if imm32 is not None:
    imm32.ImmGetDefaultIMEWnd.argtypes = [ctypes.c_void_p]
    imm32.ImmGetDefaultIMEWnd.restype = ctypes.c_void_p


# --- Hotkey Parsing ---

_SPECIAL_VKS: dict[str, int] = {
    "space": 0x20,
    "tab": 0x09,
    "enter": 0x0D,
    "return": 0x0D,
    "esc": 0x1B,
    "escape": 0x1B,
    "backspace": 0x08,
    "delete": 0x2E,
    "del": 0x2E,
    "insert": 0x2D,
    "ins": 0x2D,
    "home": 0x24,
    "end": 0x23,
    "pageup": 0x21,
    "pagedown": 0x22,
    "up": 0x26,
    "down": 0x28,
    "left": 0x25,
    "right": 0x27,
    "`": 0xC0,
    "~": 0xC0,
    "-": 0xBD,
    "=": 0xBB,
    "[": 0xDB,
    "]": 0xDD,
    "\\": 0xDC,
    ";": 0xBA,
    "'": 0xDE,
    ",": 0xBC,
    ".": 0xBE,
    "/": 0xBF,
}
for _i in range(1, 25):
    _SPECIAL_VKS[f"f{_i}"] = 0x70 + (_i - 1)


@dataclass(frozen=True)
class ParsedHotkey:
    raw: str
    modifiers: int
    vk: int


def parse_hotkey(hotkey_str: str) -> ParsedHotkey:
    """Parse a human-readable hotkey like 'Ctrl+Alt+E' into Win32 (modifiers, vk)."""
    if not hotkey_str or not isinstance(hotkey_str, str):
        raise ValueError(Message("shortcut_empty"))
    parts = [p.strip().lower() for p in hotkey_str.split("+") if p.strip()]
    if not parts:
        raise ValueError(Message("shortcut_invalid", shortcut=hotkey_str))

    modifiers = 0
    key_tokens: list[str] = []
    for token in parts:
        if token in ("ctrl", "control"):
            modifiers |= MOD_CONTROL
        elif token in ("alt", "menu"):
            modifiers |= MOD_ALT
        elif token == "shift":
            modifiers |= MOD_SHIFT
        elif token in ("win", "windows", "meta", "super"):
            modifiers |= MOD_WIN
        else:
            key_tokens.append(token)

    if len(key_tokens) != 1:
        raise ValueError(Message("shortcut_main", shortcut=hotkey_str))
    if modifiers == 0:
        raise ValueError(Message("shortcut_modifier", shortcut=hotkey_str))

    key = key_tokens[0]
    if len(key) == 1 and ("a" <= key <= "z" or "0" <= key <= "9"):
        vk = ord(key.upper())
    elif key in _SPECIAL_VKS:
        vk = _SPECIAL_VKS[key]
    else:
        raise ValueError(Message("shortcut_key", key=key, shortcut=hotkey_str))

    return ParsedHotkey(raw=hotkey_str.strip(), modifiers=modifiers, vk=vk)


# --- IME Composition Guard ---

def is_ime_composing() -> bool:
    """Return True if a Chinese/CJK IME candidate/composition box is currently visible."""
    found_candidate = False

    def _enum_cb(hwnd, _lparam):
        nonlocal found_candidate
        if not user32.IsWindowVisible(hwnd):
            return True
        buf = ctypes.create_unicode_buffer(256)
        length = user32.GetClassNameW(hwnd, buf, 256)
        if length <= 0:
            return True
        cls_lower = buf.value.lower()
        for pat in IME_CANDIDATE_CLASS_PATTERNS:
            if pat in cls_lower:
                rect = RECT()
                if user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                    if (rect.right - rect.left) > 10 and (rect.bottom - rect.top) > 10:
                        found_candidate = True
                        return False
        return True

    try:
        cb = WNDENUMPROC(_enum_cb)
        user32.EnumWindows(cb, 0)
    except Exception:
        pass
    return found_candidate


# --- Synthetic Input Helpers ---

def _make_key_input(vk: int, key_up: bool = False) -> INPUT:
    inp = INPUT()
    inp.type = INPUT_KEYBOARD
    inp.union.ki.wVk = vk
    inp.union.ki.wScan = 0
    inp.union.ki.dwFlags = KEYEVENTF_KEYUP if key_up else 0
    inp.union.ki.time = 0
    inp.union.ki.dwExtraInfo = OUR_SYNTHETIC_EXTRA_INFO
    return inp


def _send_inputs(inputs: list[INPUT]) -> None:
    if not inputs:
        return
    arr = (INPUT * len(inputs))(*inputs)
    user32.SendInput(len(inputs), arr, ctypes.sizeof(INPUT))


def wait_and_release_interfering_modifiers(max_wait_ms: int = 240) -> None:
    """Wait briefly for user to release Alt/Shift/Win, then synthesize key-up if still held."""
    interfering = (VK_LMENU, VK_RMENU, VK_LSHIFT, VK_RSHIFT, VK_LWIN, VK_RWIN)
    deadline = time.perf_counter() + (max_wait_ms / 1000.0)
    while time.perf_counter() < deadline:
        if not any(user32.GetAsyncKeyState(vk) & 0x8000 for vk in interfering):
            return
        time.sleep(0.015)

    # User is still holding Alt/Shift; send clean key-up so Ctrl+C isn't interpreted as Ctrl+Alt+C.
    ups: list[INPUT] = []
    for vk in interfering:
        if user32.GetAsyncKeyState(vk) & 0x8000:
            ups.append(_make_key_input(vk, key_up=True))
    if ups:
        _send_inputs(ups)
        time.sleep(0.015)


def send_ctrl_combo(vk: int) -> None:
    """Safely send Ctrl+<vk> without stuck modifiers."""
    wait_and_release_interfering_modifiers()
    ctrl_already_down = bool(
        (user32.GetAsyncKeyState(VK_LCONTROL) & 0x8000)
        or (user32.GetAsyncKeyState(VK_RCONTROL) & 0x8000)
    )
    seq: list[INPUT] = []
    if not ctrl_already_down:
        seq.append(_make_key_input(VK_LCONTROL, key_up=False))
    seq.append(_make_key_input(vk, key_up=False))
    seq.append(_make_key_input(vk, key_up=True))
    if not ctrl_already_down:
        seq.append(_make_key_input(VK_LCONTROL, key_up=True))
    _send_inputs(seq)


def send_ctrl_c() -> None:
    send_ctrl_combo(ord("C"))


def send_ctrl_v() -> None:
    send_ctrl_combo(ord("V"))


def send_ctrl_z() -> None:
    send_ctrl_combo(ord("Z"))


def get_cursor_physical_pos() -> tuple[int, int]:
    pt = POINT()
    if user32.GetCursorPos(ctypes.byref(pt)):
        return int(pt.x), int(pt.y)
    return 0, 0


def restore_foreground_window(hwnd: int) -> bool:
    """Restore focus to target top-level window."""
    if not hwnd:
        return False
    h = ctypes.c_void_p(int(hwnd))
    if user32.IsIconic(h):
        user32.ShowWindow(h, 9)  # SW_RESTORE
    return bool(user32.SetForegroundWindow(h))


def is_point_on_own_process_window(phys_x: int, phys_y: int, own_pid: int) -> bool:
    """Thread-safe pure Win32 hit-test checking if screen point lies on any window of own_pid.

    Automatically covers floating icon, popup window, open QComboBox dropdowns, and dialogs
    without touching Qt widgets from the low-level mouse hook thread.
    """
    hwnd = user32.WindowFromPoint(POINT(int(phys_x), int(phys_y)))
    if not hwnd:
        return False
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value) == own_pid


def is_point_on_non_text_surface(phys_x: int, phys_y: int) -> bool:
    """Return True if point lies on desktop, taskbar, or notification overflow."""
    hwnd = user32.WindowFromPoint(POINT(int(phys_x), int(phys_y)))
    if not hwnd:
        return True
    buf = ctypes.create_unicode_buffer(256)
    length = user32.GetClassNameW(hwnd, buf, 256)
    cls = buf.value.lower() if length > 0 else ""
    return cls in NON_TEXT_WINDOW_CLASSES


# --- Dedicated Hook & Hotkey Thread ---

@dataclass(frozen=True)
class SelectionGestureEvent:
    phys_x: int
    phys_y: int
    gesture: str  # "drag" | "double_click" | "shift_click"
    alt_held: bool
    down_phys_x: int = 0
    down_phys_y: int = 0


class InputHookService:
    """Dedicated Win32 thread running WH_MOUSE_LL, WH_KEYBOARD_LL, and RegisterHotKey."""

    def __init__(
        self,
        on_selection_gesture: Callable[[SelectionGestureEvent], None],
        on_dismiss: Callable[[str], None],
        on_hotkey: Callable[[str], None],
        is_point_in_own_ui: Callable[[int, int], bool],
        on_popup_outside_click: Callable[[], None] | None = None,
    ) -> None:
        self._on_selection_gesture = on_selection_gesture
        self._on_dismiss = on_dismiss
        self._on_hotkey = on_hotkey
        self._is_point_in_own_ui = is_point_in_own_ui
        self._on_popup_outside_click = on_popup_outside_click

        self._thread: threading.Thread | None = None
        self._ready_event = threading.Event()
        self._msg_hwnd: int = 0

        self._mouse_hook = None
        self._kbd_hook = None
        self._mouse_proc_ref = None
        self._kbd_proc_ref = None
        self._wnd_proc_ref = None

        # Atomic-ish flags read inside hook callbacks (zero lock contention!)
        self.selection_enabled: bool = True
        self.icon_visible: bool = False
        self.ocr_active = False
        self.popup_visible: bool = False
        self.paused: bool = False

        # Mouse gesture tracking state (only accessed on hook thread)
        self._down_pos: tuple[int, int] | None = None
        self._down_fg_hwnd: int = 0
        self._down_fg_rect: tuple[int, int, int, int] | None = None
        self._down_in_client: bool = True
        self._last_up_time_ms: int = 0
        self._last_up_pos: tuple[int, int] = (0, 0)

        # Hotkey registration state
        self._hotkey_lock = threading.Lock()
        self._desired_hotkeys: dict[str, str] = {}
        self._id_to_action: dict[int, str] = {}
        self._last_conflicts: list[str] = []
        self._reload_done_event = threading.Event()

    def start(self, hotkeys: dict[str, str]) -> list[str]:
        """Start hook thread and register initial hotkeys. Returns list of conflict messages."""
        with self._hotkey_lock:
            self._desired_hotkeys = dict(hotkeys)
        self._ready_event.clear()
        self._thread = threading.Thread(
            target=self._run_loop, name="GlobalRewriter-InputHooks", daemon=True
        )
        self._thread.start()
        self._ready_event.wait(timeout=3.0)
        with self._hotkey_lock:
            return list(self._last_conflicts)

    def reload_hotkeys(self, hotkeys: dict[str, str]) -> list[str]:
        """Dynamically re-register hotkeys on the hook thread. Returns conflict messages."""
        with self._hotkey_lock:
            self._desired_hotkeys = dict(hotkeys)
            self._reload_done_event.clear()
        if self._msg_hwnd:
            user32.PostMessageW(
                ctypes.c_void_p(self._msg_hwnd), WM_APP_RELOAD_HOTKEYS, 0, 0
            )
            self._reload_done_event.wait(timeout=2.0)
        with self._hotkey_lock:
            return list(self._last_conflicts)

    def stop(self) -> None:
        if self._msg_hwnd:
            user32.PostMessageW(ctypes.c_void_p(self._msg_hwnd), WM_APP_STOP, 0, 0)
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2.0)
        self._thread = None

    @staticmethod
    def _get_rect_tuple(hwnd: int) -> tuple[int, int, int, int] | None:
        if not hwnd:
            return None
        r = RECT()
        if user32.GetWindowRect(ctypes.c_void_p(hwnd), ctypes.byref(r)):
            return (int(r.left), int(r.top), int(r.right), int(r.bottom))
        return None

    def _mouse_proc(self, nCode: int, wParam: int, lParam: int) -> int:
        if nCode >= 0 and lParam:
            try:
                info = ctypes.cast(lParam, ctypes.POINTER(MSLLHOOKSTRUCT)).contents
                if info.dwExtraInfo == OUR_SYNTHETIC_EXTRA_INFO:
                    return user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

                x, y = int(info.pt.x), int(info.pt.y)

                if wParam in (WM_MOUSEWHEEL, WM_MOUSEHWHEEL):
                    if self.icon_visible:
                        self._on_dismiss("scroll")
                elif wParam in (WM_RBUTTONDOWN, WM_MBUTTONDOWN):
                    in_own = self._is_point_in_own_ui(x, y)
                    if not in_own:
                        if self.icon_visible:
                            self._on_dismiss("mouse_click")
                        if self.popup_visible and self._on_popup_outside_click is not None:
                            self._on_popup_outside_click()
                elif wParam == WM_LBUTTONDOWN:
                    in_own = self._is_point_in_own_ui(x, y)
                    if not in_own:
                        if self.icon_visible:
                            self._on_dismiss("mouse_click")
                        if self.popup_visible and self._on_popup_outside_click is not None:
                            self._on_popup_outside_click()
                    if self.selection_enabled and not self.paused and not in_own:
                        self._down_pos = (x, y)
                        fg = int(user32.GetForegroundWindow() or 0)
                        self._down_fg_hwnd = fg
                        self._down_fg_rect = self._get_rect_tuple(fg)
                        self._down_in_client = True
                    elif in_own:
                        self._down_pos = None
                elif wParam == WM_LBUTTONUP:
                    if (
                        self.selection_enabled
                        and not self.paused
                        and self._down_pos is not None
                    ):
                        down_x, down_y = self._down_pos
                        dx = x - down_x
                        dy = y - down_y
                        dist = math.hypot(dx, dy)
                        self._down_pos = None

                        if not self._is_point_in_own_ui(x, y):
                            # Reject drags that moved or resized the foreground window!
                            fg_now = int(user32.GetForegroundWindow() or 0)
                            rect_now = self._get_rect_tuple(fg_now)
                            window_moved = (
                                self._down_fg_hwnd == fg_now
                                and self._down_fg_rect is not None
                                and rect_now is not None
                                and rect_now != self._down_fg_rect
                            )

                            now_ms = int(info.time)
                            dbl_time = int(user32.GetDoubleClickTime() or 500)
                            dbl_dx = max(4, int(user32.GetSystemMetrics(SM_CXDOUBLECLK) or 4))
                            dbl_dy = max(4, int(user32.GetSystemMetrics(SM_CYDOUBLECLK) or 4))

                            is_dbl = (
                                (now_ms - self._last_up_time_ms) <= dbl_time
                                and abs(x - self._last_up_pos[0]) <= dbl_dx
                                and abs(y - self._last_up_pos[1]) <= dbl_dy
                            )
                            shift_held = bool(user32.GetAsyncKeyState(VK_SHIFT) & 0x8000)
                            alt_held = bool(user32.GetAsyncKeyState(VK_MENU) & 0x8000)

                            self._last_up_time_ms = now_ms
                            self._last_up_pos = (x, y)

                            gesture: str | None = None
                            if not window_moved:
                                if dist >= 6.0:
                                    gesture = "drag"
                                elif is_dbl:
                                    gesture = "double_click"
                                elif shift_held:
                                    gesture = "shift_click"

                            if gesture is not None:
                                self._on_selection_gesture(
                                    SelectionGestureEvent(
                                        phys_x=x,
                                        phys_y=y,
                                        gesture=gesture,
                                        alt_held=alt_held,
                                        down_phys_x=down_x,
                                        down_phys_y=down_y,
                                    )
                                )
            except Exception:
                pass
        return user32.CallNextHookEx(self._mouse_hook, nCode, wParam, lParam)

    def _kbd_proc(self, nCode: int, wParam: int, lParam: int) -> int:
        if nCode >= 0 and (self.icon_visible or self.ocr_active) and wParam in (WM_KEYDOWN, WM_SYSKEYDOWN) and lParam:
            try:
                info = ctypes.cast(lParam, ctypes.POINTER(KBDLLHOOKSTRUCT)).contents
                if info.dwExtraInfo != OUR_SYNTHETIC_EXTRA_INFO:
                    vk = int(info.vkCode)
                    # Don't dismiss on bare Alt/Shift press used to trigger selection.
                    if self.ocr_active and vk == VK_ESCAPE:
                        self._on_dismiss("ocr_cancel")
                    elif self.icon_visible and vk not in (VK_MENU, VK_LMENU, VK_RMENU, VK_SHIFT, VK_LSHIFT, VK_RSHIFT):
                        self._on_dismiss("key")
            except Exception:
                pass
        return user32.CallNextHookEx(self._kbd_hook, nCode, wParam, lParam)

    def _register_all_hotkeys(self) -> None:
        hwnd_ptr = ctypes.c_void_p(self._msg_hwnd)
        # Unregister old hotkeys first
        for hk_id in list(self._id_to_action.keys()):
            user32.UnregisterHotKey(hwnd_ptr, hk_id)
        self._id_to_action.clear()

        conflicts: list[str] = []
        seen_combos: dict[tuple[int, int], str] = {}

        with self._hotkey_lock:
            desired = dict(self._desired_hotkeys)

        next_id = 100
        for action, combo_str in desired.items():
            try:
                parsed = parse_hotkey(combo_str)
            except ValueError as exc:
                conflicts.append(Message("shortcut_config", action=action, error=exc.args[0]))
                continue

            combo_key = (parsed.modifiers, parsed.vk)
            if combo_key in seen_combos:
                conflicts.append(
                    Message("shortcut_duplicate", shortcut=parsed.raw, first=seen_combos[combo_key], second=action)
                )
                continue
            seen_combos[combo_key] = action

            ok = user32.RegisterHotKey(
                hwnd_ptr, next_id, parsed.modifiers | MOD_NOREPEAT, parsed.vk
            )
            if ok:
                self._id_to_action[next_id] = action
                next_id += 1
            else:
                err_code = int(kernel32.GetLastError())
                if err_code == 1409:
                    conflicts.append(Message("shortcut_taken", shortcut=parsed.raw))
                else:
                    conflicts.append(Message("shortcut_fail", shortcut=parsed.raw, code=err_code))

        with self._hotkey_lock:
            self._last_conflicts = conflicts
            self._reload_done_event.set()

    def _wnd_proc(self, hwnd, msg, wParam, lParam) -> int:
        if msg == WM_HOTKEY:
            action = self._id_to_action.get(int(wParam))
            if action and not self.paused:
                try:
                    self._on_hotkey(action)
                except Exception:
                    pass
            return 0
        if msg == WM_APP_RELOAD_HOTKEYS:
            self._register_all_hotkeys()
            return 0
        if msg == WM_APP_STOP:
            user32.DestroyWindow(ctypes.c_void_p(hwnd))
            return 0
        if msg == WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wParam, lParam)

    def _run_loop(self) -> None:
        hinst = kernel32.GetModuleHandleW(None)
        class_name = f"GlobalRewriterMsgWnd_{id(self)}"
        self._wnd_proc_ref = WNDPROC(self._wnd_proc)

        wc = WNDCLASSEXW()
        wc.cbSize = ctypes.sizeof(WNDCLASSEXW)
        wc.lpfnWndProc = self._wnd_proc_ref
        wc.hInstance = hinst
        wc.lpszClassName = class_name
        user32.RegisterClassExW(ctypes.byref(wc))

        HWND_MESSAGE = ctypes.c_void_p(-3)
        hwnd = user32.CreateWindowExW(
            0, class_name, "GlobalRewriterHotkeys", 0, 0, 0, 0, 0, HWND_MESSAGE, None, hinst, None
        )
        self._msg_hwnd = int(hwnd) if hwnd else 0

        self._register_all_hotkeys()

        self._mouse_proc_ref = HOOKPROC(self._mouse_proc)
        self._kbd_proc_ref = HOOKPROC(self._kbd_proc)
        self._mouse_hook = user32.SetWindowsHookExW(WH_MOUSE_LL, self._mouse_proc_ref, None, 0)
        self._kbd_hook = user32.SetWindowsHookExW(WH_KEYBOARD_LL, self._kbd_proc_ref, None, 0)

        if not self._mouse_hook:
            logger.error("Failed to install WH_MOUSE_LL hook (err=%d)", kernel32.GetLastError())
        if not self._kbd_hook:
            logger.error("Failed to install WH_KEYBOARD_LL hook (err=%d)", kernel32.GetLastError())

        self._ready_event.set()

        msg = MSG()
        while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) > 0:
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))

        # Clean teardown
        if self._mouse_hook:
            user32.UnhookWindowsHookEx(self._mouse_hook)
            self._mouse_hook = None
        if self._kbd_hook:
            user32.UnhookWindowsHookEx(self._kbd_hook)
            self._kbd_hook = None
        if self._msg_hwnd:
            hwnd_ptr = ctypes.c_void_p(self._msg_hwnd)
            for hk_id in list(self._id_to_action.keys()):
                user32.UnregisterHotKey(hwnd_ptr, hk_id)
            self._id_to_action.clear()
            self._msg_hwnd = 0
