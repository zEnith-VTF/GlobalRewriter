"""Keep integration tests away from the machine's credential manager."""

from unittest.mock import Mock

import pytest

from global_rewriter import secrets_store
from global_rewriter.logging_setup import clear_registered_secrets


@pytest.fixture(autouse=True)
def memory_keyring(monkeypatch, tmp_path):
    # Optional packs and audio caches must never influence an offline test run.
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    records = {}
    backend = Mock()
    backend.get_password.side_effect = lambda service, name: records.get((service, name))
    backend.set_password.side_effect = lambda service, name, value: records.__setitem__((service, name), value)
    backend.delete_password.side_effect = lambda service, name: records.pop((service, name), None)
    monkeypatch.delenv(secrets_store.ENV_VAR_NAME, raising=False)
    monkeypatch.delenv("PYTHON_KEYRING_BACKEND", raising=False)
    monkeypatch.setattr(secrets_store, "keyring", backend)
    monkeypatch.setattr(secrets_store, "_BACKEND_INITIALIZED", False)
    clear_registered_secrets()
    yield records
    clear_registered_secrets()


@pytest.fixture(scope="session")
def ecdict_packs(tmp_path_factory):
    """Exercise the real CLI on a synthetic CSV, including a reverse-only mapping."""
    import csv
    import subprocess
    import sys
    from pathlib import Path

    from global_rewriter.ecdict_schema import FIELDS

    root = tmp_path_factory.mktemp("ecdict-packs")
    source = root / "ecdict.csv"
    rows = [
        dict(word="run", phonetic="rʌn", definition=r"v. move quickly\nn. a race", translation=r"v. 跑步\nn. 赛跑",
             pos="v:80/n:20", collins=5, oxford=1, tag="cet4 ielts", bnc=234, frq=201,
             exchange="p:ran/i:running/3:runs"),
        dict(word="running", definition="participial form", exchange="0:run/1:i"),
        dict(word="meeting", translation="n. 会议", oxford=1, exchange="0:meet"),
        dict(word="meet", definition="to greet", pos="v:100", frq=400, exchange="i:meeting"),
        dict(word="gleam", translation="n. 微光", tag="cet6"),
        dict(word="gleamt", definition="synthetic", exchange="0:gleam/1:p"),
        dict(word="uncommon", definition="adj. rare", frq=100000),
        dict(word="apple", definition="n. a fruit", translation="n. 苹果", collins=3),
    ]
    with source.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=FIELDS)
        writer.writeheader()
        writer.writerows(rows)
    subprocess.run(
        [sys.executable, str(Path(__file__).resolve().parents[1] / "scripts/build_ecdict_pack.py"),
         str(source), "--out-dir", str(root), "--pack-version", "fixture-1",
         "--base-url", "https://packs.example.test/release"],
        check=True,
    )
    return root
