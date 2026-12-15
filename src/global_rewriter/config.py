"""Configuration (TOML) and lightweight UI state (JSON) management."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import tomllib
from collections.abc import Callable, Iterator
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from global_rewriter.i18n import LANGUAGES, STRINGS, resolve_language, tr
from global_rewriter.language import TARGET_IDS, target_id, write_language_id, write_language_options
from global_rewriter.logging_setup import register_secret
from global_rewriter.migrations import (
    CURRENT_CONFIG_SCHEMA_VERSION,
    UnsupportedSchema,
    atomic_write,
    encode_toml,
    load_state_data,
    migrate_config,
    read_writable_config,
    schema_version,
    state_bytes,
)
from global_rewriter import APP_NAME
from global_rewriter.ui.theme import THEMES

logger = logging.getLogger("global_rewriter.config")

DEFAULT_IDIOMATIC_PROMPT = (
    "You are a native English writer. Rewrite the user's text (usually Chinese, "
    "sometimes mixed with English) into natural, idiomatic English that a fluent "
    "native speaker would actually write. Do not translate word for word; "
    "restructure sentences when needed. Keep the original meaning, tone and level "
    "of formality. Keep technical terms, code, names, URLs, @mentions, emoji and "
    "line breaks unchanged. Output only the rewritten English text, with no quotes, "
    "explanations or prefixes."
)

DEFAULT_FORMAL_PROMPT = (
    "You are a native English writer. Rewrite the user's text (usually Chinese, "
    "sometimes mixed with English) into natural, idiomatic English that a fluent "
    "native speaker would actually write. Do not translate word for word; "
    "restructure sentences when needed. Use a clear, polite, professional tone "
    "suitable for email or work communication. Keep technical terms, code, names, "
    "URLs, @mentions, emoji and line breaks unchanged. Output only the rewritten "
    "English text, with no quotes, explanations or prefixes."
)

DEFAULT_POLISH_PROMPT = (
    "Polish the user's English text so it reads naturally and idiomatically, "
    "fixing grammar and awkward phrasing. Keep the meaning, tone and formatting. "
    "Output only the revised text."
)

DEFAULT_CASUAL_PROMPT = (
    "You are a native English writer. Rewrite or polish the user's text (if Chinese "
    "or mixed, convert to English first) into casual, relaxed, natural everyday "
    "English as a native speaker would message a friend or close colleague. Keep "
    "the original meaning, technical terms, code, names, URLs, @mentions, emoji "
    "and line breaks unchanged. Output only the revised English text, with no "
    "quotes, explanations or prefixes."
)

DEFAULT_FORMAL_EN_PROMPT = (
    "Rewrite the user's English text in a clear, polite, professional tone suitable "
    "for email or work communication while fixing grammar and awkward phrasing. "
    "Keep the original meaning, technical terms, code, names, URLs, @mentions, "
    "emoji and line breaks unchanged. Output only the revised English text, with "
    "no quotes, explanations or prefixes."
)

DEFAULT_GRAMMAR_EN_PROMPT = (
    "Fix only grammar, spelling, punctuation, and clear phrasing errors in the "
    "user's English text. Make minimal edits and preserve the original wording, "
    "tone, technical terms, code, names, URLs, @mentions, emoji and line breaks. "
    "Output only the corrected English text, with no quotes, explanations or prefixes."
)

DEFAULT_GRAMMAR_ZH_PROMPT = (
    "Translate the user's Chinese (or mixed) text into accurate, grammatically "
    "clean English with minimal stylistic embellishment. Keep technical terms, "
    "code, names, URLs, @mentions, emoji and line breaks unchanged. Output only "
    "the English text, with no quotes, explanations or prefixes."
)

DEFAULT_TRANSLATE_PROMPT = (
    "You are a professional translator. Translate the user's text accurately and "
    "naturally into {target_lang}. Keep technical terms, code, names, URLs, "
    "@mentions, emoji and line breaks unchanged. Output only the translated text, "
    "with no quotes, explanations or prefixes."
)

DEFAULT_WORD_LOOKUP_PROMPT = (
    "You are a concise English-Chinese dictionary. For the user's English word, "
    "output in this clean compact plain-text format (no markdown stars or code fences):\n"
    "<word>   英 /.../   美 /.../\n\n"
    "<pos>. <concise Chinese definitions separated by ；>\n"
    "(up to 3 most common parts of speech, one per line)\n\n"
    "例：<one short natural English example sentence>\n"
    "    <concise Chinese translation of the example>"
)

_WRITE_RULES = (
    "Preserve meaning, technical terms, code, proper names, URLs, @mentions, emoji and line breaks. "
    "Output only the revised text, without explanations, prefixes or surrounding quotes."
)
DEFAULT_WRITE_SAME_LANGUAGE_PROMPT = (
    "Revise the text in the same language as the input. Do not translate it. "
    "For mixed-language text, keep each passage in its original language. {tone_instruction} "
    + _WRITE_RULES
)
DEFAULT_WRITE_TARGET_PROMPT = (
    "Write naturally in {target_lang}. Translate only if needed. {tone_instruction} " + _WRITE_RULES
)

DEFAULT_WORD_LOOKUP_EN_PROMPT = (
    "You are a concise English dictionary. For the user's English word, write only in English, "
    "using plain text without Markdown stars or code fences. Give UK and US IPA, up to three common "
    "parts of speech with clear, short English definitions, and one natural English example. Use this format:\n"
    "<word>   UK /.../   US /.../\n\n"
    "<pos>. <short English definition>\n\n"
    "e.g. <one natural English sentence>"
)

DEFAULT_DOUBLE_CLICK_TRANSLATE_PROCESSES: tuple[str, ...] = (
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
)

DEFAULT_TARGET_LANGUAGES = TARGET_IDS

DEFAULT_BLACKLIST_PROCESSES: tuple[str, ...] = (
    "eldenring.exe",
    "cs2.exe",
    "valorant-win64-shipping.exe",
    "genshinimpact.exe",
)

DEFAULT_NO_CLIPBOARD_PROCESSES: tuple[str, ...] = (
    "windowsterminal.exe",
    "cmd.exe",
    "powershell.exe",
    "pwsh.exe",
    "conhost.exe",
    "explorer.exe",
)


@dataclass(frozen=True)
class ApiConfig:
    base_url: str = "https://api.openai.com/v1"
    model: str = "gpt-4o-mini"
    temperature: float = 0.3
    timeout_seconds: float = 20.0
    proxy: str = ""
    online_pronunciation: bool = True


@dataclass(frozen=True)
class FloatingIconConfig:
    enabled: bool = True
    alt_only: bool = False
    double_click_auto_translate: bool = True
    trigger_delay_ms: int = 150
    auto_hide_ms: int = 3000
    max_selection_chars: int = 5000
    double_click_translate_processes: frozenset[str] = field(
        default_factory=lambda: frozenset(DEFAULT_DOUBLE_CLICK_TRANSLATE_PROCESSES)
    )
    blacklist_processes: frozenset[str] = field(
        default_factory=lambda: frozenset(DEFAULT_BLACKLIST_PROCESSES)
    )
    no_clipboard_fallback_processes: frozenset[str] = field(
        default_factory=lambda: frozenset(DEFAULT_NO_CLIPBOARD_PROCESSES)
    )


@dataclass(frozen=True)
class HotkeyConfig:
    idiomatic: str = "Ctrl+Alt+E"
    formal: str = "Ctrl+Alt+F"
    polish: str = "Ctrl+Alt+G"
    undo: str = "Ctrl+Alt+Z"
    output_language: str = "en"
    screenshot_ocr: str = "Ctrl+Alt+Q"


@dataclass(frozen=True)
class OcrConfig:
    enabled: bool = True
    engine: str = "windows"
    language: str = "auto"
    vision_model: str = ""
    auto_fallback_to_vision: bool = False


@dataclass(frozen=True)
class TranslationConfig:
    target_languages: tuple[str, ...] = DEFAULT_TARGET_LANGUAGES


@dataclass(frozen=True)
class UiConfig:
    ui_language: str = "auto"
    dictionary_language: str = "auto"
    theme: str = "auto"


@dataclass(frozen=True)
class DictionaryConfig:
    offline_enabled: bool = True
    pack_manifest_url: str = ""


@dataclass(frozen=True)
class PromptsConfig:
    idiomatic: str = DEFAULT_IDIOMATIC_PROMPT
    formal: str = DEFAULT_FORMAL_PROMPT
    polish: str = DEFAULT_POLISH_PROMPT
    casual: str = DEFAULT_CASUAL_PROMPT
    formal_en: str = DEFAULT_FORMAL_EN_PROMPT
    grammar_en: str = DEFAULT_GRAMMAR_EN_PROMPT
    grammar_zh: str = DEFAULT_GRAMMAR_ZH_PROMPT
    translate: str = DEFAULT_TRANSLATE_PROMPT
    word_lookup: str = DEFAULT_WORD_LOOKUP_PROMPT
    word_lookup_en: str = DEFAULT_WORD_LOOKUP_EN_PROMPT
    write_same_language: str = DEFAULT_WRITE_SAME_LANGUAGE_PROMPT
    write_target: str = DEFAULT_WRITE_TARGET_PROMPT


@dataclass(frozen=True)
class AppConfig:
    api: ApiConfig = field(default_factory=ApiConfig)
    floating_icon: FloatingIconConfig = field(default_factory=FloatingIconConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    translation: TranslationConfig = field(default_factory=TranslationConfig)
    prompts: PromptsConfig = field(default_factory=PromptsConfig)
    ui: UiConfig = field(default_factory=UiConfig)
    dictionary: DictionaryConfig = field(default_factory=DictionaryConfig)
    schema_version: int = CURRENT_CONFIG_SCHEMA_VERSION
    has_plaintext_api_key: bool = False
    plaintext_nonempty: bool = False
    loaded_from_disk: bool = field(default=True, compare=False)
    ocr: OcrConfig = field(default_factory=OcrConfig)


@dataclass
class UiState:
    last_tab: str = "translate"  # "translate" | "write"
    last_target_lang: str = "auto"
    last_write_tone: str = "idiomatic"  # "idiomatic" | "formal" | "casual" | "grammar"
    active_mode: str = "idiomatic"  # "idiomatic" | "formal" | "polish"
    floating_enabled: bool | None = None
    alt_only: bool | None = None
    double_click_auto_translate: bool | None = None
    popup_width: int = 420
    popup_height: int = 300
    schema_version: int = CURRENT_CONFIG_SCHEMA_VERSION
    legacy_key_slot: str = ""  # First configured remote slot or "done". Never the credential.
    last_write_lang: str = "same"
    onboarding_completed: bool = False


def get_app_data_dir() -> Path:
    appdata = os.environ.get("APPDATA")
    base = Path(appdata) if appdata else Path.home()
    return base / APP_NAME


def get_config_path(app_data_dir: Path | None = None) -> Path:
    return (app_data_dir or get_app_data_dir()) / "config.toml"


def get_state_path(app_data_dir: Path | None = None) -> Path:
    return (app_data_dir or get_app_data_dir()) / "state.json"


def _find_example_config_path() -> Path | None:
    if getattr(sys, "frozen", False):
        meipass = getattr(sys, "_MEIPASS", None)
        if meipass:
            candidate = Path(meipass) / "config.example.toml"
            if candidate.is_file():
                return candidate
    # Source checkout layout: <repo>/src/global_rewriter/config.py -> <repo>/config.example.toml
    repo_root = Path(__file__).resolve().parent.parent.parent
    candidate = repo_root / "config.example.toml"
    if candidate.is_file():
        return candidate
    return None


def _render_fallback_toml() -> str:
    """Fallback TOML content if config.example.toml cannot be found."""
    bl = ", ".join(f'"{p}"' for p in DEFAULT_BLACKLIST_PROCESSES)
    nc = ", ".join(f'"{p}"' for p in DEFAULT_NO_CLIPBOARD_PROCESSES)
    langs = ", ".join(f'"{x}"' for x in DEFAULT_TARGET_LANGUAGES)
    return (
        "# GlobalRewriter settings. Never store API keys here.\n"
        f"schema_version = {CURRENT_CONFIG_SCHEMA_VERSION}\n\n"
        "[ui]\n"
        'theme = "auto"\n'
        'ui_language = "auto"\n'
        'dictionary_language = "auto"\n\n'
        "[dictionary]\n"
        "offline_enabled = true\n"
        'pack_manifest_url = ""\n\n'
        "[api]\n"
        'base_url = "https://api.openai.com/v1"\n'
        'model = "gpt-4o-mini"\n'
        "temperature = 0.3\n"
        "timeout_seconds = 20\n"
        'proxy = ""\n'
        f"online_pronunciation = {str(ApiConfig.online_pronunciation).lower()}\n\n"
        "[floating_icon]\n"
        "enabled = true\n"
        "alt_only = false\n"
        "trigger_delay_ms = 150\n"
        "auto_hide_ms = 3000\n"
        "max_selection_chars = 5000\n"
        f"blacklist_processes = [{bl}]\n"
        f"no_clipboard_fallback_processes = [{nc}]\n\n"
        "[hotkeys]\n"
        'idiomatic = "Ctrl+Alt+E"\n'
        'formal = "Ctrl+Alt+F"\n'
        'polish = "Ctrl+Alt+G"\n'
        'undo = "Ctrl+Alt+Z"\n'
        'screenshot_ocr = "Ctrl+Alt+Q"\n'
        'output_language = "en"\n\n'
        "[ocr]\n"
        "enabled = true\n"
        'engine = "windows"\n'
        'language = "auto"\n'
        'vision_model = ""\n'
        "auto_fallback_to_vision = false\n\n"
        "[translation]\n"
        f"target_languages = [{langs}]\n\n"
        "[prompts]\n"
        f'idiomatic = """{DEFAULT_IDIOMATIC_PROMPT}"""\n'
        f'formal = """{DEFAULT_FORMAL_PROMPT}"""\n'
        f'polish = """{DEFAULT_POLISH_PROMPT}"""\n'
        f'casual = """{DEFAULT_CASUAL_PROMPT}"""\n'
        f'formal_en = """{DEFAULT_FORMAL_EN_PROMPT}"""\n'
        f'grammar_en = """{DEFAULT_GRAMMAR_EN_PROMPT}"""\n'
        f'grammar_zh = """{DEFAULT_GRAMMAR_ZH_PROMPT}"""\n'
        f'write_same_language = """{DEFAULT_WRITE_SAME_LANGUAGE_PROMPT}"""\n'
        f'write_target = """{DEFAULT_WRITE_TARGET_PROMPT}"""\n'
        f'translate = """{DEFAULT_TRANSLATE_PROMPT}"""\n'
        f'word_lookup = """{DEFAULT_WORD_LOOKUP_PROMPT}"""\n'
        f'word_lookup_en = """{DEFAULT_WORD_LOOKUP_EN_PROMPT}"""\n'
    )


def ensure_config_file(config_path: Path | None = None) -> Path:
    """Create %APPDATA%\\GlobalRewriter\\config.toml from template if absent."""
    target = config_path or get_config_path()
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        example = _find_example_config_path()
        if example is not None:
            shutil.copyfile(example, target)
        else:
            target.write_text(_render_fallback_toml(), encoding="utf-8")
        logger.info("Initialized default config file at %s", target)
    return target


def _as_str(val: Any, default: str) -> str:
    if isinstance(val, str) and val.strip():
        return val.strip()
    return default


def _as_optional_str(val: Any, default: str) -> str:
    if isinstance(val, str):
        return val.strip()
    return default


def _as_float(val: Any, default: float, lo: float, hi: float) -> float:
    try:
        num = float(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _as_int(val: Any, default: int, lo: int, hi: int) -> int:
    try:
        num = int(val)
    except (TypeError, ValueError):
        return default
    return max(lo, min(hi, num))


def _as_bool(val: Any, default: bool) -> bool:
    if isinstance(val, bool):
        return val
    return default


def _as_lower_set(val: Any, default: tuple[str, ...]) -> frozenset[str]:
    if isinstance(val, list):
        items = [str(x).strip().lower() for x in val if str(x).strip()]
        return frozenset(items)
    return frozenset(default)


def _language_option(value: Any) -> str:
    return value if value in LANGUAGES else "auto"


def _theme_option(value: Any) -> str:
    return value if value in THEMES else "auto"


# BCP 47 language, optional script/region, variants, extensions and private use.
# Whether a matching OCR pack is installed is checked only at recognition time.
_OCR_LANGUAGE = re.compile(
    r"[a-z]{2,3}(?:-[a-z]{3}){0,3}(?:-[a-z]{4})?(?:-[a-z]{2}|-[0-9]{3})?"
    r"(?:-(?:[a-z0-9]{5,8}|[0-9][a-z0-9]{3}))*"
    r"(?:-[0-9a-wy-z](?:-[a-z0-9]{2,8})+)*(?:-x(?:-[a-z0-9]{1,8})+)?",
    re.ASCII | re.IGNORECASE,
)


def _ocr_config(raw: Any) -> OcrConfig:
    if not isinstance(raw, dict):
        return OcrConfig()
    language = _as_str(raw.get("language"), "auto")
    return OcrConfig(
        enabled=_as_bool(raw.get("enabled"), True),
        engine="vision" if raw.get("engine") == "vision" else "windows",
        language=language if _OCR_LANGUAGE.fullmatch(language) else "auto",
        vision_model=_as_optional_str(raw.get("vision_model"), ""),
        auto_fallback_to_vision=raw.get("auto_fallback_to_vision") is True,
    )


def load_config(config_path: Path | None = None) -> tuple[AppConfig, list[str]]:
    """Load config.toml, creating defaults if missing. Returns (AppConfig, warnings)."""
    target = ensure_config_file(config_path)
    warnings: list[str] = []
    try:
        raw_bytes = target.read_bytes()
        data = tomllib.loads(raw_bytes.decode("utf-8-sig"))
    except Exception as exc:
        warnings.append(STRINGS[resolve_language()]["config_error"])
        logger.error("Failed to parse config.toml: %s", type(exc).__name__)
        return AppConfig(loaded_from_disk=False), warnings

    ui_raw = data.get("ui") if isinstance(data.get("ui"), dict) else {}
    ui_cfg = UiConfig(
        ui_language=_language_option(ui_raw.get("ui_language")),
        dictionary_language=_language_option(ui_raw.get("dictionary_language")),
        theme=_theme_option(ui_raw.get("theme")),
    )
    api_raw = data.get("api") if isinstance(data.get("api"), dict) else {}
    plaintext = _as_optional_str(api_raw.get("api_key"), "")
    if plaintext:
        register_secret(plaintext)
    messages = STRINGS[resolve_language(ui_cfg.ui_language)]
    try:
        migrate_config(target, raw_bytes, data)
        version = CURRENT_CONFIG_SCHEMA_VERSION
    except UnsupportedSchema as exc:
        version = data["schema_version"] if exc.args[0] == "schema_newer" else 0
        warnings.append(messages[exc.args[0]].format(file="config.toml"))
        logger.warning("%s", warnings[-1])
    except (OSError, ValueError):
        version = 1
        warnings.append(messages["migration_error"].format(file="config.toml"))
        logger.warning("%s", warnings[-1])
    if "api_key" in api_raw:
        warnings.append(messages["plaintext"])
        logger.warning("Ignored a plaintext credential field in config.toml")

    api_cfg = ApiConfig(
        base_url=_as_str(api_raw.get("base_url"), ApiConfig.base_url).rstrip("/"),
        model=_as_str(api_raw.get("model"), ApiConfig.model),
        temperature=_as_float(api_raw.get("temperature"), 0.3, 0.0, 2.0),
        timeout_seconds=_as_float(api_raw.get("timeout_seconds"), 20.0, 3.0, 120.0),
        proxy=_as_optional_str(api_raw.get("proxy"), ""),
        online_pronunciation=_as_bool(
            api_raw.get("online_pronunciation"), ApiConfig.online_pronunciation
        ),
    )

    fi_raw = (
        data.get("floating_icon") if isinstance(data.get("floating_icon"), dict) else {}
    )
    fi_cfg = FloatingIconConfig(
        enabled=_as_bool(fi_raw.get("enabled"), True),
        alt_only=_as_bool(fi_raw.get("alt_only"), False),
        double_click_auto_translate=_as_bool(
            fi_raw.get("double_click_auto_translate"), True
        ),
        trigger_delay_ms=_as_int(fi_raw.get("trigger_delay_ms"), 150, 50, 1000),
        auto_hide_ms=_as_int(fi_raw.get("auto_hide_ms"), 3000, 1000, 30000),
        max_selection_chars=_as_int(fi_raw.get("max_selection_chars"), 5000, 100, 50000),
        double_click_translate_processes=_as_lower_set(
            fi_raw.get("double_click_translate_processes"),
            DEFAULT_DOUBLE_CLICK_TRANSLATE_PROCESSES,
        ),
        blacklist_processes=_as_lower_set(
            fi_raw.get("blacklist_processes"), DEFAULT_BLACKLIST_PROCESSES
        ),
        no_clipboard_fallback_processes=_as_lower_set(
            fi_raw.get("no_clipboard_fallback_processes"), DEFAULT_NO_CLIPBOARD_PROCESSES
        ),
    )

    hk_raw = data.get("hotkeys") if isinstance(data.get("hotkeys"), dict) else {}
    hk_cfg = HotkeyConfig(
        idiomatic=_as_str(hk_raw.get("idiomatic"), HotkeyConfig.idiomatic),
        formal=_as_str(hk_raw.get("formal"), HotkeyConfig.formal),
        polish=_as_str(hk_raw.get("polish"), HotkeyConfig.polish),
        undo=_as_str(hk_raw.get("undo"), HotkeyConfig.undo),
        screenshot_ocr=_as_optional_str(hk_raw.get("screenshot_ocr"), HotkeyConfig.screenshot_ocr),
        output_language=write_language_id(hk_raw.get("output_language"), fallback="en"),
    )

    tr_raw = (
        data.get("translation") if isinstance(data.get("translation"), dict) else {}
    )
    langs_raw = tr_raw.get("target_languages")
    if isinstance(langs_raw, list):
        langs = tuple(dict.fromkeys(target_id(x) for x in langs_raw if isinstance(x, str) and x.strip()))
        if not langs:
            langs = DEFAULT_TARGET_LANGUAGES
    else:
        langs = DEFAULT_TARGET_LANGUAGES
    tr_cfg = TranslationConfig(target_languages=langs)

    pr_raw = data.get("prompts") if isinstance(data.get("prompts"), dict) else {}
    pr_cfg = PromptsConfig(
        idiomatic=_as_str(pr_raw.get("idiomatic"), DEFAULT_IDIOMATIC_PROMPT),
        formal=_as_str(pr_raw.get("formal"), DEFAULT_FORMAL_PROMPT),
        polish=_as_str(pr_raw.get("polish"), DEFAULT_POLISH_PROMPT),
        casual=_as_str(pr_raw.get("casual"), DEFAULT_CASUAL_PROMPT),
        formal_en=_as_str(pr_raw.get("formal_en"), DEFAULT_FORMAL_EN_PROMPT),
        grammar_en=_as_str(pr_raw.get("grammar_en"), DEFAULT_GRAMMAR_EN_PROMPT),
        grammar_zh=_as_str(pr_raw.get("grammar_zh"), DEFAULT_GRAMMAR_ZH_PROMPT),
        translate=_as_str(pr_raw.get("translate"), DEFAULT_TRANSLATE_PROMPT),
        word_lookup=_as_str(pr_raw.get("word_lookup"), DEFAULT_WORD_LOOKUP_PROMPT),
        word_lookup_en=_as_str(pr_raw.get("word_lookup_en"), DEFAULT_WORD_LOOKUP_EN_PROMPT),
        write_same_language=_as_str(pr_raw.get("write_same_language"), DEFAULT_WRITE_SAME_LANGUAGE_PROMPT),
        write_target=_as_str(pr_raw.get("write_target"), DEFAULT_WRITE_TARGET_PROMPT),
    )

    dictionary = data.get("dictionary") if isinstance(data.get("dictionary"), dict) else {}
    return (
        AppConfig(
            api=api_cfg,
            floating_icon=fi_cfg,
            hotkeys=hk_cfg,
            ocr=_ocr_config(data.get("ocr")),
            translation=tr_cfg,
            prompts=pr_cfg,
            ui=ui_cfg,
            dictionary=DictionaryConfig(
                offline_enabled=_as_bool(dictionary.get("offline_enabled"), True),
                pack_manifest_url=_as_optional_str(dictionary.get("pack_manifest_url"), ""),
            ),
            schema_version=version,
            has_plaintext_api_key="api_key" in api_raw,
            plaintext_nonempty=bool(plaintext),
        ),
        warnings,
    )


_PLAINTEXT_FIELD = re.compile(
    r"""(?m)^[ \t]*(?:(?:api|"api"|'api')[ \t]*\.[ \t]*)?(?:api_key|"api_key"|'api_key')[ \t]*=[ \t]*"""
)


def _without_api_key(text: str, data: dict) -> str:
    """Accept a removal only if TOML says precisely the intended field disappeared."""
    api = data["api"].copy()
    original = api.pop("api_key")
    expected = {**data, "api": api}
    for match in _PLAINTEXT_FIELD.finditer(text):
        # Find the entire value, including triple-quoted strings and embedded hashes.
        for end in re.finditer(r"(?m)(?:\r?\n|\Z)", text[match.end():]):
            pos = match.end() + end.start()
            value = text[match.end():pos]
            try:
                if tomllib.loads("value = " + value).get("value") != original:
                    break
            except tomllib.TOMLDecodeError:
                if not value.startswith(('"""', "'" * 3, "[", "{")):
                    break
                continue
            comment = ""
            for marker in re.finditer("#", value):
                try:
                    if tomllib.loads("value = " + value[:marker.start()]).get("value") == original:
                        comment = value[marker.start():]
                        break
                except tomllib.TOMLDecodeError:
                    continue
            tail = pos if comment else match.end() + end.end()
            candidate = text[:match.start()] + comment + text[tail:]
            try:
                parsed = tomllib.loads(candidate)
            except tomllib.TOMLDecodeError:
                break
            if not api:
                parsed.setdefault("api", {})
            if parsed == expected:
                return candidate
            break
    raise ValueError("Cannot safely remove this credential field")


def scrub_plaintext_api_key_in_config(
    config_path: Path,
    *,
    expected: bytes | None = None,
    expected_url: str | None = None,
    move: Callable[[str], None] | None = None,
) -> bool:
    """Remove only a confirmed [api] key, verifying a requested transfer before removal."""
    raw = config_path.read_bytes()
    if expected is not None and raw != expected:
        raise OSError("Configuration changed since confirmation")
    data = tomllib.loads(raw.decode("utf-8-sig"))
    schema_version(data)
    api = data.get("api")
    if not isinstance(api, dict) or "api_key" not in api:
        return False
    if expected_url is not None and _as_str(api.get("base_url"), ApiConfig.base_url).rstrip("/") != expected_url:
        raise ValueError("Provider changed since configuration was loaded")
    raw = migrate_config(config_path, raw, data)
    text = raw.decode("utf-8-sig")
    updated = _without_api_key(text, tomllib.loads(text))
    if move is not None:
        cleaned = _as_optional_str(api["api_key"], "")
        if not cleaned:
            raise ValueError("Empty plaintext credential")
        register_secret(cleaned)
        move(cleaned)
    atomic_write(config_path, encode_toml(updated, raw), expected=raw)
    return True


def _toml_quote(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def _floating_updates(settings: dict[str, Any]) -> dict[str, str]:
    updates = {}
    for key, value in settings.items():
        if key == "blacklist_processes":
            if not isinstance(value, (list, tuple, set, frozenset)) or not all(isinstance(x, str) for x in value):
                raise ValueError("Expected a collection of process names")
            if isinstance(value, (set, frozenset)):
                value = sorted(value)
        elif key not in ("enabled", "alt_only", "double_click_auto_translate") or not isinstance(value, bool):
            raise ValueError("Invalid floating icon setting")
        updates[key] = json.dumps(value, ensure_ascii=False)
    return updates


def update_api_settings_in_config(
    base_url: str,
    model: str,
    proxy: str,
    config_path: Path | None = None,
    *,
    online_pronunciation: bool | None = None,
    offline_enabled: bool | None = None,
    ui_language: str | None = None,
    dictionary_language: str | None = None,
    ocr: OcrConfig | None = None,
    theme: str | None = None,
    floating_icon: dict[str, Any] | None = None,
    hotkeys: HotkeyConfig | None = None,
) -> Path:
    """Save the dialog in a single atomic replacement, including optional UI settings."""
    updates = {
        "base_url": _toml_quote(base_url.strip().rstrip("/")),
        "model": _toml_quote(model.strip()),
        "proxy": _toml_quote(proxy.strip()),
    }
    if online_pronunciation is not None:
        updates["online_pronunciation"] = "true" if online_pronunciation else "false"
    sections = {"api": updates}
    if offline_enabled is not None:
        sections["dictionary"] = {"offline_enabled": "true" if offline_enabled else "false"}
    if ui := _ui_updates(ui_language, dictionary_language, theme):
        sections["ui"] = ui
    if floating_icon:
        sections["floating_icon"] = _floating_updates(floating_icon)
    if hotkeys is not None:
        sections["hotkeys"] = {key: _toml_quote(value.strip()) for key, value in asdict(hotkeys).items()}
    if ocr is not None:
        return update_ocr_settings_in_config(ocr, config_path, _sections=sections)
    return _update_sections(config_path, sections)


def update_ocr_settings_in_config(
    ocr: OcrConfig,
    config_path: Path | None = None,
    *,
    screenshot_ocr: str | None = None,
    _sections: dict[str, dict[str, str]] | None = None,
) -> Path:
    """Persist OCR preferences and an optional shortcut in one checked replacement."""
    settings = _ocr_config(asdict(ocr))
    sections = dict(_sections or {})
    sections["ocr"] = {key: json.dumps(value, ensure_ascii=False) for key, value in asdict(settings).items()}
    if screenshot_ocr is not None:
        sections["hotkeys"] = {"screenshot_ocr": json.dumps(screenshot_ocr.strip(), ensure_ascii=False)}
    return _update_sections(config_path, sections)


def _ui_updates(ui_language: str | None, dictionary_language: str | None, theme: str | None) -> dict[str, str]:
    options = {"ui_language": ui_language, "dictionary_language": dictionary_language}
    updates = {key: _toml_quote(_language_option(val)) for key, val in options.items() if val is not None}
    if theme is not None:
        updates["theme"] = _toml_quote(_theme_option(theme))
    return updates


def update_ui_settings_in_config(
    ui_language: str | None = None,
    dictionary_language: str | None = None,
    config_path: Path | None = None,
    *,
    theme: str | None = None,
) -> Path:
    """Save only supplied preferences, preserving unrelated UI options."""
    updates = _ui_updates(ui_language, dictionary_language, theme)
    return _update_sections(config_path, {"ui": updates}) if updates else ensure_config_file(config_path)


# Values have already been validated by tomllib. Match whole quoted tokens so that
# brackets, escaped quotes and hashes inside process names never terminate the value.
_TOML_STRING = r"""(?:"(?:\\.|[^"\\])*"|'[^']*')"""
_SCALAR = re.compile(rf"(?:{_TOML_STRING}|true|false|[-+.\w]+)([ \t]*(?:#.*)?)")
_ARRAY_LINE = re.compile(rf"(?:{_TOML_STRING}|[ \t,])*(\])?([ \t]*(?:#.*)?)")


def _value_suffix(value: str, lines: Iterator[str], out: list[str]) -> str:
    if scalar := _SCALAR.fullmatch(value):
        return scalar[1]
    if value.startswith("["):
        # The shipped example spans several lines. Keep interior comments directly
        # above the replacement and the closing bracket's comment on the new line.
        part = value[1:]
        while match := _ARRAY_LINE.fullmatch(part):
            if match[1]:
                return match[2]
            if match[2].strip():
                out.append(match[2])
            part = next(lines, None)
            if part is None:
                break
    raise ValueError("Cannot safely replace this configuration value")


def _update_sections(config_path: Path | None, sections: dict[str, dict[str, str]]) -> Path:
    target = ensure_config_file(config_path)
    raw = read_writable_config(target)
    text = raw.decode("utf-8-sig")
    newline = "\r\n" if "\r\n" in text else "\n"
    section_re = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
    key_re = re.compile(r"^(\s*)(\w+)(\s*=\s*)(.*)$")
    out: list[str] = []
    pending: dict[str, str] = {}
    remaining = sections.copy()
    multiline = None
    lines = iter(text.splitlines())
    for line in lines:
        # A custom prompt can itself contain TOML-looking lines.
        if multiline:
            out.append(line)
            if multiline in line:
                multiline = None
            continue
        if match := re.match(r"""^\s*\w+\s*=\s*("{3}|'{3})""", line):
            if match[1] not in line[match.end():]:
                multiline = match[1]
        if section := section_re.match(line):
            out.extend(f"{k} = {v}" for k, v in pending.items())
            pending = remaining.pop(section[1].strip(), {}).copy()
        elif (key := key_re.match(line)) and key[2] in pending:
            indent, name, eq, old_value = key.groups()
            suffix = _value_suffix(old_value, lines, out)
            line = f"{indent}{name}{eq}{pending.pop(name)}{suffix}"
        out.append(line)
    out.extend(f"{k} = {v}" for k, v in pending.items())
    for section_name, settings in remaining.items():
        out.extend(["", f"[{section_name}]"])
        out.extend(f"{k} = {v}" for k, v in settings.items())
    updated = newline.join(out) + (newline if text.endswith("\n") else "")
    expected = tomllib.loads(text)
    for section, values in sections.items():
        expected.setdefault(section, {}).update(
            {key: tomllib.loads(f"value = {val}")["value"] for key, val in values.items()}
        )
    if tomllib.loads(updated) != expected:
        raise ValueError("Unexpected configuration change")
    atomic_write(target, encode_toml(updated, raw), expected=raw)
    logger.info("Updated configuration sections: %s", ", ".join(sections))
    return target


def load_state(
    state_path: Path | None = None, *, warnings: list[str] | None = None,
    target_languages: tuple[str, ...] = DEFAULT_TARGET_LANGUAGES,
) -> UiState:
    """Load persisted UI/tray state from state.json."""
    target = state_path or get_state_path()
    if not target.is_file():
        return UiState()
    try:
        raw = load_state_data(target)
        # Existing profiles predate onboarding. Only an explicit false requests it again.
        state = UiState(onboarding_completed=raw.get("onboarding_completed") is not False)
        binding = raw.get("legacy_key_slot")
        if isinstance(binding, str) and re.fullmatch(
            r"done|provider:(?:deepseek|openai|gemini|openrouter|custom:[0-9a-f]{12})", binding
        ):
            state.legacy_key_slot = binding
        if raw.get("last_tab") in {"translate", "write"}:
            state.last_tab = raw["last_tab"]
        if isinstance(raw.get("last_target_lang"), str) and raw["last_target_lang"].strip():
            state.last_target_lang = target_id(raw["last_target_lang"]).strip()
        if raw.get("last_write_tone") in {"idiomatic", "formal", "casual", "grammar"}:
            state.last_write_tone = raw["last_write_tone"]
        write_lang = write_language_id(raw.get("last_write_lang"))
        if write_lang in write_language_options(target_languages):
            state.last_write_lang = write_lang
        if raw.get("active_mode") in {"idiomatic", "formal", "polish"}:
            state.active_mode = raw["active_mode"]
        if isinstance(raw.get("floating_enabled"), bool):
            state.floating_enabled = raw["floating_enabled"]
        if isinstance(raw.get("alt_only"), bool):
            state.alt_only = raw["alt_only"]
        if isinstance(raw.get("double_click_auto_translate"), bool):
            state.double_click_auto_translate = raw["double_click_auto_translate"]
        if isinstance(raw.get("popup_width"), int):
            state.popup_width = max(340, min(1200, raw["popup_width"]))
        if isinstance(raw.get("popup_height"), int):
            state.popup_height = max(240, min(900, raw["popup_height"]))
        return state
    except UnsupportedSchema as exc:
        warning = tr(exc.args[0], file="state.json")
    except (OSError, ValueError, TypeError):
        warning = tr("migration_error", file="state.json")
    logger.warning("%s", warning)
    if warnings is not None:
        warnings.append(warning)
    return UiState(onboarding_completed=True)


def save_state(state: UiState, state_path: Path | None = None) -> bool:
    """Atomically save UI/tray state to state.json."""
    target = state_path or get_state_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        raw = target.read_bytes() if target.exists() else None
        data = json.loads(raw.decode("utf-8-sig")) if raw is not None else {}
        if not isinstance(data, dict):
            raise ValueError("Invalid state")
        schema_version(data)
        data.update(asdict(state))
        data["schema_version"] = CURRENT_CONFIG_SCHEMA_VERSION
        data["last_target_lang"] = target_id(state.last_target_lang)
        data["last_write_lang"] = write_language_id(state.last_write_lang)
        atomic_write(target, state_bytes(data), expected=raw, create_only=raw is None)
        return True
    except UnsupportedSchema as exc:
        logger.warning("%s", tr(exc.args[0], file="state.json"))
    except (OSError, TypeError, ValueError) as exc:
        logger.warning("Failed to save state.json: %s", type(exc).__name__)
    return False
