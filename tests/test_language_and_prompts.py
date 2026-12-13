"""Tests for Chinese/English detection, translation routing, and prompt selection."""

from __future__ import annotations

from global_rewriter.i18n import tr
from global_rewriter.config import PromptsConfig
from global_rewriter.controller import resolve_hotkey_mode
from global_rewriter.language import (
    AUTO_TARGET_OPTION,
    is_chinese_or_mixed,
    is_single_english_word,
    resolve_translation_direction,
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
