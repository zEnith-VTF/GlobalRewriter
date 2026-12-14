"""Build both optional ECDICT packs offline, from the project root.

python scripts/build_ecdict_pack.py ecdict.csv --out-dir build/ecdict --pack-version 1
Publish the two .gz assets, ecdict-packs.json and SHA256SUMS at the specified --base-url.
"""

from __future__ import annotations

import argparse
import csv
import gzip
import hashlib
import json
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))

from global_rewriter.ecdict_schema import FIELDS, PACK_BASE_URL, SCHEMA, SCHEMA_VERSION

INSERT = f"INSERT OR IGNORE INTO entries VALUES ({','.join('?' for _ in FIELDS)})"


def build_full(db: sqlite3.Connection, source: Path) -> None:
    db.executescript(SCHEMA)
    db.execute("CREATE TEMP TABLE forms(form TEXT, lemma TEXT, priority INTEGER)")
    with source.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        if not reader.fieldnames or not {"word", "definition", "translation", "exchange"} <= set(reader.fieldnames):
            raise ValueError("Expected an ECDICT CSV with a header")
        for row in reader:
            word = (row["word"] or "").strip().lower()
            if not word:
                continue
            row["word"] = word
            for key in ("bnc", "frq", "collins", "oxford"):
                value = (row.get(key) or "").strip()
                row[key] = int(value) if value.isdecimal() else 0
            db.execute(INSERT, [row.get(k) or (0 if k in ("bnc", "frq", "collins", "oxford") else "") for k in FIELDS])
            for item in (row["exchange"] or "").split("/"):
                kind, _, forms = item.partition(":")
                if kind not in ("0", "p", "d", "i", "3", "r", "t", "s"):
                    continue
                for value in forms.lower().split(","):
                    form = value.strip()
                    if not form or form == word:
                        continue
                    # 0 is a direct lemma reference. 1 is a grammatical code, never a word.
                    mapping = (word, form, 0) if kind == "0" else (form, word, 1)
                    db.execute("INSERT INTO forms VALUES (?, ?, ?)", mapping)
    db.execute("""
        INSERT OR IGNORE INTO inflections
        SELECT f.form, f.lemma FROM forms f JOIN entries e ON e.word=f.lemma
        ORDER BY f.priority, e.oxford DESC, e.collins DESC, f.lemma
    """)
    db.commit()


def build_standard(db: sqlite3.Connection, full: Path) -> None:
    db.executescript(SCHEMA)
    db.execute("ATTACH DATABASE ? AS source", (str(full),))
    db.execute("""
        INSERT INTO entries SELECT * FROM source.entries
        WHERE oxford>0 OR collins>0 OR tag<>'' OR bnc BETWEEN 1 AND 60000 OR frq BETWEEN 1 AND 60000
        ORDER BY oxford DESC, collins DESC, (tag<>'') DESC,
                 min(coalesce(nullif(bnc,0),9999999), coalesce(nullif(frq,0),9999999)), word
        LIMIT 90000
    """)
    db.execute("""
        INSERT INTO inflections SELECT form, lemma FROM source.inflections
        JOIN entries ON entries.word=lemma
    """)
    db.commit()


def build_packs(source: Path, output: Path, version: str, base_url: str) -> None:
    output.mkdir(parents=True, exist_ok=True)
    checksums = []
    packs = {}
    # ECDICT and this project use the same MIT terms. Retain the upstream copyright.
    license_terms = (Path(__file__).resolve().parents[1] / "LICENSE").read_text(encoding="utf8")
    notice = "MIT License\n\nCopyright (c) 2025 Linwei\n\n"
    notice += license_terms[license_terms.index("Permission is hereby"):]
    with tempfile.TemporaryDirectory(dir=output) as work:
        full = Path(work) / "full.sqlite"
        for tier in ("full", "standard"):
            path = Path(work) / f"{tier}.sqlite"
            with closing(sqlite3.connect(path)) as db:
                if tier == "full":
                    build_full(db, source)
                else:
                    build_standard(db, full)
                count = db.execute("SELECT count(*) FROM entries").fetchone()[0]
                if not count:
                    raise ValueError(f"No eligible {tier} entries")
                metadata = {
                    "tier": tier, "schema_version": SCHEMA_VERSION, "entry_count": str(count),
                    "pack_version": version, "license": "MIT", "license_text": notice,
                    "source": "https://github.com/skywind3000/ECDICT",
                }
                db.executemany("INSERT INTO meta VALUES (?,?)", metadata.items())
                db.commit()
            dest = output / f"ecdict-{tier}.sqlite.gz"
            with path.open("rb") as raw, dest.open("wb") as file, gzip.GzipFile(
                filename="", mode="wb", fileobj=file, mtime=0, compresslevel=6
            ) as compressed:
                shutil.copyfileobj(raw, compressed)
            with dest.open("rb") as file:
                sha = hashlib.file_digest(file, "sha256").hexdigest()
            checksums.append(f"{sha}  {dest.name}")
            packs[tier] = {
                "url": f"{base_url.rstrip('/')}/{dest.name}", "sha256": sha, "size": dest.stat().st_size,
                "entry_count": count, "pack_version": version,
            }
            print(f"{tier}: {count} entries, {dest.stat().st_size} compressed bytes")
    manifest = {"schema_version": int(SCHEMA_VERSION), "packs": packs}
    (output / "ecdict-packs.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf8", newline="\n")
    (output / "SHA256SUMS").write_text("\n".join(checksums) + "\n", encoding="ascii", newline="\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv", type=Path)
    parser.add_argument("--out-dir", type=Path, default=Path("build/ecdict"))
    parser.add_argument("--pack-version", default="1")
    parser.add_argument("--base-url", default=PACK_BASE_URL)
    args = parser.parse_args()
    build_packs(args.csv, args.out_dir, args.pack_version, args.base_url)
