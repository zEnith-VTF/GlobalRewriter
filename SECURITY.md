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

- Remote endpoints use Windows Credential Manager or `REWRITER_API_KEY`. The environment value wins. Loopback endpoints ignore both sources. A local key entered in Settings is held in memory only for that endpoint and session.
- A plaintext `api_key` in TOML is ignored with a warning, but the original file still contains what you typed. Keep secrets out of prompts, proxy URLs and configuration.
- Translation and rewriting send the selection and instructions to your configured endpoint. Check the destination before testing or switching providers. The non-loopback HTTP warning is advisory. Use HTTPS for remote services.
- Online dictionary audio is enabled by default. A playback request on a cache miss sends the word to Youdao. Disable online pronunciation to use Windows SAPI only.
- Dictionary entries, starred words, configuration and exports may contain personal information. Treat them as private. Logging uses redaction, but review even short excerpts for paths, endpoints and identifying information before sharing them.
- Compare the EXE's SHA-256 with the entry in `SHA256SUMS.txt` from the same release. A match establishes integrity relative to the published checksum. It cannot establish the identity of the publisher.
- Starting with v1.2.0, [verify the GitHub artifact attestation](README.md#verify) for the EXE and check the [build workflow](.github/workflows/release.yml) and source commit against the intended release. Signed SLSA provenance records the build origin. The EXE remains unsigned under Windows Authenticode and SmartScreen warnings may still appear.
- The VirusTotal link in each release from v1.2.0 looks up the EXE's SHA-256. The workflow never uploads the binary to VirusTotal. Reports may be missing or incomplete. No scan guarantees safety.
