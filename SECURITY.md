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

Never post real keys, Authorization headers, private prompts, selected text, model output or full logs. If a key has been exposed, revoke it with its provider and replace it. Deleting a public comment alone cannot revoke a key.

## Data and trust boundaries

- Remote credentials are scoped to official HTTPS presets or custom origins. Paths on the same origin share a key. The global `REWRITER_API_KEY` overrides saved credentials for **every remote provider**. Loopback endpoints ignore both sources. A local key entered in Settings is held in memory only for that endpoint and session.
- The previous shared key can migrate only to the originally selected remote slot. A failed migration stays bound to that slot in `state.json`. Selecting a provider in Settings never transfers the shared key.
- A plaintext `api_key` in TOML is ignored. Removal requires confirmation, and a transfer requires an empty slot and a verified write. The original v1 backup `config.toml.v1.bak` may still contain the key. Check backups and rotate exposed credentials. Keep secrets out of prompts, proxy URLs and configuration.
- Translation and rewriting send the selection and instructions to your configured endpoint. Check the destination before testing or switching providers. The non-loopback HTTP warning is advisory. Use HTTPS for remote services.
- Online dictionary audio is enabled by default. A playback request on a cache miss sends the word to Youdao. Disable online pronunciation to use Windows SAPI only.
- An installed ECDICT hit uses only the local SQLite file. **AI Deep Dive** sends the lemma to your configured model on demand. A miss or disabled pack falls back to the existing cache and model path, so enabling local lookup alone does not guarantee offline use.
- Only **Download** in dictionary settings fetches a manifest and pack. Each URL and redirect must use HTTPS. The compressed file must match the manifest SHA-256 before decompression, followed by SQLite integrity, schema and index checks before replacement. The manifest is the trust source. Use only a trusted `pack_manifest_url`. Manual imports validate the database locally and have no remote checksum. Import only trusted packs.
- Dictionary entries, starred words, configuration and exports may contain personal information. Treat them as private. Logging uses redaction, but review even short excerpts for paths, endpoints and identifying information before sharing them.
- **Export diagnostics…** writes a local text report. It includes the endpoint origin, model, shortcuts, credential source and up to 100 filtered log lines. Review these details before sharing. Unknown log messages and free-form exception payloads are withheld.
- Compare the EXE's SHA-256 with the entry in `SHA256SUMS.txt` from the same release. A match establishes integrity relative to the published checksum. It cannot establish the identity of the publisher.
- Starting with v1.2.0, [verify the GitHub artifact attestation](README.md#verify) for the EXE and check the [build workflow](.github/workflows/release.yml) and source commit against the intended release. Signed SLSA provenance records the build origin. The EXE remains unsigned under Windows Authenticode and SmartScreen warnings may still appear.
- The VirusTotal link in each release from v1.2.0 looks up the EXE's SHA-256. The workflow never uploads the binary to VirusTotal. Reports may be missing or incomplete. No scan guarantees safety.

## Local build and separate dictionary assets

The [v1.2.0 reference build](README.md#footprint) was 28,718,051 bytes without dictionary data. One isolated idle run measured a 33.398 MiB private working set, 37.070 MiB of private commit, 75.484 MiB of summed working sets and 0.008122% machine-normalized CPU. These figures vary by environment. Always verify the downloaded artifact against its own release.

The optional `ecdict-v1` packs use [MIT-licensed ECDICT data](https://github.com/skywind3000/ECDICT/tree/39cfb9672c0906b63569e0453c2e6abfb9ab182a). Standard contains 59,137 headwords in 7,054,610 compressed bytes. Full contains 770,611 headwords in 39,196,369 compressed bytes. Check the compressed file against the dictionary release's `SHA256SUMS` before manual import. The application release's EXE attestation does not cover these separate assets.
