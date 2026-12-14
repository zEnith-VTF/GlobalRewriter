"""Shared, data-only ECDICT pack format used by the offline builder and reader."""

SCHEMA_VERSION = "1"
TIERS = ("standard", "full")
PACK_BASE_URL = "https://github.com/zEnith-VTF/GlobalRewriter/releases/download/ecdict-v1"
FIELDS = ("word", "phonetic", "definition", "translation", "pos", "collins", "oxford", "tag", "bnc", "frq", "exchange")
SCHEMA = """
CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT);
CREATE TABLE entries(
    word TEXT PRIMARY KEY, phonetic TEXT, definition TEXT, translation TEXT, pos TEXT,
    collins INTEGER, oxford INTEGER, tag TEXT, bnc INTEGER, frq INTEGER, exchange TEXT
);
CREATE TABLE inflections(form TEXT PRIMARY KEY, lemma TEXT NOT NULL);
"""
