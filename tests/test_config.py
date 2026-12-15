"""Tests for config.toml initialization, parsing, validation, and state.json persistence."""

from __future__ import annotations

import codecs
import json
import tomllib
from dataclasses import asdict
from pathlib import Path
from unittest.mock import Mock

import pytest

from global_rewriter import config
from global_rewriter.config import (
    AppConfig,
    HotkeyConfig,
    OcrConfig,
    UiConfig,
    UiState,
    ensure_config_file,
    load_config,
    load_state,
    save_state,
    update_api_settings_in_config,
    update_ui_settings_in_config,
)


def test_ensure_and_load_default_config(tmp_path: Path) -> None:
    cfg_path = tmp_path / "GlobalRewriter" / "config.toml"
    assert not cfg_path.exists()

    cfg, warnings = load_config(cfg_path)
    assert cfg_path.is_file()
    assert warnings == []
    assert cfg.api.base_url == "https://api.openai.com/v1"
    assert cfg.api.model == "gpt-4o-mini"
    assert cfg.api.temperature == 0.3
    assert cfg.api.timeout_seconds == 20.0
    assert cfg.api.online_pronunciation is True
    assert cfg.ui.theme == "auto"
    assert cfg.hotkeys.idiomatic == "Ctrl+Alt+E"
    assert cfg.hotkeys.formal == "Ctrl+Alt+F"
    assert cfg.hotkeys.polish == "Ctrl+Alt+G"
    assert cfg.hotkeys.undo == "Ctrl+Alt+Z"
    assert cfg.floating_icon.max_selection_chars == 5000
    assert "eldenring.exe" in cfg.floating_icon.blacklist_processes
    assert "windowsterminal.exe" in cfg.floating_icon.no_clipboard_fallback_processes


@pytest.mark.parametrize("value, expected", [
    ('"dark"', "dark"), ('"light"', "light"), ('"auto"', "auto"), ('"Dark"', "auto"),
    ('""', "auto"), ("0", "auto"), ("true", "auto"), ('["light"]', "auto"),
])
def test_theme_validation_and_schema(tmp_path, value, expected):
    path = tmp_path / "config.toml"
    raw = f"schema_version = 2\n[ui]\ntheme = {value}\n".encode()
    path.write_bytes(raw)
    cfg, warnings = load_config(path)
    assert not warnings and cfg.schema_version == 2
    assert cfg.ui == UiConfig(theme=expected) and path.read_bytes() == raw


