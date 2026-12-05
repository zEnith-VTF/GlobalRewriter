"""Windows UI Automation worker for zero-clipboard selection, editability, and password checks."""

from __future__ import annotations

import ctypes
import logging
import os
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FuturesTimeoutError
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path

from global_rewriter import APP_NAME

logger = logging.getLogger("global_rewriter.uia")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

# UIA constants
UIA_ValuePatternId = 10002
UIA_TextPatternId = 10014
UIA_TextPattern2Id = 10024
UIA_TextEditPatternId = 10032
UIA_IsReadOnlyAttributeId = 40015

UIA_EditControlTypeId = 50004
UIA_DocumentControlTypeId = 50030
UIA_TextControlTypeId = 50020
UIA_HyperlinkControlTypeId = 50005
UIA_ListItemControlTypeId = 50007
UIA_DataItemControlTypeId = 50029

TextUnit_Character = 0
TextPatternRangeEndpoint_Start = 0
TextPatternRangeEndpoint_End = 1

# Win32 constants
GA_ROOT = 2
GWL_STYLE = -16
ES_READONLY = 0x0800
EM_GETPASSWORDCHAR = 0x00D2
SMTO_ABORTIFHUNG = 0x0002
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

BROWSER_PROCESSES: frozenset[str] = frozenset(
    {
        "chrome.exe",
        "msedge.exe",
        "firefox.exe",
        "brave.exe",
        "opera.exe",
        "vivaldi.exe",
        "arc.exe",
    }
)


RECT = wintypes.RECT
POINT = wintypes.POINT


class GUITHREADINFO(ctypes.Structure):
    _fields_ = [
        ("cbSize", wintypes.DWORD),
        ("flags", wintypes.DWORD),
        ("hwndActive", ctypes.c_void_p),
        ("hwndFocus", ctypes.c_void_p),
        ("hwndCapture", ctypes.c_void_p),
        ("hwndMenuOwner", ctypes.c_void_p),
        ("hwndMoveSize", ctypes.c_void_p),
        ("hwndCaret", ctypes.c_void_p),
        ("rcCaret", RECT),
    ]


user32.GetForegroundWindow.argtypes = []
user32.GetForegroundWindow.restype = ctypes.c_void_p

user32.GetAncestor.argtypes = [ctypes.c_void_p, wintypes.UINT]
user32.GetAncestor.restype = ctypes.c_void_p

user32.GetWindowThreadProcessId.argtypes = [ctypes.c_void_p, ctypes.POINTER(wintypes.DWORD)]
user32.GetWindowThreadProcessId.restype = wintypes.DWORD

user32.GetGUIThreadInfo.argtypes = [wintypes.DWORD, ctypes.POINTER(GUITHREADINFO)]
user32.GetGUIThreadInfo.restype = wintypes.BOOL

user32.GetClassNameW.argtypes = [ctypes.c_void_p, wintypes.LPWSTR, ctypes.c_int]
user32.GetClassNameW.restype = ctypes.c_int

user32.GetWindowRect.argtypes = [ctypes.c_void_p, ctypes.POINTER(RECT)]
user32.GetWindowRect.restype = wintypes.BOOL

user32.WindowFromPoint.argtypes = [POINT]
user32.WindowFromPoint.restype = ctypes.c_void_p

user32.SendMessageTimeoutW.argtypes = [
    ctypes.c_void_p,
    wintypes.UINT,
    ctypes.c_size_t,
    ctypes.c_ssize_t,
    wintypes.UINT,
    wintypes.UINT,
    ctypes.POINTER(ctypes.c_size_t),
]
user32.SendMessageTimeoutW.restype = ctypes.c_ssize_t

_is_64bit = ctypes.sizeof(ctypes.c_void_p) == 8
_GetWindowLong = user32.GetWindowLongPtrW if _is_64bit else user32.GetWindowLongW
_GetWindowLong.argtypes = [ctypes.c_void_p, ctypes.c_int]
_GetWindowLong.restype = ctypes.c_ssize_t

kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
kernel32.OpenProcess.restype = ctypes.c_void_p

