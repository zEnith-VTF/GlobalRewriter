"""Prompt assembly for hotkey modes, Translate tab, and Write tab."""

from __future__ import annotations

from global_rewriter.config import PromptsConfig
from global_rewriter.language import (
    AUTO_TARGET_OPTION,
    is_chinese_or_mixed,
    is_single_english_word,
    resolve_translation_direction,
)

MODE_LABELS: dict[str, str] = {
    "idiomatic": "地道英文",
    "formal": "正式英文",
    "polish": "润色英文",
}

WRITE_TONES: tuple[tuple[str, str], ...] = (
    ("idiomatic", "地道"),
    ("formal", "正式"),
    ("casual", "随意"),
    ("grammar", "只修语法"),
)

MODE_TO_WRITE_TONE: dict[str, str] = {
    "idiomatic": "idiomatic",
    "formal": "formal",
    "polish": "idiomatic",
}


def build_hotkey_prompt(mode: str, prompts: PromptsConfig) -> str:
    """Resolve the system prompt for a hotkey rewrite mode."""
    if mode == "formal":
        return prompts.formal
    if mode == "polish":
        return prompts.polish
    return prompts.idiomatic


def build_translate_prompt(
    text: str,
    target_option: str,
    prompts: PromptsConfig,
    *,
    prefer_word_lookup: bool = False,
) -> tuple[str, str, str]:
    """Return (system_prompt, source_label, resolved_target_lang).

    When `prefer_word_lookup` is True (e.g. webpage double-click) and `text` is a single
    English word targeting Auto or Simplified Chinese, use the concise dictionary prompt.
    """
    source_label, target_lang = resolve_translation_direction(text, target_option)
    if (
        prefer_word_lookup
        and is_single_english_word(text)
        and target_option in ("", AUTO_TARGET_OPTION, "简体中文")
    ):
        return prompts.word_lookup, "词典", "简体中文"

    template = prompts.translate
    if "{target_lang}" in template:
        system_prompt = template.replace("{target_lang}", target_lang)
    else:
        system_prompt = f"{template}\nTarget language: {target_lang}"
    return system_prompt, source_label, target_lang


def build_write_prompt(
    text: str,
    tone: str,
    prompts: PromptsConfig,
    custom_instruction: str = "",
) -> tuple[str, str]:
    """Return (system_prompt, mode_hint) for the Write tab, supporting custom instructions."""
    zh = is_chinese_or_mixed(text)
    mode_hint = "中→英改写" if zh else "英文润色"

    if tone == "formal":
        base_prompt = prompts.formal if zh else prompts.formal_en
    elif tone == "casual":
        base_prompt = prompts.casual
    elif tone == "grammar":
        base_prompt = prompts.grammar_zh if zh else prompts.grammar_en
    else:
        base_prompt = prompts.idiomatic if zh else prompts.polish

    extra = (custom_instruction or "").strip()
    if extra:
        combined = (
            f"{base_prompt}\n\n"
            f"Additional user instruction (highest priority while keeping output clean with no explanations): "
            f"{extra}"
        )
        return combined, "自定义改写"

    return base_prompt, mode_hint
