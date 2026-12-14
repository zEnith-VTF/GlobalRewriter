"""Tests for persistent DictionaryStore (cache, favorites, exports) and inline diff renderer."""

from __future__ import annotations

import codecs
import csv
import json
import re
from pathlib import Path

import pytest

from global_rewriter.i18n import tr
from global_rewriter import dict_store
from global_rewriter.dict_store import DictionaryStore, normalize_word_key, parse_dictionary_card
from global_rewriter.diff_view import render_inline_diff_html, tokenize_for_diff


def test_dict_cache_persistence_and_case_insensitivity(tmp_path: Path) -> None:
    store = DictionaryStore(tmp_path)
    assert store.get_cached("Serendipity") is None

    definition = "serendipity  英 /ˌserənˈdɪpəti/\nn. 机缘巧合"
    store.put_cached("  Serendipity ", definition)
    assert store.get_cached("serendipity") == definition
    assert store.get_cached("SERENDIPITY") == definition

    # Reload from disk in a fresh instance
    reloaded = DictionaryStore(tmp_path)
    assert reloaded.get_cached("serendipity") == definition


def test_dict_cache_eviction(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setattr(dict_store, "MAX_CACHE_ENTRIES", 3)
    store = DictionaryStore(tmp_path)
    now = {"t": 1000}
    monkeypatch.setattr(dict_store.time, "time", lambda: now["t"])

    for word in ("alpha", "beta", "gamma", "delta"):
        now["t"] += 10
        store.put_cached(word, f"{word} def")

    assert store.get_cached("alpha") is None  # oldest evicted
    assert store.get_cached("beta") == "beta def"
    assert store.get_cached("gamma") == "gamma def"
    assert store.get_cached("delta") == "delta def"


def test_vocabulary_favorites_and_exports(tmp_path: Path) -> None:
    store = DictionaryStore(tmp_path)
    assert store.favorite_count() == 0
    assert store.is_favorite("era") is False

    # Star two words
    assert store.toggle_favorite("era", "era\nn. 时代；年代") is True
    assert store.toggle_favorite("ephemeral", "ephemeral\nadj. 短暂的\t转瞬即逝的") is True
    assert store.favorite_count() == 2
    assert store.is_favorite("ERA") is True

    # Reload from disk
    reloaded = DictionaryStore(tmp_path)
    assert reloaded.favorite_count() == 2
    assert {e.word for e in reloaded.list_favorites()} == {"era", "ephemeral"}

    # Export Markdown
    md_path = tmp_path / "out" / "vocab.md"
    assert reloaded.export_favorites(md_path) == 2
    md_text = md_path.read_text(encoding="utf-8")
    assert f"# GlobalRewriter {tr('vocab')}" in md_text
    assert "## era" in md_text
    assert "## ephemeral" in md_text

    # Export CSV (UTF-8 with BOM for Excel compatibility)
    csv_path = tmp_path / "out" / "vocab.csv"
    assert reloaded.export_favorites(csv_path) == 2
    with csv_path.open("r", encoding="utf-8-sig", newline="") as f:
        rows = list(csv.reader(f))
    assert rows[0] == [
        "Word", "Lemma", "Phonetic", "PartOfSpeech", "Definition", "Example", "Language", "Source", "Tags", "AddedAt",
    ]
    assert csv_path.read_bytes().startswith(codecs.BOM_UTF8)
    assert len(rows) == 3

    # Export Anki TSV (flattens newlines to <br> and strips internal tabs)
    tsv_path = tmp_path / "out" / "vocab.tsv"
    assert reloaded.export_favorites(tsv_path) == 2
    tsv_lines = tsv_path.read_text(encoding="utf-8").splitlines()
    assert len(tsv_lines) == 6
    assert tsv_lines[:4] == [
        "#separator:tab", "#html:true", "#columns:Word\tPhonetic\tPartOfSpeech\tDefinition\tExample\tTags",
        "#tags column:6",
    ]
    for line in tsv_lines[4:]:
        assert line.count("\t") == 5
        assert line.endswith("globalrewriter en")

    # Unstar one word
    assert reloaded.toggle_favorite("era", "era\nn. 时代") is False
    assert reloaded.is_favorite("era") is False
    assert reloaded.favorite_count() == 1
    assert normalize_word_key("  Era ") == "era"


def test_tokenize_for_diff_english_cjk_and_newlines() -> None:
    assert tokenize_for_diff("Hello, world!\r\n你好") == [
        "Hello",
        ",",
        " ",
        "world",
        "!",
        "\n",
        "你",
        "好",
    ]


def test_render_inline_diff_html_escaping_and_spans() -> None:
    html_out = render_inline_diff_html(
        "I think <old> will finish.",
        "This <new> should complete.",
    )
    # Safely escaped angle brackets (kept as unchanged surrounding tokens)
    assert "&lt;" in html_out
    assert "&gt;" in html_out
    assert "<old>" not in html_out
    assert "<new>" not in html_out
    # Red strikethrough deletion + space separation + green insertion
    assert "text-decoration: line-through;" in html_out
    assert "#F87171" in html_out
    assert "#4ADE80" in html_out
    assert "</span> <span" in html_out
    # Identical text has no diff highlight spans
    same_html = render_inline_diff_html("No changes here.", "No changes here.")
    assert "line-through" not in same_html
    assert "#4ADE80" not in same_html


def test_legacy_upgrade_merges_forms_without_losing_definitions(tmp_path):
    path = tmp_path / "vocabulary.json"
    original = {
        "ran": {"word": "ran", "definition": "ran\nv. 跑过", "added_at": "2023-08-01"},
        "running": {"word": "running", "definition": "running\nv. 奔跑", "added_at": "2023-09-01"},
        "apple": {"word": "Apple", "definition": "apple\nn. fruit", "added_at": "2023-10-01"},
    }
    path.write_text(json.dumps(original), encoding="utf8")
    prior = path.read_bytes()
    store = DictionaryStore(tmp_path)
    assert store.favorite_count() == 2
    assert all(store.is_favorite(form) for form in ("run", "runs", "ran", "running", "apple"))
    assert path.read_bytes() == prior
    assert store.record_surface("run", "runs")
    assert store.record_surface("run", "runs")
    upgraded = json.loads(path.read_bytes())
    assert upgraded["schema_version"] == 2
    assert set(upgraded["entries"]) == {"run", "apple"}
    merged = upgraded["entries"]["run"]
    assert merged["surface_forms"] == ["ran", "running", "runs"]
    assert merged["legacy_entries"] == [original["ran"], original["running"]]
    assert "跑过" in merged["definition"] and "奔跑" in merged["definition"]
    assert merged["source"] == "legacy" and merged["lang"] == "zh-CN"
    assert upgraded["entries"]["apple"]["added_at"] == "2023-10-01"
    assert not DictionaryStore(tmp_path).toggle_favorite("RUNS", "")
    assert DictionaryStore(tmp_path).favorite_count() == 1


def test_new_favorite_alias_and_cache_survive_reload(tmp_path):
    store = DictionaryStore(tmp_path)
    store.put_cached("running", "Run.")
    assert store.get_cached("ran") == "Run."
    assert store.toggle_favorite("running", "run\nv. 跑步")
    assert store.record_surface(" Run ", "ran")
    assert store.is_favorite("run")
    assert store.toggle_favorite("gleamt", "gleam\nn. 微光", lemma="gleam", source="ecdict")
    again = DictionaryStore(tmp_path)
    assert again.is_favorite("gleamt")
    entries = {e.word: e for e in again.list_favorites()}
    assert entries["run"].surface_forms == ["running", "ran"]
    assert entries["run"].lemma == "run" and entries["run"].source == "ai"
    assert not again.toggle_favorite("ran", "")
    assert again.favorite_count() == 1


@pytest.mark.parametrize(("header", "expected"), [
    ("run   英 /rʌn/   美 /rən/", "英 /rʌn/   美 /rən/"),
    ("run   UK /rʌn/   US /rən/", "UK /rʌn/   US /rən/"),
    ("run /rʌn/", "/rʌn/"),
    ("run\n[rʌn]", "[rʌn]"),
])
def test_card_fields_and_full_fallback(header, expected):
    card = header + "\r\nv. move quickly\nn. a race\ne.g. Run fast.\n跑快点。"
    item = parse_dictionary_card("running", card, lang="en")
    assert item.word == item.lemma == "run"
    assert item.phonetic == expected
    assert item.pos == "v. n."
    assert item.definition == "v. move quickly\nn. a race"
    assert item.example == "Run fast.\n跑快点。"
    assert item.raw_text == card
    assert parse_dictionary_card("run", "unstructured & <data>").definition == "unstructured & <data>"
    assert parse_dictionary_card("run", "run\nv. 跑\n例：跑步").example == "跑步"


def test_anki_and_csv_protect_columns_and_escape_markup(tmp_path):
    store = DictionaryStore(tmp_path)
    text = 'word   UK /a/   US /b/\nn. <b>"A"&\tB</b>\rnext\n例：<img src="x">\tHere.\r\nsecond'
    store.toggle_favorite("word", text, lang="en", tags=["cet4", "two terms", "bad\t<script>", "cet4", ""])
    tsv = tmp_path / "anki.tsv"
    store.export_favorites(tsv)
    data = tsv.read_bytes()
    assert not data.startswith(codecs.BOM_UTF8) and b"\r" not in data
    rows = data.decode().splitlines()
    assert len(rows) == 5 and rows[3] == "#tags column:6"
    word, phonetic, pos, definition, example, tags = rows[4].split("\t")
    assert (word, pos) == ("word", "n.") and "UK /a/" in phonetic
    assert "&lt;b&gt;&quot;A&quot;&amp; B&lt;/b&gt;<br>next" in definition
    assert "&lt;img" in example and "<br>second" in example
    assert "<img" not in rows[4] and "<script>" not in rows[4]
    assert tags.split().count("cet4") == 1 and "globalrewriter" in tags.split()
    assert all(re.fullmatch(r"[a-zA-Z0-9_-]+", t) for t in tags.split())
    out = tmp_path / "structured.csv"
    store.export_favorites(out)
    with out.open(encoding="utf-8-sig", newline="") as f:
        row = next(csv.DictReader(f))
    assert row["Language"] == "en" and row["Source"] == "ai"
    assert row["PartOfSpeech"] == "n." and row["Word"] == row["Lemma"] == "word"
    assert row["Example"].endswith("second") and row["Tags"] == tags


def test_markdown_bilingual_fields_and_html_escaping(tmp_path):
    from global_rewriter import i18n

    store = DictionaryStore(tmp_path)
    store.toggle_favorite("ran", "run /rʌn/\nv. <test>\ne.g. Go.")
    previous = i18n.language_events.preference
    try:
        for language, title, example in [("en", "Definition", "Example"), ("zh-CN", "释义", "例句")]:
            i18n.set_language(language)
            path = tmp_path / "out.md"
            store.export_favorites(path)
            md = path.read_text(encoding="utf8")
            assert "## run" in md and "ran" in md and "/rʌn/" in md and "v." in md
            assert title in md and example in md and "Go." in md and "globalrewriter" in md
            assert "&lt;test&gt;" in md and "<test>" not in md
    finally:
        i18n.set_language(previous)


def test_legacy_rows_can_be_read_without_writing(tmp_path):
    path = tmp_path / "vocabulary.json"
    text = json.dumps([{"word": "children", "definition": "n. kids", "added_at": "2021-01-01"}])
    path.write_text(text, encoding="utf8")
    store = DictionaryStore(tmp_path)
    assert store.is_favorite("child")
    assert store.list_favorites()[0].definition == "kids"
    assert path.read_text(encoding="utf8") == text


@pytest.mark.parametrize("bad", [
    b"{", b'{"schema_version":5,"entries":{}}',
    b'{"schema_version":2,"entries":{"run":{"word":"run","definition":"x","added_at":"","surface_forms":null}}}',
])
def test_no_overwrite_on_unknown_or_malformed_vocabulary(tmp_path, bad):
    path = tmp_path / "vocabulary.json"
    path.write_bytes(bad)
    store = DictionaryStore(tmp_path)
    with pytest.raises(ValueError):
        store.toggle_favorite("add", "new")
    assert path.read_bytes() == bad and store.favorite_count() == 0
