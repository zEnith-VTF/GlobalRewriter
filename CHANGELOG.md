# Changelog

Changes are grouped by release following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

## [1.4.0] - 2026-12-15

### Added

- **Unified Fluent theme system (`ui/theme.py`)** with **Dark**, **Light**, and **Follow system** (`auto`) modes, Windows DWM title-bar/corner/border synchronization, live hot-switching without restart, and application-wide custom Fluent checkbox painting (`FluentCheckboxStyle`).
- **Themed dialogs (`ui/dialogs.py`)** replacing raw system message boxes across settings notices, credential prompts, plaintext key migration, and update dialogs.
- **Five-section Windows 11 Fluent Settings Center (`ui/settings/`)** covering **Model & API**, **Dictionary & Audio**, **Screenshot OCR**, **General & Hotkeys**, and **About & Diagnostics**, with draft staging and atomic save/rollback, live theme/language preview that reverts on cancel, an interactive global shortcut recorder with conflict validation, and an application process exclusion editor.
- **Two-stage Snipaste-style Screenshot OCR (`ui/screenshot_overlay.py` & `ocr_flow.py`)** with 1px physical-pixel crosshair tracking in idle state, 8 corner/edge resize handles plus interior move drag clamped to multi-monitor mixed-DPI virtual desktop bounds, and a DPR-scaled auto-flipping 4-button floating action bar (**Translate** / `Enter` / double-click, **Copy text** / `C`, **Vision** / `V`, **Cancel** / `Esc` / right-click).
- **Offline Copy-text OCR path (`copy_only`)** that runs `Windows.Media.Ocr` locally with zero tokens, writes recognized text straight to the clipboard (preserving `Win+V` history), displays a tray confirmation, and releases the in-memory PNG immediately without opening the popup; falls back gracefully to the popup with **Retry with Vision** on offline failure.
- **Popup Pin, editable source bar, and Quick input** in the redesigned three-zone popup (`ui/popup/`): expand and edit source text inline to re-translate or rewrite without losing an OCR crop, pin the popup to ignore outside clicks and stray selections, or left-click the tray icon to open a blank quick-input scratchpad directly.
- **First-run Welcome guide (`ui/welcome_dialog.py`)**, a non-modal localized overview of the four entry points and current shortcuts shown once on eligible tray launches and guarded away from existing profiles, smoke runs, and hidden-tray sessions.
- **Light-mode and Screenshot OCR bilingual previews** in `docs/images/` and `docs/images/zh/`, plus refreshed v1.4.0 screenshots and demo GIF.

### Changed

- **Popup visual hierarchy and streaming performance**: separated header, context toolbar, content card, and footer; unified dictionary example sentences and translations into a single continuous left-accent quote block; added an explicit run button beside custom rewrite instructions; promoted **Copy** to the primary action on read-only, dictionary, OCR, and quick-input views while hiding **Replace**; eliminated per-chunk layout reflows during streaming and restricted size persistence to actual manual resize drags.
- **Streamlined tray interaction**: single left-click on the tray icon opens Quick input, while the right-click menu is organized into four focused sections with a **Selection triggers** submenu and live dark/light menu styling.

### Fixed

- Guarded offscreen Qt windows (`WA_DontShowOnScreen`) from native positioning, raising, or foreground activation across popups and the screenshot overlay, backed by a full-suite visibility audit.
- Preserved original external selection text for Undo even after editing source text inline inside the popup.

## [1.3.0] - 2026-12-14

### Added

- Press `Ctrl+Alt+Q` or choose **Screenshot OCR** in the tray to select a region across monitors with different DPI settings. Windows 11's native `Windows.Media.Ocr` reads the selection offline in memory using installed language packs and removes extra spaces between Chinese characters.
- **Vision OCR** can retry a crop with a vision-capable model, including local Ollama. Sending images by default or automatically retrying failed recognition requires explicit opt-in in Settings.
- Recognized text opens in the Translate and Write popup. Look up single English words in an installed ECDICT pack, star them and export favorites to Anki TSV. Text requests still follow the configured provider and cache rules.
- **Check for updates** in the tray and Settings makes one credential-free GitHub request on demand. Open the official release page or copy the Scoop update command. There is no background polling, download or installation.
- A standard-library generator and [local submission guide](docs/PACKAGING.md) for WinGet and Scoop manifests, with candidates for the published v1.2.0 Windows EXE.
- [Code signing preparation](docs/CODE_SIGNING.md) covering SignPath Foundation eligibility, draft application materials and a proposed release workflow. The v1.2.0 EXE remains unsigned.

## [1.2.0] - 2026-12-14

### Added

