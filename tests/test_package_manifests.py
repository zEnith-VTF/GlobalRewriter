"""Validate the release manifest CLI offline, with no package managers or downloads."""

import json
import re
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from global_rewriter import __version__

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts/generate_package_manifests.py"
PACKAGE = "zEnith-VTF.GlobalRewriter"
HOME = "https://github.com/zEnith-VTF/GlobalRewriter"
VERSION = "1.2.0"
DATE = "2026-12-14"
SHA256 = "9d6eda79ac3c673d5cc5f7ea8c35e7648103e0276f45d4d735e35f84a98d41c2"
CONFIG_SHA256 = "92fb83cf77e49e510346d76a03cfb7cfa1d5fdcce5a48ca42490a5c065a44eca"
RELEASE_SUMS = f"{SHA256}  GlobalRewriter.exe\r\n{CONFIG_SHA256}  config.example.toml\r\n"


def generate(cwd, *args, version=VERSION, date=DATE):
    # Isolated Python without site-packages enforces the standard-library-only CLI contract.
    return subprocess.run(
        [sys.executable, "-I", "-S", str(SCRIPT), "--version", version, "--release-date", date, *args],
        cwd=cwd, capture_output=True, text=True, timeout=15,
    )


def check_files(root, version, digest, date):
    folder = root / "winget/manifests/z/zEnith-VTF/GlobalRewriter" / version
    names = {
        "version": f"{PACKAGE}.yaml",
        "installer": f"{PACKAGE}.installer.yaml",
        "defaultLocale": f"{PACKAGE}.locale.en-US.yaml",
        "locale": f"{PACKAGE}.locale.zh-CN.yaml",
    }
    assert {p.name for p in folder.iterdir()} == set(names.values())
    docs = {}
    for kind, filename in names.items():
        doc = yaml.safe_load((folder / filename).read_text(encoding="utf8"))
        assert doc["PackageIdentifier"] == PACKAGE and doc["PackageVersion"] == version
        assert doc["ManifestType"] == kind and doc["ManifestVersion"] == "1.28.0"
        docs[kind] = doc
    assert docs["version"]["DefaultLocale"] == docs["defaultLocale"]["PackageLocale"] == "en-US"
    assert docs["locale"]["PackageLocale"] == "zh-CN"
    for locale in (docs["defaultLocale"], docs["locale"]):
        assert locale["Publisher"] == "zEnith-VTF" and locale["PackageName"] == "GlobalRewriter"
        assert locale["License"] == "MIT" and locale["LicenseUrl"] == f"{HOME}/blob/v{version}/LICENSE"
        assert locale["PackageUrl"] == HOME and locale["PublisherSupportUrl"] == f"{HOME}/issues"
        assert locale["ReleaseNotesUrl"] == f"{HOME}/releases/tag/v{version}"
        for field in ("Copyright", "PublisherUrl", "ShortDescription", "Description", "Documentations"):
            assert locale[field]
    assert docs["defaultLocale"]["Moniker"] == "globalrewriter" and docs["defaultLocale"]["Tags"]

    url = f"{HOME}/releases/download/v{version}/GlobalRewriter.exe"
    installer = docs["installer"]
    assert installer["InstallerType"] == "portable" and installer["UpgradeBehavior"] == "install"
    assert installer["ReleaseDate"] == date and installer["Commands"] == ["globalrewriter"]
    assert installer["Installers"] == [
        {"Architecture": "x64", "InstallerUrl": url, "InstallerSha256": digest.upper()}
    ]
    scoop = json.loads((root / "scoop/bucket/globalrewriter.json").read_text(encoding="utf8"))
    assert scoop["version"] == version and scoop["description"]
    assert scoop["homepage"] == HOME and scoop["license"] == "MIT" and scoop["checkver"] == "github"
    assert scoop["architecture"] == {"64bit": {"url": url, "hash": digest.lower()}}
    assert scoop["bin"] == [["GlobalRewriter.exe", "globalrewriter"]]
    assert scoop["shortcuts"] == [["GlobalRewriter.exe", "GlobalRewriter"]]
    update = scoop["autoupdate"]["architecture"]["64bit"]
    assert update["url"].replace("$version", version) == url
    assert update["hash"]["url"] == "$baseurl/SHA256SUMS.txt"
    pattern = re.compile(update["hash"]["regex"])
    assert pattern.groups == 1 and pattern.findall(RELEASE_SUMS) == [SHA256]
    decoys = [f"{CONFIG_SHA256}  {name}" for name in ("other.exe", "GlobalRewriter.exe.bak", "GlobalRewriterXexe")]
    assert pattern.findall("\n".join([*decoys, f"{SHA256}  GlobalRewriter.exe"])) == [SHA256]


