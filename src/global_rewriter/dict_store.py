"""Persistent local dictionary cache and vocabulary favorites store (with CSV/Markdown/Anki export)."""

from __future__ import annotations

import csv
import html
import json
import logging
import re
import time
from dataclasses import asdict, dataclass, field
from pathlib import Path

from global_rewriter.config import get_app_data_dir
from global_rewriter.i18n import tr
from global_rewriter.lemmatizer import lemmatize_english_word
from global_rewriter.migrations import atomic_write

logger = logging.getLogger("global_rewriter.dict_store")

MAX_CACHE_ENTRIES = 2000
VOCAB_SCHEMA = 2
_ANKI_COLUMNS = ("Word", "Phonetic", "PartOfSpeech", "Definition", "Example", "Tags")
_PHONETIC = re.compile(r"(?:(?:英|美|UK|US|BrE|AmE)\s*[:：]?\s*)?(?:/[^/\n]+/|\[[^\]\n]+\])", re.I)
_POS = re.compile(r"^(n|v|vt|vi|adj|adv|prep|pron|conj|aux|interj|int|art|num|det|abbr|a|ad)\.\s*", re.I)
_EXAMPLE = re.compile(r"^(?:e\.g\.|example(?: sentence)?s?\b|例句|示例|例(?=[：:\s]))\s*[：:]?\s*", re.I)


@dataclass
class VocabEntry:
    word: str
    definition: str
    added_at: str
    lemma: str = ""
    surface_forms: list[str] = field(default_factory=list)
    phonetic: str = ""
    pos: str = ""
    example: str = ""
    lang: str = "zh-CN"
    source: str = "legacy"
    tags: list[str] = field(default_factory=lambda: ["globalrewriter", "en"])
    raw_text: str = ""
    legacy_entries: list[dict] = field(default_factory=list)

    @classmethod
    def from_json(cls, raw: dict) -> VocabEntry:
        entry = cls(**raw)
        for name in (
            "word", "definition", "added_at", "lemma", "phonetic", "pos", "example", "lang", "source", "raw_text",
        ):
            if not isinstance(getattr(entry, name), str):
                raise ValueError
        for values in (entry.surface_forms, entry.tags):
            if not isinstance(values, list) or not all(isinstance(item, str) for item in values):
                raise ValueError
        if not isinstance(entry.legacy_entries, list):
            raise ValueError
        entry.lemma = entry.lemma.strip().lower() or normalize_word_key(entry.word)
        entry.tags = _safe_tags(entry.tags)
        return entry


def normalize_word_key(word: str) -> str:
    return lemmatize_english_word(word).lemma.lower()


def _safe_tags(tags: list[str]) -> list[str]:
    clean = ["globalrewriter", "en"]
    for value in tags:
        if isinstance(value, str):
            token = re.sub(r"[^a-zA-Z0-9_-]+", "-", value.strip()).strip("-_").lower()
            if token and len(token) <= 64 and token not in clean:
                clean.append(token)
    return clean


def parse_dictionary_card(
    word: str, text: str, *, lemma: str | None = None, lang: str = "zh-CN", source: str = "ai",
    tags: list[str] | None = None, added_at: str | None = None,
) -> VocabEntry:
    """Parse common ECDICT and model layouts while retaining the original response."""
    surface = word.strip()
    key = lemma.strip().lower() if lemma else normalize_word_key(surface)
    lines = [line.strip() for line in text.splitlines() if line.strip()]
    phonetic = ""
    if lines:
        first = lines[0].replace("**", "")
        head = first.split(maxsplit=1)[0].lower() if first.strip() else ""
        if head in (key, surface.lower()) and (first.lower() == head or _PHONETIC.search(first)):
            phonetic = "   ".join(_PHONETIC.findall(first))
            lines.pop(0)
        if not phonetic and lines and _PHONETIC.search(lines[0]) and not _PHONETIC.sub("", lines[0]).strip():
            phonetic = "   ".join(_PHONETIC.findall(lines.pop(0)))
    definitions, examples, parts = [], [], []
    in_examples = False
    for line in lines:
        if match := _EXAMPLE.match(line):
            in_examples = True
            line = line[match.end():].strip()
        if not line:
            continue
        if in_examples:
            examples.append(line)
        else:
            if pos := _POS.match(line):
                part = pos[1].lower() + "."
                if part not in parts:
                    parts.append(part)
            definitions.append(line)
    if len(definitions) == 1 and parts:
        definitions[0] = _POS.sub("", definitions[0])
    return VocabEntry(
        word=key, lemma=key, surface_forms=[surface] if key != surface.lower() else [],
        phonetic=phonetic, pos=" ".join(parts), definition="\n".join(definitions) or text.strip(),
        example="\n".join(examples), lang=lang, source=source, tags=_safe_tags(tags or []),
        raw_text=text, added_at=added_at if added_at is not None else time.strftime("%Y-%m-%d %H:%M:%S"),
    )


