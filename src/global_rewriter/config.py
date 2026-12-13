"""Configuration (TOML) and lightweight UI state (JSON) management."""

from __future__ import annotations

import json
import logging
import os
import re
import shutil
import sys
import tomllib
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

from global_rewriter import APP_NAME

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

DEFAULT_DOUBLE_CLICK_TRANSLATE_PROCESSES: tuple[str, ...] = (
    "chrome.exe",
    "msedge.exe",
    "firefox.exe",
    "brave.exe",
    "opera.exe",
    "vivaldi.exe",
    "arc.exe",
)

DEFAULT_TARGET_LANGUAGES: tuple[str, ...] = (
    "自动 (中↔英)",
    "English",
    "简体中文",
    "繁體中文",
    "日本語",
    "한국어",
    "Français",
    "Deutsch",
    "Español",
)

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


@dataclass(frozen=True)
class TranslationConfig:
    target_languages: tuple[str, ...] = DEFAULT_TARGET_LANGUAGES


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


@dataclass(frozen=True)
class AppConfig:
    api: ApiConfig = field(default_factory=ApiConfig)
    floating_icon: FloatingIconConfig = field(default_factory=FloatingIconConfig)
    hotkeys: HotkeyConfig = field(default_factory=HotkeyConfig)
    translation: TranslationConfig = field(default_factory=TranslationConfig)
    prompts: PromptsConfig = field(default_factory=PromptsConfig)


@dataclass
class UiState:
    last_tab: str = "translate"  # "translate" | "write"
    last_target_lang: str = "自动 (中↔英)"
    last_write_tone: str = "idiomatic"  # "idiomatic" | "formal" | "casual" | "grammar"
    active_mode: str = "idiomatic"  # "idiomatic" | "formal" | "polish"
    floating_enabled: bool | None = None
    alt_only: bool | None = None
    double_click_auto_translate: bool | None = None
    popup_width: int = 420
    popup_height: int = 300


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
        "# GlobalRewriter 配置文件\n"
        "# 请勿在此文件中填写明文 api_key，请使用环境变量 REWRITER_API_KEY 或托盘菜单保存到凭据管理器。\n\n"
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
        'undo = "Ctrl+Alt+Z"\n\n'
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
        f'translate = """{DEFAULT_TRANSLATE_PROMPT}"""\n'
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


def load_config(config_path: Path | None = None) -> tuple[AppConfig, list[str]]:
    """Load config.toml, creating defaults if missing. Returns (AppConfig, warnings)."""
    target = ensure_config_file(config_path)
    warnings: list[str] = []
    try:
        raw_bytes = target.read_bytes()
        data = tomllib.loads(raw_bytes.decode("utf-8-sig"))
    except Exception as exc:
        warnings.append(f"配置文件解析失败，已使用默认配置：{exc}")
        logger.error("Failed to parse config.toml: %s", exc)
        return AppConfig(), warnings

    api_raw = data.get("api") if isinstance(data.get("api"), dict) else {}
    if isinstance(api_raw, dict) and str(api_raw.get("api_key", "")).strip():
        warnings.append(
            "检测到 config.toml 中存在明文 api_key，出于安全原因已忽略；"
            "请改用环境变量 REWRITER_API_KEY 或托盘菜单「设置 API Key」。"
        )
        logger.warning("Plaintext api_key entry in config.toml was ignored")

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
    )

    tr_raw = (
        data.get("translation") if isinstance(data.get("translation"), dict) else {}
    )
    langs_raw = tr_raw.get("target_languages")
    if isinstance(langs_raw, list):
        langs = tuple(str(x).strip() for x in langs_raw if str(x).strip())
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
    )

    return (
        AppConfig(
            api=api_cfg,
            floating_icon=fi_cfg,
            hotkeys=hk_cfg,
            translation=tr_cfg,
            prompts=pr_cfg,
        ),
        warnings,
    )


