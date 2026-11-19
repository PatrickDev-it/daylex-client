"""Validate a legal snapshot before making it available to the API."""

from __future__ import annotations

import argparse
import json
import sqlite3
from contextlib import closing
from datetime import UTC, datetime, timedelta
from pathlib import Path

from .jobs import digest
from .registry import RAW_FILES, RAW_SOURCES, admitted
from .temporal import verify_versions

TABLES = ("acts", "articles", "rulings", "gaps", "articles_fts", "rulings_fts", "meta")


def verify(path: Path, raw: Path | None = None, max_age_days: int = 30) -> dict[str, object]:
    if not path.is_file():
        raise ValueError(f"legal snapshot missing: {path}")
    with closing(sqlite3.connect(path)) as db:
        if db.execute("PRAGMA quick_check").fetchone() != ("ok",):
            raise ValueError("legal snapshot failed SQLite quick_check")
        tables = {row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type IN ('table', 'view')")}
        if missing := set(TABLES) - tables:
            raise ValueError(f"legal snapshot missing tables: {', '.join(sorted(missing))}")
        meta = dict(db.execute("SELECT key, value FROM meta"))
        built_at = datetime.fromisoformat(meta["built_at"])
        if built_at.tzinfo is None:
            raise ValueError("legal snapshot built_at has no timezone")
        age = datetime.now(UTC) - built_at
        if age < -timedelta(minutes=5) or age > timedelta(days=max_age_days):
            raise ValueError(f"legal snapshot age outside 0..{max_age_days} days: {age}")
        recorded = json.loads(meta["counts"])
        counts = {table: db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
                  for table in ("acts", "articles", "rulings", "gaps")}
        if any(counts[table] != recorded.get(table, 0) for table in counts):
            raise ValueError(f"legal snapshot counts differ: recorded={recorded}, actual={counts}")
        for table, source in (("articles_fts", "articles"), ("rulings_fts", "rulings")):
            indexed = db.execute(f"SELECT count(*) FROM {table}").fetchone()[0]
            if indexed != counts[source]:
                raise ValueError(f"legal snapshot {table} indexes {indexed}/{counts[source]} rows")
            # External-content count(*) reads the source, even when the actual index is empty.
            # rank=1 checks postings against that source. Never repair a broken snapshot silently.
            try:
                db.execute(f"INSERT INTO {table}({table}, rank) VALUES('integrity-check', 1)")
            except sqlite3.DatabaseError as exc:
                raise ValueError(f"legal snapshot FTS integrity failed: {table}") from exc
        db.rollback()  # the verifier never publishes changes to the snapshot
        for source, in db.execute("SELECT DISTINCT source FROM acts"):
            admitted(source)
        versions = verify_versions(db, json.loads(meta.get("source_records", "{}" )).get("resources", {}))
        if meta.get("temporal_schema") == "1" and (
                not {"legal_versions", "legal_versions_fts"} <= tables
                or versions != int(meta["temporal_observations"])):
            raise ValueError("temporal schema/count differs from manifest")
    manifest = json.loads(meta["manifest"])
    source_records = json.loads(meta.get("source_records", "null"))
    expected_files = ({*source_records["resources"], "sources.json"} if source_records else set(RAW_FILES))
    if set(manifest) != expected_files or not all(manifest.values()):
        raise ValueError("legal snapshot source manifest is incomplete")
    if source_records:
        if source_records.get("schema") != 1 or source_records.get("release_id") != meta.get("release_id"):
            raise ValueError("source manifest schema/release mismatch")
        resources = source_records["resources"]
        for name, source in RAW_SOURCES.items():
            if resources.get(name, {}).get("source") != source:
                raise ValueError("source manifest base attribution mismatch")
        for name, item in resources.items():
            if item.get("sha256") != manifest[name]:
                raise ValueError("source record hash mismatch")
            if item.get("role") != "derived":
                source = admitted(item["source"])
                if item.get("url"):
                    source.check_url(item["url"])
    if raw is not None:
        for name, expected in manifest.items():
            source = (raw / name).resolve()
            if not source.is_relative_to(raw.resolve()):
                raise ValueError("source manifest path escapes raw directory")
            if not source.is_file():
                raise ValueError(f"legal source missing: {source}")
            if digest(source) != expected:
                raise ValueError(f"legal source hash mismatch: {name}")
        if source_records and json.loads((raw / "sources.json").read_text()) != source_records:
            raise ValueError("source records differ from original manifest")
    return {"built_at": built_at.isoformat(), "counts": counts, "manifest": manifest, "temporal_versions": versions,
            "release_id": meta.get("release_id"), "source_records": source_records}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    parser.add_argument("--raw", type=Path)
    parser.add_argument("--max-age-days", type=int, default=30)
    args = parser.parse_args()
    print(json.dumps(verify(args.path, args.raw, args.max_age_days)))


if __name__ == "__main__":
    main()
