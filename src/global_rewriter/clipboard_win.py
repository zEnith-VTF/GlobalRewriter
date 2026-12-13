"""Thread-safe multi-format Windows clipboard manager with Win+V exclusion."""

from __future__ import annotations

import ctypes
import logging
import threading
import time
from collections.abc import Callable
from ctypes import wintypes
from dataclasses import dataclass, field

from global_rewriter.i18n import tr

logger = logging.getLogger("global_rewriter.clipboard")

user32 = ctypes.windll.user32
kernel32 = ctypes.windll.kernel32

CF_TEXT = 1
CF_OEMTEXT = 7
CF_DIB = 8
CF_UNICODETEXT = 13
CF_HDROP = 15
CF_LOCALE = 16
CF_DIBV5 = 17

GMEM_MOVEABLE = 0x0002

# Safe standard formats backed by plain HGLOBAL memory blocks.
_SAFE_STANDARD_FORMATS: frozenset[int] = frozenset(
    {
        CF_UNICODETEXT,
        CF_TEXT,
        CF_OEMTEXT,
        CF_LOCALE,
        CF_DIB,
        CF_DIBV5,
        CF_HDROP,
    }
)

# Safe registered format names backed by plain HGLOBAL memory blocks.
_SAFE_REGISTERED_FORMAT_NAMES: frozenset[str] = frozenset(
    {
        "HTML Format",
        "Rich Text Format",
        "PNG",
        "GIF",
        "JFIF",
        "image/png",
        "UniformResourceLocator",
        "UniformResourceLocatorW",
        "FileName",
        "FileNameW",
        "Preferred DropEffect",
    }
)

# Cap individual format snapshot to 16 MB so giant image blobs never blow memory budget.
MAX_FORMAT_BYTES = 16 * 1024 * 1024

# Explicit 64-bit safe prototypes
user32.OpenClipboard.argtypes = [ctypes.c_void_p]
user32.OpenClipboard.restype = wintypes.BOOL

user32.CloseClipboard.argtypes = []
user32.CloseClipboard.restype = wintypes.BOOL

user32.EmptyClipboard.argtypes = []
user32.EmptyClipboard.restype = wintypes.BOOL

user32.EnumClipboardFormats.argtypes = [wintypes.UINT]
user32.EnumClipboardFormats.restype = wintypes.UINT

user32.GetClipboardData.argtypes = [wintypes.UINT]
user32.GetClipboardData.restype = ctypes.c_void_p

user32.SetClipboardData.argtypes = [wintypes.UINT, ctypes.c_void_p]
user32.SetClipboardData.restype = ctypes.c_void_p

user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
user32.IsClipboardFormatAvailable.restype = wintypes.BOOL

user32.GetClipboardSequenceNumber.argtypes = []
user32.GetClipboardSequenceNumber.restype = wintypes.DWORD

user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
user32.RegisterClipboardFormatW.restype = wintypes.UINT

user32.GetClipboardFormatNameW.argtypes = [wintypes.UINT, wintypes.LPWSTR, ctypes.c_int]
user32.GetClipboardFormatNameW.restype = ctypes.c_int

kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
kernel32.GlobalAlloc.restype = ctypes.c_void_p

kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
kernel32.GlobalFree.restype = ctypes.c_void_p

kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
kernel32.GlobalLock.restype = ctypes.c_void_p

kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
kernel32.GlobalUnlock.restype = wintypes.BOOL

kernel32.GlobalSize.argtypes = [ctypes.c_void_p]
kernel32.GlobalSize.restype = ctypes.c_size_t

_FMT_EXCLUDE_MONITOR = user32.RegisterClipboardFormatW(
    "ExcludeClipboardContentFromMonitorProcessing"
)
_FMT_CAN_INCLUDE_HISTORY = user32.RegisterClipboardFormatW(
    "CanIncludeInClipboardHistory"
)
_FMT_CAN_UPLOAD_CLOUD = user32.RegisterClipboardFormatW(
    "CanUploadToCloudClipboard"
)


@dataclass
class ClipboardSnapshot:
    formats: dict[int, bytes] = field(default_factory=dict)
    sequence_number: int = 0


def _get_format_name(fmt: int) -> str:
    buf = ctypes.create_unicode_buffer(256)
    length = user32.GetClipboardFormatNameW(fmt, buf, 256)
    return buf.value if length > 0 else ""


def _is_safe_backup_format(fmt: int) -> bool:
    if fmt in _SAFE_STANDARD_FORMATS:
        return True
    if fmt >= 0xC000:
        name = _get_format_name(fmt)
        return name in _SAFE_REGISTERED_FORMAT_NAMES
    return False