def _toml_quote(value: str) -> str:
    escaped = value.replace("\\", "\\\\").replace('"', '\\"')
    return f'"{escaped}"'


def update_api_settings_in_config(
    base_url: str,
    model: str,
    proxy: str,
    config_path: Path | None = None,
    *,
    online_pronunciation: bool | None = None,
) -> Path:
    """Update the supplied [api] settings, leaving unspecified options in place."""
    target = ensure_config_file(config_path)
    raw = target.read_text(encoding="utf-8-sig")
    lines = raw.splitlines(keepends=True)

    updates = {
        "base_url": _toml_quote(base_url.strip().rstrip("/")),
        "model": _toml_quote(model.strip()),
        "proxy": _toml_quote(proxy.strip()),
    }
    if online_pronunciation is not None:
        updates["online_pronunciation"] = "true" if online_pronunciation else "false"
    written: set[str] = set()
    in_api = False
    api_insert_idx: int | None = None
    out: list[str] = []

    section_re = re.compile(r"^\s*\[([^\]]+)\]\s*(?:#.*)?$")
    key_re = re.compile(r"^(\s*)(\w+)(\s*=\s*)(.*)$")

    for line in lines:
        sec_m = section_re.match(line)
        if sec_m:
            if in_api:
                # Before leaving [api], insert any missing keys
                for k, v in updates.items():
                    if k not in written:
                        out.append(f"{k} = {v}\n")
                        written.add(k)
            in_api = sec_m.group(1).strip() == "api"
            out.append(line)
            if in_api:
                api_insert_idx = len(out)
            continue

        if in_api:
            km = key_re.match(line)
            if km and km[2] in updates:
                indent, key_name, eq_part, old_value = km.groups()
                newline = "\r\n" if line.endswith("\r\n") else "\n"
                value = updates[key_name]
                if key_name == "online_pronunciation":
                    old_value = old_value.rstrip("\r\n")
                    comment = re.fullmatch(r"(?:true|false)(\s*#.*)", old_value)
                    if comment:
                        value += comment[1]
                out.append(f"{indent}{key_name}{eq_part}{value}{newline}")
                written.add(key_name)
                continue
        out.append(line)

    if in_api:
        if written != updates.keys() and not out[-1].endswith("\n"):
            out.append("\n")
        for k, v in updates.items():
            if k not in written:
                out.append(f"{k} = {v}\n")
                written.add(k)
    elif api_insert_idx is None:
        if out and not out[-1].endswith("\n"):
            out.append("\n")
        out.append("\n[api]\n")
        for k, v in updates.items():
            out.append(f"{k} = {v}\n")

    tmp = target.with_suffix(".toml.tmp")
    tmp.write_text("".join(out), encoding="utf-8")
    tmp.replace(target)
    logger.info("Updated [api] settings in %s", target)
    return target


def load_state(state_path: Path | None = None) -> UiState:
    """Load persisted UI/tray state from state.json."""
    target = state_path or get_state_path()
    if not target.is_file():
        return UiState()
    try:
        raw = json.loads(target.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return UiState()
        state = UiState()
        if raw.get("last_tab") in {"translate", "write"}:
            state.last_tab = raw["last_tab"]
        if isinstance(raw.get("last_target_lang"), str) and raw["last_target_lang"].strip():
            state.last_target_lang = raw["last_target_lang"].strip()
        if raw.get("last_write_tone") in {"idiomatic", "formal", "casual", "grammar"}:
            state.last_write_tone = raw["last_write_tone"]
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
    except Exception as exc:
        logger.warning("Failed to load state.json, using defaults: %s", exc)
        return UiState()


def save_state(state: UiState, state_path: Path | None = None) -> None:
    """Atomically save UI/tray state to state.json."""
    target = state_path or get_state_path()
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(
            json.dumps(asdict(state), ensure_ascii=False, indent=2),
            encoding="utf-8",
        )
        tmp.replace(target)
    except Exception as exc:
        logger.warning("Failed to save state.json: %s", exc)
