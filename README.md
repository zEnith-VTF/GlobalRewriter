<div align="center">

# GlobalRewriter

**Translate selections and screenshots, look up English words and review rewrites on Windows 11.**

[English](README.md) · [简体中文](README_ZH.md)

[![Latest release](https://img.shields.io/github/v/release/zEnith-VTF/GlobalRewriter?label=Release&color=1262D6)](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest)
[![CI](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml/badge.svg)](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/ci.yml)
[![Windows 11](https://img.shields.io/badge/Windows-11-0078D4)](#start)
[![Portable EXE 29.101 MB](https://img.shields.io/badge/Portable%20EXE-29.101%20MB-1262D6)](#footprint)
[![Private commit 36.031 MiB](https://img.shields.io/badge/Private%20commit-36.031%20MiB-1262D6)](#footprint)
[![649 tests](https://img.shields.io/badge/Tests-649%20passed-22863A)](#source)
[![License MIT](https://img.shields.io/badge/License-MIT-22863A)](LICENSE)

<p align="center">
  <img src="docs/images/demo.gif" width="864" alt="Look up a word, translate a selection, review a word diff and replace the original text" />
</p>

[Quick start](#start) · [Screenshot OCR](#ocr) · [Data flow](#privacy) · [Verify the EXE](#verify) · [Measurements](#footprint)

</div>

<p align="center">
  <img src="docs/images/preview_floating_badge.png" alt="Floating icon beside selected text" width="460" />
</p>

| Streaming translation | Dictionary card |
| --- | --- |
| <img src="docs/images/preview_translate.png" alt="Streaming translation" width="100%" /> | <img src="docs/images/preview_dictionary.png" alt="Dictionary card" width="100%" /> |

<p align="center">
  <img src="docs/images/preview_write_diff.png" alt="Word-level diff in the Write tab" width="538" />
</p>

These [previews use real Qt widgets](scripts/render_previews.py) with fictional text, simulated connections and illustrative timings.

<a id="start"></a>
## Quick start

### Install

**Portable EXE.** Download `GlobalRewriter.exe` and `SHA256SUMS.txt` from the [same release](https://github.com/zEnith-VTF/GlobalRewriter/releases/latest), [verify the file](#verify), then launch it. No Python installation is needed.

**Scoop.** If you use Scoop, add the project's bucket once and install its published build.

```powershell
scoop bucket add zenith-vtf https://github.com/zEnith-VTF/scoop-bucket
scoop install zenith-vtf/globalrewriter
```

Windows OCR works without a key. To translate or rewrite text, right-click the tray icon, choose **Settings and models…** and configure one of the providers below.

**Check the provider before testing.** Windows Credential Manager stores a separate key for each official preset and each custom origin (scheme, host and port). Leaving the field blank keeps that provider's key. The old shared key can migrate only to the first configured remote provider, and only if its slot is empty. **`REWRITER_API_KEY` overrides saved keys across all remote providers.** Loopback endpoints ignore both cloud credential sources.

### 1. DeepSeek, OpenAI or Gemini

Select **DeepSeek**, **OpenAI** or **Google Gemini (OpenAI-compatible)**. Check the HTTPS base URL, enter that provider’s API key, then choose a model available to your account. **Fetch models** queries the endpoint. You can also type the model ID. Click **Test connection**, then **Save and apply**. Provider charges may apply.

### 2. OpenRouter

Select **OpenRouter** and check `https://openrouter.ai/api/v1`. Enter one [OpenRouter key](https://openrouter.ai/docs/quickstart) and choose an available `provider/model` ID. Test and save. To switch models later, change just the model ID under the same preset. Pricing and routing depend on the model and provider.

### 3. Local Ollama

Install [Ollama](https://ollama.com/) and download a [local model](https://ollama.com/library/qwen2.5:7b) while online. Download time and hardware requirements vary.

```powershell
ollama pull qwen2.5:7b
```

Start Ollama. Select **Local Ollama**, check `http://127.0.0.1:11434/v1` and choose `qwen2.5:7b`. **Leave the API key blank.** Model discovery, connection tests, translation and writing omit the authorization header and leave your cloud credential untouched. Loopback requests bypass proxies and redirects. If another local service requires a key, a manually entered key applies only to that endpoint for this session. Turn off **Use Youdao audio for pronunciation**, test and save. With a downloaded local model and Windows SAPI, you can work completely offline without hosted API fees.

**First check** — Select a sentence in an editor and click the floating icon. Try **Translate**, then **Write → Diff**. Double-click an English word on a supported read-only browser page to open a card.

<a id="ocr"></a>
## Screenshot OCR in v1.3.0

Press **Ctrl+Alt+Q** or choose **Screenshot OCR** in the tray. Drag across text in an image, scanned PDF or game. You can span monitors with different display scales. Press **Esc** or right-click to cancel the selection.

Windows 11's built-in `Windows.Media.Ocr` reads the crop offline without an API key. The app keeps the image in memory, saves no screenshot file and removes extra spaces between Chinese characters. **Translation or lookup starts immediately.** The recognized text may go to your configured model even when the image stays local.

- **A single English word** opens a dictionary card on an installed ECDICT hit. Star it, then use **Export vocabulary** in the tray to create an Anki TSV.
- **A sentence** opens in **Translate**. Choose **Write** to revise it or **Copy OCR** to copy the original. Screenshots are read-only.
- **Languages** depend on installed Windows OCR packs. Chinese editions of Windows 11 typically include Chinese and English. Add Japanese, Korean or another OCR pack in Windows language settings, then select the language in the app.
- **Vision OCR** lets you retry a poor result with a vision-capable model at your configured endpoint, including local Ollama. If Windows OCR fails, choose **Retry with Vision**. Keep the Windows engine selected and automatic fallback off for manual retries only.
- **Games** should run in borderless windowed or windowed mode. Exclusive fullscreen DirectX can produce a black capture. The app uses ordinary user-mode desktop capture without process injection.

### Check for updates

Select **Check for updates** in the tray or at the bottom of Settings. The checker makes one credential-free request per check and never polls in the background. If an update is available, open the official GitHub release page or copy `scoop update globalrewriter` to run yourself. The app never downloads or installs an update.

<p align="center">
  <img src="docs/images/preview_settings.png" alt="Settings with Windows OCR, optional vision fallback, ECDICT and Check for updates" width="700" />
</p>

## Daily use

- **Translate** detects Chinese and English automatically or uses a selected target, including custom languages. Results stream into a resizable two-tab popup. Read-only selections support **Copy** and disable **Replace**.
- **Write** starts with **Match source** to polish text in its original language. Choose **English** for the classic Chinese-to-English rewrite or English polish, **Simplified Chinese**, or another language from `[translation].target_languages`. Write remembers this choice separately from Translate. Choose Natural, Formal, Casual or Grammar only, or add a one-off instruction and press Enter. **Diff** highlights word-level edits. Copy and Replace use clean text.
- **Dictionary** opens for single English words on supported browser pages when the target is Auto or matches the definition language. Forms such as *ran* and *running* share a cached definition and a single favorite under *run*. Star a word to save it. Existing favorites upgrade on the next change, retaining the original entries.
- **Export vocabulary** in the tray creates Markdown, UTF-8 CSV or [Anki TSV](https://docs.ankiweb.net/manual/importing/text-files#file-headers). In Anki 2.1.54 or later, map the first five columns to word, phonetic, part of speech, definition and example fields. The header identifies column six as tags.
- **Offline dictionary (ECDICT)** in Settings lets you download a Standard or Full pack when published, or import a compatible `.sqlite` or `.sqlite.gz` file. Both use `%LOCALAPPDATA%\GlobalRewriter\dicts\ecdict.sqlite`. Local hits need no key. **AI Deep Dive** asks your model for examples and collocations. Misses follow the usual cache and model path. See the [pack build instructions](CONTRIBUTING.md#building-optional-ecdict-packs).
- **Language** in the tray and **Interface language** in Settings switch immediately between English, Simplified Chinese and the system default. Chinese Windows locales select Simplified Chinese, all others select English. **Dictionary definitions** can follow the interface or stay in either language. Switching languages keeps the open result and makes no new request. Regenerate to request a new definition.
- **Advanced (config.toml)** lets you change prompts, providers, shortcuts, selection delays and application exclusions. Use **Reload configuration** after editing. The client supports OpenAI-compatible Chat Completions, model discovery and automatic proxy refresh. Check the [configuration template](config.example.toml).

| Key | Action |
| --- | --- |
| `Ctrl+Alt+Q` | Select a screen region for OCR and translation |
| `Ctrl+Alt+E` | Replace in place using the current tray mode |
| `Ctrl+Alt+F` / `Ctrl+Alt+G` | Formal English / Polish English |
| `Ctrl+Alt+Z` | Undo the last replacement in the original window |
| `Ctrl+Enter` / `Esc` | Replace an editable selection from the popup / Close |

Rewrite hotkeys default to English independently of the Write tab. In `config.toml`, set `output_language = "same"` under `[hotkeys]` to polish in the original language, or use a target such as `"ja"`. Reload configuration from the tray. Set it back to `"en"` to use the original English prompts.

```toml
[ui]
ui_language = "auto"
dictionary_language = "auto"

[api]
online_pronunciation = true
```

Both language fields accept `auto`, `zh-CN` or `en`. Edit existing sections in place.

<a id="privacy"></a>
## Privacy and data flow

| Trigger | Data and destination |
| --- | --- |
| Screenshot OCR | A full desktop frame stays in memory during selection. The crop is kept for recognition and retry until dismissal or cancellation. Windows OCR runs locally. Recognized text follows the translation and dictionary rules below. **Copy OCR** uses the normal clipboard. |
| Vision OCR | A manual retry sends the crop and transcription instructions to your configured model, which may be remote. Selecting the vision engine sends every crop. Opting into automatic fallback sends the crop if Windows OCR fails. |
| Check for updates | One GET to `https://api.github.com/repos/zEnith-VTF/GlobalRewriter/releases/latest` on demand. The request includes the app version and sends no credentials, screenshots or text. No startup checks or background polling. |
| Select text | Windows UI Automation reads the selection locally. A clipboard fallback attempts to restore previous formats and exclude temporary writes from history. Explicit **Copy** uses the normal clipboard. |
| Translate, write, use a rewrite shortcut or double-click for a dictionary lookup | On a cache miss or regeneration, the selected text and prompt go only to your configured LLM `base_url` or local Ollama. Browser double-click can start this automatically. Disable it in the tray if needed. Consider any configured proxy, redirects and downstream provider policies. |
| Fetch models or test the connection | The selected endpoint receives a model-list request or a short test prompt and applicable credentials. |
| Play US or UK audio | Online pronunciation is **on by default**. On an audio cache miss, the word goes to `dict.youdao.com`. MP3s are cached in `%LOCALAPPDATA%\GlobalRewriter\audio_cache`. If playback fails, Windows SAPI is used. With the switch off, pronunciation uses only local SAPI, makes no network request and bypasses the audio cache. |
| Telemetry, analytics and automatic usage reporting | **None.** |

Under `%APPDATA%\GlobalRewriter\`, `config.toml` stores settings and prompts, `state.json` remembers UI choices, `dict_cache.json` holds words and definitions by language, and `vocabulary.json` holds favorites. Old unprefixed entries count as Chinese definitions. These files can contain readable private content. `logs\rewriter.log` contains redacted diagnostics. Review any excerpt before sharing.

Choose **Export diagnostics…** in the tray to save a local text report with runtime versions, selected configuration fields and up to 100 sanitized log lines. Review the endpoint host, model name and keyboard shortcuts before sharing. The app does not send the report.

Plaintext `api_key` entries in TOML are ignored. At startup or reload you can remove one, or move it to an empty remote provider slot. Check `config.toml.v1.bak` separately and rotate any exposed key. **A remote `http://` endpoint sends keys and selected text in cleartext.** Settings warns but allows saving. Use HTTPS for remote providers. The warning exempts loopback addresses including `localhost`, `127.0.0.1` and `[::1]`. See [SECURITY.md](SECURITY.md).

<a id="verify"></a>
## Unsigned binary, SmartScreen and verification

The open-source PyInstaller single-file EXE is unsigned. The project has not purchased a commercial code-signing certificate. [Windows SmartScreen](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) may warn about an unfamiliar download. The global low-level mouse hook (`WH_MOUSE_LL`) detects selection gestures. `SendInput` supports the copy and paste fallback. These behaviors can also produce antivirus false positives. Investigate alerts before running the file.

Keep `GlobalRewriter.exe` and `SHA256SUMS.txt` from the same release together. Run PowerShell in that directory.

```powershell
Get-FileHash GlobalRewriter.exe -Algorithm SHA256
$expected = @(Get-Content -LiteralPath .\SHA256SUMS.txt |
    Where-Object { $_ -match '^[0-9a-f]{64}\s+GlobalRewriter\.exe$' })
$actual = (Get-FileHash -LiteralPath .\GlobalRewriter.exe -Algorithm SHA256).Hash
if ($expected.Count -ne 1 -or $actual -ne ($expected[0] -split '\s+')[0]) {
    throw 'Missing or mismatched checksum. Do not run the EXE.'
}
'SHA-256 matches'
```

A match verifies the file against the published checksum. It does not authenticate the publisher. Review the [public release build logs](https://github.com/zEnith-VTF/GlobalRewriter/actions/workflows/release.yml) and [workflow](.github/workflows/release.yml), or [run the source](#source).

### Build provenance attestation

Starting with v1.2.0, the release workflow generates a [GitHub artifact attestation](https://docs.github.com/en/actions/concepts/security/artifact-attestations) for `GlobalRewriter.exe` and `SHA256SUMS.txt`. Verify the EXE with [GitHub CLI](https://cli.github.com/manual/gh_attestation_verify) in the download directory.

```powershell
gh attestation verify .\GlobalRewriter.exe -R zEnith-VTF/GlobalRewriter
```

The signed SLSA provenance links the exact EXE to the public GitHub Actions workflow and source commit that built it. The command checks the repository. To require a specific release commit, append `--source-digest <commit-sha>` with its full Git commit ID. The EXE has no commercial Authenticode signature, so SmartScreen may still warn you.

### VirusTotal reports

Each release from v1.2.0 includes a VirusTotal link. To look up the file yourself, replace `<sha256>` in `https://www.virustotal.com/gui/file/<sha256>` with the 64 characters next to `GlobalRewriter.exe` in `SHA256SUMS.txt`. The lookup uses only the hash. A new release may have no report yet, and a clean report cannot guarantee safety.

## Comparing workflows

The table summarizes the linked project documentation. **—** means the exact workflow was not confirmed. A browser extension is distinct from a user-installable plugin system. No cross-product memory tests were run.

| Project | Platform | Bring an API key? | Screenshot OCR | Word diff | Browser double-click + Anki | Plugins | Stack and focus | License |
| --- | --- | --- | --- | --- | --- | --- | --- | --- |
| **GlobalRewriter** | Windows 11 only | Cloud yes, local Ollama no | Windows offline + optional vision | Yes | Yes, TSV import | No | PyQt5 + Win32, single tray EXE | MIT |
| [STranslate](https://github.com/STranslate/STranslate) | Windows | Depends on service, [local options](https://stranslate.zggsong.com/) | Yes | — | Vocabulary tools, exact pair — | [Yes](https://stranslate.zggsong.com/plugins/) | WPF, multi-service translation | MIT |
| [WritingTools](https://github.com/theJayTea/WritingTools) | Windows, Linux, macOS | Cloud yes, local optional | — | — | — | — | [Python + PySide6](https://github.com/theJayTea/WritingTools/blob/main/Windows_and_Linux/requirements.txt), Swift on Mac, system-wide writing | GPL-3.0 |
| [nextai-translator](https://github.com/nextai-translator/nextai-translator) | Windows, macOS, Linux, browser | Yes for documented cloud setup | Screenshot translation | — | Vocabulary book, exact pair — | — | [Tauri + React](https://github.com/nextai-translator/nextai-translator/blob/main/package.json), desktop and browser | [AGPL-3.0](https://github.com/nextai-translator/nextai-translator/blob/main/LICENSE) |
| [Pot (archived)](https://github.com/pot-app/pot-desktop) | Windows, macOS, Linux | Depends on service, local Ollama | Yes | — | [Anki integration](https://github.com/pot-app/pot-desktop/blob/master/README_EN.md), exact pair — | Yes | Tauri, multiple engines | GPL-3.0 |

<a id="footprint"></a>
## Architecture and measured footprint

PyQt5 builds the interface, httpx streams model responses, keyring accesses Windows Credential Manager, and comtypes and pywin32 connect to Windows. Seven locked WinRT packages expose native OCR and in-memory image decoding. The client uses Win32 input hooks, UI Automation and per-monitor DPI awareness. The EXE includes no embedded browser, Pillow or ONNX Runtime.

One local **v1.3.0** build on Windows 11 x64 `10.0.26300.0`, 24 logical processors, Python 3.11.0, PyInstaller 6.22.3 and PowerShell 7.6.11 produced these results. Published artifacts and other machines may differ.

| Metric | Observed result |
| --- | --- |
| Single-file EXE | 29,100,574 bytes = 27.752 MiB = 29.101 MB, rounded |
| [Private working set](https://learn.microsoft.com/en-us/windows/win32/api/psapi/ns-psapi-process_memory_counters_ex2) | 33,869,824 bytes (32.301 MiB) |
| [Private commit](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.privatememorysize64) | 37,781,504 bytes (36.031 MiB) |
| [Working sets](https://learn.microsoft.com/en-us/dotnet/api/system.diagnostics.process.workingset64), summed | 79,937,536 bytes (76.234 MiB) |
| Idle CPU, machine-normalized | 0.008134% observed over 8.0039 s after 18 s of settling |

The [measurement script](scripts/measure_footprint.ps1) uses an isolated profile under `build/footprint/`. The tray and hooks load with input processing paused, shortcuts unregistered and credential and startup-setting checks skipped. No translations run. The Qt event loop quits normally after 30 seconds. Both the one-file launcher and GUI child are included. The private working set counts only resident private pages. `PrivateMemorySize64` counts private committed bytes, including memory that may be paged out. `WorkingSet64` counts resident pages and may double-count shared pages when summed. Memory is a snapshot at the end of the sample. CPU is the sum of CPU-time deltas divided by elapsed time and logical processor count, multiplied by 100. The two processes used 0.015625 CPU seconds in this sample. Other runs can differ.

The optional packs use [MIT-licensed ECDICT data](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a) and ship separately. These measurements are for `ecdict-v1`. The EXE size and idle sample above exclude dictionary data.

| Pack | Headwords | Download (gzip) | Installed (SQLite) |
| --- | ---: | ---: | ---: |
| Standard | 59,137 | 7,054,610 bytes | 13,606,912 bytes |
| Full | 770,611 | 39,196,369 bytes | 90,746,880 bytes |

<a id="source"></a>
## Run from source, test and reproduce

Use Windows 11, Python 3.11 x64 and PowerShell to reproduce the locked environment. Start from the revision you want to evaluate.

```powershell
git clone https://github.com/zEnith-VTF/GlobalRewriter.git
cd GlobalRewriter
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements.lock --only-binary=:all:
$env:PYTHONPATH = "src"
.\.venv\Scripts\python.exe -m global_rewriter
```

If the app is running from the output directory, exit it before rebuilding. From the project root in PowerShell 7.2+, run the test suite, build the EXE and measure it on a quiet desktop. Version 1.3.0 passed **649 tests** including Windows integration tests.

```powershell
.\.venv\Scripts\python.exe -m pip install --require-hashes -r requirements-dev.lock --only-binary=:all:
.\.venv\Scripts\python.exe -m pytest -v -W error
$env:PYTHONHASHSEED = "0"
$env:SOURCE_DATE_EPOCH = git log -1 --format=%ct
.\.venv\Scripts\python.exe -m PyInstaller --clean --noconfirm GlobalRewriter.spec
.\scripts\measure_footprint.ps1
```

## Contributing and license

[Contributing guide](CONTRIBUTING.md) · [Changelog](CHANGELOG.md) · [Report a bug or suggest a feature](https://github.com/zEnith-VTF/GlobalRewriter/issues/new/choose) · [Security policy](SECURITY.md) · [MIT license](LICENSE)
