<div align="center">

# GlobalRewriter

**A lightweight native Windows 11 DeepL-style selection translator, instant dictionary card, and AI writing assistant.**

[English](README.md) · [简体中文](README_ZH.md)

[![Latest Release](https://img.shields.io/github/v/release/zEnith-VTF/GlobalRewriter?label=Release&color=1262D6)](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest)
[![CI](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml/badge.svg)](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml)
[![Windows 11](https://img.shields.io/badge/Platform-Windows%2011-0078D4?logo=windows11&logoColor=white)](#quick-start)
[![Python 3.11+](https://img.shields.io/badge/Python-3.11%2B-3776AB?logo=python&logoColor=white)](#run-from-source)
[![License: MIT](https://img.shields.io/badge/License-MIT-22C55E.svg)](LICENSE)
[![OpenAI Compatible](https://img.shields.io/badge/API-OpenAI%20Compatible-1262D6)](#model--api-configuration)
[![RAM Budget](https://img.shields.io/badge/Private%20RAM-~34%20MB-4ADE80)](#architecture--performance)

*DeepL-inspired matte-charcoal UI · Single-file portable `.exe` · 0% idle CPU · Works with DeepSeek, OpenAI, Gemini, OpenRouter & local Ollama*

</div>

---

## Why GlobalRewriter?

Getting **selection translation**, **instant browser double-click dictionary lookup**, and **AI writing polish with inline diff** on Windows usually means installing bloated Electron apps (>300 MB RAM), constantly fighting broken connections after toggling system proxies or TUN VPNs, or paying tokens repeatedly to look up the same words.

**GlobalRewriter** is built natively on Win32 APIs + lean PyQt5 with FreeType anti-aliased typography: a single **~26.5 MB portable `.exe`** that sits quietly in your system tray at **~34 MB Private RAM** and **0.0% idle CPU**, never pollutes Windows `Win+V` clipboard history, and never writes your API keys or selected text to plaintext configs or logs.

---

## Screenshots

### 1. Unobtrusive Floating Selection Badge (Light & Dark Adaptive)

> Uses Windows UI Automation to locate exact selection bounds (with smart drag-coordinate fallback for WeChat, Electron, and custom editors). The 34×34 charcoal badge snaps **3dp** to the bottom-right of your selection without stealing window focus.

<p align="center">
  <img src="docs/images/preview_floating_badge.png" alt="Floating selection badge preview" width="460" />
</p>

### 2. Streaming Translation · Instant Dictionary Card (US/UK Audio + 0ms Local Cache + Favorites)

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/preview_translate.png" alt="Translation mode" width="100%" /><br/>
      <b>Streaming Translation</b> (auto language detection / target switcher / one-click Replace or Copy)
    </td>
    <td align="center" width="50%">
      <img src="docs/images/preview_dictionary.png" alt="Dictionary card mode" width="100%" /><br/>
      <b>Double-Click Dictionary Card</b> (IPA phonetics / highlighted definitions / US & UK audio / <code>★</code> favorites)
    </td>
  </tr>
</table>

### 3. AI Writing Polish (Custom Prompt + Inline Diff) · Visual Model & API Settings

<table>
  <tr>
    <td align="center" width="50%">
      <img src="docs/images/preview_write_diff.png" alt="Write mode with inline diff" width="100%" /><br/>
      <b>Write Mode + Custom Instruction + Word Diff</b> (red/green inline comparison; Copy/Replace outputs clean text)
    </td>
    <td align="center" width="50%">
      <img src="docs/images/preview_settings.png" alt="Settings and model switcher dialog" width="100%" /><br/>
      <b>Visual Settings & Model Switcher</b> (provider presets / live <code>/models</code> fetch / latency ping)
    </td>
  </tr>
</table>

---

## Key Features

- **Frictionless Global Text Selection**
  - Reads selections and bounding rectangles via native Win32 hooks + Windows UI Automation first; seamlessly falls back to multi-format clipboard backup/restore for non-UIA apps while tagging `ExcludeClipboardContentFromMonitorProcessing` so **Windows `Win+V` clipboard history stays spotless**.
  - Selecting a new passage while the popup is open automatically dismisses the previous popup and tracks the new selection.
  - **Browser Double-Click Auto-Dictionary**: double-click any English word on read-only web pages (Chrome, Edge, Firefox, Brave, Arc, Vivaldi) to open a dictionary card immediately without an extra click (toggleable from the tray).
- **DeepL-Inspired Dual-Mode Popup + FreeType Typography**
  - **Translate Tab**: automatic Chinese↔English detection or explicit target language selection with SSE streaming; read-only targets automatically disable *Replace* while keeping *Copy* enabled.
  - **Write Tab**: 4 built-in tones (*Idiomatic*, *Formal*, *Casual*, *Grammar Only*) plus an inline **one-off Custom Instruction box** (e.g., *"Make it concise for a GitHub PR review"* + Enter).
  - **Word-Level Inline Diff**: toggle clean red-strikethrough / green-addition diff view to inspect every edit at a glance; *Copy* and *Replace* always output clean revised plain text.
  - Uses Qt's **FreeType anti-aliased font engine** on Windows for sharp Latin, CJK, and IPA rendering at any DPI.
- **0ms Local Dictionary Cache, US/UK Pronunciation & Vocabulary Book**
  - Looked-up English words are cached persistently in `dict_cache.json` for **0ms repeat lookups at zero API token cost**.
  - Built-in **US / UK audio pronunciation** buttons (cached MP3 playback via Win32 MCI with offline Windows SAPI5 fallback) and **☆ / ★** favorite toggling.
  - Export your starred vocabulary directly from the system tray to **Markdown (`.md`)**, **Excel UTF-8 CSV (`.csv`)**, or **Anki TSV (`.tsv`)**.
- **Visual Settings Dialog & Self-Healing Windows Proxy Handling**
  - Open **Settings & Model Switcher** from the popup `⚙` button or tray menu: pick presets (DeepSeek, OpenAI, Google Gemini, OpenRouter, local Ollama, or Custom), fetch `/models` asynchronously, manage your encrypted API key, configure HTTP proxy, and run a live latency ping test.
  - Automatically merges Windows Registry system proxy with environment variables (fixing Python's `NO_PROXY` short-circuit pitfall on Windows autostart), keeps loopback (`localhost` / `127.0.0.1` / `::1`) direct for local Ollama, and auto-rebuilds connections whenever you toggle system proxy or TUN mode.
- **Instant Headless Hotkeys + Undo**
  - Rewrite selected text in place via native Win32 `RegisterHotKey` without opening a popup, with IME composition guard, safe modifier-key release, and one-key `Ctrl+Alt+Z` Undo.

---

## Quick Start

### Option 1: Portable Single-File Executable (Recommended)

1. Download **`GlobalRewriter.exe`** from [Latest Release](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest).
2. Double-click to run — no installation or Python runtime required. The app sits quietly in your system tray.
3. Right-click the tray icon → **Settings & Switch Model…** (`设置与切换模型…`), choose a provider (DeepSeek, OpenAI, Gemini, OpenRouter, Ollama, etc.), paste your API key, click **Test Connection**, and **Save**.

### Option 2: Run from Source

Requires **Windows 11** and **Python 3.11+**:

```powershell
git clone https://github.com/zEnith-VTF/GlobalRewriter.git
cd GlobalRewriter

python -m venv .venv
.\.venv\Scripts\Activate.ps1
pip install -r requirements.txt

$env:PYTHONPATH = "src"
python -m global_rewriter
```

---

## Default Hotkeys

| Hotkey | Action | Notes |
| :--- | :--- | :--- |
| `Ctrl+Alt+E` | In-place rewrite (follows active tray mode) | Defaults to *Idiomatic English*; switchable from tray |
| `Ctrl+Alt+F` | In-place rewrite to Formal English | Fixed professional tone |
| `Ctrl+Alt+G` | In-place English polish | Fixes phrasing and grammar |
| `Ctrl+Alt+Z` | Undo last in-place replacement | Verifies matching target window before restoring |
| `Ctrl+Enter` | Replace selection from popup | Enabled only in editable text inputs |
| `Esc` | Close popup window | Clicking outside the popup also dismisses it |

> Hotkeys, trigger delays, process blacklists, and all prompt templates can be customized in `%APPDATA%\GlobalRewriter\config.toml` (accessible from the Settings dialog).

---

## Model & API Configuration

Compatible with any OpenAI Chat Completions (`/v1/chat/completions`) provider:

| Provider Preset | Default Base URL | Example Models |
| :--- | :--- | :--- |
| **DeepSeek** | `https://api.deepseek.com/v1` | `deepseek-chat`, `deepseek-reasoner` |
| **OpenAI** | `https://api.openai.com/v1` | `gpt-4o-mini`, `gpt-4.1-mini`, `gpt-4o` |
| **Google Gemini** | `https://generativelanguage.googleapis.com/v1beta/openai` | `gemini-2.5-flash`, `gemini-2.5-pro` |
| **OpenRouter** | `https://openrouter.ai/api/v1` | `openai/gpt-4o-mini`, `anthropic/claude-3.5-haiku` |
| **Local Ollama** | `http://127.0.0.1:11434/v1` | `qwen2.5:7b`, `llama3.1:8b` |
| **Custom** | Any OpenAI-compatible gateway | Type any model ID or click Fetch Models |

> **Environment Variable**: Setting `REWRITER_API_KEY` is also supported and takes precedence over Windows Credential Manager.

---

## Privacy & Security

- **Zero Plaintext Secrets**: API keys are stored encrypted in Windows Credential Manager (`keyring`) or read from `REWRITER_API_KEY`. Any plaintext `api_key` accidentally added to `config.toml` is ignored with a warning.
- **Strictly Redacted Logs**: `%APPDATA%\GlobalRewriter\logs\rewriter.log` records only non-sensitive metadata (mode, character count, elapsed time, error code) — **never** user text, model output, or API keys.
- **Clipboard Hygiene**: Multi-format clipboard backup/restore preserves rich clipboard contents (Unicode, HTML, RTF, images) and marks temporary operations to stay out of Windows `Win+V` history.

---

## Architecture & Performance

- **Minimal Dependency Footprint**: Only 5 runtime packages (`PyQt5`, `httpx`, `keyring`, `comtypes`, `pywin32`) — no Electron or embedded browser engine.
- **Measured Footprint**: Portable `GlobalRewriter.exe` (~26.5 MB) idles at **~34 MB Private Working Set** (<80 MB total RSS) and **0.0% CPU**.
- **Module Overview**:
  - `src/global_rewriter/win32_input.py` / `uia_helper.py` / `clipboard_win.py` / `win32_dpi.py` — native Win32 hooks, hotkeys, UIA selection probing, multi-format clipboard, and Per-Monitor DPI v2 math
  - `src/global_rewriter/llm_client.py` / `prompts.py` / `language.py` — streaming SSE client, Windows Registry + env proxy merging, language detection, and prompt routing
  - `src/global_rewriter/dict_store.py` / `pronunciation.py` / `diff_view.py` — persistent dictionary cache, vocabulary export, US/UK pronunciation playback, and word-level inline diff
  - `src/global_rewriter/ui/` — vector brand icon suite, floating badge, DeepL-style popup, Settings dialog, and system tray

---

## Testing & Building Locally

```powershell
# Install dev dependencies and run all 66 unit tests
pip install -r requirements-dev.txt
pytest -v

# Build single-file portable dist\GlobalRewriter.exe
pyinstaller --clean --noconfirm GlobalRewriter.spec
```

---

## Contributing & License

Issues and Pull Requests are welcome! Please read [CONTRIBUTING.md](CONTRIBUTING.md) before submitting changes.

Released under the [MIT License](LICENSE).
