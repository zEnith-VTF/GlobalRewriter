# Security policy

## Supported versions

| Version | Maintenance |
| --- | --- |
| Latest stable release | Target for security fixes |
| Current development branch (`main`) | Reports welcome for changes under development |
| Earlier releases | No separate backport commitment. Please check the latest release. |

Use the [release list](https://github.com/zEnith-VTF/GlobalRewriter/releases) to identify the latest stable version.

## Report privately

1. Visit the repository’s [Security tab](https://github.com/zEnith-VTF/GlobalRewriter/security). If **Report a vulnerability** is available, submit a [private security report](https://github.com/zEnith-VTF/GlobalRewriter/security/advisories/new).
2. If the private option is unavailable, ask the maintainer in [Discussions](https://github.com/zEnith-VTF/GlobalRewriter/discussions) or a public issue **only for a private contact method**. Wait for a private channel before sharing any details. [GitHub explains how private reporting works](https://docs.github.com/en/code-security/how-tos/report-and-fix-vulnerabilities/report-privately).
3. In the private channel, include the release or commit, Windows build, affected feature, impact and minimal reproduction using fictional input. Coordinate disclosure with the maintainer.

Never post real keys, Authorization headers, private prompts, screenshots, selected or recognized text, model output or full logs. If a key has been exposed, revoke it with its provider and replace it. Deleting a public comment alone cannot revoke a key.

## Data and trust boundaries

### Screenshot OCR

- **Capture.** Pressing `Ctrl+Alt+Q` or choosing **Screenshot OCR** freezes the entire virtual desktop in memory for two-stage region selection. The app uses ordinary user-mode GDI capture without injecting code into other processes. You can drag and fine-tune the selection edges before choosing an action. Cancelling before confirmation skips PNG encoding and immediately releases the full frame. Confirming an action releases the full frame and keeps only the cropped PNG in memory for recognition and retry. It does not save or log screenshot files.
- **Lifetime.** Closing the popup, cancelling, completing **Copy text**, starting a new selection, pausing or quitting drops the controller's reference to the crop. Cancellation is cooperative. An in-flight worker may hold its copy until it returns, and cancellation cannot recall an image already sent.
- **Default recognition and offline Copy text.** Windows 11's `Windows.Media.Ocr` uses installed OCR language packs locally without a key. The default `engine = "windows"` and `auto_fallback_to_vision = false` keep images local unless you explicitly choose **Vision** or **Retry with Vision**. Choosing **Copy text** (`C`) on the capture action bar runs offline OCR with zero network requests and zero LLM tokens, writes the plain text to the ordinary clipboard (`Win+V` history enabled), and immediately frees the in-memory PNG without opening the translation popup. Only if offline recognition fails does it open the popup with an optional **Retry with Vision** button.
- **Vision consent.** Choosing **Vision** (`V`) on the capture bar or **Retry with Vision** in the popup sends the current crop once. Choosing the vision engine in Settings sends each subsequent crop. Enabling automatic fallback sends a crop when Windows lacks a language pack, finds no text or cannot run recognition. Both persistent choices are opt-in. Only select pixels you are willing to share.
- **Vision destination.** The app re-encodes the crop without PNG metadata, scales the longest edge down to at most 2,048 pixels and includes the image as a base64 data URL with a transcription prompt. The request uses the configured model endpoint and its applicable credentials. The vision model override changes the model on that endpoint. A local vision-capable Ollama model can handle this step on loopback.
- **Recognized text.** Confirming **Translate** (`Enter` or double-click) or **Vision** (`V`) starts lookup or translation after recognition. Even with offline OCR, a dictionary miss or a sentence can send text to the configured model automatically. Write and AI Deep Dive also use that endpoint. Dictionary caches, favorites and exports can retain words and definitions. **Copy text** and **Copy source** write text to the ordinary clipboard, which may keep history.

### Manual update checks

Only **Check for updates** in the tray or Settings starts a check. The app makes one HTTPS GET to `https://api.github.com/repos/zEnith-VTF/GlobalRewriter/releases/latest` per check, with one check allowed at a time. There are no startup checks or background polls. A separate client sends the host, an Accept header and a User-Agent containing the app version. It sends no credentials, cookies, selections, screenshots or configuration to GitHub and follows no redirects. GitHub can see the source IP. The configured or system proxy may carry the request.

Release notes appear as plain text. The app accepts stable numeric version tags and validates the repository and tag URL. Opening the official Releases page is a separate browser action subject to your browser's settings. **Copy Scoop command** puts the fixed text `scoop update globalrewriter` on the clipboard. The updater never runs that command, downloads a binary or installs software.

### Providers, local data and release verification

- Remote credentials are scoped to official HTTPS presets or custom origins. Paths on the same origin share a key. The global `REWRITER_API_KEY` overrides saved credentials for **every remote provider**. Loopback endpoints ignore both sources. A local key entered in Settings is held in memory only for that endpoint and session.
- The previous shared key can migrate only to the originally selected remote slot. A failed migration stays bound to that slot in `state.json`. Selecting a provider in Settings never transfers the shared key.
- A plaintext `api_key` in TOML is ignored. Removal requires confirmation, and a transfer requires an empty slot and a verified write. The original v1 backup `config.toml.v1.bak` may still contain the key. Check backups and rotate exposed credentials. Keep secrets out of prompts, proxy URLs and configuration.
- Translation and rewriting send the selection and instructions to your configured endpoint. Check the destination before testing or switching providers. The non-loopback HTTP warning is advisory. Use HTTPS for remote services.
- Online dictionary audio is enabled by default. A playback request on a cache miss sends the word to Youdao. Disable online pronunciation to use Windows SAPI only.
- An installed ECDICT hit uses only the local SQLite file. **AI Deep Dive** sends the lemma to your configured model on demand. A miss or disabled pack falls back to the existing cache and model path, so enabling local lookup alone does not guarantee offline use.
- Only **Download** in dictionary settings fetches a manifest and pack. Each URL and redirect must use HTTPS. The compressed file must match the manifest SHA-256 before decompression, followed by SQLite integrity, schema and index checks before replacement. The manifest is the trust source. Use only a trusted `pack_manifest_url`. Manual imports validate the database locally and have no remote checksum. Import only trusted packs.
- Dictionary entries, starred words, configuration and exports may contain personal information. Treat them as private. Logging uses redaction, but review even short excerpts for paths, endpoints and identifying information before sharing them.
- **Export diagnostics…** writes a local text report. It includes the endpoint origin, model, shortcuts, credential source and up to 100 filtered log lines. Review these details before sharing. Unknown log messages and free-form exception payloads are withheld.
- **Windows appearance preference.** When `[ui].theme = "auto"`, the app performs a read-only query of `HKCU\Software\Microsoft\Windows\CurrentVersion\Themes\Personalize\AppsUseLightTheme` to follow Windows dark or light mode. It never writes to that key and makes no network requests.
- Compare the EXE's SHA-256 with the entry in `SHA256SUMS.txt` from the same release. A match establishes integrity relative to the published checksum. It cannot establish the identity of the publisher.
- Starting with v1.2.0, [verify the GitHub artifact attestation](README.md#verify) for the EXE and check the [build workflow](.github/workflows/release.yml) and source commit against the intended release. Signed SLSA provenance records the build origin. The EXE remains unsigned under Windows Authenticode and SmartScreen warnings may still appear.
- The VirusTotal link in each release from v1.2.0 looks up the EXE's SHA-256. The workflow never uploads the binary to VirusTotal. Reports may be missing or incomplete. No scan guarantees safety.

## Local build and separate dictionary assets

The [v1.4.0 local reference build](README.md#footprint) was 29,179,575 bytes without dictionary data. One isolated idle run measured a 35.934 MiB private working set, 40.293 MiB of private commit, 78.246 MiB of summed working sets and 0% machine-normalized CPU (0.0 CPU seconds) over 8.0019 seconds after an 18-second warmup. These figures vary by environment. Always verify the downloaded artifact against its own release.

The optional `ecdict-v1` packs use [MIT-licensed ECDICT data](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a). Standard contains 59,137 headwords in 7,054,610 compressed bytes. Full contains 770,611 headwords in 39,196,369 compressed bytes. Check the compressed file against the dictionary release's `SHA256SUMS` before manual import. The application release's EXE attestation does not cover these separate assets.
