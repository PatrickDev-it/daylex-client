"""The host's data, saved and checked (rfc/046 E3): the operations database, the case files, the run log and the
configuration, in one archive that deploy/bootstrap.sh puts back as it is (`tar -xzf ARCHIVE -C /`).

    python -m paperagent_server.backup create            the archive, then the rotation
    python -m paperagent_server.backup verify [NAME]     the newest archive (or NAME) restored in a new folder, checked
    python -m paperagent_server.backup latest            the newest archive: name, bytes, sha256

Run as root by deploy/backup.sh. It prints counts, sizes and hashes, never a file name or a byte of content: the
case files' names can hold a client's. Every setting comes from the deploy env files (BackupSettings.from_env).
"""

from __future__ import annotations

import hashlib
import io
import json
import os
import shutil
import sqlite3
import stat
import sys
import tarfile
import tempfile
import time
from collections.abc import Callable, Mapping, Sequence
from contextlib import closing
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO

from .kit.config import ENV_DIR

ARCHIVE_PREFIX, ARCHIVE_SUFFIX = "paperagent-", ".tar.gz"
STAMP = "%Y%m%dT%H%M%SZ"
SIDECAR = ".sha256"
# The archive's last member: what was archived, with the hash of every file's bytes as the archive took them. It
# lands inside the state directory, where a restore leaves it as the record of where the data came from.
MANIFEST_NAME = "backup-manifest.json"
SCHEMA = 1
# One thread, as the host is shared; most of the bytes are PDFs, which gain little from more.
COMPRESS_LEVEL = 6
CHUNK = 1024 * 1024


class BackupError(RuntimeError):
    """The backup or its check failed; exit 1."""


class Refused(BackupError):
    """Nothing was written, because the disk would be left under its free-space limit; exit 2."""


@dataclass(frozen=True)
class BackupSettings:
    directory: Path
    keep_days: int
    min_free_percent: int
    operations_db: Path
    fascicoli: Path
    run_log: Path
    config_dir: Path = ENV_DIR

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> BackupSettings:
        """From the service's environment (deploy/common.env, api.env, desktop.env); BackupError naming every key
        that is missing or not a number in its range."""
        env = os.environ if env is None else env
        keys = ("BACKUP_DIR", "BACKUP_KEEP_DAYS", "DISK_MIN_FREE_PERCENT", "OPERATIONS_DB", "FASCICOLI_DIR", "RUN_LOG")
        if missing := [k for k in keys if not env.get(k)]:
            raise BackupError(f"configurazione incompleta, mancano: {', '.join(missing)} (deploy/*.env)")
        numbers = {}
        for key, (low, high) in {"BACKUP_KEEP_DAYS": (1, 3650), "DISK_MIN_FREE_PERCENT": (1, 99)}.items():
            try:
                numbers[key] = int(env[key])
            except ValueError as e:
                raise BackupError(f"{key}={env[key]!r} non è un numero intero (da {low} a {high})") from e
            if not low <= numbers[key] <= high:
                raise BackupError(f"{key}={numbers[key]} fuori intervallo: da {low} a {high}")
        return cls(directory=Path(env["BACKUP_DIR"]), keep_days=numbers["BACKUP_KEEP_DAYS"],
                   min_free_percent=numbers["DISK_MIN_FREE_PERCENT"], operations_db=Path(env["OPERATIONS_DB"]),
                   fascicoli=Path(env["FASCICOLI_DIR"]), run_log=Path(env["RUN_LOG"]))


def arcname(path: Path) -> str:
    """Where a path sits in the archive: its real location without the root, so that extracting at / puts it back
    (the state directory is a symlink to /var/lib/private/paperagent while the API runs under a dynamic user)."""
    real = path.resolve()
    return real.relative_to(real.anchor).as_posix()


def room_after(directory: Path, needed: int, min_free_percent: int) -> tuple[bool, float]:
    """Whether `needed` more bytes leave the disk of `directory` at least `min_free_percent` free, and what would be free."""
    usage = shutil.disk_usage(directory)
    left = 100 * (usage.free - needed) / usage.total
    return left >= min_free_percent, left


def _require_room(directory: Path, needed: int, min_free_percent: int) -> None:
    ok, left = room_after(directory, needed, min_free_percent)
    if not ok:
        raise Refused(f"il disco resterebbe al {left:.1f}% libero, sotto il {min_free_percent}%: niente scritto")