def test_published_manifests_match_cli_and_release_checksums(tmp_path):
    # The app can advance before the next release has a published EXE checksum.
    assert tuple(map(int, __version__.split("."))) >= tuple(map(int, VERSION.split(".")))
    sums = tmp_path / "SHA256SUMS.txt"
    sums.write_bytes(RELEASE_SUMS.encode("ascii"))
    result = generate(tmp_path, "--checksums-file", str(sums))
    assert result.returncode == 0, result.stderr
    check_files(ROOT / "packaging", VERSION, SHA256, DATE)
    output = tmp_path / "packaging"
    files = [p for p in output.rglob("*") if p.is_file()]
    assert len(files) == 5
    for path in files:
        committed = ROOT / "packaging" / path.relative_to(output)
        assert path.read_text(encoding="utf8") == committed.read_text(encoding="utf8")


def test_future_release_direct_digest_and_custom_output(tmp_path):
    result = generate(
        tmp_path, "--sha256", "aB" * 32, "--out-dir", "new files", version="10.22.0", date="2028-02-29",
    )
    assert result.returncode == 0, result.stderr
    check_files(tmp_path / "new files", "10.22.0", "aB" * 32, "2028-02-29")


def test_checksum_file_accepts_bom_and_ignores_other_assets(tmp_path):
    path = tmp_path / "sums"
    path.write_bytes(f"{CONFIG_SHA256}  config.example.toml\n{SHA256.upper()}  GlobalRewriter.exe".encode("utf-8-sig"))
    result = generate(tmp_path, "--checksums-file", str(path))
    assert result.returncode == 0, result.stderr
    check_files(tmp_path / "packaging", VERSION, SHA256, DATE)


@pytest.mark.parametrize("version", ["v1.2.0", "1.2", "1.02.0", "1.2.0-alpha", "../1.2.0", "１.2.3"])
def test_bad_version(tmp_path, version):
    result = generate(tmp_path, "--sha256", SHA256, version=version)
    assert result.returncode == 2 and "version X.Y.Z" in result.stderr
    assert not (tmp_path / "packaging").exists()


@pytest.mark.parametrize("date", ["2026-02-29", "20261214", "2026-1-1", "2026-W01-1"])
def test_bad_release_date(tmp_path, date):
    result = generate(tmp_path, "--sha256", SHA256, date=date)
    assert result.returncode == 2 and "YYYY-MM-DD" in result.stderr
    assert not (tmp_path / "packaging").exists()


@pytest.mark.parametrize("digest", ["a" * 63, "0" * 65, "z" * 64, f"{SHA256}\n"])
def test_bad_digest(tmp_path, digest):
    result = generate(tmp_path, "--sha256", digest)
    assert result.returncode == 2 and "64 hexadecimal" in result.stderr
    assert not (tmp_path / "packaging").exists()


@pytest.mark.parametrize("content", [f"{SHA256}  GlobalRewriter.exe.bak", RELEASE_SUMS * 2, "bad  GlobalRewriter.exe"])
def test_bad_or_ambiguous_checksums(tmp_path, content):
    path = tmp_path / "sums"
    path.write_bytes(content.encode("ascii"))
    result = generate(tmp_path, "--checksums-file", str(path))
    assert result.returncode == 2 and "exactly one SHA-256 entry" in result.stderr
    assert not (tmp_path / "packaging").exists()


def test_exactly_one_digest_source_required(tmp_path):
    assert generate(tmp_path).returncode == 2
    assert generate(tmp_path, "--sha256", SHA256, "--checksums-file", "unused").returncode == 2
    assert not (tmp_path / "packaging").exists()
