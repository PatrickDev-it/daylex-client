"""The deployment gate rejects stale, incomplete, or corrupted legal snapshots."""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime, timedelta

import pytest

from paperagent_server.legal.build import SCHEMA
from paperagent_server.legal.registry import RAW_FILES
from paperagent_server.legal.verify import verify


def snapshot(tmp_path, built_at):
    raw = tmp_path / "raw"
    raw.mkdir(parents=True)
    manifest = {}
    for name in RAW_FILES:
        content = name.encode()
        (raw / name).write_bytes(content)
        manifest[name] = hashlib.sha256(content).hexdigest()
    path = tmp_path / "legal.sqlite"
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.executemany("INSERT INTO meta VALUES(?, ?)", [
            ("built_at", built_at.isoformat()),
            ("counts", json.dumps({"acts": 0, "articles": 0, "rulings": 0})),
            ("manifest", json.dumps(manifest)),
        ])
    return path, raw


def test_a_fresh_complete_snapshot_passes_with_matching_source_hashes(tmp_path):
    path, raw = snapshot(tmp_path, datetime.now(UTC))
    assert verify(path, raw)["counts"]["gaps"] == 0


def test_a_legacy_snapshot_without_gaps_is_rejected(tmp_path):
    path, raw = snapshot(tmp_path, datetime.now(UTC))
    with sqlite3.connect(path) as db:
        db.execute("DROP TABLE gaps")
    with pytest.raises(ValueError, match="missing tables: gaps"):
        verify(path, raw)


def test_a_stale_snapshot_and_a_changed_source_are_rejected(tmp_path):
    path, raw = snapshot(tmp_path / "stale", datetime.now(UTC) - timedelta(days=31))
    with pytest.raises(ValueError, match="age outside"):
        verify(path, raw)
    path, raw = snapshot(tmp_path / "fresh", datetime.now(UTC))
    (raw / RAW_FILES[0]).write_bytes(b"changed")
    with pytest.raises(ValueError, match="hash mismatch"):
        verify(path, raw)
