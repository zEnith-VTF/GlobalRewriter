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
    write_language_id,
)

MODE_LABELS = {key: f"mode_{key}" for key in ("idiomatic", "formal", "polish")}
WRITE_TONES = ("idiomatic", "formal", "casual", "grammar")
_TONE_INSTRUCTIONS = {
    "idiomatic": "Use natural, idiomatic phrasing and retain the original register.",
    "formal": "Use a clear, formal and professional tone suitable for work correspondence.",
    "casual": "Use a relaxed, casual tone that sounds conversational without adding slang.",
    "grammar": "Correct grammar, spelling and punctuation only. Make the fewest edits needed in the output language.",
    "polish": "Polish grammar and awkward phrasing while preserving the author's voice and style.",
}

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
    output_language: str = "en",
) -> tuple[str, str]:
    """Return (system_prompt, mode_hint) for the Write tab, supporting custom instructions."""
    language = write_language_id(output_language, fallback="en")
    if language == "en":
        # Preserve the original templates verbatim, including user overrides.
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
    else:
        instruction = _TONE_INSTRUCTIONS.get(tone, _TONE_INSTRUCTIONS["idiomatic"])
        if language == "same":
            mode_hint = Message("write_same")
            base_prompt = prompts.write_same_language
        else:
            mode_hint = Message("write_target")
            base_prompt = prompts.write_target
            if "{target_lang}" not in base_prompt:
                base_prompt += "\nOutput language: {target_lang}."
        if "{tone_instruction}" not in base_prompt:
            base_prompt += "\n{tone_instruction}"
        # Substitute only the two known slots. Leave unrelated braces in custom templates intact.
        base_prompt = base_prompt.replace("{tone_instruction}", instruction)
        if language != "same":
            target = STRINGS["en"][language] if language in TARGET_IDS else language
            base_prompt = base_prompt.replace("{target_lang}", target)

    extra = (custom_instruction or "").strip()
    if extra:
        combined = (
            f"{base_prompt}\n\n"
            f"Additional user instruction (highest priority while keeping output clean with no explanations): "
            f"{extra}"
        )
        return combined, Message("custom")

    return base_prompt, mode_hint
