"""The backup (rfc/046 E3): one archive of the database, the case files, the run log and the configuration, restored
and checked by hash, and what it must never do: print a client's file name, fill the disk, keep archives forever."""

from __future__ import annotations

import io
import os
import re
import shutil
import sqlite3
import tarfile
from collections import namedtuple
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

import pytest

from paperagent_server import backup
from paperagent_server.backup import BackupError, BackupSettings, Refused
from paperagent_server.kit.config import read_env_file
from paperagent_server.operations.operations import OperationsStore

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
# What a client's file may be called: it must reach no output of the backup.
CLIENT_FILE = "Rossi_contro_Bianchi_atto_di_citazione.pdf"
NOW = datetime(2026, 11, 16, 3, 30, tzinfo=UTC).timestamp()


@pytest.fixture
def host(tmp_path: Path) -> BackupSettings:
    state, config = tmp_path / "var" / "lib" / "paperagent", tmp_path / "etc" / "paperagent"
    case = state / "fascicoli" / "u_3f9a" / "conv-1"
    case.mkdir(parents=True)
    (case / CLIENT_FILE).write_bytes(os.urandom(5000))
    (case / "index.json").write_text('{"pages": 12}', encoding="utf-8")
    (state / "fascicoli" / "u_3f9a" / "empty").mkdir()
    config.mkdir(parents=True)
    (config / "token.env").write_text("API_TOKEN=" + "t" * 40 + "\n", encoding="utf-8")
    run_log = tmp_path / "var" / "log" / "paperagent" / "runs.jsonl"
    run_log.parent.mkdir(parents=True)
    run_log.write_text('{"outcome": "done"}\n' * 20, encoding="utf-8")
    database = state / "operations.sqlite"
    store = OperationsStore(database)
    with store.connection() as db:
        db.execute("INSERT INTO users(key_hash, holder, last_seen) VALUES('h1', 'Studio Prova', 1)")
        db.execute("INSERT INTO requests(id, key_hash, holder, area, method, path, started, prompt) "
                   "VALUES('r1', 'h1', 'Studio Prova', 'chat', 'POST', '/v1/runs', 1, 'Scrivi una diffida')")
    return BackupSettings(directory=tmp_path / "srv" / "backups", keep_days=14, min_free_percent=15,
                          operations_db=database, fascicoli=state / "fascicoli", run_log=run_log, config_dir=config)


def test_the_archive_restores_with_every_hash_and_every_row_count(host: BackupSettings) -> None:
    made = backup.create(host, clock=lambda: NOW)
    assert made["archive"] == "paperagent-20261116T033000Z.tar.gz" and made["files"] == 5
    checked = backup.verify(host)
    # 2 case files, the run log, 1 configuration file, the database
    assert (checked["files"], checked["matched"], checked["missing"], checked["extra"]) == (5, 5, 0, 0)
    assert checked["integrity"] == "ok" and checked["seal"] == "ok"
    assert (checked["tables"], checked["rowsMatch"]) == (6, 6) and checked["tableRows"]["requests"] == 1
    # The restore folder was a copy of client files: nothing of it stays.
    assert sorted(p.name for p in host.directory.iterdir()) == [made["archive"], made["archive"] + ".sha256"]


def test_the_archive_restores_at_the_root_as_the_rebuild_does(host: BackupSettings, tmp_path: Path) -> None:
    backup.create(host, clock=lambda: NOW)
    root = tmp_path / "root"
    with tarfile.open(backup.archives(host)[-1]) as tar:
        names = tar.getnames()
        tar.extractall(root, filter="data")
    # bootstrap.sh's `tar -xzf state.tgz -C /` finds the same layout: real paths, relative to the root.
    assert backup.arcname(host.run_log) in names and backup.arcname(host.config_dir / "token.env") in names
    assert (root / backup.arcname(host.run_log)).read_bytes() == host.run_log.read_bytes()
    with closing(sqlite3.connect(root / backup.arcname(host.operations_db))) as db:
        assert db.execute("SELECT COUNT(*) FROM users").fetchone() == (1,)