- Write now defaults to Match source and remembers the selected output language. Choose English, Simplified Chinese or another configured target with any tone and an optional instruction. Hotkeys keep their English defaults and accept a separate `[hotkeys].output_language` setting.
- English dictionary lookups share cached definitions and favorites across inflected forms. The card shows the original selection beside its lemma.
- Optional Standard and Full ECDICT packs, with verified downloads, local imports and removal in Settings. Local hits open immediately without a model request. AI Deep Dive adds usage examples and collocations on demand.
- Vocabulary v2 groups saved forms by lemma and preserves legacy entries. Export structured Markdown, UTF-8 CSV or six-column Anki TSV with escaped HTML and a dedicated tags column.
- GitHub build provenance attestations for the Windows EXE and `SHA256SUMS.txt`. Release notes now include the EXE's SHA-256, a VirusTotal lookup link and the GitHub CLI verification command.
- A pull request template with verification and privacy checks, and a Contributor Covenant v2.1 Code of Conduct with private reporting instructions.
- Separate SHA-256 dependency locks for Windows Python 3.11 runtime and development environments. CI and release builds install verified wheels, and releases record build tool versions and use a fixed Python hash seed.
- Windows CI checks Python with Ruff, parses the example TOML and GitHub YAML, and treats test warnings as errors. A parallel job checks the packaged EXE size, excludes PIL and verifies isolated Qt startup and shutdown with `--smoke-test`.
- 80 offline tests for credential storage, Windows startup settings, UI Automation, Qt widgets and application launch modes. CI publishes `coverage.xml` and requires at least 83% statement coverage.
- Versioned TOML settings and JSON state. The first v1 settings upgrade preserves the original as `config.toml.v1.bak`. Newer or invalid versions are protected from writes.
- Separate credentials for each provider and custom origin, with a one-time transfer of the old shared key to the configured remote provider. Settings show environment overrides. A confirmation dialog can remove or securely move an ignored plaintext key.
- Redacted main-thread and worker exception reports. The tray can export a local text file with environment details, a configuration summary and up to 100 sanitized log lines for review.

### Changed

- Separated popup styles, controls, layout and HTML formatting from window interactions. Existing `popup_window` imports still work.
- Split selection probing, popup requests and rewriting with undo into separate modules. `AppController` still coordinates Qt events, settings and the application lifecycle.

### Fixed

- Windows tests keep Qt windows and the system tray off the desktop. Packaged smoke tests check that the tray icon stays hidden while the application starts and shuts down.
- Detect the fail and null backends in keyring 25.7.0 and fall back to Windows Credential Manager unless the user explicitly selected a backend.

## [1.1.0] - 2026-12-13

### Added

- English and Simplified Chinese interfaces with automatic Windows language selection, a tray language menu and live switching in Settings.
- Independent dictionary definition language. Follow the interface or pin English or Chinese. English cards include phonetics, definitions by part of speech and an example.
- An online pronunciation switch. Youdao audio stays enabled by default. Turning it off uses Windows SAPI only and bypasses the audio cache.
- A warning for non-loopback HTTP API endpoints, with saving still available.
- Keyless local Ollama support for model discovery, connection tests, translation and rewriting. Loopback endpoints ignore stored cloud credentials and environment keys. An explicitly entered local key applies only to that endpoint for the current session.
- English and Simplified Chinese screenshots rendered from real Qt widgets and a 20-second demo of lookup, translation, word-level comparison and in-place replacement.
- A Windows one-file footprint measurement script, bilingual quick starts, a data flow overview, release verification steps, issue forms and a security policy.

### Changed

- Language selectors and dictionary routing use stable IDs. Switching languages preserves open results and does not request another generation.
- Dictionary caches separate English and Chinese definitions. Previous unprefixed entries remain available as Chinese definitions. Existing favorites are preserved.
- Markdown vocabulary exports and user-facing status and error messages follow the interface language.
- Configuration examples use English comments. Both READMEs document the v1.1.0 build measurements and how to reproduce them.

### Fixed

- Settings updates retain inline comments and handle Windows line endings and legacy configuration files without a final newline.
- Long English controls and the HTTP warning receive sufficient space in the tested Qt layouts.
- English dictionary cards keep a space between `e.g.` and the example sentence.

## [1.0.1]

### Fixed

- Respect Windows system proxy settings when an environment bypass list is present. Keep local endpoints direct when using automatic proxy selection.

## [1.0.0]

### Added

- Initial Windows 11 release with selection translation, streaming results, configurable shortcuts and undo.
- Browser dictionary cards, pronunciation, a persistent cache, favorites and Markdown, CSV and Anki TSV exports.
- English rewriting and polishing with custom instructions, a word-level diff and OpenAI-compatible provider settings.
