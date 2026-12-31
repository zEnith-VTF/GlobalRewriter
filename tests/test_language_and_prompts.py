"""Tests for Chinese/English detection, translation routing, and prompt selection."""

from __future__ import annotations

import json
import tomllib
from pathlib import Path

import pytest

from global_rewriter.i18n import Message, tr
from global_rewriter.config import (
    DEFAULT_TARGET_LANGUAGES, PromptsConfig, _render_fallback_toml, load_config, load_state, save_state,
)
from global_rewriter.controller import resolve_hotkey_mode
from global_rewriter.language import (
    AUTO_TARGET_OPTION,
    is_chinese_or_mixed,
    is_single_english_word,
    resolve_translation_direction,
    write_language_options,
)
from global_rewriter.prompts import (
    build_hotkey_prompt,
    build_translate_prompt,
    build_write_prompt,
)


def test_language_detection_cases() -> None:
    assert is_chinese_or_mixed("这个功能我明天再看一下，有问题再找你") is True
    assert is_chinese_or_mixed("这个 PR 的 API design 有点问题，麻烦 review 一下") is True
    assert is_chinese_or_mixed("CI 跑挂了") is True
    assert is_chinese_or_mixed("Please take a look at this PR when you have a moment.") is False
    assert is_chinese_or_mixed("I visited 北京 last summer and really enjoyed the food there.") is False


def test_translation_direction_auto_and_explicit() -> None:
    assert resolve_translation_direction("你好世界", AUTO_TARGET_OPTION) == ("zh", "en")
    assert resolve_translation_direction("Hello world", AUTO_TARGET_OPTION) == ("en", "zh-CN")
    assert resolve_translation_direction("你好世界", "日本語") == ("zh", "ja")
    assert resolve_translation_direction("Hello world", "Français") == ("en", "fr")


def test_write_tab_prompts_zh_vs_en() -> None:
    prompts = PromptsConfig()

    p_zh_id, hint_zh = build_write_prompt("明天再看一下", "idiomatic", prompts)
    assert p_zh_id == prompts.idiomatic
    assert hint_zh == tr("rewrite")

    p_en_id, hint_en = build_write_prompt("I will check tomorrow.", "idiomatic", prompts)
    assert p_en_id == prompts.polish
    assert hint_en == tr("polish")

    p_zh_f, _ = build_write_prompt("请查收附件", "formal", prompts)
    p_en_f, _ = build_write_prompt("Please find attached.", "formal", prompts)
    assert p_zh_f == prompts.formal
    assert p_en_f == prompts.formal_en

    p_zh_g, _ = build_write_prompt("他昨天去公园了", "grammar", prompts)
    p_en_g, _ = build_write_prompt("He go to park yesterday.", "grammar", prompts)
    assert p_zh_g == prompts.grammar_zh
    assert p_en_g == prompts.grammar_en

    p_casual, _ = build_write_prompt("回头聊", "casual", prompts)
    assert p_casual == prompts.casual


def test_translate_prompt_substitution() -> None:
    prompts = PromptsConfig()
    sys_prompt, src, tgt = build_translate_prompt("测试", AUTO_TARGET_OPTION, prompts)
    assert src == "zh"
    assert tgt == "en"
    assert "English" in sys_prompt
    assert "{target_lang}" not in sys_prompt


@pytest.mark.parametrize("code,native,english,chinese", [
    ("pt", "Português", "Portuguese", "葡萄牙语"),
    ("it", "Italiano", "Italian", "意大利语"),
    ("ru", "Русский", "Russian", "俄语"),
])
def test_language_presets_route_by_code_and_name(code, native, english, chinese):
    for name in (code, native, english, chinese):
        prompt, source, target = build_translate_prompt("测试", name, PromptsConfig())
        assert (source, target) == ("zh", code)
        assert english in prompt
    assert write_language_options((code, native, english, chinese)) == ("same", "en", "zh-CN", code)


