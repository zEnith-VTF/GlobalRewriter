"""Windows auto-start management via HKCU\\Software\\Microsoft\\Windows\\CurrentVersion\\Run."""

from __future__ import annotations

import logging
import sys
import winreg
from pathlib import Path

from global_rewriter import APP_NAME

logger = logging.getLogger("global_rewriter.autostart")

RUN_KEY_PATH = r"Software\Microsoft\Windows\CurrentVersion\Run"


def build_autostart_command() -> str:
    """Build the registry command string for frozen .exe or source launch."""
    if getattr(sys, "frozen", False):
        return f'"{sys.executable}"'
    exe = Path(sys.executable)
    pythonw = exe.with_name("pythonw.exe")
    launcher = pythonw if pythonw.is_file() else exe
    return f'"{launcher}" -m global_rewriter'


def is_autostart_enabled(value_name: str = APP_NAME) -> bool:
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER, RUN_KEY_PATH, 0, winreg.KEY_READ
        ) as key:
            val, _ = winreg.QueryValueEx(key, value_name)
            return bool(str(val).strip())
    except FileNotFoundError:
        return False
    except OSError as exc:
        logger.warning("Failed to query autostart registry key: %s", exc)
        return False


def set_autostart_enabled(enabled: bool, value_name: str = APP_NAME) -> bool:
    """Enable or disable HKCU Run autostart. Returns resulting state."""
    try:
        with winreg.OpenKey(
            winreg.HKEY_CURRENT_USER,
            RUN_KEY_PATH,
            0,
            winreg.KEY_SET_VALUE | winreg.KEY_READ,
        ) as key:
            if enabled:
                cmd = build_autostart_command()
                winreg.SetValueEx(key, value_name, 0, winreg.REG_SZ, cmd)
                logger.info("Enabled autostart registry entry")
                return True
            try:
                winreg.DeleteValue(key, value_name)
                logger.info("Removed autostart registry entry")
            except FileNotFoundError:
                pass
            return False
    except OSError as exc:
        logger.error("Failed to update autostart registry entry: %s", exc)
        return is_autostart_enabled(value_name)
