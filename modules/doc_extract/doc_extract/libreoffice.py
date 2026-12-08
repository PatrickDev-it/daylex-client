"""LibreOffice, headless, as a converter: the old Office formats (.doc, .xls, .ppt) and any Office file the readers
could not parse become a PDF the caller reads. A fresh profile and a fresh directory for each file, a deadline and
the kill of everything it started; the directory goes with it. The profile is locked (`_SETTINGS`): a file's links to
other files and to remote pictures are not followed, its macros do not run, and the program's own HTTP and HTTPS
requests go to a proxy that is not there."""

from __future__ import annotations

import os
import shutil
import tempfile
import threading
from dataclasses import dataclass, field
from pathlib import Path

from . import guard
from .guard import Problem

__all__ = ["PARALLEL", "LibreOffice"]

PARALLEL = 2  # conversions at once through one `LibreOffice`; each takes 300 MB or more
# What the converter inherits: the paths and locale it needs to start, and none of the caller's secrets.
_ENV_KEPT = frozenset(["PATH", "SYSTEMROOT", "SYSTEMDRIVE", "WINDIR", "COMSPEC", "PATHEXT", "TEMP", "TMP", "LANG", "LC_ALL",
                       "LD_LIBRARY_PATH", "USERPROFILE", "APPDATA", "LOCALAPPDATA", "PROGRAMDATA", "PROGRAMFILES"])


_SECURITY = "/org.openoffice.Office.Common/Security/Scripting"
_WRITER, _CALC = "/org.openoffice.Office.Writer/Content/Update", "/org.openoffice.Office.Calc/Content/Update"
_INET = "/org.openoffice.Inet/Settings"
# What the profile of every conversion says, last: a link is not updated (2 is "never") and a link whose referer is not
# trusted is not followed, which is what stops a remote picture in a .docx or an .odt; macros are off at the highest
# level; HTTP and HTTPS go through a proxy (type 2, "manual") on a port nothing listens on, even for the local addresses,
# which is what stops the one a .doc names in a field. Measured on LibreOffice 26.2 (rfc/101): without these a file
# made the program request a URL of its own choosing.
_SETTINGS = (
    (_SECURITY, "BlockUntrustedRefererLinks", "true"), (_SECURITY, "MacroSecurityLevel", "3"),
    (_SECURITY, "DisableMacrosExecution", "true"), (_WRITER, "Link", "2"), (_WRITER, "Field", "false"),
    (_WRITER, "Chart", "false"), (_CALC, "Link", "2"), (_INET, "ooInetProxyType", "2"),
    (_INET, "ooInetHTTPProxyName", "127.0.0.1"), (_INET, "ooInetHTTPProxyPort", "1"),
    (_INET, "ooInetHTTPSProxyName", "127.0.0.1"), (_INET, "ooInetHTTPSProxyPort", "1"), (_INET, "ooInetNoProxy", ""),
)
_REGISTRY_HEAD = ('<?xml version="1.0" encoding="UTF-8"?>\n<oor:items xmlns:oor="http://openoffice.org/2001/registry" '
                  'xmlns:xs="http://www.w3.org/2001/XMLSchema" xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance">\n')


def _lock_down(profile: Path) -> None:
    """`_SETTINGS` written into a profile's user registry, after whatever a template put there: the last word wins."""
    registry = profile / "user" / "registrymodifications.xcu"
    before = registry.read_text(encoding="utf-8", errors="replace") if registry.is_file() else ""
    kept, closed, _ = before.rpartition("</oor:items>")
    registry.parent.mkdir(parents=True, exist_ok=True)
    registry.write_text((kept if closed else _REGISTRY_HEAD) + "".join(
        f'<item oor:path="{path}"><prop oor:name="{name}" oor:op="fuse"><value>{value}</value></prop></item>\n'
        for path, name, value in _SETTINGS) + "</oor:items>\n", encoding="utf-8")


@dataclass(frozen=True)
class LibreOffice:
    """Where LibreOffice is and how long it may take. `program` is the soffice launcher, or None for `soffice` or
    `libreoffice` on the PATH; `profile_template` a profile started once and kept, copied into each fresh profile to
    save the first-start work (25 s on a Windows workstation). `parallel` conversions run at once through one
    instance, and two instances (a `dataclasses.replace` of one too) share no slot: a process that wants a limit over
    all of them keeps one instance."""

    program: str | None = None
    profile_template: str | None = None
    timeout_s: float = 120  # a hostile file may never finish: it is killed, with what it started
    parallel: int = PARALLEL
    _slots: threading.BoundedSemaphore = field(init=False, repr=False, compare=False)

    def __post_init__(self) -> None:
        if self.parallel < 1:
            raise ValueError("parallel is at least 1")
        object.__setattr__(self, "_slots", threading.BoundedSemaphore(self.parallel))

    def launcher(self) -> str | None:
        if self.program:
            return self.program if Path(self.program).is_file() else None
        return shutil.which("soffice") or shutil.which("libreoffice")

    def convert(self, data: bytes, extension: str, target: str = "pdf") -> bytes:
        """What LibreOffice makes of a file in the format `target` ("pdf", "doc"...): `extension` is the one the
        file's format has (".doc"), for LibreOffice picks its filter by it. A `Problem` when it cannot."""
        if (program := self.launcher()) is None:
            raise Problem("converter_missing")
        with self._slots, tempfile.TemporaryDirectory(prefix="doc-extract-", ignore_cleanup_errors=True) as tmp:
            folder = Path(tmp)
            (source := folder / f"input{extension}").write_bytes(data)
            if self.profile_template:
                shutil.copytree(self.profile_template, folder / "profile")
            _lock_down(folder / "profile")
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
