"""Optional, read-only ECDICT queries and transactional pack installation."""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import sqlite3
import tempfile
import threading
from collections.abc import Callable, Iterator
from contextlib import closing
from dataclasses import dataclass
from pathlib import Path

import httpx

from global_rewriter import APP_NAME
from global_rewriter.ecdict_schema import FIELDS, PACK_BASE_URL, SCHEMA_VERSION, TIERS
from global_rewriter.i18n import tr
from global_rewriter.lemmatizer import lemmatize_english_word
from global_rewriter.llm_client import build_system_proxy_mounts, is_loopback_url

DEFAULT_MANIFEST_URL = PACK_BASE_URL + "/ecdict-packs.json"
MAX_DOWNLOAD = 512 * 1024**2
MAX_DATABASE = 1024**3
CHUNK = 128 * 1024
Progress = Callable[[int, int], None]
_LOCK = threading.RLock()


class PackError(ValueError):
    """Only a translation key may be passed to the UI, never URLs or driver errors."""

    def __init__(self, key: str = "dict_invalid"):
        super().__init__(key)
        self.key = key


class PackCancelled(PackError):
    def __init__(self):
        super().__init__("cancelled")


def _check_cancel(cancel: threading.Event | None) -> None:
    if cancel and cancel.is_set():
        raise PackCancelled()


def default_dictionary_path() -> Path:
    root = os.environ.get("LOCALAPPDATA") or tempfile.gettempdir()
    return Path(root) / APP_NAME / "dicts" / "ecdict.sqlite"


@dataclass(frozen=True, slots=True)
class PackInfo:
    tier: str
    entry_count: int
    pack_version: str
    size: int


@dataclass(frozen=True, slots=True)
class OfflineDictEntry:
    word: str
    surface: str
    phonetic: str
    definition: str
    translation: str
    pos: str
    collins: int
    oxford: int
    tag: str
    bnc: int
    frq: int
    exchange: str

    @property
    def tags(self) -> list[str]:
        tags = re.findall(r"[a-zA-Z0-9_-]+", self.tag)
        if self.oxford:
            tags.append("oxford")
        if self.collins:
            tags.append(f"collins-{self.collins}")
        return tags

    def card_text(self, language: str, *, include_badges: bool = True) -> str:
        head = self.word
        if self.phonetic:
            head += "   /" + self.phonetic.strip("/") + "/"
        body = (self.definition if language == "en" else self.translation) or self.translation or self.definition
        body = body.replace("\\n", "\n")
        if self.pos and not re.match(r"[a-z]{1,6}\.", body, re.I):
            primary = re.match(r"([a-z]{1,6})[.:]", self.pos, re.I)
            if primary:
                body = f"{primary[1]}. {body}"
        parts = [head, body]
        badges = self.tag.split()
        if self.oxford:
            badges.append(tr("dict_oxford"))
        if self.collins:
            badges.append(tr("dict_collins", count=self.collins))
        ranks = [n for n in (self.bnc, self.frq) if n > 0]
        if ranks and min(ranks) <= 10000:
            badges.append(tr("dict_frequency", rank=min(ranks)))
        if badges and include_badges:
            parts.append(" · ".join(badges))
        return "\n".join(parts)


def _connect(path: Path) -> sqlite3.Connection:
    db = sqlite3.connect(path.resolve().as_uri() + "?mode=ro&immutable=1", uri=True, timeout=0.1)
    db.execute("PRAGMA trusted_schema=OFF")
    db.execute("PRAGMA query_only=ON")
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 1024 * 1024)
    db.row_factory = sqlite3.Row
    return db


def _metadata(db: sqlite3.Connection, size: int) -> PackInfo:
    data = dict(db.execute("SELECT key, value FROM meta LIMIT 32"))
    if data.get("schema_version") != SCHEMA_VERSION or data.get("tier") not in TIERS:
        raise PackError()
    if data.get("license") != "MIT" or not data.get("pack_version"):
        raise PackError()
    count = int(data.get("entry_count", "0"))
    if count <= 0:
        raise PackError()
    return PackInfo(data["tier"], count, data["pack_version"], size)


