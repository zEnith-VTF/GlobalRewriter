"""Tests for persistent DictionaryStore (cache, favorites, exports) and inline diff renderer."""

from __future__ import annotations

import csv
from pathlib import Path

from global_rewriter.i18n import tr
from global_rewriter import dict_store
from global_rewriter.dict_store import DictionaryStore, normalize_word_key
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
    assert rows[0] == ["Word", "Definition", "AddedAt"]
    assert len(rows) == 3

    # Export Anki TSV (flattens newlines to <br> and strips internal tabs)
    tsv_path = tmp_path / "out" / "vocab.tsv"
    assert reloaded.export_favorites(tsv_path) == 2
    tsv_lines = tsv_path.read_text(encoding="utf-8").splitlines()
    assert len(tsv_lines) == 2
    for line in tsv_lines:
        assert line.count("\t") == 1
        assert "<br>" in line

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
