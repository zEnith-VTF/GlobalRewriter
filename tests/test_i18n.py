"""Locale selection, stable routing IDs, persistence and localized status messages."""

import json
import tomllib
from pathlib import Path
from string import Formatter

import pytest

from global_rewriter import i18n
from global_rewriter.config import (
    PromptsConfig,
    UiConfig,
    load_config,
    load_state,
    save_state,
    update_api_settings_in_config,
    update_ui_settings_in_config,
)
from global_rewriter.dict_store import DictionaryStore
from global_rewriter.language import target_id
from global_rewriter.llm_client import LLMClient
from global_rewriter.prompts import build_translate_prompt, build_write_prompt
from global_rewriter.win32_input import parse_hotkey


@pytest.fixture(autouse=True)
def restore_language():
    preference = i18n.language_events.preference
    yield
    i18n.set_language(preference)


def test_translation_tables_are_complete_and_compatible():
    zh = i18n.STRINGS["zh-CN"]
    en = i18n.STRINGS["en"]
    assert zh.keys() == en.keys()
    formatter = Formatter()
    for key, chinese in zh.items():
        english = en[key]
        assert chinese.strip() and english.strip(), key
        assert sorted(part[1:] for part in formatter.parse(chinese) if part[1]) == sorted(
            part[1:] for part in formatter.parse(english) if part[1]
        ), key


@pytest.mark.parametrize(
    "locale, expected",
    [("zh_CN", "zh-CN"), ("zh-Hant-TW", "zh-CN"), ("zh_HK", "zh-CN"),
     ("en_US", "en"), ("de_DE", "en"), ("ja_JP", "en")],
)
def test_follow_system_and_dictionary_overrides(monkeypatch, locale, expected):
    monkeypatch.setattr(i18n, "system_language", lambda: locale)
    i18n.set_language("auto")
    assert i18n.language_events.effective == expected
    assert i18n.dictionary_language() == expected
    assert i18n.dictionary_language("zh-CN") == "zh-CN"
    assert i18n.dictionary_language("en") == "en"


@pytest.mark.parametrize("invalid", ['"fr"', "false", "3", '["en"]'])
def test_language_config_validation_and_legacy_defaults(tmp_path: Path, invalid):
    path = tmp_path / "config.toml"
    path.write_text("[api]\n", encoding="utf-8")
    cfg, warnings = load_config(path)
    assert not warnings and cfg.ui == UiConfig("auto", "auto")
    assert cfg.api.online_pronunciation
    path.write_text(f"[ui]\nui_language = {invalid}\ndictionary_language = {invalid}", encoding="utf-8")
    assert load_config(path)[0].ui == UiConfig("auto", "auto")


def test_language_config_preserves_comments_custom_prompts_and_api(tmp_path: Path):
    path = tmp_path / "config.toml"
    path.write_bytes(
        b'[api]\r\nbase_url = "https://example.com/#a"  # keep URL note\r\n'
        b'online_pronunciation = false  # private\r\n'
        b'[ui]\r\nui_language = "auto" # keep UI note\r\ndictionary_language = "en"\r\n'
        b'[prompts]\r\nword_lookup_en = """custom\r\n[ui]\r\nui_language = "untouched"\r\n"""'
    )
    update_ui_settings_in_config("zh-CN", config_path=path)
    saved = path.read_bytes()
    assert b'ui_language = "zh-CN" # keep UI note\r\n' in saved
    assert b'base_url = "https://example.com/#a"  # keep URL note' in saved
    assert b"\r\r\n" not in saved
    cfg, warnings = load_config(path)
    assert not warnings and cfg.ui == UiConfig("zh-CN", "en")
    assert not cfg.api.online_pronunciation
    update_api_settings_in_config(
        "https://example.org", "m", "", path, ui_language="en", dictionary_language="zh-CN"
    )
    cfg, warnings = load_config(path)
    assert not warnings and cfg.ui == UiConfig("en", "zh-CN")
    assert 'ui_language = "untouched"' in cfg.prompts.word_lookup_en
    assert b'base_url = "https://example.org"  # keep URL note' in path.read_bytes()