def validate_pack(path: Path, cancel: threading.Event | None = None) -> PackInfo:
    _check_cancel(cancel)
    try:
        with closing(_connect(path)) as db:
            if cancel:
                db.set_progress_handler(lambda: int(cancel.is_set()), 10000)
            tables = {"entries": FIELDS, "meta": ("key", "value"), "inflections": ("form", "lemma")}
            actual = {row["name"] for row in db.execute("PRAGMA table_list") if row["type"] == "table"}
            if not set(tables) <= actual:
                raise PackError()
            for name, fields in tables.items():
                columns = list(db.execute(f"PRAGMA table_info({name})"))
                if tuple(row["name"] for row in columns) != fields:
                    raise PackError()
                for row in columns:
                    kind = "INTEGER" if row["name"] in ("collins", "oxford", "bnc", "frq") else "TEXT"
                    if row["type"].upper() != kind:
                        raise PackError()
                if [row["name"] for row in columns if row["pk"]] != [fields[0]]:
                    raise PackError()
                if name == "inflections" and not columns[1]["notnull"]:
                    raise PackError()
            info = _metadata(db, path.stat().st_size)
            if db.execute("PRAGMA integrity_check(1)").fetchone()[0] != "ok":
                raise PackError()
            if db.execute("SELECT count(*) FROM entries").fetchone()[0] != info.entry_count:
                raise PackError()
            if db.execute("""
                SELECT 1 FROM inflections i LEFT JOIN entries e ON i.lemma=e.word
                WHERE e.word IS NULL OR i.form IS NULL OR i.form='' LIMIT 1
            """).fetchone():
                raise PackError()
            return info
    except (sqlite3.Error, TypeError, ValueError, OverflowError) as exc:
        _check_cancel(cancel)
        raise PackError() from exc


def _validate_url(url: str, allow_loopback: bool = False) -> None:
    try:
        parsed = httpx.URL(url)
    except (httpx.InvalidURL, TypeError) as exc:
        raise PackError("dict_unsafe_url") from exc
    local = is_loopback_url(url)
    if not parsed.host or parsed.userinfo or (local and not allow_loopback) or (parsed.scheme != "https" and not local):
        raise PackError("dict_unsafe_url")


def parse_manifest(data: bytes, tier: str, *, allow_loopback: bool = False) -> dict:
    try:
        manifest = json.loads(data)
        if tier not in TIERS or manifest["schema_version"] != int(SCHEMA_VERSION):
            raise PackError()
        pack = manifest["packs"][tier]
        if not re.fullmatch(r"[0-9a-fA-F]{64}", pack["sha256"]):
            raise PackError()
        if type(pack.get("size", 0)) is not int or not 0 <= pack.get("size", 0) <= MAX_DOWNLOAD:
            raise PackError()
        _validate_url(pack["url"], allow_loopback)
        return pack
    except (KeyError, TypeError, json.JSONDecodeError, UnicodeError) as exc:
        raise PackError() from exc


def _stream(
    client: httpx.Client, url: str, limit: int, cancel: threading.Event | None, allow_loopback: bool
) -> Iterator[bytes]:
    for _ in range(6):
        _check_cancel(cancel)
        _validate_url(url, allow_loopback)
        with client.stream("GET", url, headers={"Accept-Encoding": "identity"}) as response:
            if response.has_redirect_location:
                url = str(response.url.join(response.headers["location"]))
                continue
            response.raise_for_status()
            if response.headers.get("content-encoding", "identity").lower() != "identity":
                raise PackError()
            total = 0
            for chunk in response.iter_bytes(CHUNK):
                _check_cancel(cancel)
                total += len(chunk)
                if total > limit:
                    raise PackError()
                yield chunk
            return
    raise PackError("dict_unsafe_url")


