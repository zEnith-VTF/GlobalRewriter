"""Lightweight Unicode-based language detection for Chinese/English routing."""

from __future__ import annotations

import re

AUTO_TARGET_OPTION = "自动 (中↔英)"
_SINGLE_EN_WORD_RE = re.compile(r"^[A-Za-z][A-Za-z'’\-]{0,34}$")


def is_single_english_word(text: str) -> bool:
    """Return True if trimmed text is a single English word (suitable for dictionary lookup)."""
    cleaned = text.strip()
    if not cleaned:
        return False
    return bool(_SINGLE_EN_WORD_RE.match(cleaned))


def count_scripts(text: str) -> tuple[int, int]:
    """Return (cjk_char_count, latin_letter_count)."""
    cjk = 0
    latin = 0
    for ch in text:
        code = ord(ch)
        if (
            0x4E00 <= code <= 0x9FFF
            or 0x3400 <= code <= 0x4DBF
            or 0xF900 <= code <= 0xFAFF
            or 0x20000 <= code <= 0x2A6DF
        ):
            cjk += 1
        elif (0x41 <= code <= 0x5A) or (0x61 <= code <= 0x7A):
            latin += 1
    return cjk, latin


def is_chinese_or_mixed(text: str) -> bool:
    """Return True if text is Chinese or Chinese-dominant mixed Chinese/English."""
    cjk, latin = count_scripts(text)
    if cjk == 0:
        return False
    if latin == 0:
        return True
    ratio = cjk / (cjk + latin)
    return ratio >= 0.15 or (cjk >= 2 and latin <= 20)


def resolve_translation_direction(
    text: str,
    target_option: str,
) -> tuple[str, str]:
    """Return (source_label, target_language) for the Translate tab."""
    is_zh = is_chinese_or_mixed(text)
    cleaned = (target_option or "").strip()

    if not cleaned or cleaned == AUTO_TARGET_OPTION:
        if is_zh:
            return "中文", "English"
        return "English", "简体中文"

    cjk, latin = count_scripts(text)
    if is_zh:
        source_label = "中文"
    elif latin > 0 and cjk == 0:
        source_label = "English"
    else:
        source_label = "自动检测"
    return source_label, cleaned