kernel32.CloseHandle.argtypes = [ctypes.c_void_p]
kernel32.CloseHandle.restype = wintypes.BOOL

kernel32.QueryFullProcessImageNameW.argtypes = [
    ctypes.c_void_p,
    wintypes.DWORD,
    wintypes.LPWSTR,
    ctypes.POINTER(wintypes.DWORD),
]
kernel32.QueryFullProcessImageNameW.restype = wintypes.BOOL


@dataclass(frozen=True)
class SelectionProbe:
    text: str | None
    source_hwnd: int
    root_hwnd: int
    process_name: str
    pid: int
    is_password: bool
    is_editable: bool
    via_uia: bool
    selection_rect: tuple[int, int, int, int] | None = None  # (left, top, right, bottom) of last selected line


def get_window_pid(hwnd: int) -> int:
    if not hwnd:
        return 0
    pid = wintypes.DWORD(0)
    user32.GetWindowThreadProcessId(ctypes.c_void_p(int(hwnd)), ctypes.byref(pid))
    return int(pid.value)


def get_process_name_from_pid(pid: int) -> str:
    if not pid:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(512)
        buf = ctypes.create_unicode_buffer(512)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return os.path.basename(buf.value).lower()
        return ""
    finally:
        kernel32.CloseHandle(handle)


def get_root_hwnd(hwnd: int) -> int:
    if not hwnd:
        return 0
    root = user32.GetAncestor(ctypes.c_void_p(int(hwnd)), GA_ROOT)
    return int(root) if root else int(hwnd)


def get_window_class_name(hwnd: int) -> str:
    if not hwnd:
        return ""
    buf = ctypes.create_unicode_buffer(256)
    length = user32.GetClassNameW(ctypes.c_void_p(int(hwnd)), buf, 256)
    return buf.value if length > 0 else ""


def _get_gui_thread_info(hwnd: int) -> GUITHREADINFO | None:
    if not hwnd:
        return None
    pid = wintypes.DWORD(0)
    tid = user32.GetWindowThreadProcessId(ctypes.c_void_p(int(hwnd)), ctypes.byref(pid))
    if not tid:
        return None
    info = GUITHREADINFO()
    info.cbSize = ctypes.sizeof(GUITHREADINFO)
    if user32.GetGUIThreadInfo(tid, ctypes.byref(info)):
        return info
    return None


def _is_win32_password_edit(hwnd: int) -> bool:
    if not hwnd:
        return False
    res = ctypes.c_size_t(0)
    ok = user32.SendMessageTimeoutW(
        ctypes.c_void_p(int(hwnd)),
        EM_GETPASSWORDCHAR,
        0,
        0,
        SMTO_ABORTIFHUNG,
        80,
        ctypes.byref(res),
    )
    return bool(ok and res.value != 0)


def _win32_edit_readonly_state(hwnd: int) -> bool | None:
    """Return True if Win32 Edit is read-only, False if editable, None if not Win32 Edit."""
    if not hwnd:
        return None
    cls = get_window_class_name(hwnd).lower()
    if "edit" in cls:
        style = _GetWindowLong(ctypes.c_void_p(int(hwnd)), GWL_STYLE)
        return bool(style & ES_READONLY)
    return None


def _normalize_newlines(text: str) -> str:
    return text.replace("\r\n", "\n").replace("\r", "\n")


