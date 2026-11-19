"""Legal evidence construction and re-resolution use the temporal resolver as the sole authority."""
from __future__ import annotations

from ..evidence import EvidencePack
from ..provenance import Evidence, Origin
from .temporal import resolve


def article_evidence(library, act: str, num: str, as_of: str | None = None) -> Evidence | None:
    result = resolve(library, act, num, as_of)
    row = result['evidence']
    if row is None:
        return None
    return Evidence.of(Origin.LEGAL_AUTHORITY, row['text'], name=f'art. {result["num"]} {act}',
                       verified=True, effective_on=as_of or '', voice='legislatore',
                       scope='legal:' + (library.release_id() or 'unversioned') + ':' + (as_of or 'snapshot'),
                       source_sha256=row.get('source_sha256', ''), unit_kind='article_text')


def citation(library, act: str, num: str, as_of: str | None, *, quote: str = '',
             start: int | None = None, end: int | None = None) -> dict:
    source = article_evidence(library, act, num, as_of)
    if source is None:
        raise ValueError('legal version unavailable or conflicting')
    pack = EvidencePack((source,))
    span = pack.quote(source.source_id, quote) if quote else pack.cite(source.source_id, start, end)
    result = pack.resolve(span.id)
    result['locator'] = {'act': act, 'num': num, 'as_of': as_of, 'release_id': library.release_id()}
    return result


def verify_citation(library, record: dict) -> dict:
    locator = record['locator']
    if locator.get('release_id') != library.release_id():
        raise ValueError('citation snapshot no longer active')
    actual = citation(library, locator['act'], locator['num'], locator.get('as_of'),
                      start=record['start'], end=record['end'])
    if record != actual:
        raise ValueError('citation/version/span mismatch')
    return actual
