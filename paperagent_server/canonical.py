"""The one serialisation behind every identity derived from content: sorted keys, no spaces, UTF-8 as written.

Job ids, release ids, citation ids and document revisions are its hashes, persisted in databases and in clients'
saved reviews: changing a byte here changes all of them at once, which is the point of having it once.
"""

from __future__ import annotations

import hashlib
import json


def canonical(value: object) -> bytes:
    return json.dumps(value, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()


def canonical_sha256(value: object) -> str:
    return hashlib.sha256(canonical(value)).hexdigest()
