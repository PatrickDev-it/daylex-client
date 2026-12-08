"""LibreOffice, headless, as a converter: the old Office formats (.doc, .xls, .ppt) and any Office file the readers
could not parse become a PDF the caller reads. A fresh profile and a fresh directory for each file, a deadline and
the kill of everything it started; the directory goes with it."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
from dataclasses import dataclass
from pathlib import Path

from . import guard
from .guard import Problem

__all__ = ["PARALLEL", "LibreOffice"]

PARALLEL = 2  # conversions at once in one process; each LibreOffice takes 300 MB or more
_SLOTS = threading.BoundedSemaphore(PARALLEL)
# What the converter inherits: the paths and locale it needs to start, and none of the caller's secrets.
_ENV_KEPT = frozenset(["PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG", "LC_ALL",
                       "LD_LIBRARY_PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES"])


@dataclass(frozen=True)
class LibreOffice:
    """Where LibreOffice is and how long it may take. `program` is the soffice launcher, or None for `soffice` or
    `libreoffice` on the PATH; `profile_template` a profile started once and kept, copied into each fresh profile to
    save the first-start work (25 s on a Windows workstation)."""

    program: str | None = None
    profile_template: str | None = None
    timeout_s: float = 120  # a hostile file may never finish: it is killed, with what it started

    def launcher(self) -> str | None:
        if self.program:
            return self.program if Path(self.program).is_file() else None
        return shutil.which("soffice") or shutil.which("libreoffice")

    def convert(self, data: bytes, extension: str, target: str = "pdf") -> bytes:
        """What LibreOffice makes of a file in the format `target` ("pdf", "doc"...): `extension` is the one the
        file's format has (".doc"), for LibreOffice picks its filter by it. A `Problem` when it cannot."""
        if (program := self.launcher()) is None:
            raise Problem("converter_missing")
        with _SLOTS, tempfile.TemporaryDirectory(prefix="doc-extract-", ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp)
            (source := folder / f"input{extension}").write_bytes(data)
            if self.profile_template:
                shutil.copytree(self.profile_template, folder / "profile")
            env = {**{k: v for k, v in os.environ.items() if k.upper() in _ENV_KEPT}, "HOME": tmp, "TMPDIR": tmp}
            done = guard.run([program, "--headless", "--norestore", "--nolockcheck",
                              f"-env:UserInstallation={(folder / 'profile').as_uri()}", "--convert-to", target,
                              "--outdir", str(folder), str(source)], self.timeout_s, env=env)
            made = folder / f"input.{target.split(':')[0]}"
            if done is None:
                raise Problem("converter_timeout", seconds=self.timeout_s)
            if not made.is_file() or made.stat().st_size > guard.limits().max_part_bytes:
                raise Problem("converter_failed")
            return made.read_bytes()
