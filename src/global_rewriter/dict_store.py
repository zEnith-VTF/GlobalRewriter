"""Persistent local dictionary cache and vocabulary favorites store (with CSV/Markdown/Anki export)."""

from __future__ import annotations

import csv
import json
import logging
import time
from dataclasses import asdict, dataclass
from pathlib import Path

from global_rewriter.i18n import tr
from global_rewriter.config import get_app_data_dir

logger = logging.getLogger("global_rewriter.dict_store")

MAX_CACHE_ENTRIES = 2000


@dataclass
class VocabEntry:
    word: str
    definition: str
    added_at: str


def normalize_word_key(word: str) -> str:
    return word.strip().lower()


class DictionaryStore:
    """Thread-safe JSON-backed cache for word lookups and starred vocabulary entries."""

    def __init__(self, app_data_dir: Path | None = None) -> None:
        base = app_data_dir or get_app_data_dir()
        self._cache_path = base / "dict_cache.json"
        self._vocab_path = base / "vocabulary.json"
        self._cache: dict[str, dict] = self._load_json_dict(self._cache_path)
        self._vocab: dict[str, dict] = self._load_json_dict(self._vocab_path)

    @staticmethod
    def _load_json_dict(path: Path) -> dict[str, dict]:
        if not path.is_file():
            return {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return data if isinstance(data, dict) else {}
        except Exception as exc:
            logger.warning("Failed to load %s: %s", path.name, exc)
            return {}

    @staticmethod
    def _save_json_dict(path: Path, data: dict) -> None:
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            tmp = path.with_suffix(".json.tmp")
            tmp.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp.replace(path)
        except Exception as exc:
            logger.warning("Failed to save %s: %s", path.name, exc)

    # --- Dictionary Lookup Cache ---

    def get_cached(self, word: str, language: str = "zh-CN") -> str | None:
        key = normalize_word_key(word)
        if not key:
            return None
        entry = self._cache.get(f"{language}:{key}")
        if entry is None and language == "zh-CN":
            entry = self._cache.get(key)  # Legacy English-to-Chinese entries.
        if isinstance(entry, dict) and isinstance(entry.get("text"), str) and entry["text"].strip():
            entry["ts"] = int(time.time())
            return entry["text"]
        return None

    def put_cached(self, word: str, definition_text: str, language: str = "zh-CN") -> None:
        key = normalize_word_key(word)
        cleaned = definition_text.strip()
        if not key or not cleaned:
            return
        if language == "zh-CN":
            self._cache.pop(key, None)  # Upgraded by this explicit refresh.
        self._cache[f"{language}:{key}"] = {"text": cleaned, "ts": int(time.time())}
        if len(self._cache) > MAX_CACHE_ENTRIES:
            # Evict oldest entries beyond cap
            ordered = sorted(
                self._cache.items(),
                key=lambda kv: int(kv[1].get("ts", 0)) if isinstance(kv[1], dict) else 0,
            )
            for old_key, _ in ordered[: len(self._cache) - MAX_CACHE_ENTRIES]:
                self._cache.pop(old_key, None)
        self._save_json_dict(self._cache_path, self._cache)

    # --- Vocabulary Book (Favorites) ---

    def is_favorite(self, word: str) -> bool:
        key = normalize_word_key(word)
        return bool(key and key in self._vocab)

    def toggle_favorite(self, word: str, definition: str) -> bool:
        """Toggle favorite status for `word`. Returns True if now starred, False if removed."""
        key = normalize_word_key(word)
        if not key:
            return False
        if key in self._vocab:
            self._vocab.pop(key, None)
            self._save_json_dict(self._vocab_path, self._vocab)
            return False

        entry = VocabEntry(
            word=word.strip(),
            definition=definition.strip(),
            added_at=time.strftime("%Y-%m-%d %H:%M:%S"),
        )
        self._vocab[key] = asdict(entry)
        self._save_json_dict(self._vocab_path, self._vocab)
        return True

    def list_favorites(self) -> list[VocabEntry]:
        items: list[VocabEntry] = []
        for raw in self._vocab.values():
            if isinstance(raw, dict) and raw.get("word"):
                items.append(
                    VocabEntry(
                        word=str(raw.get("word", "")),
                        definition=str(raw.get("definition", "")),
                        added_at=str(raw.get("added_at", "")),
                    )
                )
        items.sort(key=lambda e: e.added_at, reverse=True)
        return items

    def favorite_count(self) -> int:
        return len(self._vocab)

    def export_favorites(self, dest_path: Path) -> int:
        """Export favorites to Markdown (.md), CSV (.csv), or Anki TSV (.tsv/.txt). Returns count."""
        entries = self.list_favorites()
        suffix = dest_path.suffix.lower()
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        if suffix == ".csv":
            with dest_path.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow(["Word", "Definition", "AddedAt"])
                for e in entries:
                    writer.writerow([e.word, e.definition, e.added_at])
        elif suffix in (".tsv", ".txt"):
            # Anki-friendly tab-separated format (Word<TAB>HTML/single-line definition)
            lines = []
            for e in entries:
                flat = e.definition.replace("\t", " ").replace("\r\n", "<br>").replace("\n", "<br>")
                lines.append(f"{e.word}\t{flat}")
            dest_path.write_text("\n".join(lines), encoding="utf-8")
        else:
            # Clean Markdown format
            parts = [f"# GlobalRewriter {tr('vocab')}\n"]
            for e in entries:
                saved = tr("added", date=e.added_at)
                parts.append(f"## {e.word}\n*{saved}*\n\n{e.definition}\n")
            dest_path.write_text("\n".join(parts), encoding="utf-8")

        return len(entries)