def test_single_english_word_lookup_routing() -> None:
    prompts = PromptsConfig()
    assert is_single_english_word("era") is True
    assert is_single_english_word("era ") is True  # Chromium double-click trailing space
    assert is_single_english_word("well-known") is True
    assert is_single_english_word("don't") is True
    assert is_single_english_word("end of an era") is False
    assert is_single_english_word("时代") is False
    assert is_single_english_word("12345") is False

    # Single English word with prefer_word_lookup -> dictionary prompt
    p_dict, src_d, tgt_d = build_translate_prompt(
        "era ", AUTO_TARGET_OPTION, prompts, prefer_word_lookup=True, dictionary_language="zh-CN"
    )
    assert p_dict == prompts.word_lookup
    assert src_d == "dictionary"
    assert tgt_d == "zh-CN"

    # Explicit non-Chinese target -> regular translation prompt
    p_jp, _, tgt_jp = build_translate_prompt(
        "era", "日本語", prompts, prefer_word_lookup=True
    )
    assert p_jp != prompts.word_lookup
    assert tgt_jp == "ja"

    # Multi-word English sentence -> regular translation prompt
    p_sent, src_s, tgt_s = build_translate_prompt(
        "The end of an era", AUTO_TARGET_OPTION, prompts, prefer_word_lookup=True
    )
    assert p_sent != prompts.word_lookup
    assert (src_s, tgt_s) == ("en", "zh-CN")


def test_hotkey_mode_option_a_resolution() -> None:
    prompts = PromptsConfig()
    assert resolve_hotkey_mode("idiomatic", "idiomatic") == "idiomatic"
    assert resolve_hotkey_mode("idiomatic", "formal") == "formal"
    assert resolve_hotkey_mode("idiomatic", "polish") == "polish"
    assert resolve_hotkey_mode("formal", "idiomatic") == "formal"
    assert resolve_hotkey_mode("polish", "idiomatic") == "polish"
    assert build_hotkey_prompt("formal", prompts) == prompts.formal
    assert build_hotkey_prompt("polish", prompts) == prompts.polish
    assert build_hotkey_prompt("idiomatic", prompts) == prompts.idiomatic


def test_write_prompt_custom_instruction() -> None:
    prompts = PromptsConfig()
    sys_prompt, hint = build_write_prompt(
        "I think this takes two days.",
        "formal",
        prompts,
        custom_instruction="改成英文 GitHub PR 评论风格",
    )
    assert hint == tr("custom")
    assert prompts.formal_en in sys_prompt
    assert "改成英文 GitHub PR 评论风格" in sys_prompt

    # Blank / whitespace custom instruction preserves default hint
    plain_prompt, plain_hint = build_write_prompt(
        "I think this takes two days.",
        "formal",
        prompts,
        custom_instruction="   ",
    )
    assert plain_prompt == prompts.formal_en
    assert plain_hint == tr("polish")


TONES = [("idiomatic", "idiomatic"), ("formal", "professional"), ("casual", "casual"), ("grammar", "fewest edits")]


@pytest.mark.parametrize("tone,marker", TONES)
@pytest.mark.parametrize("text", [
    "明天再看一下。", "He go home.", "見直してください。", "Morgen prüfe ich es.",
    "Mira esto mañana.", "Vérifiez demain.", "확인해 주세요.", "请 review 这个 PR\n@lee 🙂",
])
def test_same_language_never_forces_translation(text, tone, marker):
    prompt, hint = build_write_prompt(text, tone, PromptsConfig(), output_language="same")
    assert "same language as the input" in prompt and "Do not translate" in prompt
    assert "mixed-language" in prompt and "English" not in prompt
    assert marker in prompt and "{tone_instruction}" not in prompt
    assert all(value in prompt for value in (
        "technical terms", "code", "proper names", "URLs", "@mentions", "emoji", "line breaks",
        "only the revised text", "explanations", "quotes",
    ))
    assert isinstance(hint, Message) and hint.key == "write_same"


