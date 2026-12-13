"""Tests for config.toml initialization, parsing, validation, and state.json persistence."""

from __future__ import annotations

from pathlib import Path

import pytest

from global_rewriter.config import (
    AppConfig,
    UiState,
    ensure_config_file,
    load_config,
    load_state,
    save_state,
    update_api_settings_in_config,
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
    assert cfg.hotkeys.idiomatic == "Ctrl+Alt+E"
    assert cfg.hotkeys.formal == "Ctrl+Alt+F"
    assert cfg.hotkeys.polish == "Ctrl+Alt+G"
    assert cfg.hotkeys.undo == "Ctrl+Alt+Z"
    assert cfg.floating_icon.max_selection_chars == 5000
    assert "eldenring.exe" in cfg.floating_icon.blacklist_processes
    assert "windowsterminal.exe" in cfg.floating_icon.no_clipboard_fallback_processes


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
    assert any("明文 api_key" in w for w in warnings)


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
        last_target_lang="日本語",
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