class UIAutomationWorker:
    """Isolated COM worker thread wrapping Windows IUIAutomation safely."""

    def __init__(self) -> None:
        self._executor = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix="GlobalRewriter-UIA"
        )
        self._uia = None
        self._uia_mod = None
        self._com_initialized = False

    def _ensure_uia_on_worker(self):
        if self._uia is not None:
            return self._uia, self._uia_mod

        import comtypes
        import comtypes.client

        if not self._com_initialized:
            try:
                comtypes.CoInitializeEx(comtypes.COINIT_MULTITHREADED)
                self._com_initialized = True
            except OSError as exc:
                # RPC_E_CHANGED_MODE (-2147417850): comtypes.__init__ already initialized STA on this thread.
                if getattr(exc, "winerror", None) == -2147417850:
                    self._com_initialized = True
                else:
                    raise

        # Ensure writable gen_dir for PyInstaller frozen executables.
        local_appdata = os.environ.get("LOCALAPPDATA") or os.environ.get("TEMP") or "."
        gen_dir = Path(local_appdata) / APP_NAME / "comtypes_gen"
        gen_dir.mkdir(parents=True, exist_ok=True)
        comtypes.client.gen_dir = str(gen_dir)

        uia_mod = comtypes.client.GetModule("UIAutomationCore.dll")
        uia = comtypes.client.CreateObject(
            "{FF48DBA4-60EF-4201-AA87-54103EEF594E}",
            interface=uia_mod.IUIAutomation,
        )
        self._uia = uia
        self._uia_mod = uia_mod
        return uia, uia_mod

    def shutdown(self) -> None:
        def _cleanup():
            self._uia = None
            if self._com_initialized:
                try:
                    import comtypes

                    comtypes.CoUninitialize()
                except Exception:
                    pass
                self._com_initialized = False

        try:
            self._executor.submit(_cleanup).result(timeout=1.0)
        except Exception:
            pass
        self._executor.shutdown(wait=False)

    @staticmethod
    def _extract_last_line_rect(rng, root_hwnd: int) -> tuple[int, int, int, int] | None:
        """Extract physical (left, top, right, bottom) of the last selected text line."""
        try:
            raw = rng.GetBoundingRectangles()
            if not raw or len(raw) < 4:
                return None
        except Exception:
            return None

        win_rect = RECT()
        has_win = bool(
            root_hwnd and user32.GetWindowRect(ctypes.c_void_p(int(root_hwnd)), ctypes.byref(win_rect))
        )

        valid: list[tuple[int, int, int, int]] = []
        n = (len(raw) // 4) * 4
        for i in range(0, n, 4):
            left = float(raw[i])
            top = float(raw[i + 1])
            width = float(raw[i + 2])
            height = float(raw[i + 3])
            if width <= 0.5 or height <= 0.5 or height > 400.0:
                continue
            r_left = round(left)
            r_top = round(top)
            r_right = round(left + width)
            r_bottom = round(top + height)
            if has_win:
                # Reject bogus/offscreen bounding boxes outside the active window.
                if (
                    r_right < win_rect.left - 24
                    or r_left > win_rect.right + 24
                    or r_bottom < win_rect.top - 24
                    or r_top > win_rect.bottom + 24
                ):
                    continue
            valid.append((r_left, r_top, r_right, r_bottom))

        if not valid:
            return None
        return valid[-1]

    def _extract_from_element(self, uia_mod, elem, max_chars: int, root_hwnd: int = 0):
        """Return (selected_text_or_none, range_is_readonly_or_none, last_line_rect_or_none)."""
        if elem is None:
            return None, None, None
        for pattern_id, iface in (
            (UIA_TextPatternId, uia_mod.IUIAutomationTextPattern),
            (UIA_TextPattern2Id, getattr(uia_mod, "IUIAutomationTextPattern2", None)),
        ):
            if iface is None:
                continue
            try:
                raw_pat = elem.GetCurrentPattern(pattern_id)
                if not raw_pat:
                    continue
                tp = raw_pat.QueryInterface(iface)
                ranges = tp.GetSelection()
                if not ranges or ranges.Length <= 0:
                    continue
                parts: list[str] = []
                ro_votes: list[bool] = []
                last_rect: tuple[int, int, int, int] | None = None
                total_len = 0
                for idx in range(ranges.Length):
                    rng = ranges.GetElement(idx)
                    if not rng:
                        continue
                    piece = rng.GetText(max_chars + 1 - total_len)
                    if piece:
                        parts.append(piece)
                        total_len += len(piece)
                        rect = self._extract_last_line_rect(rng, root_hwnd)
                        if rect is not None:
                            last_rect = rect
                    try:
                        ro_val = rng.GetAttributeValue(UIA_IsReadOnlyAttributeId)
                        if isinstance(ro_val, bool):
                            ro_votes.append(ro_val)
                    except Exception:
                        pass
                    if total_len > max_chars:
                        break
                joined = "".join(parts)
                if joined:
                    ro_result = (
                        any(ro_votes) if ro_votes and all(v is True for v in ro_votes)
                        else (False if (ro_votes and any(v is False for v in ro_votes)) else None)
                    )
                    return joined, ro_result, last_rect
            except Exception:
                continue
        return None, None, None

    def _check_element_editable(
        self,
        uia,
        uia_mod,
        elem,
        range_is_readonly: bool | None,
        focus_hwnd: int,
        process_name: str,
    ) -> bool:
        """Determine whether the selected control accepts text replacement."""
        # 1. Explicit TextRange read-only attribute is the strongest signal (Chrome/Edge/Notepad).
        if range_is_readonly is True:
            return False
        if range_is_readonly is False:
            return True

        # 2. Check Win32 Edit control ES_READONLY directly when available.
        win32_ro = _win32_edit_readonly_state(focus_hwnd)
        if win32_ro is True:
            return False
        if win32_ro is False:
            return True

        # 3. Inspect UIA element + up to 4 ancestors for Edit / ValuePattern / TextEditPattern.
        walker = None
        try:
            walker = uia.ControlViewWalker
        except Exception:
            walker = None

        cur = elem
        saw_readonly_value = False
        saw_readonly_control_type = False
        for depth in range(5):
            if cur is None:
                break
            try:
                if not cur.CurrentIsEnabled:
                    return False
            except Exception:
                pass
            try:
                raw_val = cur.GetCurrentPattern(UIA_ValuePatternId)
                if raw_val:
                    vp = raw_val.QueryInterface(uia_mod.IUIAutomationValuePattern)
                    if vp.CurrentIsReadOnly:
                        saw_readonly_value = True
                    else:
                        return True
            except Exception:
                pass
            try:
                if cur.GetCurrentPattern(UIA_TextEditPatternId):
                    return True
            except Exception:
                pass
            try:
                ctype = int(cur.CurrentControlType)
                if ctype == UIA_EditControlTypeId:
                    if not saw_readonly_value:
                        return True
                elif depth == 0 and ctype in (
                    UIA_TextControlTypeId,
                    UIA_HyperlinkControlTypeId,
                    UIA_ListItemControlTypeId,
                    UIA_DataItemControlTypeId,
                ):
                    saw_readonly_control_type = True
            except Exception:
                pass
            if walker is None:
                break
            try:
                cur = walker.GetParentElement(cur)
            except Exception:
                break

        if saw_readonly_value:
            return False

        # 4. In browsers, if neither range nor element/ancestors reported Edit/editable, it's a read-only webpage!
        if process_name in BROWSER_PROCESSES:
            return False

        # 5. In WeChat/chat apps, plain Text / ListItem bubbles are read-only.
        if saw_readonly_control_type:
            return False

        # 6. Check Win32 caret presence as positive signal; fallback to editable for custom engines (e.g. UE Slate).
        gti = _get_gui_thread_info(focus_hwnd)
        if gti is not None and gti.hwndCaret:
            return True

        return True

    def _probe_impl(self, phys_x: int, phys_y: int, max_chars: int) -> SelectionProbe:
        own_pid = os.getpid()
        fg_hwnd = int(user32.GetForegroundWindow() or 0)
        root_hwnd = get_root_hwnd(fg_hwnd)
        pid = get_window_pid(root_hwnd or fg_hwnd)

        # If foreground window hasn't finished switching away from our own popup yet,
        # inspect the actual window under the mouse cursor.
        if pid == 0 or pid == own_pid:
            pt_hwnd = int(user32.WindowFromPoint(POINT(int(phys_x), int(phys_y))) or 0)
            pt_root = get_root_hwnd(pt_hwnd)
            pt_pid = get_window_pid(pt_root or pt_hwnd)
            if pt_pid and pt_pid != own_pid:
                fg_hwnd = pt_hwnd
                root_hwnd = pt_root
                pid = pt_pid

        gti = _get_gui_thread_info(fg_hwnd)
        focus_hwnd = int(gti.hwndFocus) if (gti and gti.hwndFocus) else fg_hwnd
        process_name = get_process_name_from_pid(pid)

        if _is_win32_password_edit(focus_hwnd):
            return SelectionProbe(
                text=None,
                source_hwnd=focus_hwnd,
                root_hwnd=root_hwnd,
                process_name=process_name,
                pid=pid,
                is_password=True,
                is_editable=False,
                via_uia=False,
            )

        try:
            uia, uia_mod = self._ensure_uia_on_worker()
        except Exception as exc:
            logger.warning("UIA unavailable, falling back to clipboard: %s", exc)
            return SelectionProbe(
                text=None,
                source_hwnd=focus_hwnd,
                root_hwnd=root_hwnd,
                process_name=process_name,
                pid=pid,
                is_password=False,
                is_editable=process_name not in BROWSER_PROCESSES,
                via_uia=False,
            )

        focused_elem = None
        point_elem = None
        try:
            cand = uia.GetFocusedElement()
            if cand is not None and int(cand.CurrentProcessId) != own_pid:
                focused_elem = cand
        except Exception:
            focused_elem = None

        if focused_elem is not None:
            try:
                if focused_elem.CurrentIsPassword:
                    return SelectionProbe(
                        text=None,
                        source_hwnd=focus_hwnd,
                        root_hwnd=root_hwnd,
                        process_name=process_name,
                        pid=pid,
                        is_password=True,
                        is_editable=False,
                        via_uia=True,
                    )
            except Exception:
                pass

        # Try focused element first, then element under cursor.
        selected_text, range_ro, sel_rect = self._extract_from_element(
            uia_mod, focused_elem, max_chars, root_hwnd=root_hwnd
        )
        active_elem = focused_elem

        if not selected_text:
            try:
                point_elem = uia.ElementFromPoint(POINT(int(phys_x), int(phys_y)))
            except Exception:
                point_elem = None
            if point_elem is not None:
                try:
                    if point_elem.CurrentIsPassword:
                        return SelectionProbe(
                            text=None,
                            source_hwnd=focus_hwnd,
                            root_hwnd=root_hwnd,
                            process_name=process_name,
                            pid=pid,
                            is_password=True,
                            is_editable=False,
                            via_uia=True,
                        )
                except Exception:
                    pass
                selected_text, range_ro, sel_rect = self._extract_from_element(
                    uia_mod, point_elem, max_chars, root_hwnd=root_hwnd
                )
                if selected_text:
                    active_elem = point_elem

        # For editability, if point_elem is in a browser and focused_elem didn't have selection, prefer point_elem.
        edit_elem = active_elem or point_elem or focused_elem
        is_editable = self._check_element_editable(
            uia, uia_mod, edit_elem, range_ro, focus_hwnd, process_name
        )

        return SelectionProbe(
            text=selected_text,
            source_hwnd=focus_hwnd,
            root_hwnd=root_hwnd,
            process_name=process_name,
            pid=pid,
            is_password=False,
            is_editable=is_editable,
            via_uia=bool(selected_text),
            selection_rect=sel_rect,
        )

    def probe_selection(
        self,
        phys_x: int,
        phys_y: int,
        max_chars: int = 5000,
        timeout_s: float = 0.6,
    ) -> SelectionProbe:
        """Probe current selection, password status, and editability via UIA with timeout."""
        fut = self._executor.submit(self._probe_impl, phys_x, phys_y, max_chars)
        try:
            return fut.result(timeout=timeout_s)
        except FuturesTimeoutError:
            logger.warning("UIA probe timed out after %.2fs", timeout_s)
            fg = int(user32.GetForegroundWindow() or 0)
            root = get_root_hwnd(fg)
            pid = get_window_pid(root)
            pname = get_process_name_from_pid(pid)
            return SelectionProbe(
                text=None,
                source_hwnd=fg,
                root_hwnd=root,
                process_name=pname,
                pid=pid,
                is_password=False,
                is_editable=pname not in BROWSER_PROCESSES,
                via_uia=False,
            )

    def _is_password_focused_impl(self) -> bool:
        fg = int(user32.GetForegroundWindow() or 0)
        gti = _get_gui_thread_info(fg)
        focus_hwnd = int(gti.hwndFocus) if (gti and gti.hwndFocus) else fg
        if _is_win32_password_edit(focus_hwnd):
            return True
        try:
            uia, _ = self._ensure_uia_on_worker()
            elem = uia.GetFocusedElement()
            return bool(elem and elem.CurrentIsPassword)
        except Exception:
            return False

    def is_password_focused(self, timeout_s: float = 0.3) -> bool:
        try:
            return self._executor.submit(self._is_password_focused_impl).result(
                timeout=timeout_s
            )
        except Exception:
            return False

    def _verify_selection_intact_impl(self, expected_root_hwnd: int) -> bool:
        fg = int(user32.GetForegroundWindow() or 0)
        if not fg or get_root_hwnd(fg) != expected_root_hwnd:
            return False
        try:
            uia, uia_mod = self._ensure_uia_on_worker()
            elem = uia.GetFocusedElement()
            if elem is None:
                return True
            raw_pat = elem.GetCurrentPattern(UIA_TextPatternId)
            if not raw_pat:
                # Target control doesn't expose UIA TextPattern (e.g. WeChat/UE Slate); trust foreground match.
                return True
            tp = raw_pat.QueryInterface(uia_mod.IUIAutomationTextPattern)
            ranges = tp.GetSelection()
            if not ranges or ranges.Length <= 0:
                return False
            for idx in range(ranges.Length):
                rng = ranges.GetElement(idx)
                if rng and rng.GetText(16):
                    return True
            return False
        except Exception:
            return True

    def verify_selection_intact(
        self, expected_root_hwnd: int, timeout_s: float = 0.4
    ) -> bool:
        try:
            return self._executor.submit(
                self._verify_selection_intact_impl, expected_root_hwnd
            ).result(timeout=timeout_s)
        except Exception:
            return True

    def _has_active_uia_selection_impl(self) -> bool:
        try:
            uia, uia_mod = self._ensure_uia_on_worker()
            elem = uia.GetFocusedElement()
            if elem is None:
                return False
            text, _, _ = self._extract_from_element(uia_mod, elem, 64)
            return bool(text)
        except Exception:
            return False

    def has_active_uia_selection(self, timeout_s: float = 0.3) -> bool:
        try:
            return self._executor.submit(self._has_active_uia_selection_impl).result(
                timeout=timeout_s
            )
        except Exception:
            return False

    def _try_select_preceding_text_impl(self, expected_text: str) -> bool:
        """Select replaced text right before caret via UIA TextRange for deterministic Undo."""
        if not expected_text:
            return False
        norm_expected = _normalize_newlines(expected_text)
        char_count = len(norm_expected)
        try:
            uia, uia_mod = self._ensure_uia_on_worker()
            elem = uia.GetFocusedElement()
            if elem is None:
                return False
            raw_pat = elem.GetCurrentPattern(UIA_TextPatternId)
            if not raw_pat:
                return False
            tp = raw_pat.QueryInterface(uia_mod.IUIAutomationTextPattern)
            ranges = tp.GetSelection()
            if not ranges or ranges.Length <= 0:
                return False
            caret = ranges.GetElement(0)
            if caret is None:
                return False
            probe = caret.Clone()
            probe.MoveEndpointByUnit(
                TextPatternRangeEndpoint_Start, TextUnit_Character, -char_count
            )
            found = probe.GetText(char_count + 32)
            if _normalize_newlines(found or "") == norm_expected:
                probe.Select()
                return True
            return False
        except Exception:
            return False

    def try_select_preceding_text(
        self, expected_text: str, timeout_s: float = 0.4
    ) -> bool:
        try:
            return self._executor.submit(
                self._try_select_preceding_text_impl, expected_text
            ).result(timeout=timeout_s)
        except Exception:
            return False