def test_theme_only_write_preserves_other_preferences_and_comments(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(
        b"schema_version = 2\r\n[ui]\r\nui_language = 'en'\r\ndictionary_language = 'zh-CN'\r\n"
        b"theme  =  'dark'   # appearance"
    )
    update_ui_settings_in_config(theme="light", config_path=path)
    assert load_config(path)[0].ui == UiConfig("en", "zh-CN", "light")
    assert path.read_bytes().endswith(b'\r\ntheme  =  "light"   # appearance')
    update_ui_settings_in_config("auto", config_path=path)
    assert load_config(path)[0].ui == UiConfig("auto", "zh-CN", "light")
    update_ui_settings_in_config("zh-CN", "en", path, theme="unknown")
    assert load_config(path)[0].ui == UiConfig("zh-CN", "en", "auto")


def test_onboarding_first_launch_and_completion(tmp_path):
    path = tmp_path / "fresh" / "state.json"
    state = load_state(path)
    assert state.onboarding_completed is False and not path.exists()
    assert save_state(state, path)
    assert load_state(path).onboarding_completed is False
    state.onboarding_completed = True
    assert save_state(state, path)
    assert json.loads(path.read_bytes())["onboarding_completed"] is True
    assert load_state(path).onboarding_completed is True


@pytest.mark.parametrize("fields, expected", [
    ({}, True), ({"schema_version": 2}, True), ({"onboarding_completed": True}, True),
    ({"onboarding_completed": False}, False), ({"onboarding_completed": 0}, True),
    ({"onboarding_completed": None}, True),
])
def test_onboarding_legacy_profiles_do_not_restart(tmp_path, fields, expected):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"other": [1], **fields}), encoding="utf-8")
    state = load_state(path)
    assert state.onboarding_completed is expected
    assert save_state(state, path)
    data = json.loads(path.read_bytes())
    assert data["onboarding_completed"] is expected and data["other"] == [1]
    assert data["schema_version"] == 2


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
@pytest.mark.parametrize("names", [[], ['game#2.exe', 'quoted"name.exe', "测试].exe", r"a\b.exe"]])
def test_atomic_settings_roundtrip(tmp_path, monkeypatch, newline, names):
    path = tmp_path / "config.toml"
    text = (
        "schema_version = 2\n[ui]\ntheme = 'dark'  # color\nui_language = 'zh-CN'\n"
        "[api]\nmodel = 'old#model' # model\ncustom = 123\n"
        "[floating_icon]\nenabled = true # switch\ntrigger_delay_ms = 401\n"
        r"""  blacklist_processes  = ["cs2.exe", "x\"#]", '##].exe',]""" "   # keep [#]\n"
        "[hotkeys]\nundo = 'Ctrl+Z' # undo\ncustom = 'unchanged'\n"
        '[prompts]\nformal = """hello\n[floating_icon]\nblacklist_processes = ["fake"]\n"""\n'
    )
    raw = codecs.BOM_UTF8 + text.replace("\n", newline).encode()
    path.write_bytes(raw)
    replace = Mock(wraps=config.atomic_write)
    monkeypatch.setattr(config, "atomic_write", replace)
    hotkeys = HotkeyConfig("Alt+1", "Alt+2", "Alt+3", "Alt+4", "ja", "")
    floating = dict(enabled=False, alt_only=True, double_click_auto_translate=False, blacklist_processes=names)
    ocr = OcrConfig(language="ja", vision_model='v#"q')
    update_api_settings_in_config(
        "https://example.test", 'model#"2', "", path, theme="light", hotkeys=hotkeys, floating_icon=floating,
        dictionary_language="en", ocr=ocr, offline_enabled=False,
    )
    saved = path.read_bytes()
    replace.assert_called_once_with(path, saved, expected=raw)
    assert saved.startswith(codecs.BOM_UTF8) and b"\r\r\n" not in saved
    assert b"\n" not in saved.replace(newline.encode(), b"")
    decoded = saved.decode("utf-8-sig")
    assert 'theme = "light"  # color' in decoded and 'undo = "Alt+4" # undo' in decoded
    assert "enabled = false # switch" in decoded and 'model = "model#\\"2" # model' in decoded
    assert f"  blacklist_processes  = {json.dumps(names, ensure_ascii=False)}   # keep [#]{newline}" in decoded
    expected = tomllib.loads(text)
    expected["api"].update(base_url="https://example.test", model='model#"2', proxy="")
    expected["ui"].update(theme="light", dictionary_language="en")
    expected["floating_icon"].update(floating)
    expected["hotkeys"].update(asdict(hotkeys))
    expected["ocr"] = asdict(ocr)
    expected["dictionary"] = {"offline_enabled": False}
    assert tomllib.loads(decoded) == expected
    cfg, warnings = load_config(path)
    assert not warnings and cfg.ui == UiConfig("zh-CN", "en", "light")
    assert cfg.hotkeys == hotkeys and cfg.ocr == ocr
    assert cfg.floating_icon.blacklist_processes == frozenset(names)
    assert cfg.floating_icon.alt_only and not cfg.floating_icon.enabled
    assert not cfg.floating_icon.double_click_auto_translate


def test_multiline_example_and_empty_array_can_be_replaced_repeatedly(tmp_path):
    path = ensure_config_file(tmp_path / "config.toml")
    original = tomllib.loads(path.read_text(encoding="utf8"))
    for names in ([], frozenset({"a.exe", "b.exe"}), ("app.exe",)):
        update_api_settings_in_config(
            original["api"]["base_url"], original["api"]["model"], "", path,
            floating_icon={"blacklist_processes": names},
        )
        original["floating_icon"]["blacklist_processes"] = sorted(names)
        assert tomllib.loads(path.read_text(encoding="utf8")) == original


