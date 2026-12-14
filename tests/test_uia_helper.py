"""Deterministic UI Automation and Win32 fallbacks without a live desktop."""

import sys
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from global_rewriter import uia_helper as uia


@pytest.fixture
def worker(monkeypatch):
    # Replace the module's DLL references, leaving ctypes' shared function objects intact.
    windows = Mock()
    windows.GetForegroundWindow.return_value = 11
    windows.GetAncestor.side_effect = lambda hwnd, flag: hwnd.value
    windows.GetGUIThreadInfo.return_value = False
    windows.SendMessageTimeoutW.return_value = False
    windows.GetWindowRect.return_value = False
    monkeypatch.setattr(uia, "user32", windows)
    monkeypatch.setattr(uia, "kernel32", Mock())
    monkeypatch.setattr(uia, "_GetWindowLong", Mock(return_value=0))
    monkeypatch.setattr(uia, "get_window_pid", lambda hwnd: 101)
    monkeypatch.setattr(uia, "get_process_name_from_pid", lambda pid: "editor.exe")
    monkeypatch.setattr(uia, "get_window_class_name", lambda hwnd: "Canvas")
    instance = uia.UIAutomationWorker()
    instance._uia = Mock(ControlViewWalker=None)
    instance._uia_mod = SimpleNamespace(
        IUIAutomationTextPattern=object(), IUIAutomationTextPattern2=object(), IUIAutomationValuePattern=object()
    )
    try:
        yield instance
    finally:
        instance.shutdown()


def text_range(text, readonly=None, bounds=()):
    rng = Mock()
    rng.GetText.side_effect = lambda limit: text[:limit]
    rng.GetAttributeValue.return_value = readonly
    rng.GetBoundingRectangles.return_value = bounds
    return rng


def element(*ranges, password=False, control=uia.UIA_DocumentControlTypeId):
    elem = Mock(CurrentIsPassword=password, CurrentIsEnabled=True, CurrentProcessId=101, CurrentControlType=control)
    selection = Mock(Length=len(ranges))
    selection.GetElement.side_effect = ranges.__getitem__
    pattern = Mock()
    pattern.QueryInterface.return_value.GetSelection.return_value = selection
    elem.GetCurrentPattern.side_effect = lambda kind: pattern if kind == uia.UIA_TextPatternId else None
    return elem


@pytest.mark.parametrize("changed_mode", [True, False])
def test_com_initialization_cache_and_cleanup(worker, monkeypatch, tmp_path, changed_mode):
    client = Mock()
    com = Mock(client=client, COINIT_MULTITHREADED=0)
    if changed_mode:
        conflict = OSError()
        conflict.winerror = -2147417850
        com.CoInitializeEx.side_effect = conflict
    monkeypatch.setitem(sys.modules, "comtypes", com)
    monkeypatch.setitem(sys.modules, "comtypes.client", client)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    worker._uia = None
    for _ in range(2):
        result = worker._executor.submit(worker._ensure_uia_on_worker).result(timeout=2)
        assert result == (client.CreateObject.return_value, client.GetModule.return_value)
    com.CoInitializeEx.assert_called_once_with(0)
    client.GetModule.assert_called_once_with("UIAutomationCore.dll")
    client.CreateObject.assert_called_once()
    assert client.gen_dir == str(tmp_path / uia.APP_NAME / "comtypes_gen")
    worker.shutdown()
    com.CoUninitialize.assert_called_once_with()
    assert worker._uia is None


def test_last_line_discards_degenerate_and_offscreen_bounds(worker):
    def window_rect(hwnd, out):
        out._obj.right = out._obj.bottom = 200
        return True

    uia.user32.GetWindowRect.side_effect = window_rect
    rng = text_range("line", bounds=[1, 2, 9, 10, 12, 35, 80, 16, 400, 50, 2, 2, 0, 0, 1, 401, 9, 9, 0, 2])
    assert worker._extract_last_line_rect(rng, 11) == (12, 35, 92, 51)
    rng.GetBoundingRectangles.side_effect = OSError
    assert worker._extract_last_line_rect(rng, 11) is None


@pytest.mark.parametrize(("votes", "readonly"), [
    ((True, True), True), ((True, False), False), ((None, "unsupported"), None),
])
def test_multirange_caps_at_one_over_limit_and_votes(worker, votes, readonly):
    first = text_range("abc", votes[0], [1, 2, 3, 4])
    second = text_range("defgh", votes[1], [10, 20, 50, 15])
    rest = text_range("unused")
    result = worker._extract_from_element(worker._uia_mod, element(first, second, rest), 5)
    assert result == ("abcdef", readonly, (10, 20, 60, 35))
    second.GetText.assert_called_once_with(3)
    rest.GetText.assert_not_called()


def test_second_pattern_when_first_is_unavailable(worker):
    rng = text_range("selection")
    rng.GetAttributeValue.side_effect = OSError
    elem = element(rng)
    pattern = elem.GetCurrentPattern(uia.UIA_TextPatternId)
    elem.GetCurrentPattern.side_effect = [OSError(), pattern]
    assert worker._extract_from_element(worker._uia_mod, elem, 100) == ("selection", None, None)
    pattern.QueryInterface.assert_called_once_with(worker._uia_mod.IUIAutomationTextPattern2)


@pytest.mark.parametrize(("range_ro", "style", "expected"), [
    (True, 0, False), (False, uia.ES_READONLY, True), (None, uia.ES_READONLY, False), (None, 0, True),
])
def test_range_overrides_native_edit_style(worker, monkeypatch, range_ro, style, expected):
    monkeypatch.setattr(uia, "get_window_class_name", lambda hwnd: "RichEdit")
    uia._GetWindowLong.return_value = style
    assert worker._check_element_editable(worker._uia, worker._uia_mod, None, range_ro, 11, "chrome.exe") is expected
    assert uia._GetWindowLong.called == (range_ro is None)


