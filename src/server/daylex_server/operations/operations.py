"""Single writer API for device bindings, presence and bounded operational history."""
from __future__ import annotations

import hashlib
import json
import math
import os
import re
import secrets
import sqlite3
import time
import uuid
from collections.abc import Callable, Iterable, Iterator
from contextlib import contextmanager
from pathlib import Path

from ..access import KEY_BYTES, PREFIX, digest, valid_name
from ..operations_contract import ONLINE_SECONDS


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
                CREATE TABLE IF NOT EXISTS accounts (
                    id TEXT PRIMARY KEY, key_hash TEXT UNIQUE NOT NULL, first_name TEXT NOT NULL,
                    last_name TEXT NOT NULL DEFAULT '', email TEXT NOT NULL DEFAULT '',
                    organization TEXT NOT NULL DEFAULT '', created REAL NOT NULL, deleted INTEGER NOT NULL DEFAULT 0);
                CREATE TABLE IF NOT EXISTS admin_sessions (
                    token_hash TEXT PRIMARY KEY, expires REAL NOT NULL, touched REAL NOT NULL);
            """)
            columns = {r[1] for r in db.execute('PRAGMA table_info(requests)')}
            if 'session_id' not in columns:
                db.execute("ALTER TABLE requests ADD COLUMN session_id TEXT")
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
        hashed = hashlib.sha256(device.encode()).hexdigest() if device and required else None
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT device_hash, revoked FROM users WHERE key_hash=?", (key_hash,)).fetchone()
            if row and row["revoked"]:
                raise DeviceDenied("Chiave revocata. Contatta l’amministratore.", 401)
            if required and row and row["device_hash"] and row["device_hash"] != hashed:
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

    def prompt(self, ident: str, prompt: str, *, capture: bool, session_id: str = "") -> None:
        with self.connection() as db:
            db.execute("UPDATE requests SET session_id=? WHERE id=?", (session_id, ident))
        if capture:
            with self.connection() as db:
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
            account = db.execute("SELECT a.key_hash,a.deleted FROM accounts a JOIN users u ON a.id=u.holder WHERE u.key_hash=?", (key_hash,)).fetchone()
            if account and (account['deleted'] or account['key_hash'] != key_hash):
                raise KeyError(key_hash)
            changed = db.execute(f"UPDATE users SET {columns[action]} WHERE key_hash=?", (key_hash,))
            if not changed.rowcount:
                raise KeyError(key_hash)
            db.execute("INSERT INTO admin_audit VALUES(?,?,?)", (self.clock(), action, key_hash))

    def import_accounts(self, rows: list[tuple[str, str, str]]) -> None:
        """Adopt existing invitations without changing their key or session ownership."""
        with self.connection() as db:
            for key_hash, holder, _issued in rows:
                if not valid_name(holder):
                    continue
                db.execute("INSERT OR IGNORE INTO accounts(id,key_hash,first_name,created) VALUES(?,?,?,?)",
                           (holder, key_hash, holder, self.clock()))
                db.execute("INSERT OR IGNORE INTO users(key_hash,holder,last_seen,foreground) VALUES(?,?,0,0)",
                           (key_hash, holder))

    def key_holder(self, key_hash: str) -> str | None:
        with self.connection() as db:
            row = db.execute("SELECT id FROM accounts WHERE key_hash=? AND deleted=0", (key_hash,)).fetchone()
        return row[0] if row else None

    def create_admin_session(self, token_hash: str) -> None:
        with self.connection() as db:
            db.execute('DELETE FROM admin_sessions WHERE expires<? OR touched<?', (self.clock(), self.clock()-1200))
            db.execute('INSERT INTO admin_sessions VALUES(?,?,?)', (token_hash, self.clock()+3600, self.clock()))

    def admin_session(self, token_hash: str, *, active: bool = False) -> bool:
        with self.connection() as db:
            row = db.execute('SELECT 1 FROM admin_sessions WHERE token_hash=? AND expires>? AND touched>?',
                             (token_hash, self.clock(), self.clock()-1200)).fetchone()
            if row and active:
                db.execute('UPDATE admin_sessions SET touched=?,expires=? WHERE token_hash=?',
                           (self.clock(), self.clock()+3600, token_hash))
            return bool(row)

    def revoke_admin_session(self, token_hash: str) -> None:
        with self.connection() as db:
            db.execute('DELETE FROM admin_sessions WHERE token_hash=?', (token_hash,))

    def create_account(self, first_name: str, last_name: str, email: str, organization: str) -> dict:
        key = PREFIX + secrets.token_urlsafe(KEY_BYTES)
        ident, hashed = 'u_' + uuid.uuid4().hex, digest(key)
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            if email and db.execute("SELECT 1 FROM accounts WHERE lower(email)=lower(?) AND deleted=0", (email,)).fetchone():
                raise ValueError("Esiste già un utente con questa email.")
            db.execute("INSERT INTO accounts VALUES(?,?,?,?,?,?,?,0)",
                       (ident, hashed, first_name, last_name, email, organization, self.clock()))
            db.execute("INSERT INTO users(key_hash,holder,last_seen,foreground) VALUES(?,?,0,0)", (hashed, ident))
            db.execute("INSERT INTO admin_audit VALUES(?,?,?)", (self.clock(), 'create', hashed))
        return {'id': ident, 'key': key}

    def account_action(self, ident: str, action: str) -> dict:
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT * FROM accounts WHERE id=? AND deleted=0", (ident,)).fetchone()
            if not row:
                raise KeyError(ident)
            if action == 'delete':
                db.execute("UPDATE users SET revoked=1,device_hash=NULL WHERE holder=?", (ident,))
                db.execute("DELETE FROM requests WHERE holder=?", (ident,))
                db.execute("UPDATE accounts SET deleted=1,first_name='',last_name='',email='',organization='' WHERE id=?", (ident,))
                self._unexempt(db, ident)
                result = {'accepted': True}
            elif action == 'rotate':
                key = PREFIX + secrets.token_urlsafe(KEY_BYTES)
                hashed = digest(key)
                db.execute("UPDATE users SET revoked=1 WHERE holder=?", (ident,))
                db.execute("INSERT INTO users(key_hash,holder,last_seen,foreground) VALUES(?,?,0,0)", (hashed, ident))
                db.execute("UPDATE accounts SET key_hash=? WHERE id=?", (hashed, ident))
                result = {'key': key, 'id': ident}
            else:
                raise ValueError('Azione non valida.')
            db.execute("INSERT INTO admin_audit VALUES(?,?,?)", (self.clock(), action, row['key_hash']))
        return result

    def update_account(self, ident: str, first_name: str, last_name: str, email: str, organization: str) -> dict:
        with self.connection() as db:
            db.execute('BEGIN IMMEDIATE')
            row = db.execute('SELECT key_hash FROM accounts WHERE id=? AND deleted=0', (ident,)).fetchone()
            if not row:
                raise KeyError(ident)
            if email and db.execute('SELECT 1 FROM accounts WHERE lower(email)=lower(?) AND id!=? AND deleted=0',
                                    (email, ident)).fetchone():
                raise ValueError('Esiste già un utente con questa email.')
            db.execute('UPDATE accounts SET first_name=?,last_name=?,email=?,organization=? WHERE id=?',
                       (first_name, last_name, email, organization, ident))
            db.execute('INSERT INTO admin_audit VALUES(?,?,?)', (self.clock(), 'profile_update', row['key_hash']))
        return {'accepted': True, 'id': ident}

    def conversation(self, holder: str, session_id: str) -> list[dict]:
        with self.connection() as db:
            return [dict(r) for r in db.execute(
                "SELECT id,started,prompt,outcome,seconds FROM requests WHERE holder=? AND session_id=? ORDER BY started LIMIT 500",
                (holder, session_id))]

    def control(self) -> dict:
        """The maintenance switch as the administrator set it, the holders it exempts included."""
        with self.connection() as db:
            row = db.execute("SELECT value FROM control WHERE name='maintenance'").fetchone()
        return {"schema": 1, **(json.loads(row[0]) if row else {"maintenance": False, "message": ""})}

    def status(self, holder: str | None = None) -> dict:
        """The service as a caller sees it, which never names the exempt: to a holder the maintenance exempts, open."""
        value = self.control()
        if holder in value.pop("exempt", []):
            value.update(maintenance=False, message="")
        return value

    def maintenance(self, enabled: bool, message: str, exempt: Iterable[str] = ()) -> dict:
        """While on, new work is refused to every holder but those in `exempt`, each a holder with an active key
        (else KeyError). Turning it off clears them."""
        holders = sorted(set(exempt)) if enabled else []
        value = {"maintenance": enabled, "message": message, "exempt": holders, "updatedAt": self.clock()}
        with self.connection() as db:
            for holder in holders:
                if not db.execute("SELECT 1 FROM users WHERE holder=? AND revoked=0", (holder,)).fetchone():
                    raise KeyError(holder)
            db.execute("INSERT OR REPLACE INTO control VALUES('maintenance',?)", (json.dumps(value),))
            db.execute("INSERT INTO admin_audit VALUES(?,?,NULL)",
                       (self.clock(), f"maintenance:{enabled}" + (f" exempt:{','.join(holders)}" if holders else "")))
        return {"schema": 1, **value}

    def _unexempt(self, db: sqlite3.Connection, holder: str) -> None:
        """A deleted account leaves the exemptions: left in, every later save of the list names a holder without an
        active key and is refused (10-12, the account deleted and the one replacing it kept in maintenance)."""
        row = db.execute("SELECT value FROM control WHERE name='maintenance'").fetchone()
        value = json.loads(row[0]) if row else {}
        if holder in value.get("exempt", []):
            value["exempt"].remove(holder)
            value["updatedAt"] = self.clock()
            db.execute("UPDATE control SET value=? WHERE name='maintenance'", (json.dumps(value),))

    def workflow(self) -> dict:
        """The product explainer as the administrators last saved it; `workflow` None means the shipped one."""
        with self.connection() as db:
            row = db.execute("SELECT value FROM control WHERE name='workflow'").fetchone()
        return json.loads(row[0]) if row else {"revision": 0, "workflow": None, "updatedAt": None}

    def save_workflow(self, revision: int, workflow: dict | None) -> dict:
        """Stores the explainer, or None to restore the shipped one, only over the revision the editor started
        from: two administrators never overwrite each other's work unseen. A stale revision raises ValueError."""
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT value FROM control WHERE name='workflow'").fetchone()
            current = json.loads(row[0])["revision"] if row else 0
            if revision != current:
                raise ValueError("Un altro amministratore ha salvato una versione più recente. Ricarica per vederla.")
            value = {"revision": current + 1, "workflow": workflow, "updatedAt": self.clock()}
            db.execute("INSERT OR REPLACE INTO control VALUES('workflow',?)", (json.dumps(value, ensure_ascii=False),))
            db.execute("INSERT INTO admin_audit VALUES(?,?,NULL)",
                       (self.clock(), "workflow:reset" if workflow is None else "workflow:save"))
        return value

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
                "SELECT u.key_hash,u.holder,u.revoked,u.last_seen,u.area,u.platform,u.version,u.foreground,"
                "u.device_hash IS NOT NULL AS bound,a.first_name,a.last_name,a.email,a.organization,a.created "
                "FROM users u LEFT JOIN accounts a ON a.id=u.holder "
                "WHERE a.id IS NULL OR (a.deleted=0 AND a.key_hash=u.key_hash) ORDER BY u.last_seen DESC")]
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
            bucket = 3600 if hours <= 24 else 86400
            samples = [dict(r) for r in db.execute(f"SELECT CAST(started/? AS INTEGER)*? AS at,COUNT(*) requests,"
                f"SUM(outcome IN ('error','cancelled','interrupted')) errors FROM requests WHERE {where} GROUP BY at ORDER BY at",
                (bucket, bucket, *args))]
            conversations = [dict(r) for r in db.execute(f"SELECT holder,session_id,COUNT(*) requests,MAX(started) last_seen,"
                f"SUM(outcome='running') running FROM requests WHERE {where} AND session_id IS NOT NULL AND session_id!='' "
                "GROUP BY holder,session_id ORDER BY last_seen DESC LIMIT 100", args)]
            audit = [dict(r) for r in db.execute("SELECT at,action FROM admin_audit ORDER BY at DESC LIMIT 8")]
        for user in users:
            user["online"] = bool(user["foreground"] and not user["revoked"] and now - user["last_seen"] < ONLINE_SECONDS)
            user['name'] = ' '.join(filter(None, (user['first_name'], user['last_name']))) or user['holder']
        sample_map = {r['at']: r for r in samples}
        series = [sample_map.get(at, {'at': at, 'requests': 0, 'errors': 0})
                  for at in range(int((now-hours*3600)//bucket)*bucket, int(now//bucket)*bucket+1, bucket)]
        counts["running"] = counts["running"] or 0
        counts["errors"] = counts["errors"] or 0
        counts["p95Seconds"] = p95[0] if p95 else None
        return {"at": now, "hours": hours, "users": users, "metrics": counts, "requests": rows,
                "areas": groups, "status": self.control(), "onlineSeconds": ONLINE_SECONDS,
                "series": series, "conversations": conversations, "audit": audit}
