"""Offline ECDICT construction, validation and transactional installs."""

import gzip
import hashlib
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import pytest

from global_rewriter import config, ecdict_store as ec
from global_rewriter.ui.popup.formatter import format_output_html

MANIFEST = "https://packs.example.test/release/ecdict-packs.json"


def database(packs, dest):
    dest.write_bytes(gzip.decompress((packs / "ecdict-full.sqlite.gz").read_bytes()))
    return dest


def transport(packs, *, tamper=False, redirect=""):
    def respond(request):
        assert not {"authorization", "cookie", "x-api-key"} & set(request.headers)
        if request.url.path.endswith(".json"):
            if redirect:
                return httpx.Response(302, headers={"location": redirect})
            return httpx.Response(200, content=(packs / "ecdict-packs.json").read_bytes())
        content = (packs / request.url.path.split("/")[-1]).read_bytes()
        return httpx.Response(200, content=content + (b"altered" if tamper else b""))

    return httpx.MockTransport(respond)


@pytest.mark.parametrize(("tier", "count"), [("standard", 5), ("full", 8)])
def test_download_and_query_real_packs(ecdict_packs, tmp_path, tier, count):
    data = (ecdict_packs / "ecdict-packs.json").read_bytes()
    record = ec.parse_manifest(data, tier)
    archive = ecdict_packs / f"ecdict-{tier}.sqlite.gz"
    assert record["sha256"] == hashlib.sha256(archive.read_bytes()).hexdigest()
    assert f'{record["sha256"]}  {archive.name}' in (ecdict_packs / "SHA256SUMS").read_text()
    store = ec.ECDictStore()
    assert store.path == tmp_path / "local" / "GlobalRewriter" / "dicts" / "ecdict.sqlite"
    assert not store.info() and store.lookup("run") is None
    progress = []
    result = store.download(
        tier, manifest_url=MANIFEST, transport=transport(ecdict_packs),
        progress=lambda done, total: progress.append((done, total)),
    )
    assert result == store.info() and result.tier == tier and result.entry_count == count
    assert result.pack_version == "fixture-1" and result.size == store.path.stat().st_size
    assert progress[-1] == (record["size"], record["size"])
    assert bool(store.lookup("uncommon")) == (tier == "full")
    assert store.lookup("meeting").word == "meeting"
    assert store.lookup("gleamt").word == "gleam"
    assert store.lookup("gleam").card_text("en").startswith("gleam\nn. 微光")
    assert "v. to greet" in store.lookup("meet").card_text("zh-CN")
    for surface in ["Ran", "running", "runs", "run"]:
        hit = store.lookup(surface)
        assert hit.word == "run" and hit.surface == surface
        assert "v. move quickly\nn. a race" in hit.card_text("en")
        assert "跑步" in hit.card_text("zh-CN")
        assert {"oxford", "collins-5", "cet4"} <= set(hit.tags)
        assert "/rʌn/" in format_output_html(hit.card_text("zh-CN"), True)
    assert store.lookup("run' OR 1=1 --") is None
    assert bool(store.lookup("running", lemmatize=False)) == (tier == "full")
    with ThreadPoolExecutor(max_workers=4) as pool:
        assert all(row.word == "run" for row in pool.map(store.lookup, ["ran"] * 20))
    store.remove()
    assert store.info() is None and not store.path.exists()


def test_raw_import_and_rollback(ecdict_packs, tmp_path):
    store = ec.ECDictStore()
    source = database(ecdict_packs, tmp_path / "local.sqlite")
    store.import_file(source)
    assert source.is_file()
    original = store.path.read_bytes()
    with pytest.raises(ec.PackError, match="dict_hash_error"):
        store.download("standard", manifest_url=MANIFEST, transport=transport(ecdict_packs, tamper=True))
    cancel = threading.Event()
    with pytest.raises(ec.PackCancelled):
        store.download("full", transport=transport(ecdict_packs), cancel=cancel,
                       progress=lambda *_: cancel.set())
    with pytest.raises(ec.PackCancelled):
        store.import_file(source, cancel=cancel)
    assert store.path.read_bytes() == original
    assert list(store.path.parent.iterdir()) == [store.path]