def _anki_field(value: str) -> str:
    escaped = html.escape(value.replace("\t", " "))
    return "<br>".join(escaped.splitlines())


def _markdown(value: str) -> str:
    # Model-provided markup must not introduce embedded HTML or remote images.
    return html.escape(value).replace("[", r"\[").replace("]", r"\]").replace("\n", "  \n")


class DictionaryStore:
    """GUI-thread JSON-backed cache for word lookups and starred vocabulary entries."""

    def __init__(self, app_data_dir: Path | None = None) -> None:
        base = app_data_dir or get_app_data_dir()
        self._cache_path = base / "dict_cache.json"
        self._vocab_path = base / "vocabulary.json"
        self._cache: dict[str, dict] = self._load_json_dict(self._cache_path)
        self._vocab: dict[str, VocabEntry] = {}
        self._vocab_readonly = False
        self._load_vocabulary()
        self._index_surfaces()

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
        for candidate in dict.fromkeys((key, word.strip().lower())):
            entry = self._cache.get(f"{language}:{candidate}")
            if entry is None and language == "zh-CN":
                entry = self._cache.get(candidate)  # Legacy English-to-Chinese entries.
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

    def _load_vocabulary(self) -> None:
        if not self._vocab_path.is_file():
            return
        try:
            data = json.loads(self._vocab_path.read_text(encoding="utf-8-sig"))
            if isinstance(data, list):
                data = {"schema_version": 1, "entries": data}
            if not isinstance(data, dict):
                raise ValueError
            version = data.get("schema_version", 1)
            if type(version) is not int or version not in (1, VOCAB_SCHEMA):
                raise ValueError
            items = data["entries"] if "schema_version" in data else data
            if isinstance(items, dict):
                items = items.values()
            elif not isinstance(items, list) or version != 1:
                raise ValueError
            for raw in items:
                if not isinstance(raw, dict) or not isinstance(raw.get("word"), str) or not raw["word"].strip():
                    raise ValueError
                if version == 1:
                    text = str(raw.get("definition", ""))
                    entry = parse_dictionary_card(
                        raw["word"], text, source="legacy", added_at=str(raw.get("added_at", "")),
                        lang="zh-CN" if re.search(r"[\u4e00-\u9fff]", text) else "en",
                    )
                    entry.legacy_entries.append(raw)
                else:
                    entry = VocabEntry.from_json(raw)
                previous = self._vocab.get(entry.lemma)
                if previous is None:
                    self._vocab[entry.lemma] = entry
                elif version == 1:
                    # Preserve every original three-field row even when several forms merge.
                    previous.legacy_entries.extend(entry.legacy_entries)
                    previous.surface_forms = list(dict.fromkeys(previous.surface_forms + entry.surface_forms))
                    for name in ("definition", "phonetic", "pos", "example"):
                        value, extra = getattr(previous, name), getattr(entry, name)
                        if extra and value != extra:
                            setattr(previous, name, "\n".join(filter(None, (value, extra))))
                else:
                    raise ValueError
        except (OSError, KeyError, ValueError, TypeError, AttributeError):
            self._vocab_readonly = True
            logger.warning("Vocabulary is unreadable or uses an unsupported schema. Writes disabled.")

    def _save_vocabulary(self) -> None:
        if self._vocab_readonly:
            raise ValueError("Vocabulary is read-only")
        data = {"schema_version": VOCAB_SCHEMA, "entries": {k: asdict(v) for k, v in self._vocab.items()}}
        self._vocab_path.parent.mkdir(parents=True, exist_ok=True)
        atomic_write(self._vocab_path, json.dumps(data, ensure_ascii=False, indent=2).encode())

    def _favorite_key(self, word: str) -> str:
        key = word.strip().lower()
        if key in self._vocab:
            return key
        return self._surface_index.get(key) or normalize_word_key(key)

    def _index_surfaces(self) -> None:
        self._surface_index = {
            form.lower(): entry.lemma for entry in self._vocab.values() for form in entry.surface_forms
            if isinstance(form, str)
        }

    def is_favorite(self, word: str) -> bool:
        return self._favorite_key(word) in self._vocab

    def record_surface(self, lemma: str, surface: str) -> bool:
        """Record a new inflection only for an already starred headword."""
        lemma = lemma.strip().lower()
        entry = self._vocab.get(lemma)
        if not entry:
            return False
        surface = surface.strip()
        if surface and surface.lower() != lemma and surface.lower() not in self._surface_index:
            entry.surface_forms.append(surface)
            try:
                self._save_vocabulary()
            except (OSError, ValueError):
                entry.surface_forms.pop()
                logger.warning("Could not record a vocabulary surface form")
            else:
                self._surface_index[surface.lower()] = lemma
        return True

    def toggle_favorite(
        self, word: str, definition: str, *, lemma: str | None = None, lang: str = "zh-CN",
        source: str = "ai", tags: list[str] | None = None, raw_text: str | None = None,
    ) -> bool:
        key = lemma.strip().lower() if lemma else self._favorite_key(word)
        if not key:
            return False
        previous = self._vocab.pop(key, None)
        if previous is None:
            entry = parse_dictionary_card(word, definition, lemma=key, lang=lang, source=source, tags=tags)
            if raw_text is not None:
                entry.raw_text = raw_text
            self._vocab[key] = entry
        try:
            self._save_vocabulary()
        except (OSError, ValueError):
            if previous:
                self._vocab[key] = previous
            else:
                self._vocab.pop(key)
            raise
        self._index_surfaces()
        return previous is None

    def list_favorites(self) -> list[VocabEntry]:
        return sorted(self._vocab.values(), key=lambda e: e.added_at, reverse=True)

    def favorite_count(self) -> int:
        return len(self._vocab)

    def export_favorites(self, dest_path: Path) -> int:
        entries = self.list_favorites()
        suffix = dest_path.suffix.lower()
        dest_path.parent.mkdir(parents=True, exist_ok=True)

        if suffix == ".csv":
            with dest_path.open("w", encoding="utf-8-sig", newline="") as f:
                writer = csv.writer(f)
                writer.writerow([
                    "Word", "Lemma", "Phonetic", "PartOfSpeech", "Definition", "Example",
                    "Language", "Source", "Tags", "AddedAt",
                ])
                for e in entries:
                    fields = [e.word, e.lemma, e.phonetic, e.pos, e.definition, e.example,
                              e.lang, e.source, " ".join(_safe_tags(e.tags)), e.added_at]
                    writer.writerow("'" + v if v.lstrip().startswith(("=", "+", "-", "@")) else v for v in fields)
        elif suffix in (".tsv", ".txt"):
            lines = ["#separator:tab", "#html:true", "#columns:" + "\t".join(_ANKI_COLUMNS), "#tags column:6"]
            for e in entries:
                fields = (e.word, e.phonetic, e.pos, e.definition, e.example, " ".join(_safe_tags(e.tags)))
                row = "\t".join(_anki_field(v) for v in fields)
                lines.append("&#35;" + row[1:] if row.startswith("#") else row)
            dest_path.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")
        else:
            parts = [f"# GlobalRewriter {tr('vocab')}\n"]
            for e in entries:
                parts.append(f"## {_markdown(e.word)}\n")
                for key, value in (
                    ("vocab_forms", ", ".join(e.surface_forms)), ("vocab_phonetic", e.phonetic),
                    ("vocab_pos", e.pos), ("vocab_definition", e.definition), ("vocab_example", e.example),
                    ("vocab_tags", " ".join(_safe_tags(e.tags))),
                ):
                    parts.append(f"- **{tr(key)}**  {_markdown(value) or '—'}")
                parts.append(f"\n*{tr('added', date=_markdown(e.added_at))}*\n")
            dest_path.write_text("\n".join(parts), encoding="utf-8")
        return len(entries)
