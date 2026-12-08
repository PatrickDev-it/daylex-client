"""The fingerprint of the code this server runs (rfc/077): /health reports it as `source` (app.SOURCE_SHA),
deploy/rollout-api.sh waits for it, an eval report says what it measured, and scripts/release_check.py compares the
package installed on the host with a commit's. Standard library only: the release check runs it on the host as it is.
"""

from __future__ import annotations

import hashlib
from collections.abc import Iterable
from pathlib import Path


def fingerprint(files: Iterable[tuple[str, bytes]]) -> str:
    """Each .py file's path relative to the package, a NUL and its bytes, in path order: 12 hex digits of the sha256."""
    digest = hashlib.sha256()
    for name, data in sorted(files, key=lambda file: file[0].split("/")):
        digest.update(name.encode() + b"\0" + data)
    return digest.hexdigest()[:12]


def source_sha(package: Path) -> str:
    return fingerprint((path.relative_to(package).as_posix(), path.read_bytes()) for path in package.rglob("*.py"))
