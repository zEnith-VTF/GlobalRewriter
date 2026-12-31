"""Lightweight Unicode-based language detection for Chinese/English routing."""

from __future__ import annotations

import re

from global_rewriter.i18n import STRINGS, tr

AUTO_TARGET_OPTION = "auto"
TARGET_IDS = ("auto", "en", "zh-CN", "zh-TW", "ja", "ko", "fr", "de", "es", "pt", "it", "ru")
# Normalize only built-in names, leaving user-defined translation targets intact.
_ALIASES = {
    "自动检测": "auto", "Auto": "auto", "自动": "auto", "中文": "zh-CN",
    "繁體中文": "zh-TW", "日本語": "ja", "한국어": "ko", "Français": "fr",
    "Deutsch": "de", "Español": "es", "Português": "pt", "Italiano": "it", "Русский": "ru",
}
for _table in STRINGS.values():
    _ALIASES.update({_table[code]: code for code in TARGET_IDS})


def target_id(value: str) -> str:
    cleaned = (value or "").strip()
    return _ALIASES.get(cleaned, cleaned or AUTO_TARGET_OPTION)


def target_label(code: str) -> str:
    return tr(code) if code in TARGET_IDS or code in ("zh", "detected") else code


_WRITE_IDS = {code.casefold(): code for code in (*TARGET_IDS, "same")}
_WRITE_IDS.update({name.casefold(): code for name, code in _ALIASES.items()})
_WRITE_IDS.update({table["same"].casefold(): "same" for table in STRINGS.values()})


def write_language_id(value: object, *, fallback: str = "same") -> str:
    """Normalize built-in choices while retaining custom language names."""
    if not isinstance(value, str):
        return fallback
    name = value.strip()
    if not name.isprintable() or not any(ch.isalpha() for ch in name):
        return fallback
    code = _WRITE_IDS.get(name.casefold(), name)
    return fallback if code == AUTO_TARGET_OPTION else code


def write_language_options(languages: tuple[str, ...]) -> tuple[str, ...]:
    choices = ("same", "en", "zh-CN", *(write_language_id(lang) for lang in languages))
    return tuple(dict.fromkeys(choices))


def write_language_label(code: str) -> str:
    return tr("same") if code == "same" else target_label(code)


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
    """Return stable (source_id, target_id) for the Translate tab."""
    is_zh = is_chinese_or_mixed(text)
    target = target_id(target_option)
    if target == AUTO_TARGET_OPTION:
        return ("zh", "en") if is_zh else ("en", "zh-CN")

    cjk, latin = count_scripts(text)
    source = "zh" if is_zh else ("en" if latin and not cjk else "detected")
    return source, target
