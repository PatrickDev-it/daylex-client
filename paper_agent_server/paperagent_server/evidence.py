"""Resolvable citations over immutable extracted units; semantic support is a separate verdict."""
from __future__ import annotations

import hashlib
import json
from dataclasses import asdict, dataclass
from types import MappingProxyType

from .provenance import Evidence, Origin


def _hash(value: object) -> str:
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False,
                                     separators=(',', ':')).encode()).hexdigest()


@dataclass(frozen=True)
class CitationSpan:
    source_id: str
    start: int
    end: int
    quote: str
    unit: str = 'unicode_code_point'

    @property
    def id(self) -> str:
        return 'citation:' + _hash(asdict(self))

    def record(self) -> dict:
        return {'id': self.id, **asdict(self)}


class EvidencePack:
    """A run-owned source snapshot; callers cannot turn supplied JSON into verified ingress."""
    def __init__(self, sources: tuple[Evidence, ...], scope: str = '') -> None:
        self.sources: dict[str, Evidence] = {}
        self.citations: dict[str, CitationSpan] = {}
        self.scope = scope
        for source in sources:
            rebuilt = Evidence.of(**{k: v for k, v in asdict(source).items() if k != 'source_id'})
            if source.source_id != rebuilt.source_id:
                raise ValueError('source identity does not match snapshot')
            if source.scope and source.scope != scope and not (
                    source.origin == Origin.LEGAL_AUTHORITY and source.scope.startswith('legal:')):
                raise ValueError('source outside authorized scope')
            self.sources[source.source_id] = source
        self.sources = MappingProxyType(self.sources)

    def cite(self, source_id: str, start: int, end: int) -> CitationSpan:
        source = self.sources[source_id]
        if type(start) is not int or type(end) is not int or not 0 <= start < end <= len(source.text):
            raise ValueError('citation span outside source unit')
        citation = CitationSpan(source_id, start, end, source.text[start:end])
        self.citations[citation.id] = citation
        return citation

    def quote(self, source_id: str, quote: str) -> CitationSpan:
        text = self.sources[source_id].text
        if not quote or text.count(quote) != 1:
            raise ValueError('quote missing or ambiguous; explicit span required')
        start = text.index(quote)
        return self.cite(source_id, start, start + len(quote))

    def resolve(self, citation_id: str) -> dict:
        citation = self.citations[citation_id]
        source = self.sources[citation.source_id]
        if citation.id != citation_id or source.text[citation.start:citation.end] != citation.quote:
            raise ValueError('citation integrity failure')
        return {**citation.record(), 'source': source.record(), 'structural_verdict': 'verified',
                'semantic_verdict': 'not_evaluated', 'applicability': 'unknown',
                'locator_kind': source.unit_kind,
                'page_span': {'start': citation.start, 'end': citation.end, 'unit': citation.unit}
                if source.unit_kind == 'extracted_page' else None,
                'original_byte_span': None}

    def record(self, *, include_text: bool = False) -> dict:
        sources = [{**e.record(), **({'text': e.text} if include_text else {})} for e in self.sources.values()]
        return {'schema': 1, 'sources': sources, 'citations': [self.resolve(k) for k in self.citations],
                'snapshot_sha256': _hash(sorted(self.sources)), 'legal_qualification': False}
