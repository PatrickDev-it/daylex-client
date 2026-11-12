"""Single writer API for device bindings, presence and bounded operational history."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from pathlib import Path

from .operations_contract import ONLINE_SECONDS


class DeviceDenied(Exception):
    def __init__(self, message: str, status: int = 403):
        super().__init__(message)
        self.status = status


class OperationsStore:
    def __init__(self, path: Path, *, clock: Callable[[], float] = time.time):
        self.path, self.clock = path, clock
        path.parent.mkdir(parents=True, exist_ok=True)
        with self.connection() as db:
            db.executescript("""
                CREATE TABLE IF NOT EXISTS users (
                    key_hash TEXT PRIMARY KEY, holder TEXT NOT NULL, device_hash TEXT,
                    revoked INTEGER NOT NULL DEFAULT 0, last_seen REAL NOT NULL,
                    area TEXT NOT NULL DEFAULT 'chat', platform TEXT NOT NULL DEFAULT '',
                    version TEXT NOT NULL DEFAULT '', foreground INTEGER NOT NULL DEFAULT 1);
                CREATE TABLE IF NOT EXISTS requests (
                    id TEXT PRIMARY KEY, key_hash TEXT NOT NULL, holder TEXT NOT NULL, area TEXT NOT NULL,
                    method TEXT NOT NULL, path TEXT NOT NULL, started REAL NOT NULL, finished REAL,
                    seconds REAL, status INTEGER, outcome TEXT NOT NULL DEFAULT 'running', prompt TEXT);
                CREATE INDEX IF NOT EXISTS request_time ON requests(started);
                CREATE INDEX IF NOT EXISTS request_holder ON requests(holder, started);
                CREATE TABLE IF NOT EXISTS control (name TEXT PRIMARY KEY, value TEXT NOT NULL);
                CREATE TABLE IF NOT EXISTS admin_audit (at REAL NOT NULL, action TEXT NOT NULL, key_hash TEXT);
            """)
        if os.name != "nt":
            os.chmod(path, 0o600)

    @contextmanager
    def connection(self) -> Iterator[sqlite3.Connection]:
        db = sqlite3.connect(self.path, timeout=10)
        db.execute("PRAGMA secure_delete=ON")
        db.row_factory = sqlite3.Row
        try:
            with db:
                yield db
        finally:
            db.close()

    def authorize(self, key_hash: str, holder: str, device: str, *, required: bool) -> None:
        if device and not re.fullmatch(r"[A-Za-z0-9_-]{43}", device):
            raise DeviceDenied("Identità del dispositivo non valida.")
        if required and not device:
            raise DeviceDenied("Aggiorna Daylex per associare questa chiave al computer.", 426)
        hashed = hashlib.sha256(device.encode()).hexdigest() if device else None
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT device_hash, revoked FROM users WHERE key_hash=?", (key_hash,)).fetchone()
            if row and row["revoked"]:
                raise DeviceDenied("Chiave revocata. Contatta l’amministratore.", 401)
            if row and row["device_hash"] and row["device_hash"] != hashed:
                raise DeviceDenied("Chiave già associata a un altro computer. Contatta l’amministratore.")
            db.execute("""INSERT INTO users(key_hash,holder,device_hash,last_seen) VALUES(?,?,?,?)
                ON CONFLICT(key_hash) DO UPDATE SET holder=excluded.holder,
                device_hash=COALESCE(users.device_hash,excluded.device_hash),last_seen=excluded.last_seen""",
                (key_hash, holder, hashed, self.clock()))

    def presence(self, key_hash: str, area: str, platform: str, version: str, foreground: bool) -> None:
        with self.connection() as db:
            db.execute("UPDATE users SET last_seen=?,area=?,platform=?,version=?,foreground=? WHERE key_hash=?",
                       (self.clock(), area, platform, version, foreground, key_hash))

    def begin(self, key_hash: str, holder: str, area: str, method: str, path: str) -> str:
        ident = uuid.uuid4().hex
        with self.connection() as db:
            db.execute("INSERT INTO requests(id,key_hash,holder,area,method,path,started) VALUES(?,?,?,?,?,?,?)",
                       (ident, key_hash, holder, area, method, path, self.clock()))
        return ident

    def prompt(self, ident: str, prompt: str, *, capture: bool) -> None:
        if capture:
            with self.connection() as db:
                # Never documents, attachments, history or drafts. The original submitted prompt only.
                db.execute("UPDATE requests SET prompt=? WHERE id=?", (prompt, ident))

    def finish(self, ident: str, status: int, seconds: float, outcome: str) -> None:
        with self.connection() as db:
            db.execute("UPDATE requests SET finished=?,seconds=?,status=?,outcome=? WHERE id=? AND finished IS NULL",
                       (self.clock(), max(0, seconds), status, outcome, ident))

    def interrupt_pending(self) -> None:
        """Called once at process startup: a crashed process did not complete its outstanding work."""
        with self.connection() as db:
            db.execute("UPDATE requests SET finished=?,outcome='interrupted' WHERE finished IS NULL", (self.clock(),))

    def manage(self, key_hash: str, action: str) -> None:
        columns = {"revoke": "revoked=1", "restore": "revoked=0", "reset_device": "device_hash=NULL"}
        if action not in columns:
            raise ValueError("Azione non valida")
        with self.connection() as db:
            changed = db.execute(f"UPDATE users SET {columns[action]} WHERE key_hash=?", (key_hash,))
            if not changed.rowcount:
                raise KeyError(key_hash)
            db.execute("INSERT INTO admin_audit VALUES(?,?,?)", (self.clock(), action, key_hash))

    def status(self) -> dict:
        with self.connection() as db:
            row = db.execute("SELECT value FROM control WHERE name='maintenance'").fetchone()
        return {"schema": 1, **(json.loads(row[0]) if row else {"maintenance": False, "message": ""})}

    def maintenance(self, enabled: bool, message: str) -> dict:
        value = {"maintenance": enabled, "message": message, "updatedAt": self.clock()}
        with self.connection() as db:
            db.execute("INSERT OR REPLACE INTO control VALUES('maintenance',?)", (json.dumps(value),))
            db.execute("INSERT INTO admin_audit VALUES(?,?,NULL)", (self.clock(), f"maintenance:{enabled}"))
        return {"schema": 1, **value}

    def purge(self, *, days: int, now: float | None = None) -> None:
        cutoff = (self.clock() if now is None else now) - days * 86400
        with self.connection() as db:
            db.execute("DELETE FROM requests WHERE started<?", (cutoff,))
            db.execute("DELETE FROM admin_audit WHERE at<?", (cutoff,))

    def snapshot(self, *, hours: int = 24, holder: str = "", area: str = "", limit: int = 100) -> dict:
        now = self.clock()
        where, args = "started>=?", [now - hours * 3600]
        for column, value in (("holder", holder), ("area", area)):
            if value:
                where += f" AND {column}=?"
                args.append(value)
        with self.connection() as db:
            users = [dict(row) for row in db.execute(
                "SELECT key_hash,holder,revoked,last_seen,area,platform,version,foreground,"
                "device_hash IS NOT NULL AS bound FROM users ORDER BY last_seen DESC")]
            rows = [dict(row) for row in db.execute(
                f"SELECT * FROM requests WHERE {where} ORDER BY started DESC LIMIT ?", (*args, limit))]
            counts = dict(db.execute(f"""SELECT COUNT(*) requests,
                SUM(outcome='running') running, SUM(outcome IN ('error','cancelled','interrupted')) errors,
                AVG(seconds) meanSeconds FROM requests WHERE {where}""", args).fetchone())
            measured = db.execute(f"SELECT COUNT(seconds) FROM requests WHERE {where}", args).fetchone()[0]
            p95 = db.execute(f"SELECT seconds FROM requests WHERE {where} AND seconds IS NOT NULL "
                             "ORDER BY seconds LIMIT 1 OFFSET ?", (*args, max(0, math.ceil(measured * .95) - 1))).fetchone()
            groups = [dict(row) for row in db.execute(f"""SELECT area,COUNT(*) requests,AVG(seconds) meanSeconds
                FROM requests WHERE {where} GROUP BY area ORDER BY requests DESC""", args)]
        for user in users:
            user["online"] = bool(user["foreground"] and not user["revoked"] and now - user["last_seen"] < ONLINE_SECONDS)
        counts["running"] = counts["running"] or 0
        counts["errors"] = counts["errors"] or 0
        counts["p95Seconds"] = p95[0] if p95 else None
        return {"at": now, "hours": hours, "users": users, "metrics": counts, "requests": rows,
                "areas": groups, "status": self.status(), "onlineSeconds": ONLINE_SECONDS}
