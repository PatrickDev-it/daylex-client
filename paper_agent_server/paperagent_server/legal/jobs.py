"""Durable, single-writer batch jobs and immutable response checkpoints."""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import time
import uuid
from collections.abc import Callable
from contextlib import contextmanager
from pathlib import Path

from .registry import admitted


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def digest(path: Path) -> str:
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def sync_dir(path: Path) -> None:
    if os.name != "nt":
        fd = os.open(path, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def atomic_write(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        with tmp.open("xb") as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(tmp, path)
        sync_dir(path.parent)
    finally:
        tmp.unlink(missing_ok=True)


class RetryLater(Exception):
    def __init__(self, reason: str, delay: float = 10):
        super().__init__(reason)
        self.delay = max(1, delay)


class Jobs:
    """An OS lock survives neither a crash nor reboot; SQLite checkpoints survive both."""

    def __init__(self, root: Path):
        self.root = root
        root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(root / "jobs.sqlite", timeout=30)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        self.db.executescript("""
            CREATE TABLE IF NOT EXISTS jobs(
              id TEXT PRIMARY KEY, source TEXT NOT NULL, spec TEXT NOT NULL,
              status TEXT NOT NULL DEFAULT 'pending', attempts INTEGER NOT NULL DEFAULT 0,
              next_at REAL NOT NULL DEFAULT 0, error TEXT, result TEXT);
            CREATE TABLE IF NOT EXISTS checkpoints(
              job TEXT, name TEXT, sha256 TEXT NOT NULL, metadata TEXT NOT NULL,
              PRIMARY KEY(job,name));
        """)
        self._locked = False

    def close(self) -> None:
        self.db.close()

    @contextmanager
    def writer(self):
        if self._locked:
            raise RuntimeError("nested ingestion writer")
        with (self.root / "writer.lock").open("a+b") as handle:
            handle.seek(0)
            if os.name == "nt":
                import msvcrt
                if handle.read(1) == b"":
                    handle.write(b"0")
                    handle.flush()
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
            self._locked = True
            try:
                with self.db:
                    self.db.execute("UPDATE jobs SET status='pending',next_at=0 WHERE status='running'")
                yield self
            finally:
                self._locked = False
                handle.seek(0)
                if os.name == "nt":
                    msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(handle, fcntl.LOCK_UN)

    def _require_writer(self) -> None:
        if not self._locked:
            raise RuntimeError("ingestion writer lock required")

    def enqueue(self, source: str, spec: dict) -> str:
        self._require_writer()
        admitted(source)
        identity = hashlib.sha256(canonical({"source": source, "spec": spec})).hexdigest()
        with self.db:
            self.db.execute("INSERT OR IGNORE INTO jobs(id,source,spec) VALUES(?,?,?)",
                            (identity, source, canonical(spec).decode()))
        return identity

    def blob(self, sha256: str) -> Path:
        if not re.fullmatch(r"[a-f0-9]{64}", sha256):
            raise ValueError("invalid blob digest")
        return self.root / "objects" / sha256

    def get(self, job: str, name: str) -> tuple[bytes, dict] | None:
        row = self.db.execute("SELECT * FROM checkpoints WHERE job=? AND name=?", (job, name)).fetchone()
        if row is None:
            return None
        data = self.blob(row["sha256"]).read_bytes()
        if hashlib.sha256(data).hexdigest() != row["sha256"]:
            raise ValueError("checkpoint hash mismatch")
        return data, json.loads(row["metadata"])

    def put(self, job: str, name: str, data: bytes, metadata: dict) -> str:
        self._require_writer()
        sha256 = hashlib.sha256(data).hexdigest()
        existing = self.get(job, name)
        if existing is not None:
            if existing != (data, metadata):
                raise ValueError("immutable checkpoint conflict")
            return sha256
        path = self.blob(sha256)
        if path.exists():
            if digest(path) != sha256:
                raise ValueError("object hash mismatch")
        else:
            atomic_write(path, data)
        with self.db:
            self.db.execute("INSERT INTO checkpoints VALUES(?,?,?,?)",
                            (job, name, sha256, canonical(metadata).decode()))
        return sha256

    def rows(self) -> list[dict]:
        return [dict(r) for r in self.db.execute("SELECT * FROM jobs ORDER BY id")]

    def run_once(self, acquire: Callable, ids: set[str] | None = None) -> int:
        self._require_writer()
        completed = 0
        for row in self.rows():
            if (row["status"] != "pending" or row["next_at"] > time.time()
                    or (ids is not None and row["id"] not in ids)):
                continue
            with self.db:
                self.db.execute("UPDATE jobs SET status='running',attempts=attempts+1,error=NULL WHERE id=?",
                                (row["id"],))
            try:
                admitted(row["source"])
                result = acquire(self, row["id"], row["source"], json.loads(row["spec"]))
                with self.db:
                    self.db.execute("UPDATE jobs SET status='ready',result=?,next_at=0 WHERE id=?",
                                    (canonical(result).decode(), row["id"]))
                completed += 1
            except RetryLater as exc:
                with self.db:
                    self.db.execute("UPDATE jobs SET status='pending',next_at=?,error=? WHERE id=?",
                                    (time.time() + exc.delay, str(exc), row["id"]))
            except Exception as exc:  # noqa: BLE001 — persist each job's failure; never acknowledge it as ready
                # Permanent parse/admission failures need an explicit operator retry.
                with self.db:
                    self.db.execute("UPDATE jobs SET status='failed',error=? WHERE id=?",
                                    (f"{type(exc).__name__}: {exc}", row["id"]))
        return completed
