"""Exercise the Windows Run entry through a fake registry only."""

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from global_rewriter import autostart


@pytest.fixture
def registry(monkeypatch):
    reg = MagicMock(KEY_READ=1, KEY_SET_VALUE=2, REG_SZ=3)
    monkeypatch.setattr(autostart, "winreg", reg)
    return reg


@pytest.mark.parametrize(("frozen", "with_pythonw", "launcher"), [
    (True, True, "App.exe"), (False, True, "pythonw.exe"), (False, False, "python.exe"),
])
def test_command_quotes_paths_and_prefers_windowless_python(tmp_path, monkeypatch, frozen, with_pythonw, launcher):
    folder = tmp_path / "Program With Spaces"
    folder.mkdir()
    if with_pythonw:
        (folder / "pythonw.exe").touch()
    executable = folder / ("App.exe" if frozen else "python.exe")
    monkeypatch.setattr(autostart, "sys", SimpleNamespace(frozen=frozen, executable=str(executable)))
    suffix = "" if frozen else " -m global_rewriter"
    assert autostart.build_autostart_command() == f'"{folder / launcher}"{suffix}'


@pytest.mark.parametrize(("value", "enabled"), [("app", True), ("  ", False)])
def test_query_reads_named_entry(registry, value, enabled):
    registry.QueryValueEx.return_value = (value, registry.REG_SZ)
    assert autostart.is_autostart_enabled("Example") is enabled
    registry.OpenKey.assert_called_once_with(registry.HKEY_CURRENT_USER, autostart.RUN_KEY_PATH, 0, registry.KEY_READ)
    registry.QueryValueEx.assert_called_once_with(registry.OpenKey.return_value.__enter__.return_value, "Example")


@pytest.mark.parametrize("exception", [FileNotFoundError, PermissionError])
def test_missing_or_unreadable_entry_is_disabled(registry, exception):
    registry.QueryValueEx.side_effect = exception
    assert not autostart.is_autostart_enabled()


def test_enable_disable_and_repeat_removal(registry, monkeypatch):
    monkeypatch.setattr(autostart, "build_autostart_command", lambda: '"Example App.exe"')
    assert autostart.set_autostart_enabled(True)
    handle = registry.OpenKey.return_value.__enter__.return_value
    registry.OpenKey.assert_called_once_with(
        registry.HKEY_CURRENT_USER, autostart.RUN_KEY_PATH, 0, registry.KEY_READ | registry.KEY_SET_VALUE
    )
    registry.SetValueEx.assert_called_once_with(handle, autostart.APP_NAME, 0, registry.REG_SZ, '"Example App.exe"')
    assert not autostart.set_autostart_enabled(False)
    registry.DeleteValue.assert_called_once_with(handle, autostart.APP_NAME)
    registry.DeleteValue.side_effect = FileNotFoundError
    assert not autostart.set_autostart_enabled(False)
    registry.QueryValueEx.assert_not_called()


@pytest.mark.parametrize("enabled", [True, False])
def test_denied_update_reports_actual_state(registry, monkeypatch, enabled):
    monkeypatch.setattr(autostart, "build_autostart_command", lambda: "app")
    registry.SetValueEx.side_effect = registry.DeleteValue.side_effect = PermissionError
    registry.QueryValueEx.return_value = ("" if enabled else "app", registry.REG_SZ)
    assert autostart.set_autostart_enabled(enabled, "Example") is not enabled
    assert registry.QueryValueEx.call_args.args[1] == "Example"
