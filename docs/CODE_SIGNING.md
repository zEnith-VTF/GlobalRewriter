# Windows code signing preparation

**Status on 2026-12-14.** GlobalRewriter v1.2.0 is unsigned under Windows Authenticode. This maintainer draft does not indicate approval or enable signing. Keep using the [release verification instructions](../README.md#verify).

## SignPath Foundation readiness

Review the [Foundation terms](https://signpath.org/terms) before using the [application form](https://signpath.org/apply). A free service subscription and authorization to use the Foundation's certificate have separate requirements. The Foundation reviews project reputation and retains control of its certificate.

| Check | Evidence or next action |
| --- | --- |
| Public source and licensing | **Partial.** The project's own code is [MIT licensed](../LICENSE). Inventory the [bundled dependencies](../requirements.lock), notices and source distribution obligations. [PyQt5 has GPL and commercial licensing options](https://www.riverbankcomputing.com/commercial/license-faq). Confirm the distribution terms and ask SignPath how its dual-licensing restriction applies to the bundled components before claiming eligibility. |
| Maintained, documented and released | **Evidence available.** The [public repository](https://github.com/zEnith-VTF/GlobalRewriter), [changelog](../CHANGELOG.md), [reviewed changes](https://github.com/zEnith-VTF/GlobalRewriter/pull/6) and [portable x64 release](https://github.com/zEnith-VTF/GlobalRewriter/releases/tag/v1.2.0) show a working Windows application. The repository is young. Supply genuine usage and reputation evidence at application time. Approval is discretionary. |
| Traceable build | **Verified for v1.2.0.** [CI](../.github/workflows/ci.yml) and the [release workflow](../.github/workflows/release.yml) use GitHub-hosted Windows runners, Python 3.11, [hash-locked build inputs](../requirements-dev.lock), a fixed hash seed and the commit timestamp. Python patch and runner versions can affect bytes. See the provenance check below. |
| Product metadata | **Open.** The published EXE has no Windows VERSIONINFO resource. Before signing, add a version resource to the PyInstaller build, check product name `GlobalRewriter`, original filename and consistent file/product versions derived from the tag. Enforce these with [SignPath PE restrictions](https://docs.signpath.io/artifact-configuration/reference). |
| Appropriate use and system changes | **Review with SignPath.** This is a writing utility. Describe the global input hooks, UI Automation, temporary clipboard use, credential storage and optional startup entry. Document removal on the download page, including how to disable startup, clear saved credentials, exit the tray app and remove the executable and any unwanted local data. |
| Privacy and user control | **Partial.** No usage telemetry or automatic diagnostic uploads. The [data flow](../README.md#privacy) and [security policy](../SECURITY.md#data-and-trust-boundaries) cover model requests, local files and diagnostics. Online pronunciation is enabled by default and can send a word to Youdao. A dictionary miss can call the configured model. Explain each service, link its privacy policy and confirm the required first-use disclosures and opt-outs for portable distribution. |
| Governance and account security | **Partial.** [Security reporting](../SECURITY.md), [contributing guidelines](../CONTRIBUTING.md) and the [code of conduct](../CODE_OF_CONDUCT.md) exist. Confirm repository control, MFA on GitHub and SignPath for every team member, and named authors, reviewers and release approvers. Review outside changes and manually approve each signing request. |
| Review and release protection | **Open.** The public GitHub API reported `main` unprotected and no repository rulesets at the check date. Require PR review, passing CI and review of build scripts, protect release tags against unauthorized creation or changes, and restrict the signing environment before enabling the policy below. |

### Verified release evidence

Run these commands in an empty working directory with GitHub CLI. They verify published assets without launching the application.

```powershell
gh release download v1.2.0 -R zEnith-VTF/GlobalRewriter -p GlobalRewriter.exe -p SHA256SUMS.txt
Get-FileHash .\GlobalRewriter.exe -Algorithm SHA256
gh attestation verify .\GlobalRewriter.exe -R zEnith-VTF/GlobalRewriter
```

Verification passed for the 29,592,629-byte EXE with SHA-256 `9d6eda79ac3c673d5cc5f7ea8c35e7648103e0276f45d4d735e35f84a98d41c2`. The SLSA v1 provenance identifies `.github/workflows/release.yml`, `refs/tags/v1.2.0` and [commit 167abbf](https://github.com/zEnith-VTF/GlobalRewriter/commit/167abbf2c9c4b4e08bb6869d8400cdc42ed867fc). This establishes the GitHub build origin. Authenticode separately identifies the Windows signer.

## Application draft

Complete the private contact and role fields in the application form. Confirm the open checks above with the maintainer before submission.

**Project and organization.** We maintain GlobalRewriter at https://github.com/zEnith-VTF/GlobalRewriter. It is a public MIT-licensed project for Windows 11 x64. Our portable Python and PyQt5 application translates selected text, offers optional offline dictionary packs and supports multilingual rewriting with a user-selected model. We request Authenticode signing for the project's own `GlobalRewriter.exe`.

**Build and distribution.** We build from public source using GitHub Actions on hosted Windows runners. CI checks dependencies, configuration, Python code, tests, coverage and one-file startup. The release workflow packages with PyInstaller and publishes a portable EXE, configuration example, SHA-256 checksums and GitHub build provenance. The v1.2.0 release above is a verifiable unsigned example.

**Security and proposed approval policy.** We will sign only reviewed commits on the history of protected `main`, selected by protected numeric release tags matching `v*.*.*`. A trusted approver will inspect the source revision, CI run and artifact identity and manually authorize each request. Only the repository's release workflow on hosted runners may submit the application EXE. We exclude arbitrary uploads, PRs, forks, manual builds, helper tools, third-party binaries and separate dictionary assets from signing. We will investigate reported misuse and cooperate with the Foundation.

**Data handling.** We collect no usage analytics. Users choose a compatible remote model endpoint or local service. Offline dictionary hits need no model request. We disclose the online pronunciation provider, optional pack downloads, selection handling and local data storage. Users can disable online pronunciation and review locally exported diagnostics before sharing them.

## Attribution template for approved, active signing only

**Do not publish this template until SignPath approves the project and production signing is active.** Agree on the policy text with the Foundation during onboarding. Then add the following section to SECURITY.md, link it as **Code signing policy** from both READMEs and the download and release pages, and replace every role placeholder with confirmed members or public group links. Keep the required credit and privacy link visible.

> **Code signing policy**
>
> Free code signing provided by [SignPath.io](https://about.signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).
>
> Authors — [confirmed maintainers]. Reviewers — [confirmed reviewers]. Approvers — [confirmed release approvers].
>
> We sign reviewed release builds of GlobalRewriter.exe after manual approval. See the [privacy policy](https://github.com/zEnith-VTF/GlobalRewriter/blob/main/SECURITY.md#data-and-trust-boundaries).

## Release integration after approval

Follow the [SignPath GitHub integration](https://docs.signpath.io/trusted-build-systems/github). Configure repository and workflow restrictions, the GitHub App for audit verification, and a submitter-only token in a protected environment. Keep approval authority separate. Pin reviewed actions to immutable commits. Never put a private signing key or token in this repository.

1. In `.github/workflows/release.yml`, restrict the production path to tag push events. Validate the exact numeric tag and matching app version, fetch full history and require `git merge-base --is-ancestor "$env:GITHUB_SHA" origin/main` to succeed. Confirm successful CI and review for that revision. Manual dispatch may run a smoke build without signing secrets or publication rights.
2. Keep the locked build, metadata checks and isolated smoke test. Upload only `dist/GlobalRewriter.exe` as a uniquely named unsigned artifact with `actions/upload-artifact` v4 or later. Use the resulting artifact ID and configure SignPath to accept the default ZIP containing exactly that EXE. Use GitHub-hosted runners throughout.
3. Use `signpath/github-action-submit-signing-request` (current v3 interface) with `github-artifact-id`, `organization-id`, `project-slug`, `signing-policy-slug`, the approved artifact configuration and `api-token` from the environment secret. Set `wait-for-completion` to true and `output-artifact-directory` to a fresh directory. Give the signing job only the required Actions and repository read permissions. Keep attestation and publication write permissions in the final job.
4. Require manual SignPath approval. Reject unexpected files and check the returned EXE with Windows Authenticode verification, the approved publisher identity and a trusted timestamp. Confirm metadata, replace the unsigned staging EXE and rerun the smoke test. Fail closed on refusal, timeout, missing output or failed verification. Never fall back to publishing the unsigned input.
5. Generate `SHA256SUMS.txt` and the VirusTotal hash link **after** replacement. Attest the signed EXE and checksum file, then publish those same files and `config.example.toml`. Verify the downloaded signature, checksum and provenance before [regenerating package manifests](PACKAGING.md). Keep historical unsigned releases unchanged.

## Alternatives and reputation

| Route | Eligibility and cost | Operational considerations |
| --- | --- | --- |
| SignPath Foundation | Free for accepted OSS projects under the [Foundation terms](https://signpath.org/terms). | The Foundation is the certificate publisher. Expect technical restrictions, reputation review and manual approval. |
| Microsoft Artifact Signing, formerly Azure Trusted Signing | [Public Trust](https://learn.microsoft.com/en-us/azure/artifact-signing/quickstart) requires an Azure subscription and identity validation. Individuals currently need US or Canadian eligibility. Organizations must be in a supported jurisdiction. [Basic pricing](https://azure.microsoft.com/en-us/products/artifact-signing/) lists USD 9.99 per month for 5,000 signatures. | Managed signing supports CI. Check billing identity, country and certificate profile. Private Trust is unsuitable for a general public Windows download. |
| Commercial organization validation (OV) | A CA validates the organization. [Sectigo's published example](https://www.sectigo.com/ssl-certificates-tls/code-signing) starts at USD 536.25 per year on a five-year plan. Obtain a current quote including secure key storage. | Plan for a hardware token or managed HSM, CI access controls and renewals. Compare providers and check eligibility before purchase. |

[Microsoft's SmartScreen guidance](https://learn.microsoft.com/en-us/windows/apps/package-and-deploy/smartscreen-reputation) describes reputation building over time. A valid signature can still produce a warning. Several weeks and hundreds of clean installations are possible, with no fixed threshold or guaranteed timetable. Recheck terms, regional availability and pricing before a decision.