@pytest.mark.parametrize(
    "legacy, code",
    [("自动检测", "auto"), ("自动 (中↔英)", "auto"), ("简体中文", "zh-CN"),
     ("English", "en"), ("日本語", "ja"), ("Latin (classical)", "Latin (classical)")],
)
def test_legacy_state_migration_and_custom_targets(tmp_path: Path, legacy, code):
    state_path = tmp_path / "state.json"
    state_path.write_text(json.dumps({"last_target_lang": legacy}), encoding="utf-8")
    state = load_state(state_path)
    assert state.last_target_lang == code
    save_state(state, state_path)
    assert json.loads(state_path.read_text(encoding="utf-8"))["last_target_lang"] == code
    assert target_id(legacy) == code


@pytest.mark.parametrize("ui, preference, expected", [
    ("zh-CN", "auto", "zh-CN"), ("en", "auto", "en"),
    ("zh-CN", "en", "en"), ("en", "zh-CN", "zh-CN"),
])
def test_dictionary_route_uses_effective_language(ui, preference, expected):
    i18n.set_language(ui)
    prompts = PromptsConfig(word_lookup="zh instructions", word_lookup_en="en instructions")
    for target in ("auto", "", "自动检测", expected):
        assert build_translate_prompt(
            "apple", target, prompts, prefer_word_lookup=True, dictionary_language=preference
        ) == (("en instructions" if expected == "en" else "zh instructions"), "dictionary", expected)
    other = "zh-CN" if expected == "en" else "en"
    for word, target in (("apple", other), ("apple", "ja"), ("two words", "auto")):
        prompt, source, _ = build_translate_prompt(
            word, target, prompts, prefer_word_lookup=True, dictionary_language=preference
        )
        assert source != "dictionary" and "instructions" not in prompt
    assert build_write_prompt("Hello", "formal", prompts)[0] == prompts.formal_en


def test_legacy_chinese_cache_isolation_and_untouched_favorites(tmp_path: Path):
    cache = tmp_path / "dict_cache.json"
    cache.write_text(json.dumps({"apple": {"text": "苹果", "ts": 10}}), encoding="utf-8")
    store = DictionaryStore(tmp_path)
    store.toggle_favorite("apple", "苹果")
    favorites = tmp_path / "vocabulary.json"
    original = favorites.read_bytes()
    assert store.get_cached("Apple", "zh-CN") == "苹果"
    assert store.get_cached("APPLE", "en") is None
    store.put_cached("apple", "fruit", "en")
    store = DictionaryStore(tmp_path)
    assert store.get_cached("APPLE", "zh-CN") == "苹果"
    assert store.get_cached("Apple", "en") == "fruit"
    store.put_cached("apple", "苹果树", "zh-CN")
    assert store.get_cached("apple", "en") == "fruit"
    assert store.get_cached("apple", "zh-CN") == "苹果树"
    for language, title, date in (("en", "Vocabulary", "Saved on"), ("zh-CN", "生词本", "收藏时间")):
        i18n.set_language(language)
        store.export_favorites(tmp_path / "out.md")
        exported = (tmp_path / "out.md").read_text(encoding="utf-8")
        assert title in exported and date in exported and "苹果" in exported
    assert favorites.read_bytes() == original


def test_queued_api_errors_and_hotkey_validation_follow_locale():
    i18n.set_language("zh-CN")
    error = LLMClient._map_http_status(401)
    assert "认证" in error.user_message
    i18n.set_language("en")
    assert "Authentication failed (401)" in i18n.render(error.user_message)
    with pytest.raises(ValueError, match="Unsupported key"):
        parse_hotkey("Ctrl+UnknownKey")


def test_english_template_and_english_config_comments():
    text = (Path(__file__).resolve().parents[1] / "config.example.toml").read_text(encoding="utf-8")
    assert all(line.isascii() for line in text.splitlines() if line.startswith("#"))
    data = tomllib.loads(text)
    assert data["ui"] == {"ui_language": "auto", "dictionary_language": "auto", "theme": "auto"}
    prompt = data["prompts"]["word_lookup_en"]
    assert prompt == PromptsConfig().word_lookup_en
    assert "UK /" in prompt and "US /" in prompt and "e.g." in prompt