def test_array_comments_and_partial_updates(tmp_path):
    path = tmp_path / "config.toml"
    path.write_bytes(
        b"schema_version = 2\n[floating_icon]\nblacklist_processes = [ # header\n"
        b"  'foo#].exe', # first\n  # note\n  'bar.exe']  # end\nalt_only = true\n"
    )
    update_api_settings_in_config("https://example.test", "m", "", path, floating_icon={"blacklist_processes": []})
    saved = path.read_bytes()
    for note in (b"# header", b"# first", b"# note", b"blacklist_processes = []  # end"):
        assert saved.count(note) == 1
    assert load_config(path)[0].floating_icon.alt_only


@pytest.mark.parametrize("floating", [
    {"enabled": 1}, {"alt_only": "false"}, {"blacklist_processes": "game.exe"},
    {"blacklist_processes": [1]}, {"other": True},
])
def test_invalid_floating_input_aborts_entire_write(tmp_path, floating):
    path = tmp_path / "config.toml"
    raw = b"schema_version = 2\n[ui]\ntheme = 'dark'\n"
    path.write_bytes(raw)
    with pytest.raises(ValueError):
        update_api_settings_in_config("https://example.test", "m", "", path, theme="light", floating_icon=floating)
    assert path.read_bytes() == raw


def test_preserve_external_edit_during_atomic_save(tmp_path, monkeypatch):
    path = tmp_path / "config.toml"
    other = b"schema_version = 2\n[ui]\ntheme = 'dark' # concurrent edit\n"
    path.write_bytes(b"schema_version = 2\n")
    commit = config.atomic_write

    def edit_first(*args, **kwargs):
        path.write_bytes(other)
        commit(*args, **kwargs)

    monkeypatch.setattr(config, "atomic_write", edit_first)
    with pytest.raises(OSError, match="changed"):
        update_api_settings_in_config(
            "https://example.test", "m", "", path, theme="light", hotkeys=HotkeyConfig(),
            floating_icon={"enabled": True},
        )
    assert path.read_bytes() == other


@pytest.mark.parametrize(
    "setting, expected",
    [
        ("", True),
        ("online_pronunciation = true", True),
        ("online_pronunciation = false", False),
        ('online_pronunciation = "false"', True),
        ("online_pronunciation = 0", True),
    ],
)
def test_online_pronunciation_requires_toml_boolean(
    tmp_path: Path, setting: str, expected: bool
) -> None:
    path = tmp_path / "config.toml"
    path.write_text(f"[api]\n{setting}\n", encoding="utf-8")
    cfg, warnings = load_config(path)
    assert not warnings
    assert cfg.api.online_pronunciation is expected


