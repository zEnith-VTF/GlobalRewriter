# Changelog

Changes are grouped by release following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

Planned for 1.1.0.

### Added

- English and Simplified Chinese interfaces with automatic Windows language selection, a tray language menu and live switching in Settings.
- Independent dictionary definition language. Follow the interface or pin English or Chinese. English cards include phonetics, definitions by part of speech and an example.
- An online pronunciation switch. Youdao audio stays enabled by default. Turning it off uses Windows SAPI only and bypasses the audio cache.
- A warning for non-loopback HTTP API endpoints, with saving still available.
- A Windows one-file footprint measurement script, bilingual quick starts, a data flow overview, release verification steps, issue forms and a security policy.

### Changed

- Language selectors and dictionary routing use stable IDs. Switching languages preserves open results and does not request another generation.
- Dictionary caches separate English and Chinese definitions. Previous unprefixed entries remain available as Chinese definitions. Existing favorites are preserved.
- Markdown vocabulary exports and user-facing status and error messages follow the interface language.
- Configuration examples use English comments. Both READMEs document the measured candidate and the scope of the measurements.

### Fixed

- Settings updates retain inline comments and handle Windows line endings and legacy configuration files without a final newline.
- Long English controls and the HTTP warning receive sufficient space in the tested Qt layouts.

## [1.0.1]

### Fixed

- Respect Windows system proxy settings when an environment bypass list is present. Keep local endpoints direct when using automatic proxy selection.

## [1.0.0]

### Added

- Initial Windows 11 release with selection translation, streaming results, configurable shortcuts and undo.
- Browser dictionary cards, pronunciation, a persistent cache, favorites and Markdown, CSV and Anki TSV exports.
- English rewriting and polishing with custom instructions, a word-level diff and OpenAI-compatible provider settings.