@pytest.mark.parametrize("tone,marker", TONES)
@pytest.mark.parametrize("language,target", [
    ("zh-CN", "Simplified Chinese"), ("zh-TW", "Traditional Chinese"), ("ja", "Japanese"),
    ("ko", "Korean"), ("fr", "French"), ("de", "German"), ("es", "Spanish"),
    ("pt", "Portuguese"), ("it", "Italian"), ("ru", "Russian"),
    ("Latin (classical)", "Latin (classical)"),
])
def test_write_target_language_and_tone(language, target, tone, marker):
    prompt, hint = build_write_prompt("请确认", tone, PromptsConfig(), output_language=language)
    assert target in prompt and marker in prompt
    assert "{" not in prompt and "English" not in prompt
    assert isinstance(hint, Message) and hint.key == "write_target"


@pytest.mark.parametrize("language", ["en", "same", "ja", "Latin (classical)"])
def test_custom_instruction_takes_priority_in_all_languages(language):
    prompts = PromptsConfig(formal_en="my exact English template")
    base, _ = build_write_prompt("Short.", "formal", prompts, output_language=language)
    prompt, hint = build_write_prompt("Short.", "formal", prompts, "  Use one sentence.  ", language)
    assert prompt.startswith(base) and "highest priority" in prompt and prompt.endswith("Use one sentence.")
    assert hint.key == "custom"
    if language == "en":
        assert base == prompts.formal_en


@pytest.mark.parametrize("template", [
    "Keep {json} literal.", "{target_lang} first.", "{tone_instruction} first.",
    "Use {target_lang}. {tone_instruction}",
])
def test_custom_write_templates_fill_only_known_slots(tmp_path, template):
    path = tmp_path / "config.toml"
    path.write_text(
        '[prompts]\nwrite_same_language = "No translation please."\n'
        f'write_target = "{template}"\n', encoding="utf8",
    )
    cfg, _ = load_config(path)
    assert cfg.hotkeys.output_language == "en"
    prompt, _ = build_write_prompt("Hallo", "casual", cfg.prompts, output_language="日本語")
    assert prompt.count("Japanese") == 1 and prompt.count("casual") == 1
    assert "{target_lang}" not in prompt and "{tone_instruction}" not in prompt
    assert ("{json}" in prompt) == ("{json}" in template)
    same, _ = build_write_prompt("Hallo", "formal", cfg.prompts, output_language="same")
    assert same.startswith("No translation please.") and "professional" in same


def test_write_language_options_and_template_defaults():
    assert write_language_options(("auto", "English", "日语", "zh-cn", "日本語", " Latin ", "same")) == (
        "same", "en", "zh-CN", "ja", "Latin",
    )
    for source in (Path("config.example.toml").read_text(encoding="utf8"), _render_fallback_toml()):
        data = tomllib.loads(source)
        assert data["translation"]["target_languages"] == list(DEFAULT_TARGET_LANGUAGES)
        assert data["hotkeys"]["output_language"] == "en" and data["schema_version"] == 2
        assert data["prompts"]["write_same_language"] == PromptsConfig.write_same_language
        assert data["prompts"]["write_target"] == PromptsConfig.write_target


@pytest.mark.parametrize("invalid", [None, 9, [], {}, " ", "auto", "not-configured", "fr\nja"])
def test_write_state_defaults_and_unknown_language_fallback(tmp_path, invalid):
    path = tmp_path / "state.json"
    path.write_text('{"schema_version":2,"last_write_tone":"formal"}', encoding="utf8")
    assert load_state(path).last_write_lang == "same"
    path.write_text(json.dumps({"schema_version": 2, "last_write_lang": invalid, "unrelated": 42}), encoding="utf8")
    state = load_state(path)
    assert state.last_write_lang == "same"
    state.last_write_lang = " 日本語 "
    assert save_state(state, path)
    data = json.loads(path.read_bytes())
    assert data["last_write_lang"] == "ja" and data["schema_version"] == 2 and data["unrelated"] == 42