class ECDictStore:
    def __init__(self, path: Path | None = None):
        self.path = path or default_dictionary_path()

    def info(self) -> PackInfo | None:
        if not self.path.is_file():
            return None
        try:
            with closing(_connect(self.path)) as db:
                return _metadata(db, self.path.stat().st_size)
        except (sqlite3.Error, OSError, ValueError, TypeError, OverflowError):
            return None

    def lookup(self, word: str, *, lemmatize: bool = True) -> OfflineDictEntry | None:
        surface = word.strip()
        key = surface.lower()
        if not key or not self.path.is_file():
            return None
        try:
            with _LOCK, closing(_connect(self.path)) as db:
                def entry(head: str):
                    return db.execute("SELECT * FROM entries WHERE word=?", (head,)).fetchone()

                exact = entry(key)
                row = exact
                if lemmatize:
                    def exchange(form: str) -> str | None:
                        match = db.execute("SELECT lemma FROM inflections WHERE form=?", (form,)).fetchone()
                        if match:
                            return match[0]
                        return form if exact else None

                    result = lemmatize_english_word(surface, exchange_lookup=exchange)
                    if result.changed:
                        row = entry(result.lemma) or exact
                if not row:
                    return None
                values = {}
                for name in FIELDS:
                    if name in ("collins", "oxford", "bnc", "frq"):
                        values[name] = int(row[name] or 0)
                    else:
                        values[name] = str(row[name] or "").strip()
                if not values["translation"] and not values["definition"]:
                    return None
                return OfflineDictEntry(surface=surface, **values)
        except (sqlite3.Error, OSError, IndexError, ValueError, TypeError, OverflowError):
            return None

    def import_file(
        self, source: Path, *, cancel: threading.Event | None = None, progress: Progress | None = None,
        expected: dict | None = None,
    ) -> PackInfo:
        _check_cancel(cancel)
        compressed = source.name.lower().endswith(".sqlite.gz")
        if not compressed and source.suffix.lower() != ".sqlite":
            raise PackError()
        size = source.stat().st_size
        if not 0 < size <= (MAX_DOWNLOAD if compressed else MAX_DATABASE):
            raise PackError()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=self.path.parent) as work:
            candidate = Path(work) / "candidate.sqlite"
            try:
                with source.open("rb") as raw, candidate.open("wb") as dest:
                    with gzip.GzipFile(fileobj=raw) if compressed else raw as reader:
                        while chunk := reader.read(CHUNK):
                            _check_cancel(cancel)
                            if dest.tell() + len(chunk) > MAX_DATABASE:
                                raise PackError()
                            dest.write(chunk)
                            if progress:
                                progress(raw.tell(), size)
            except (gzip.BadGzipFile, EOFError) as exc:
                raise PackError() from exc
            info = validate_pack(candidate, cancel)
            if expected is not None:
                for field in ("tier", "pack_version", "entry_count"):
                    if field in expected and getattr(info, field) != expected[field]:
                        raise PackError()
            with _LOCK:
                _check_cancel(cancel)
                os.replace(candidate, self.path)
            return info

    def download(
        self, tier: str, *, manifest_url: str = "", proxy: str = "", cancel: threading.Event | None = None,
        progress: Progress | None = None, transport: httpx.BaseTransport | None = None, allow_loopback: bool = False,
    ) -> PackInfo:
        url = manifest_url or DEFAULT_MANIFEST_URL
        _check_cancel(cancel)
        _validate_url(url, allow_loopback)
        options = {}
        if transport is not None:
            options["transport"] = transport
        elif not is_loopback_url(url):
            if proxy:
                options["proxy"] = proxy
            else:
                options["mounts"] = build_system_proxy_mounts()
        with httpx.Client(timeout=30, trust_env=False, follow_redirects=False, **options) as client:
            manifest = b"".join(_stream(client, url, 256 * 1024, cancel, allow_loopback))
            pack = parse_manifest(manifest, tier, allow_loopback=allow_loopback)
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=self.path.parent) as work:
                download = Path(work) / "download.sqlite.gz"
                digest = hashlib.sha256()
                with download.open("wb") as dest:
                    for chunk in _stream(client, pack["url"], MAX_DOWNLOAD, cancel, allow_loopback):
                        digest.update(chunk)
                        dest.write(chunk)
                        if progress:
                            progress(dest.tell(), pack.get("size", 0))
                _check_cancel(cancel)
                if digest.hexdigest() != pack["sha256"].lower():
                    raise PackError("dict_hash_error")
                if pack.get("size") and download.stat().st_size != pack["size"]:
                    raise PackError()
                return self.import_file(download, cancel=cancel, expected={**pack, "tier": tier})

    def remove(self) -> None:
        with _LOCK:
            self.path.unlink(missing_ok=True)
