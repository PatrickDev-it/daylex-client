"""Access keys: one per user (or studio) using Daylex over the internet, revocable one by one.

The file (ACCESS_KEYS in deploy/api.env) holds one line per key: the key's sha256, a tab, its holder's name, a tab,
the day it was issued. Hashes only: a key is printed once, when issued, and stored nowhere. The API reads the file
again whenever it changes, so a key issued or revoked counts from the next request, with no restart.

The holder's name scopes what the server keeps per conversation (case files, tool calls awaiting their result): a
user reaches only their own conversations. A holder given a new key under the same name keeps them. The host's
own token (API_TOKEN: evals, smoke test, the developer's app) is not scoped.

    python -m daylex_server.access FILE add NAME      prints the new key, once
    python -m daylex_server.access FILE list
    python -m daylex_server.access FILE revoke NAME
"""

from __future__ import annotations

import datetime
import hashlib
import logging
import os
import secrets
import sys
import threading
from pathlib import Path

log = logging.getLogger(__name__)
PREFIX = "dlx_"
KEY_BYTES = 32
MAX_NAME_CHARS = 60
_HEADER = "# sha256(key)\tholder\tissued: written by daylex_server.access, never by hand\n"


def digest(key: str) -> str:
    return hashlib.sha256(key.encode()).hexdigest()


def planner_holder(holder: str, owner_device: str, key_hash: str, device: str) -> str | None:
    """Select a planner profile after authentication, independently of the case-file namespace."""
    if not holder or not owner_device:
        return holder
    if owner_device == "all-authenticated":
        return ""
    if key_hash and device and secrets.compare_digest(digest(key_hash + ":" + device), owner_device):
        return ""
    return None


def valid_name(name: str) -> bool:
    """A holder's name scopes their sessions as "<name>/<session>": no slash, no tab, no surrounding blanks."""
    return (0 < len(name) <= MAX_NAME_CHARS and name == name.strip() and "/" not in name
            and all(c.isprintable() and c != "\t" for c in name))


def read(path: Path) -> list[tuple[str, str, str]]:
    """(hash, holder, issued) per key; none when the file does not exist."""
    if not path.exists():
        return []
    rows = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line and not line.startswith("#"):
            key_hash, name, issued = (line.split("\t") + ["", ""])[:3]
            rows.append((key_hash, name, issued))
    return rows


def write(path: Path, rows: list[tuple[str, str, str]]) -> None:
    """Replaced whole, so the API never reads half a file. World-readable: it holds hashes, not keys."""
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(_HEADER + "".join(f"{h}\t{n}\t{i}\n" for h, n, i in rows), encoding="utf-8")
    os.chmod(temporary, 0o644)
    os.replace(temporary, path)


def _usable(rows: list[tuple[str, str, str]]) -> dict[str, str]:
    """hash -> holder for the rows a key may open. A holder "" is the host's own unscoped identity (app.caller) and
    a name valid_name refuses would break the "<name>/<session>" scoping: such a row opens nothing (the CLI `list`
    still shows it, to be revoked)."""
    holders = {}
    for key_hash, name, _ in rows:
        if valid_name(name):
            holders[key_hash] = name
        else:
            log.warning("access key %s… has no valid holder name (%r): it opens nothing; revoke it",
                        key_hash[:8], name)
    return holders


class AccessKeys:
    """Who a key belongs to, as the file says now."""

    def __init__(self, path: str) -> None:
        self.path = Path(path)
        self._lock = threading.Lock()
        self._stamp: tuple[int, int, int] | None = None
        self._holders: dict[str, str] = {}

    def holder(self, key: str) -> str | None:
        try:
            stat = self.path.stat()
            stamp: tuple[int, int, int] | None = (stat.st_ino, stat.st_mtime_ns, stat.st_size)
        except FileNotFoundError:
            stamp = None
        with self._lock:
            if stamp != self._stamp:
                self._holders = _usable(read(self.path)) if stamp else {}
                self._stamp = stamp
            return self._holders.get(digest(key))


def main(argv: list[str]) -> int:
    if len(argv) < 2 or argv[1] not in ("add", "list", "revoke") or (argv[1] != "list") != (len(argv) == 3):
        print("usage: python -m daylex_server.access FILE add NAME | list | revoke NAME", file=sys.stderr)
        return 2
    path, command = Path(argv[0]), argv[1]
    rows = read(path)
    if command == "list":
        for _, name, issued in rows:
            print(f"{issued}\t{name}")
        return 0
    return (_revoke if command == "revoke" else _add)(path, rows, argv[2])


def _revoke(path: Path, rows: list[tuple[str, str, str]], name: str) -> int:
    if name not in {n for _, n, _ in rows}:
        print(f"nessuna chiave per «{name}»", file=sys.stderr)
        return 1
    write(path, [r for r in rows if r[1] != name])
    print(f"revocata la chiave di «{name}»")
    return 0


def _add(path: Path, rows: list[tuple[str, str, str]], name: str) -> int:
    if not valid_name(name):
        print(f"nome non valido: da 1 a {MAX_NAME_CHARS} caratteri, senza / né tabulazioni", file=sys.stderr)
        return 1
    if name in {n for _, n, _ in rows}:
        print(f"«{name}» ha già una chiave: revocala prima di emetterne una nuova", file=sys.stderr)
        return 1
    key = PREFIX + secrets.token_urlsafe(KEY_BYTES)
    write(path, [*rows, (digest(key), name, datetime.datetime.now(datetime.UTC).date().isoformat())])
    print(key)
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
