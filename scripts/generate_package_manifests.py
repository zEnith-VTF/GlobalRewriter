"""Generate WinGet and Scoop metadata from a published GlobalRewriter release."""

from __future__ import annotations

import argparse
import json
import re
from datetime import date
from pathlib import Path

PACKAGE = "zEnith-VTF.GlobalRewriter"
REPOSITORY = "https://github.com/zEnith-VTF/GlobalRewriter"
SCHEMA = "1.28.0"
CHECKSUM = r"(?m)^([0-9a-fA-F]{64})[ \t]+GlobalRewriter\.exe[ \t]*\r?$"
SHORT_DESCRIPTION = "Translate selected text, look up English words and rewrite in place on Windows 11."


def exe_url(version: str) -> str:
    return f"{REPOSITORY}/releases/download/v{version}/GlobalRewriter.exe"


def read_checksum(path: Path) -> str:
    matches = re.findall(CHECKSUM, path.read_text(encoding="utf-8-sig"))
    if len(matches) != 1:
        raise ValueError("Expected exactly one SHA-256 entry for GlobalRewriter.exe")
    return matches[0]


def validate(version: str, digest: str, release_date: str) -> None:
    if not re.fullmatch(r"(?:0|[1-9][0-9]*)(?:\.(?:0|[1-9][0-9]*)){2}", version):
        raise ValueError("Expected version X.Y.Z with no leading zeros, suffix or v prefix")
    if not re.fullmatch(r"[0-9a-fA-F]{64}", digest):
        raise ValueError("Expected a SHA-256 digest of 64 hexadecimal characters")
    try:
        if date.fromisoformat(release_date).isoformat() != release_date:
            raise ValueError
    except ValueError as exc:
        raise ValueError("Expected a valid release date in YYYY-MM-DD format") from exc


def winget_files(version: str, digest: str, release_date: str) -> dict[str, str]:
    # Only validated version, hash and date values enter these YAML templates.
    def manifest(kind: str, body: str) -> str:
        schema = f"https://aka.ms/winget-manifest.{kind}.{SCHEMA}.schema.json"
        return (
            f"# yaml-language-server: $schema={schema}\n\n"
            f"PackageIdentifier: {PACKAGE}\nPackageVersion: {version}\n"
            f"{body}\nManifestType: {kind}\nManifestVersion: {SCHEMA}\n"
        )

    installer = f"""InstallerType: portable
MinimumOSVersion: 10.0.22000.0
UpgradeBehavior: install
Commands:
- globalrewriter
ReleaseDate: '{release_date}'
Installers:
- Architecture: x64
  InstallerUrl: {exe_url(version)}
  InstallerSha256: {digest.upper()}"""
    common = f"""Publisher: zEnith-VTF
PublisherUrl: https://github.com/zEnith-VTF
PublisherSupportUrl: {REPOSITORY}/issues
PackageName: GlobalRewriter
PackageUrl: {REPOSITORY}
License: MIT
LicenseUrl: {REPOSITORY}/blob/v{version}/LICENSE
Copyright: Copyright (c) 2026 zEnith-VTF"""
    notes = f"{REPOSITORY}/releases/tag/v{version}"
    english = f"""PackageLocale: en-US
{common}
ShortDescription: {SHORT_DESCRIPTION}
Description: >-
  Select text in a Windows application to translate it or review a rewrite before replacing it.
  Look up English words with optional offline ECDICT packs and export saved words to Anki.
  For model features, configure a compatible API endpoint or a local Ollama model.
Moniker: globalrewriter
Tags:
- dictionary
- ollama
- translation
- vocabulary
- writing
ReleaseNotesUrl: {notes}
Documentations:
- DocumentLabel: User guide
  DocumentUrl: {REPOSITORY}/blob/v{version}/README.md
- DocumentLabel: Security and privacy
  DocumentUrl: {REPOSITORY}/blob/v{version}/SECURITY.md"""
    chinese = f"""PackageLocale: zh-CN
{common}
ShortDescription: 在 Windows 11 上划词翻译、查英文单词和原位改写。
Description: >-
  选中文本即可翻译，或在核对改写结果后替换原文。支持可选的 ECDICT 离线词库和 Anki 生词导出。
  使用模型功能时，可配置兼容的 API 接口或本地 Ollama 模型。
ReleaseNotesUrl: {notes}
Documentations:
- DocumentLabel: 使用指南
  DocumentUrl: {REPOSITORY}/blob/v{version}/README_ZH.md"""
    return {
        f"{PACKAGE}.yaml": manifest("version", "DefaultLocale: en-US"),
        f"{PACKAGE}.installer.yaml": manifest("installer", installer),
        f"{PACKAGE}.locale.en-US.yaml": manifest("defaultLocale", english),
        f"{PACKAGE}.locale.zh-CN.yaml": manifest("locale", chinese),
    }


def scoop_manifest(version: str, digest: str) -> dict:
    return {
        "version": version,
        "description": SHORT_DESCRIPTION,
        "homepage": REPOSITORY,
        "license": "MIT",
        "architecture": {"64bit": {"url": exe_url(version), "hash": digest.lower()}},
        "bin": [["GlobalRewriter.exe", "globalrewriter"]],
        "shortcuts": [["GlobalRewriter.exe", "GlobalRewriter"]],
        "checkver": "github",
        "autoupdate": {
            "architecture": {
                "64bit": {
                    "url": exe_url("$version"),
                    "hash": {"url": "$baseurl/SHA256SUMS.txt", "regex": CHECKSUM},
                }
            }
        },
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", required=True, metavar="X.Y.Z")
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--sha256", metavar="HEX")
    source.add_argument("--checksums-file", type=Path, metavar="SHA256SUMS.txt")
    parser.add_argument("--release-date", required=True, metavar="YYYY-MM-DD")
    parser.add_argument("--out-dir", type=Path, default=Path("packaging"))
    args = parser.parse_args()
    try:
        digest = read_checksum(args.checksums_file) if args.checksums_file else args.sha256
        validate(args.version, digest, args.release_date)
        folder = args.out_dir / "winget/manifests/z/zEnith-VTF/GlobalRewriter" / args.version
        folder.mkdir(parents=True, exist_ok=True)
        for filename, text in winget_files(args.version, digest, args.release_date).items():
            (folder / filename).write_text(text, encoding="utf-8", newline="\n")
        bucket = args.out_dir / "scoop/bucket"
        bucket.mkdir(parents=True, exist_ok=True)
        data = json.dumps(scoop_manifest(args.version, digest), indent=4, ensure_ascii=False)
        (bucket / "globalrewriter.json").write_text(data + "\n", encoding="utf-8", newline="\n")
    except (OSError, ValueError) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
