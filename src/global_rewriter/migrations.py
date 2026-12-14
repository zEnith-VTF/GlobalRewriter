"""Version gates and atomic upgrades for the settings and UI state files."""

from __future__ import annotations

import codecs
import json
import os
import re
import tempfile
import tomllib
from pathlib import Path

from global_rewriter.language import target_id

CURRENT_CONFIG_SCHEMA_VERSION = 2


class UnsupportedSchema(ValueError):
    """A downgrade or invalid version must never turn into a write."""


def schema_version(data: dict) -> int:
    version = data.get("schema_version", 1)
    if type(version) is not int or version < 1:
        raise UnsupportedSchema("schema_invalid")
    if version > CURRENT_CONFIG_SCHEMA_VERSION:
        raise UnsupportedSchema("schema_newer")
    return version


def atomic_write(path: Path, content: bytes, *, expected: bytes | None = None, create_only: bool = False) -> None:
    """Stage complete bytes beside the target. Never replace an existing backup."""
    fd, name = tempfile.mkstemp(dir=path.parent, prefix=".rewriter-")
    temp = Path(name)
    try:
        with os.fdopen(fd, "wb") as stream:
            stream.write(content)
            stream.flush()
            os.fsync(stream.fileno())
        if create_only:
            try:
                os.link(temp, path)
            except FileExistsError:
                if not path.is_file() or path.is_symlink():
                    raise
        else:
            if expected is not None and path.read_bytes() != expected:
                raise OSError("File changed during update")
            os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def encode_toml(text: str, original: bytes) -> bytes:
    return text.encode("utf-8-sig" if original.startswith(codecs.BOM_UTF8) else "utf-8")


_VERSION_LINE = re.compile(
    r"""(?m)^[ \t]*(?:schema_version|"schema_version"|'schema_version')[ \t]*=[ \t]*([^#\s]+)"""
)


def migrate_config(path: Path, raw: bytes, data: dict) -> bytes:
    """Only change the top-level version. A prompt may also contain version-looking text."""
    if schema_version(data) == CURRENT_CONFIG_SCHEMA_VERSION:
        return raw
    text = raw.decode("utf-8-sig")
    version = str(CURRENT_CONFIG_SCHEMA_VERSION)
    if "schema_version" not in data:
        newline = "\r\n" if "\r\n" in text else "\n"
        updated = f"schema_version = {version}{newline}{text}"
    else:
        for match in _VERSION_LINE.finditer(text):
            updated = text[:match.start(1)] + version + text[match.end(1):]
            if tomllib.loads(updated).get("schema_version") == CURRENT_CONFIG_SCHEMA_VERSION:
                break
        else:
            raise ValueError("Cannot safely locate the top-level schema version")
    if tomllib.loads(updated) != {**data, "schema_version": CURRENT_CONFIG_SCHEMA_VERSION}:
        raise ValueError("Unexpected migration change")
    content = encode_toml(updated, raw)
    backup = path.with_name(path.name + ".v1.bak")
    if not backup.exists():
        atomic_write(backup, raw, create_only=True)
    elif not backup.is_file() or backup.is_symlink():
        raise OSError("Invalid backup destination")
    atomic_write(path, content, expected=raw)
    return content


def read_writable_config(path: Path) -> bytes:
    raw = path.read_bytes()
    return migrate_config(path, raw, tomllib.loads(raw.decode("utf-8-sig")))


def state_bytes(data: dict) -> bytes:
    return json.dumps(data, ensure_ascii=False, indent=2).encode("utf-8")


def load_state_data(path: Path) -> dict:
    raw = path.read_bytes()
    data = json.loads(raw.decode("utf-8-sig"))
    if not isinstance(data, dict):
        raise ValueError("Invalid state")
    if schema_version(data) == 1:
        data["schema_version"] = CURRENT_CONFIG_SCHEMA_VERSION
        if isinstance(data.get("last_target_lang"), str):
            data["last_target_lang"] = target_id(data["last_target_lang"])
        atomic_write(path, state_bytes(data), expected=raw)
    return data
