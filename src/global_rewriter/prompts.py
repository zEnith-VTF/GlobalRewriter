"""Prompt assembly for hotkey modes, Translate tab, and Write tab."""

from __future__ import annotations

from global_rewriter.i18n import STRINGS, Message, dictionary_language as effective_dictionary_language
from global_rewriter.config import PromptsConfig
from global_rewriter.language import (
    AUTO_TARGET_OPTION,
    TARGET_IDS,
    target_id,
    is_chinese_or_mixed,
    is_single_english_word,
    resolve_translation_direction,
)

MODE_LABELS = {key: f"mode_{key}" for key in ("idiomatic", "formal", "polish")}
WRITE_TONES = ("idiomatic", "formal", "casual", "grammar")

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
    dictionary_language: str = "auto",
) -> tuple[str, str, str]:
    """Return the prompt, source ID or dictionary marker, and resolved target ID."""
    definitions = effective_dictionary_language(dictionary_language)
    if (
        prefer_word_lookup
        and is_single_english_word(text)
        and target_id(target_option) in (AUTO_TARGET_OPTION, definitions)
    ):
        prompt = prompts.word_lookup_en if definitions == "en" else prompts.word_lookup
        return prompt, "dictionary", definitions

    source_id, target = resolve_translation_direction(text, target_option)
    target_lang = STRINGS["en"][target] if target in TARGET_IDS else target
    template = prompts.translate
    if "{target_lang}" in template:
        system_prompt = template.replace("{target_lang}", target_lang)
    else:
        system_prompt = f"{template}\nTarget language: {target_lang}"
    return system_prompt, source_id, target


def build_write_prompt(
    text: str,
    tone: str,
    prompts: PromptsConfig,
    custom_instruction: str = "",
) -> tuple[str, str]:
    """Return (system_prompt, mode_hint) for the Write tab, supporting custom instructions."""
    zh = is_chinese_or_mixed(text)
    mode_hint = Message("rewrite" if zh else "polish")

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
        return combined, Message("custom")

    return base_prompt, mode_hint