def test_save_pronunciation_in_legacy_config_and_preserve_when_omitted(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_text("[api]\ntemperature = 0.6", encoding="utf-8")
    update_api_settings_in_config(
        "https://example.com", "model", "", path, online_pronunciation=False
    )
    update_api_settings_in_config("https://example.com", "other", "", path)
    cfg, warnings = load_config(path)
    assert not warnings
    assert cfg.api.temperature == 0.6
    assert cfg.api.model == "other"
    assert cfg.api.online_pronunciation is False


def test_plaintext_api_key_in_toml_is_ignored_with_warning(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        '[api]\nbase_url = "https://api.deepseek.com/v1"\nmodel = "deepseek-chat"\n'
        'api_key = "sk-should-not-be-here-12345"\nproxy = "http://127.0.0.1:10808"\n',
        encoding="utf-8",
    )
    cfg, warnings = load_config(cfg_path)
    assert cfg.api.base_url == "https://api.deepseek.com/v1"
    assert cfg.api.model == "deepseek-chat"
    assert cfg.api.proxy == "http://127.0.0.1:10808"
    assert not hasattr(cfg.api, "api_key")
    assert any("api_key" in w for w in warnings)


def test_corrupt_toml_falls_back_to_defaults(tmp_path: Path) -> None:
    cfg_path = tmp_path / "bad.toml"
    cfg_path.write_text("[api\nbroken = ===\n", encoding="utf-8")
    cfg, warnings = load_config(cfg_path)
    assert cfg == AppConfig()
    assert len(warnings) == 1


def test_ensure_config_does_not_overwrite_existing(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text("# my custom comment\n[api]\nmodel = 'custom-model'\n", encoding="utf-8")
    ensure_config_file(cfg_path)
    content = cfg_path.read_text(encoding="utf-8")
    assert "# my custom comment" in content
    assert "custom-model" in content


def test_ui_state_roundtrip(tmp_path: Path) -> None:
    state_path = tmp_path / "state.json"
    st = UiState(
        last_tab="write",
        last_target_lang="ja",
        last_write_tone="formal",
        active_mode="polish",
        floating_enabled=False,
        alt_only=True,
        popup_width=520,
        popup_height=380,
    )
    save_state(st, state_path)
    loaded = load_state(state_path)
    assert loaded == st


def test_update_api_settings_preserves_comments_and_sections(tmp_path: Path) -> None:
    cfg_path = tmp_path / "config.toml"
    cfg_path.write_text(
        "# Top custom header comment\n"
        "[api]\n"
        'base_url = "https://api.openai.com/v1"\n'
        'model = "gpt-4o-mini"\n'
        "temperature = 0.42\n"
        "online_pronunciation = true  # keep this comment\n"
        'proxy = ""\n\n'
        "[hotkeys]\n"
        "# Keep my hotkey comment\n"
        'idiomatic = "Ctrl+Alt+Q"\n',
        encoding="utf-8",
    )

    update_api_settings_in_config(
        base_url="https://api.deepseek.com/v1/",
        model="deepseek-chat",
        proxy="http://127.0.0.1:10808",
        config_path=cfg_path,
        online_pronunciation=False,
    )

    raw = cfg_path.read_text(encoding="utf-8")
    assert "# Top custom header comment" in raw
    assert "# Keep my hotkey comment" in raw
    assert "temperature = 0.42" in raw
    assert "online_pronunciation = false  # keep this comment" in raw

    cfg, warnings = load_config(cfg_path)
    assert warnings == []
    assert cfg.api.base_url == "https://api.deepseek.com/v1"
    assert cfg.api.model == "deepseek-chat"
    assert cfg.api.proxy == "http://127.0.0.1:10808"
    assert cfg.api.temperature == 0.42
    assert cfg.api.online_pronunciation is False
    assert cfg.hotkeys.idiomatic == "Ctrl+Alt+Q"


def test_online_pronunciation_comment_preserves_crlf(tmp_path: Path) -> None:
    path = tmp_path / "config.toml"
    path.write_bytes(b"[api]\r\nonline_pronunciation = true  # keep\r\n")
    update_api_settings_in_config(
        "https://example.com", "model", "", path, online_pronunciation=False
    )
    saved = path.read_bytes()
    assert b"\r\r\n" not in saved
    assert b"online_pronunciation = false  # keep\r\n" in saved
    assert load_config(path)[0].api.online_pronunciation is False


@pytest.mark.parametrize(
    "invalid",
    [
        "",
        '[ocr]\nengine = "VISION"\nlanguage = "en_US"\nvision_model = 1\nauto_fallback_to_vision = "true"',
        '[ocr]\nengine = 2\nlanguage = "invalid"\nenabled = "false"\nauto_fallback_to_vision = 1',
        'ocr = "vision"\n[hotkeys]\nscreenshot_ocr = false',
    ],
)
def test_ocr_legacy_and_invalid_defaults(tmp_path, invalid):
    path = tmp_path / "config.toml"
    raw = ("schema_version = 2\n" + invalid).encode()
    path.write_bytes(raw)
    cfg, warnings = load_config(path)
    assert not warnings and path.read_bytes() == raw
    assert cfg.schema_version == 2
    assert cfg.ocr == OcrConfig(True, "windows", "auto", "", False)
    assert cfg.hotkeys.screenshot_ocr == "Ctrl+Alt+Q"


@pytest.mark.parametrize("language", ["auto", "zh-Hans-CN", "en-US", "ja", "es-419"])
def test_ocr_atomic_update_and_disable_shortcut(tmp_path, language):
    from global_rewriter.config import update_ocr_settings_in_config
    from global_rewriter.migrations import UnsupportedSchema

    path = tmp_path / "config.toml"
    raw = (
        b'\xef\xbb\xbfschema_version = 2\r\n# original\r\n[hotkeys]\r\nundo = "Alt+Z"\r\n'
        b'[ocr]\r\nengine = "windows"  # keep\r\nvision_model = "abc#def" # model\r\n'
    )
    path.write_bytes(raw)
    settings = OcrConfig(True, "vision", language, 'qwen#2"vl', True)
    update_ocr_settings_in_config(settings, path, screenshot_ocr="")
    data = path.read_bytes()
    assert data.startswith(raw.split(b"undo")[0])
    assert b'engine = "vision"  # keep\r\n' in data and b' # model\r\n' in data
    assert b"\n" not in data.replace(b"\r\n", b"")
    cfg, warnings = load_config(path)
    assert not warnings and cfg.ocr == settings
    assert cfg.hotkeys.screenshot_ocr == "" and cfg.hotkeys.undo == "Alt+Z"
    update_ocr_settings_in_config(OcrConfig(enabled=False), path)
    saved = load_config(path)[0]
    assert not saved.ocr.enabled and not saved.hotkeys.screenshot_ocr
    future = b"schema_version = 99\r\n"
    path.write_bytes(future)
    with pytest.raises(UnsupportedSchema):
        update_ocr_settings_in_config(settings, path)
    assert path.read_bytes() == future


def test_ocr_hotkey_registration_conflict_and_separate_dispatch(tmp_path, monkeypatch):
    from global_rewriter import win32_input
    from global_rewriter.config import update_ocr_settings_in_config
    from global_rewriter.controller import AppController

    path = tmp_path / "config.toml"
    path.write_text("schema_version = 2\n", encoding="utf-8")
    controller = Mock(_paused=False, _config=load_config(path)[0])
    hotkeys = AppController._hotkey_map(controller)
    assert list(hotkeys.values()) == ["Ctrl+Alt+" + key for key in "EFGZQ"]
    AppController._on_hotkey_main(controller, "screenshot_ocr")
    controller.screenshot_ocr_requested.emit.assert_called_once()
    controller._rewrite_flow.on_hotkey.assert_not_called()
    update_ocr_settings_in_config(OcrConfig(), path, screenshot_ocr=" Alt+Ctrl+E ")
    controller._config = load_config(path)[0]
    hooks = win32_input.InputHookService(Mock(), Mock(), Mock(), Mock())
    hooks._desired_hotkeys = AppController._hotkey_map(controller)
    fake = Mock()
    monkeypatch.setattr(win32_input, "user32", fake)
    hooks._register_all_hotkeys()
    assert fake.RegisterHotKey.call_count == 4
    assert len(hooks._last_conflicts) == 1 and hooks._last_conflicts[0].key == "shortcut_duplicate"
    assert hooks._last_conflicts[0].params["second"] == "screenshot_ocr"
    for enabled, shortcut in ((True, ""), (False, "Ctrl+Alt+Q")):
        update_ocr_settings_in_config(OcrConfig(enabled=enabled), path, screenshot_ocr=shortcut)
        controller._config = load_config(path)[0]
        assert "screenshot_ocr" not in AppController._hotkey_map(controller)
        AppController._on_hotkey_main(controller, "screenshot_ocr")
    controller.screenshot_ocr_requested.emit.assert_called_once()
