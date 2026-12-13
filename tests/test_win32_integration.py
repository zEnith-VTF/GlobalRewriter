"""Live Windows 11 integration tests for UIA COM, SendInput struct layout, and RegisterHotKey conflicts."""

from __future__ import annotations

import ctypes

from global_rewriter.uia_helper import UIAutomationWorker
from global_rewriter.win32_input import INPUT, InputHookService, is_ime_composing


def test_sendinput_struct_size_matches_win64_abi() -> None:
    expected = 40 if ctypes.sizeof(ctypes.c_void_p) == 8 else 28
    assert ctypes.sizeof(INPUT) == expected


def test_uia_worker_initializes_com_and_probes_cleanly() -> None:
    worker = UIAutomationWorker()
    try:
        probe = worker.probe_selection(100, 100, max_chars=5000, timeout_s=3.0)
        # Ensure IUIAutomation COM object actually initialized (no RPC_E_CHANGED_MODE fallback!)
        assert worker._uia is not None
        assert isinstance(probe.is_password, bool)
        assert isinstance(probe.is_editable, bool)
        assert isinstance(probe.process_name, str)
        assert isinstance(worker.is_password_focused(timeout_s=1.0), bool)
    finally:
        worker.shutdown()


def test_ime_guard_runs_without_error() -> None:
    assert isinstance(is_ime_composing(), bool)


def test_input_hook_service_register_conflict_and_reload() -> None:
    svc1 = InputHookService(
        on_selection_gesture=lambda e: None,
        on_dismiss=lambda r: None,
        on_hotkey=lambda a: None,
        is_point_in_own_ui=lambda x, y: False,
    )
    svc2 = InputHookService(
        on_selection_gesture=lambda e: None,
        on_dismiss=lambda r: None,
        on_hotkey=lambda a: None,
        is_point_in_own_ui=lambda x, y: False,
    )
    try:
        # Use obscure test hotkeys so we never collide with user's desktop apps
        c1 = svc1.start({"t1": "Ctrl+Alt+Shift+F19"})
        assert c1 == []

        # Second registration of the SAME hotkey MUST report OS-level conflict (error 1409)!
        c2 = svc2.start({"t1": "Ctrl+Alt+Shift+F19", "dup": "Ctrl+Alt+Shift+F19"})
        assert any("已被其他程序占用" in m or "already in use" in m for m in c2)
        assert any("重复分配" in m or "assigned to both" in m for m in c2)

        # Reload svc2 to a free hotkey -> zero conflicts
        c2_reloaded = svc2.reload_hotkeys({"t1": "Ctrl+Alt+Shift+F20"})
        assert c2_reloaded == []
    finally:
        svc2.stop()
        svc1.stop()