def test_the_database_in_the_archive_is_the_committed_state_of_the_live_one(host: BackupSettings) -> None:
    with closing(sqlite3.connect(host.operations_db)) as writer:
        writer.execute("INSERT INTO control VALUES('maintenance', '{}')")  # a write the API has not committed yet
        backup.create(host, clock=lambda: NOW)
        writer.rollback()
    rows = backup.verify(host)["tableRows"]
    assert rows["control"] == 0 and rows["requests"] == 1


def test_an_archive_that_differs_from_its_manifest_is_refused(host: BackupSettings) -> None:
    backup.create(host, clock=lambda: NOW)
    archive = backup.archives(host)[-1]
    forged = archive.with_name("paperagent-20261116T033001Z.tar.gz")
    with tarfile.open(archive) as source, tarfile.open(forged, "w:gz") as tar:
        for member in source:
            data = source.extractfile(member)
            if member.name.endswith("index.json"):
                member.size = 13
                tar.addfile(member, io.BytesIO(b'{"pages": 99}'))
            else:
                tar.addfile(member, data)
    with pytest.raises(BackupError, match="non coincide"):
        backup.verify(host, forged.name)
    assert not [p for p in host.directory.iterdir() if p.name.startswith(".restore-")]


def test_a_seal_that_does_not_match_the_archive_is_reported(host: BackupSettings) -> None:
    backup.create(host, clock=lambda: NOW)
    archive = backup.archives(host)[-1]
    archive.with_name(archive.name + ".sha256").write_text("0" * 64 + f"  {archive.name}\n", encoding="utf-8")
    with pytest.raises(BackupError, match="MISMATCH"):
        backup.verify(host)


def test_nothing_is_written_when_the_disk_would_fall_under_its_limit(host: BackupSettings, monkeypatch) -> None:
    usage = namedtuple("usage", "total used free")
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage(1_000_000, 900_000, 100_000))  # 10 % free
    with pytest.raises(Refused, match="15%"):
        backup.create(host, clock=lambda: NOW)
    assert list(host.directory.iterdir()) == []
    # The same disk, with room for the archive but not for the restore of it: the restore stops at the limit.
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage(10_000_000, 1_000_000, 9_000_000))
    backup.create(host, clock=lambda: NOW)
    monkeypatch.setattr(shutil, "disk_usage", lambda _: usage(10_000_000, 8_480_000, 1_520_000))  # 15.2 % free
    with pytest.raises(Refused):
        backup.verify(host)
    assert not [p for p in host.directory.iterdir() if p.name.startswith(".restore-")]


def test_archives_older_than_the_keep_days_go_the_newest_never(host: BackupSettings) -> None:
    host.directory.mkdir(parents=True)
    ages = {"20261001T033000Z": "old", "20261101T033000Z": "old", "20261102T033000Z": "kept",
            "20261115T033000Z": "kept", "20261116T033000Z": "kept"}
    for stamp in ages:
        (host.directory / f"paperagent-{stamp}.tar.gz").write_bytes(b"x")
        (host.directory / f"paperagent-{stamp}.tar.gz.sha256").write_text("x", encoding="utf-8")
    (host.directory / "notes.txt").write_text("not an archive", encoding="utf-8")
    assert backup.rotate(host, clock=lambda: NOW) == 2  # 14 days before 16-11 03:30 is 02-11 03:30
    assert sorted(p.name for p in host.directory.iterdir()) == sorted(
        [f"paperagent-{s}.tar.gz{x}" for s, v in ages.items() if v == "kept" for x in ("", ".sha256")] + ["notes.txt"])
    # Backups that stopped long ago still leave the last one.
    assert backup.rotate(host, clock=lambda: NOW + 365 * 86400) == 2 and len(backup.archives(host)) == 1


