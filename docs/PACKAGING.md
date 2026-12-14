# Packaging GlobalRewriter for Windows

These are **local submission candidates** for the portable x64 EXE. Neither package manager publishes a package when this repository changes. Keep installation claims out of the main READMEs until the corresponding channel is live.

## Recreate the manifests

From the project root, use Python 3.11 or later and the [published application release](https://github.com/zEnith-VTF/GlobalRewriter/releases/tag/v1.2.0). Keep downloads in an ignored directory. The optional ECDICT release has its own checksums.

```powershell
gh release download v1.2.0 -R zEnith-VTF/GlobalRewriter -D build/package-input -p GlobalRewriter.exe -p SHA256SUMS.txt
gh attestation verify build/package-input/GlobalRewriter.exe -R zEnith-VTF/GlobalRewriter
if ($LASTEXITCODE) { throw "Provenance verification failed" }
$hash = (Get-FileHash build/package-input/GlobalRewriter.exe -Algorithm SHA256).Hash.ToLowerInvariant()
$sums = Get-Content build/package-input/SHA256SUMS.txt
if ($sums -notcontains "$hash  GlobalRewriter.exe") { throw "Unexpected EXE digest" }
python scripts/generate_package_manifests.py --version 1.2.0 --release-date 2026-12-14 --checksums-file build/package-input/SHA256SUMS.txt
```

Use the UTC publication date, a stable `X.Y.Z` version without the tag prefix and the **published** EXE digest. For a verified digest, replace `--checksums-file …` with `--sha256 $hash`. The standard-library generator writes to [packaging](../packaging) by default. Use `--out-dir build/package-review` to stage a separate preview. A new version adds a WinGet directory and replaces the current Scoop manifest. Update the pinned release fixture in [the offline tests](../tests/test_package_manifests.py) when advancing the release.

## Local checks

```powershell
winget --version
winget validate --manifest packaging/winget/manifests/z/zEnith-VTF/GlobalRewriter/1.2.0
python -m pytest -v -W error tests/test_package_manifests.py
$app = Get-Content -Raw packaging/scoop/bucket/globalrewriter.json | ConvertFrom-Json
$rule = $app.autoupdate.architecture.'64bit'.hash
$checksums = Get-Content -Raw build/package-input/SHA256SUMS.txt
if ($checksums -notmatch $rule.regex -or $Matches[1] -ne $app.architecture.'64bit'.hash) {
    throw "Scoop checksum extraction failed"
}
```

The four [WinGet manifests](../packaging/winget/manifests/z/zEnith-VTF/GlobalRewriter/1.2.0) use the [1.28 schema](https://github.com/microsoft/winget-pkgs/tree/master/doc/manifest/schema/1.28.0). Require zero errors and warnings. The [Scoop manifest](../packaging/scoop/bucket/globalrewriter.json) uses GitHub release discovery and the first capture of the EXE line in `$baseurl/SHA256SUMS.txt`. Validate it against the [Scoop schema](https://github.com/ScoopInstaller/Scoop/blob/master/schema.json). Review every generated update against the release tag, asset URL and checksum, especially when a dictionary release was published recently.

## Submission after maintainer approval

1. **WinGet.** Check for duplicate packages and pending submissions. In a separate fork of [microsoft/winget-pkgs](https://github.com/microsoft/winget-pkgs), branch from the up-to-date default branch. Copy only the new version directory into the same `manifests/z/zEnith-VTF/GlobalRewriter/` hierarchy, omitting the local `packaging/winget/` prefix. Follow the [validation and sandbox guide](https://learn.microsoft.com/en-us/windows/package-manager/package/repository), test the portable alias and uninstall in a disposable Windows environment, then complete the [upstream checklist](https://github.com/microsoft/winget-pkgs/blob/master/.github/PULL_REQUEST_TEMPLATE.md) and CLA. Open a single-package PR and follow its validation results.
2. **Scoop.** Use the maintainer's planned `zEnith-VTF/scoop-bucket` repository. If it does not exist, provision it with the [official bucket template](https://github.com/ScoopInstaller/BucketTemplate) after approval. Copy only `bucket/globalrewriter.json` into a new branch, run the bucket tests and check version discovery and hash extraction. Test the shim, Start menu shortcut and removal in an isolated Scoop installation. Open a PR against that bucket's default branch.
3. Confirm each channel resolves the intended version after acceptance. Document each install command only after testing the published package.