@pytest.mark.parametrize("statement", [
    "DROP TABLE entries", "DROP TABLE inflections", "DELETE FROM meta WHERE key='license'",
    "UPDATE meta SET value=999 WHERE key='entry_count'", "UPDATE meta SET value=99 WHERE key='schema_version'",
    "UPDATE inflections SET lemma='missing'", "ALTER TABLE entries RENAME COLUMN word TO dummy",
    "ALTER TABLE inflections RENAME TO old; CREATE TABLE inflections(form TEXT,lemma TEXT NOT NULL)",
])
def test_invalid_schema_or_index_rejected_without_replacing(ecdict_packs, tmp_path, statement):
    store = ec.ECDictStore()
    store.import_file(ecdict_packs / "ecdict-standard.sqlite.gz")
    original = store.path.read_bytes()
    invalid = database(ecdict_packs, tmp_path / "bad.sqlite")
    with closing(sqlite3.connect(invalid)) as db:
        db.executescript(statement)
        db.commit()
    with pytest.raises(ec.PackError):
        store.import_file(invalid)
    assert store.path.read_bytes() == original
    assert list(store.path.parent.iterdir()) == [store.path]


@pytest.mark.parametrize("name", ["bad.sqlite", "bad.sqlite.gz", "bad.txt"])
def test_bad_files_cleaned_up(tmp_path, name):
    bad = tmp_path / name
    bad.write_bytes(b"invalid data")
    store = ec.ECDictStore()
    with pytest.raises(ec.PackError):
        store.import_file(bad)
    assert not store.path.exists() and bad.exists()


@pytest.mark.parametrize("bad", [
    "http://example.test/data", "file:///example.sqlite", "https://user@example.test/pack",
    "http://127.0.0.1:8765/test", "https://localhost/data",
])
def test_unsafe_urls_rejected_at_manifest_redirect_and_asset(ecdict_packs, bad):
    store = ec.ECDictStore()
    with pytest.raises(ec.PackError, match="dict_unsafe_url"):
        store.download("full", manifest_url=bad, transport=transport(ecdict_packs))
    with pytest.raises(ec.PackError, match="dict_unsafe_url"):
        store.download("standard", manifest_url=MANIFEST, transport=transport(ecdict_packs, redirect=bad))
    manifest = json.loads((ecdict_packs / "ecdict-packs.json").read_bytes())
    manifest["packs"]["full"]["url"] = bad
    with pytest.raises(ec.PackError, match="dict_unsafe_url"):
        ec.parse_manifest(json.dumps(manifest).encode(), "full")


def test_explicit_test_loopback_and_malformed_manifests(ecdict_packs):
    store = ec.ECDictStore()
    info = store.download("full", manifest_url="http://127.0.0.1/index.json", allow_loopback=True,
                          transport=transport(ecdict_packs))
    assert info.tier == "full"
    for data in (b"oops", b"{}", b'{"schema_version": 1, "packs":{"full":{"sha256":"not valid"}}}'):
        with pytest.raises(ec.PackError):
            ec.parse_manifest(data, "full")


def test_dictionary_configuration_is_optional_and_preserved(tmp_path):
    path = tmp_path / "config.toml"
    path.write_text(f'[dictionary]\npack_manifest_url = "{MANIFEST}"\n', encoding="utf8")
    assert config.load_config(path)[0].dictionary.offline_enabled
    config.update_api_settings_in_config("https://example.test", "model", "", path, offline_enabled=False)
    cfg, warnings = config.load_config(path)
    assert not warnings and cfg.dictionary == config.DictionaryConfig(False, MANIFEST)
    assert cfg.schema_version == 2