@pytest.mark.skipif(os.name == "nt", reason="POSIX permissions")
def test_the_archive_and_its_folder_are_private(host: BackupSettings) -> None:
    backup.create(host, clock=lambda: NOW)
    archive = backup.archives(host)[-1]
    assert archive.stat().st_mode & 0o777 == 0o600
    assert archive.with_name(archive.name + ".sha256").stat().st_mode & 0o777 == 0o600
    assert host.directory.stat().st_mode & 0o777 == 0o700


def test_a_missing_source_stops_the_backup_and_is_named(host: BackupSettings) -> None:
    host.run_log.unlink()
    with pytest.raises(BackupError, match="RUN_LOG"):
        backup.create(host, clock=lambda: NOW)
    assert [p.name for p in host.directory.iterdir()] == []


def test_a_corrupt_database_is_not_archived(host: BackupSettings) -> None:
    host.operations_db.write_bytes(host.operations_db.read_bytes()[:4096] + b"\0" * 8192)
    with pytest.raises((BackupError, sqlite3.DatabaseError)):
        backup.create(host, clock=lambda: NOW)
    assert backup.archives(host) == []


def test_what_it_prints_names_no_client_file_and_no_content(host: BackupSettings, monkeypatch, capsys) -> None:
    monkeypatch.setattr(BackupSettings, "from_env", classmethod(lambda cls, e=None: host))
    assert [backup.main([c]) for c in ("create", "verify", "latest")] == [0, 0, 0]
    shown = capsys.readouterr()
    for text in (shown.out, shown.err):
        assert CLIENT_FILE not in text and "Scrivi una diffida" not in text and "Rossi" not in text
    assert "matched 5" in shown.out and "integrity ok" in shown.out
    # A failure inside a case file's path says what failed, not which file.
    for archive in host.directory.iterdir():
        archive.unlink()

    def refused(*_args, **_kwargs):
        raise PermissionError(13, "x", CLIENT_FILE)

    monkeypatch.setattr(backup, "_archive", refused)
    assert backup.main(["create"]) == 1
    assert CLIENT_FILE not in capsys.readouterr().err


def test_the_deploy_files_hold_every_key_the_backup_reads() -> None:
    env = {**read_env_file(DEPLOY / "common.env"), **read_env_file(DEPLOY / "api.env"),
           **read_env_file(DEPLOY / "desktop.env")}
    settings = BackupSettings.from_env(env)
    assert (settings.keep_days, settings.min_free_percent) == (14, 15)
    assert settings.directory.as_posix() == "/srv/paperagent/backups"
    with pytest.raises(BackupError, match="BACKUP_DIR, DISK_MIN_FREE_PERCENT"):
        BackupSettings.from_env({k: v for k, v in env.items() if k not in ("BACKUP_DIR", "DISK_MIN_FREE_PERCENT")})


def test_the_backup_is_wired_into_the_install() -> None:
    install = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert re.search(r"paperagent-\{[^}]*\bbackup\b[^}]*\}\.service", install) and "paperagent-backup.timer" in install
    assert "enable --quiet --now paperagent-backup.timer" in install
    assert '"${here}/backup.sh" /opt/paperagent/bin/backup' in install
    # The host's API unit and deploy/'s differ in the file that holds OPERATIONS_DB: the backup reads the unit's own list.
    script = (DEPLOY / "backup.sh").read_text(encoding="utf-8")
    assert "systemctl show paperagent-api --property=EnvironmentFiles" in script
    # And runs the source the API runs: python -m from the unit's WorkingDirectory, never the venv's stale install.
    assert "systemctl show paperagent-api --property=WorkingDirectory" in script
    assert script.index('cd "$api_dir"') < script.index("-m paperagent_server.backup")
    assert "Persistent=true" in (DEPLOY / "paperagent-backup.timer").read_text(encoding="utf-8")
    unit = (DEPLOY / "paperagent-backup.service").read_text(encoding="utf-8")
    assert "ExecStart=/opt/paperagent/bin/backup create" in unit
    # A unit cannot read common.env's BACKUP_DIR for its ReadWritePaths: the two are held together here.
    assert f"ReadWritePaths={read_env_file(DEPLOY / 'common.env')['BACKUP_DIR']}" in unit