class ClipboardManager:
    """Thread-safe clipboard backup, read, write, copy-wait, and paste-restore."""

    def __init__(self) -> None:
        self._lock = threading.RLock()

    @staticmethod
    def _open_with_retry(retries: int = 12, delay_s: float = 0.01) -> bool:
        for _ in range(retries):
            if user32.OpenClipboard(None):
                return True
            time.sleep(delay_s)
        return False

    @staticmethod
    def _set_raw_format(fmt: int, data: bytes) -> bool:
        size = max(1, len(data))
        hglobal = kernel32.GlobalAlloc(GMEM_MOVEABLE, size)
        if not hglobal:
            return False
        ptr = kernel32.GlobalLock(hglobal)
        if not ptr:
            kernel32.GlobalFree(hglobal)
            return False
        try:
            if data:
                ctypes.memmove(ptr, data, len(data))
            else:
                ctypes.memset(ptr, 0, size)
        finally:
            kernel32.GlobalUnlock(hglobal)
        if not user32.SetClipboardData(fmt, hglobal):
            kernel32.GlobalFree(hglobal)
            return False
        return True

    @classmethod
    def _attach_history_exclusion(cls) -> None:
        zero_dword = ctypes.c_uint32(0).value.to_bytes(4, "little")
        for fmt in (_FMT_EXCLUDE_MONITOR, _FMT_CAN_INCLUDE_HISTORY, _FMT_CAN_UPLOAD_CLOUD):
            if fmt:
                cls._set_raw_format(fmt, zero_dword)

    def get_sequence_number(self) -> int:
        return int(user32.GetClipboardSequenceNumber())

    def backup(self) -> ClipboardSnapshot:
        """Snapshot safe clipboard formats (text, HTML, RTF, DIB images, file drops)."""
        with self._lock:
            snap = ClipboardSnapshot(sequence_number=self.get_sequence_number())
            if not self._open_with_retry():
                logger.warning("Could not open clipboard for backup")
                return snap
            try:
                fmt = user32.EnumClipboardFormats(0)
                while fmt:
                    if _is_safe_backup_format(fmt):
                        handle = user32.GetClipboardData(fmt)
                        if handle:
                            size = int(kernel32.GlobalSize(handle))
                            if 0 < size <= MAX_FORMAT_BYTES:
                                ptr = kernel32.GlobalLock(handle)
                                if ptr:
                                    try:
                                        snap.formats[fmt] = ctypes.string_at(ptr, size)
                                    finally:
                                        kernel32.GlobalUnlock(handle)
                    fmt = user32.EnumClipboardFormats(fmt)
            finally:
                user32.CloseClipboard()
            return snap

    def restore(
        self,
        snapshot: ClipboardSnapshot,
        expected_seq: int | None = None,
    ) -> bool:
        """Restore a previously backed-up snapshot.

        If expected_seq is provided and the clipboard was modified externally since then,
        skip restoration to avoid overwriting the user's newer copy.
        """
        with self._lock:
            if expected_seq is not None and self.get_sequence_number() != expected_seq:
                logger.info("Skipping clipboard restore because external modification detected")
                return False
            if not self._open_with_retry():
                logger.warning("Could not open clipboard for restore")
                return False
            try:
                user32.EmptyClipboard()
                for fmt, blob in snapshot.formats.items():
                    self._set_raw_format(fmt, blob)
                if snapshot.formats:
                    self._attach_history_exclusion()
                return True
            finally:
                user32.CloseClipboard()

    def clear(self) -> int:
        """Empty clipboard and return the new sequence number."""
        with self._lock:
            if not self._open_with_retry():
                return self.get_sequence_number()
            try:
                user32.EmptyClipboard()
            finally:
                user32.CloseClipboard()
            return self.get_sequence_number()

    def read_text(self) -> str | None:
        """Read Unicode text from clipboard, or None if unavailable."""
        with self._lock:
            if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
                return None
            if not self._open_with_retry():
                return None
            try:
                handle = user32.GetClipboardData(CF_UNICODETEXT)
                if not handle:
                    return None
                ptr = kernel32.GlobalLock(handle)
                if not ptr:
                    return None
                try:
                    return ctypes.wstring_at(ptr)
                finally:
                    kernel32.GlobalUnlock(handle)
            finally:
                user32.CloseClipboard()

    def write_text(self, text: str, exclude_from_history: bool = True) -> int:
        """Write Unicode text to clipboard and return the new sequence number."""
        with self._lock:
            if not self._open_with_retry():
                raise OSError(tr("clipboard_open"))
            try:
                user32.EmptyClipboard()
                encoded = (text + "\x00").encode("utf-16-le")
                if not self._set_raw_format(CF_UNICODETEXT, encoded):
                    raise OSError(tr("clipboard_write"))
                if exclude_from_history:
                    self._attach_history_exclusion()
            finally:
                user32.CloseClipboard()
            return self.get_sequence_number()

    def copy_selection(
        self,
        send_ctrl_c_fn: Callable[[], None],
        timeout_ms: int = 500,
    ) -> tuple[str | None, ClipboardSnapshot]:
        """Backup -> clear -> Ctrl+C -> wait up to timeout_ms -> read -> restore."""
        with self._lock:
            snapshot = self.backup()
            seq_after_clear = self.clear()
            text: str | None = None
            seq_after_copy = seq_after_clear
            try:
                send_ctrl_c_fn()
                deadline = time.perf_counter() + (timeout_ms / 1000.0)
                while time.perf_counter() < deadline:
                    cur_seq = self.get_sequence_number()
                    if cur_seq != seq_after_clear:
                        seq_after_copy = cur_seq
                        # Tiny settle delay for apps that publish multiple formats sequentially.
                        time.sleep(0.015)
                        text = self.read_text()
                        seq_after_copy = self.get_sequence_number()
                        break
                    time.sleep(0.015)
            finally:
                self.restore(snapshot, expected_seq=seq_after_copy)
            return text, snapshot

    def paste_and_restore(
        self,
        text: str,
        send_ctrl_v_fn: Callable[[], None],
        restore_delay_ms: int = 300,
    ) -> None:
        """Backup -> write text -> Ctrl+V -> wait restore_delay_ms -> restore backup."""
        with self._lock:
            snapshot = self.backup()
            seq_written = self.write_text(text, exclude_from_history=True)
            try:
                send_ctrl_v_fn()
                time.sleep(max(0.05, restore_delay_ms / 1000.0))
            finally:
                self.restore(snapshot, expected_seq=seq_written)
