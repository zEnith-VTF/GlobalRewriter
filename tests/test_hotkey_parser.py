"""Tests for Win32 global hotkey string parsing and validation."""

from __future__ import annotations

import pytest

from global_rewriter.win32_input import (
    MOD_ALT,
    MOD_CONTROL,
    MOD_SHIFT,
    MOD_WIN,
    parse_hotkey,
)


def test_parse_standard_hotkeys() -> None:
    e = parse_hotkey("Ctrl+Alt+E")
    assert e.modifiers == (MOD_CONTROL | MOD_ALT)
    assert e.vk == ord("E")

    f12 = parse_hotkey("ctrl + shift + f12")
    assert f12.modifiers == (MOD_CONTROL | MOD_SHIFT)
    assert f12.vk == 0x7B

    win_sp = parse_hotkey("Win+Alt+Space")
    assert win_sp.modifiers == (MOD_WIN | MOD_ALT)
    assert win_sp.vk == 0x20


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        "E",
        "Ctrl+Alt",
        "Ctrl+A+B",
        "Ctrl+Alt+UnknownKey",
    ],
)
def test_parse_invalid_hotkeys(invalid: str) -> None:
    with pytest.raises(ValueError):
        parse_hotkey(invalid)
