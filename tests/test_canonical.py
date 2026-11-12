"""The bytes behind every content identity (job, release, citation, document revision): pinned, because those hashes
are persisted and compared across versions (2026-11-11: three copies of this serialisation became one)."""

from __future__ import annotations

import hashlib

from paperagent_server.canonical import canonical, canonical_sha256
from paperagent_server.document_review import fingerprint
from paperagent_server.evidence import CitationSpan

VALUE = {"b": [1, 1.5, None, True], "a": "è dovuto: 18.450,00 €"}


def test_the_canonical_bytes_are_sorted_compact_and_utf8() -> None:
    assert canonical(VALUE) == '{"a":"è dovuto: 18.450,00 €","b":[1,1.5,null,true]}'.encode()
    assert canonical_sha256(VALUE) == hashlib.sha256(canonical(VALUE)).hexdigest()


def test_document_revisions_and_citation_ids_are_canonical_hashes() -> None:
    document = {"pages": [{"blocks": [{"type": "paragraph", "text": "Spett.le Edilnord"}]}]}
    assert fingerprint(document) == canonical_sha256(document)
    span = CitationSpan(source_id="doc:1", start=0, end=8, quote="Spett.le")
    fields = {"source_id": "doc:1", "start": 0, "end": 8, "quote": "Spett.le", "unit": "unicode_code_point"}
    assert span.id == "citation:" + canonical_sha256(fields)