class _Hashing:
    """A file as the archive reads it, hashed on the way: the manifest is of the bytes archived, not of a second read."""

    def __init__(self, handle: BinaryIO) -> None:
        self.handle, self.digest = handle, hashlib.sha256()

    def read(self, size: int = -1) -> bytes:
        data = self.handle.read(size)
        self.digest.update(data)
        return data


class _HashingSink:
    """The archive as it is written: hashed and counted, for its sidecar."""

    def __init__(self, handle: BinaryIO) -> None:
        self.handle, self.digest, self.written = handle, hashlib.sha256(), 0

    def write(self, data: bytes) -> int:
        self.digest.update(data)
        self.written += len(data)
        return self.handle.write(data)

    def flush(self) -> None:
        self.handle.flush()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        while chunk := handle.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest()


def check_database(path: Path) -> dict[str, int]:
    """The database opened read-only: PRAGMA integrity_check, then the rows of every table (counts, never a column)."""
    with closing(sqlite3.connect(f"{path.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as db:
        verdict = db.execute("PRAGMA integrity_check").fetchall()
        if verdict != [("ok",)]:
            raise BackupError(f"PRAGMA integrity_check: {len(verdict)} problemi")
        names = [r[0] for r in db.execute(
            "SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%' ORDER BY name")]
        return {name: db.execute(f'SELECT COUNT(*) FROM "{name}"').fetchone()[0] for name in names}


def snapshot_database(source: Path, target: Path) -> dict[str, int]:
    """A consistent copy of the live database by SQLite's online backup (what .backup does in the sqlite3 shell, which
    this host does not have), checked, with its rows per table."""
    with closing(sqlite3.connect(f"{source.resolve().as_uri()}?mode=ro", uri=True, timeout=30)) as live, \
            closing(sqlite3.connect(target)) as copy:
        live.backup(copy)
    return check_database(target)


def _tree(root: Path) -> tuple[list[Path], list[Path]]:
    """The directories (a parent before its children) and the other entries under `root`, in a stable order."""
    folders, entries = [root], []
    for current, names, files in os.walk(root):
        names.sort()
        folders += [Path(current) / n for n in names]
        entries += [Path(current) / n for n in sorted(files)]
    return folders, entries


def _sources(settings: BackupSettings) -> tuple[list[Path], list[Path]]:
    """What goes in beside the database: directories and files, each source named in the error if it is not there."""
    folders: list[Path] = []
    entries: list[Path] = []
    for key, path, is_dir in (("FASCICOLI_DIR", settings.fascicoli, True), ("RUN_LOG", settings.run_log, False),
                              ("config", settings.config_dir, True), ("OPERATIONS_DB", settings.operations_db, False)):
        if not (path.is_dir() if is_dir else path.is_file()):
            raise BackupError(f"{key}: la sorgente non esiste")
        if is_dir:
            more_folders, more_entries = _tree(path.resolve())
            folders += more_folders
            entries += more_entries
        elif key == "RUN_LOG":
            entries.append(path.resolve())
    return folders, entries


def _write_private(path: Path, data: bytes) -> None:
    """A new file, readable by its owner only from its first byte."""
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(fd, "wb") as handle:
        handle.write(data)


def _archive(tar: tarfile.TarFile, path: Path, name: str, like: Path | None = None) -> dict[str, Any] | None:
    """One entry into the archive. A file: its sha256 and size as the archive read it. A link is stored as it is
    (None); a file the purge removed since the walk raises FileNotFoundError. `like` lends its owner and mode: the
    database's copy is archived as the live database, not as the root-owned file it is in the stage."""
    info = tar.gettarinfo(str(path), name)
    if info is None:
        return None
    if like is not None:
        live = like.stat()
        info.uid, info.gid, info.uname, info.gname, info.mode = live.st_uid, live.st_gid, "", "", stat.S_IMODE(live.st_mode)
    if not info.isreg():
        tar.addfile(info)
        return None
    with path.open("rb") as handle:
        reading = _Hashing(handle)
        tar.addfile(info, reading)
    return {"sha256": reading.digest.hexdigest(), "size": info.size}


def create(settings: BackupSettings, *, clock: Callable[[], float] = time.time) -> dict[str, Any]:
    """The archive in `settings.directory` (0700, the archive 0600), its sha256 beside it, then the rotation. Refused,
    writing nothing, when the disk would be left under its free-space limit."""
    started = time.monotonic()
    settings.directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    if os.name != "nt":
        settings.directory.chmod(0o700)
    folders, entries = _sources(settings)
    # Every source file counted whole (the archive is smaller): the room is checked before the first byte is written.
    needed = sum(p.stat().st_size for p in entries) + settings.operations_db.stat().st_size
    _require_room(settings.directory, needed, settings.min_free_percent)
    final = settings.directory / f"{ARCHIVE_PREFIX}{datetime.fromtimestamp(clock(), UTC).strftime(STAMP)}{ARCHIVE_SUFFIX}"
    if final.exists():
        raise BackupError("esiste già un archivio con questo nome: riprova tra un secondo")
    part = final.with_name(f".{final.name}.part")
    stage = Path(tempfile.mkdtemp(prefix=".stage-", dir=settings.directory))
    try:
        copy = stage / "operations.sqlite"
        tables = snapshot_database(settings.operations_db, copy)
        files: dict[str, dict[str, Any]] = {}
        vanished = 0
        database = arcname(settings.operations_db)
        out = os.fdopen(os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb")
        with out:
            sink = _HashingSink(out)
            with tarfile.open(fileobj=sink, mode="w|gz", compresslevel=COMPRESS_LEVEL) as tar:
                for folder in folders:
                    tar.add(folder, arcname=arcname(folder), recursive=False)
                for path in entries:
                    try:
                        if recorded := _archive(tar, path, arcname(path)):
                            files[arcname(path)] = recorded
                    except FileNotFoundError:  # a case file the purge removed since the walk
                        vanished += 1
                if not (recorded := _archive(tar, copy, database, like=settings.operations_db)):
                    raise BackupError("la copia del database non è un file")
                files[database] = recorded
                manifest = json.dumps({"schema": SCHEMA, "createdAt": datetime.fromtimestamp(clock(), UTC).isoformat(
                    timespec="seconds"), "database": database, "tables": tables, "files": files},
                    sort_keys=True).encode()
                info = tarfile.TarInfo(f"{arcname(settings.operations_db.parent)}/{MANIFEST_NAME}")
                info.size, info.mtime, info.mode = len(manifest), int(clock()), 0o600
                tar.addfile(info, io.BytesIO(manifest))
            out.flush()
            os.fsync(out.fileno())
        os.replace(part, final)
        final.with_name(final.name + SIDECAR).unlink(missing_ok=True)
        _write_private(final.with_name(final.name + SIDECAR), f"{sink.digest.hexdigest()}  {final.name}\n".encode())
    finally:
        shutil.rmtree(stage, ignore_errors=True)
        part.unlink(missing_ok=True)
    return {"archive": final.name, "archiveBytes": sink.written, "sha256": sink.digest.hexdigest(),
            "files": len(files), "vanished": vanished, "tables": len(tables), "sourceBytes": needed,
            "removed": rotate(settings, clock=clock), "seconds": round(time.monotonic() - started, 1)}


def _stamp(archive: Path) -> datetime | None:
    try:
        return datetime.strptime(archive.name.removeprefix(ARCHIVE_PREFIX).removesuffix(ARCHIVE_SUFFIX), STAMP).replace(
            tzinfo=UTC)
    except ValueError:
        return None


def archives(settings: BackupSettings) -> list[Path]:
    """The archives in the folder, oldest first (their names carry the time they were made)."""
    return sorted(p for p in settings.directory.glob(f"{ARCHIVE_PREFIX}*{ARCHIVE_SUFFIX}") if _stamp(p))


def rotate(settings: BackupSettings, *, clock: Callable[[], float] = time.time) -> int:
    """Removes the archives (and their sidecars) older than `keep_days`; the newest stays whatever its age, so a
    host whose backups stopped still holds the last one. How many were removed."""
    cutoff = datetime.fromtimestamp(clock() - settings.keep_days * 86400, UTC)
    removed = 0
    for archive in archives(settings)[:-1]:
        if (stamp := _stamp(archive)) and stamp < cutoff:
            archive.unlink()
            archive.with_name(archive.name + SIDECAR).unlink(missing_ok=True)
            removed += 1
    return removed


def _named(settings: BackupSettings, name: str | None) -> Path:
    if name is None:
        found = archives(settings)
        if not found:
            raise BackupError("nessun archivio nella cartella dei backup")
        return found[-1]
    if Path(name).name != name or not name.startswith(ARCHIVE_PREFIX):
        raise BackupError("NAME è il nome di un archivio nella cartella dei backup")
    if not (settings.directory / name).is_file():
        raise BackupError("archivio non trovato")
    return settings.directory / name


def latest(settings: BackupSettings, name: str | None = None) -> dict[str, Any]:
    """Name, bytes and sha256 (from its sidecar; computed when the sidecar is missing) of the newest archive."""
    archive = _named(settings, name)
    sidecar = archive.with_name(archive.name + SIDECAR)
    digest = sidecar.read_text(encoding="utf-8").split()[0] if sidecar.is_file() else sha256_file(archive)
    return {"archive": archive.name, "archiveBytes": archive.stat().st_size, "sha256": digest}


def verify(settings: BackupSettings, name: str | None = None) -> dict[str, Any]:
    """The archive restored into a new folder of the backup directory (0700), then checked against its own manifest:
    the sha256 of every restored file, the database's integrity_check and its rows per table. The folder is removed
    at the end, whatever the verdict. Raises BackupError when anything differs; refused, restoring nothing more,
    when the restored bytes would leave the disk under its free-space limit."""
    started = time.monotonic()
    archive = _named(settings, name)
    before = shutil.disk_usage(settings.directory)
    sidecar = archive.with_name(archive.name + SIDECAR)
    seal = "missing"
    if sidecar.is_file():
        seal = "ok" if sha256_file(archive) == sidecar.read_text(encoding="utf-8").split()[0] else "MISMATCH"
    restore = Path(tempfile.mkdtemp(prefix=".restore-", dir=settings.directory))
    try:
        written, last = 0, ""
        with tarfile.open(archive, "r|gz") as tar:
            for member in tar:
                _require_room(settings.directory, written + member.size, settings.min_free_percent)
                tar.extract(member, restore, filter="data")
                written += member.size
                last = member.name
        # The manifest is the archive's last member, whatever the case files are called.
        if PurePosixPath(last).name != MANIFEST_NAME:
            raise BackupError("l'archivio non ha il suo manifesto")
        manifest = json.loads((restore / last).read_text(encoding="utf-8"))
        files = manifest["files"]
        matched = missing = 0
        for name_in, meta in files.items():
            path = restore / name_in
            if path.is_file() and path.stat().st_size == meta["size"] and sha256_file(path) == meta["sha256"]:
                matched += 1
            elif not path.is_file():
                missing += 1
        restored_files = sum(1 for p in restore.rglob("*") if p.is_file())
        extra = restored_files - len(files) - 1  # the manifest itself
        counts = check_database(restore / manifest["database"])
        rows_ok = sum(1 for t, n in manifest["tables"].items() if counts.get(t) == n)
        result = {"archive": archive.name, "archiveBytes": archive.stat().st_size, "restoredBytes": written,
                  "seal": seal, "files": len(files), "matched": matched, "missing": missing, "extra": extra,
                  "integrity": "ok", "tables": len(manifest["tables"]), "rowsMatch": rows_ok,
                  "tableRows": counts, "seconds": round(time.monotonic() - started, 1)}
    finally:
        shutil.rmtree(restore, ignore_errors=True)
    after = shutil.disk_usage(settings.directory)
    result |= {"diskFreeBeforePercent": round(100 * before.free / before.total, 2),
               "diskFreeAfterPercent": round(100 * after.free / after.total, 2)}
    if seal == "MISMATCH" or matched != len(files) or missing or extra or rows_ok != len(manifest["tables"]) \
            or set(counts) != set(manifest["tables"]):
        raise BackupError("il ripristino non coincide con il manifesto: " + json.dumps(result, sort_keys=True))
    return result


def _print(result: Mapping[str, Any]) -> None:
    for key, value in result.items():
        if isinstance(value, Mapping):
            for inner, count in value.items():
                print(f"{key} {inner} {count}")
        else:
            print(f"{key} {value}")


def main(argv: Sequence[str] | None = None) -> int:
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] not in ("create", "verify", "latest") or len(args) > (1 if args[0] == "create" else 2):
        print("usage: python -m paperagent_server.backup create | verify [NAME] | latest [NAME]", file=sys.stderr)
        return 2
    try:
        settings = BackupSettings.from_env()
        if args[0] == "create":
            result = create(settings)
        elif args[0] == "verify":
            result = verify(settings, args[1] if len(args) > 1 else None)
        else:
            result = latest(settings, args[1] if len(args) > 1 else None)
    except Refused as e:
        print(f"backup: {e}", file=sys.stderr)
        return 2
    except BackupError as e:
        print(f"backup: {e}", file=sys.stderr)
        return 1
    except (OSError, sqlite3.Error, tarfile.TarError, ValueError, KeyError) as e:
        # The class and the errno only: the rest of the message can hold a case file's name.
        print(f"backup: {type(e).__name__} {os.strerror(e.errno) if isinstance(e, OSError) and e.errno else ''}".strip(),
              file=sys.stderr)
        return 1
    _print(result)
    return 0


if __name__ == "__main__":
    sys.exit(main())