@pytest.mark.parametrize(("control", "process", "expected"), [
    (uia.UIA_EditControlTypeId, "chrome.exe", True),
    (uia.UIA_DocumentControlTypeId, "chrome.exe", False),
    (uia.UIA_DocumentControlTypeId, "custom.exe", True),
    (uia.UIA_ListItemControlTypeId, "chat.exe", False),
    (uia.UIA_TextControlTypeId, "chat.exe", False),
])
def test_control_and_process_fallback(worker, control, process, expected):
    elem = element(control=control)
    assert worker._check_element_editable(worker._uia, worker._uia_mod, elem, None, 11, process) is expected


def test_browser_text_edit_pattern_overrides_readonly_page_fallback(worker):
    elem = element()
    elem.GetCurrentPattern.side_effect = lambda kind: object() if kind == uia.UIA_TextEditPatternId else None
    assert worker._check_element_editable(worker._uia, worker._uia_mod, elem, None, 11, "chrome.exe")


@pytest.mark.parametrize(("readonly", "enabled", "expected"), [
    (True, True, False), (False, True, True), (False, False, False),
])
def test_parent_value_pattern_and_disabled_controls(worker, readonly, enabled, expected):
    parent = element(control=uia.UIA_EditControlTypeId)
    parent.CurrentIsEnabled = enabled
    value = Mock()
    value.QueryInterface.return_value.CurrentIsReadOnly = readonly
    parent.GetCurrentPattern.side_effect = lambda kind: value if kind == uia.UIA_ValuePatternId else None
    worker._uia.ControlViewWalker = Mock()
    worker._uia.ControlViewWalker.GetParentElement.side_effect = [parent, None]
    assert worker._check_element_editable(worker._uia, worker._uia_mod, element(), None, 11, "editor.exe") is expected


@pytest.mark.parametrize("source", ["native", "focus", "cursor"])
def test_password_fields_never_request_text(worker, source, monkeypatch):
    monkeypatch.setattr(uia, "_is_win32_password_edit", lambda hwnd: source == "native")
    protected = element(text_range("private"), password=True)
    worker._uia.GetFocusedElement.return_value = protected if source == "focus" else None
    worker._uia.ElementFromPoint.return_value = protected
    probe = worker.probe_selection(30, 50)
    assert probe.is_password and not probe.is_editable and probe.text is None
    assert worker.is_password_focused() == (source != "cursor")
    protected.GetCurrentPattern.assert_not_called()


def test_foreground_is_own_popup_uses_window_and_selection_under_cursor(worker, monkeypatch):
    monkeypatch.setattr(uia, "get_window_pid", lambda hwnd: uia.os.getpid() if hwnd == 11 else 101)
    uia.user32.WindowFromPoint.return_value = 22
    worker._uia.GetFocusedElement.side_effect = OSError
    worker._uia.ElementFromPoint.return_value = element(text_range("sample", True, [10, 10, 35, 12]))
    probe = worker.probe_selection(20, 20)
    assert probe == uia.SelectionProbe("sample", 22, 22, "editor.exe", 101, False, False, True, (10, 10, 45, 22))


@pytest.mark.parametrize(("process", "editable"), [("firefox.exe", False), ("editor.exe", True)])
@pytest.mark.parametrize("timed_out", [True, False])
def test_timeout_and_com_failure_preserve_window_identity(worker, monkeypatch, process, editable, timed_out):
    monkeypatch.setattr(uia, "get_process_name_from_pid", lambda pid: process)
    if timed_out:
        result = Mock()
        result.result.side_effect = TimeoutError
        monkeypatch.setattr(worker._executor, "submit", Mock(return_value=result))
    else:
        monkeypatch.setattr(worker, "_ensure_uia_on_worker", Mock(side_effect=OSError))
    assert worker.probe_selection(9, 10) == uia.SelectionProbe(None, 11, 11, process, 101, False, editable, False)
    if timed_out:
        assert not worker.is_password_focused()
        assert not worker.has_active_uia_selection()
        assert worker.verify_selection_intact(11)
        assert not worker.try_select_preceding_text("sample")


def test_selection_guard_distinguishes_lost_focus_empty_ranges_and_unsupported_pattern(worker):
    focused = worker._uia.GetFocusedElement
    focused.return_value = element(text_range("selected"))
    assert not worker.verify_selection_intact(22)
    assert worker.verify_selection_intact(11)
    assert worker.has_active_uia_selection()
    focused.return_value = element()
    assert not worker.verify_selection_intact(11)
    assert not worker.has_active_uia_selection()
    focused.return_value.GetCurrentPattern.side_effect = None
    focused.return_value.GetCurrentPattern.return_value = None
    assert worker.verify_selection_intact(11)
    assert not worker.try_select_preceding_text("example")


@pytest.mark.parametrize(("found", "expected"), [("a\r\nb", True), ("a\nc", False)])
def test_undo_selects_only_exact_preceding_text_after_newline_normalization(worker, found, expected):
    caret = text_range("")
    candidate = caret.Clone.return_value
    candidate.GetText.return_value = found
    worker._uia.GetFocusedElement.return_value = element(caret)
    assert worker.try_select_preceding_text("a\rb") is expected
    candidate.MoveEndpointByUnit.assert_called_once_with(uia.TextPatternRangeEndpoint_Start, uia.TextUnit_Character, -3)
    assert candidate.Select.called is expected
