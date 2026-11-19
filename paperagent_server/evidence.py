"""What a source is (an `Evidence` of an `Origin`) and resolvable citations over its immutable extracted units;
semantic support is a separate verdict."""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass
from enum import StrEnum
from types import MappingProxyType

_EFFECTIVE = re.compile(r"testo vigente al\s+(\d{2}/\d{2}/\d{4})", re.IGNORECASE)


class Origin(StrEnum):
    REQUEST = "request"
    OPEN_DOCUMENT = "open_document"
    CASE_DOCUMENT = "case_document"
    LEGAL_AUTHORITY = "legal_authority"
    PRECEDENT = "precedent"
    WEB_REFERENCE = "web_reference"  # search excerpt: neither case evidence nor verified legal authority
    INFERENCE = "inference"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class Evidence:
    origin: Origin
    source_id: str
    text: str
    document: int | None = None
    name: str = ""
    page: int | None = None
    confidential: bool = False
    verified: bool = False
    effective_on: str = ""  # when known for a legal authority; never guessed from the run's clock
    uncertain: bool = False  # OCR was used somewhere in the source document; exact transcription is not assured
    voice: str = ""  # who speaks in this passage, independent of the page locator
    scope: str = ""  # owning case/run; never emitted verbatim in audit records
    source_sha256: str = ""  # original uploaded bytes, not extracted/OCR text
    unit_kind: str = 'provided_text'  # snippets are not full pages merely because a page number is known

    @property
    def version(self) -> str:
        """The content revision, also embedded in source_id."""
        return self.source_id.rsplit(":", 1)[-1]

    def record(self) -> dict[str, object]:
        """Portable provenance, without pretending an extracted span is a PDF byte/page offset."""
        return {"schema_version": 2, "source_id": self.source_id, "origin": self.origin,
                "name": self.name or None, "document": self.document, "page": self.page,
                "original_sha256": self.source_sha256 or None,
                "text_sha256": hashlib.sha256(self.text.encode("utf-8")).hexdigest(),
                "text_span": {"start": 0, "end": len(self.text), "unit": "unicode_code_point"},
                "source_span": None, "unit_kind": self.unit_kind,
                "scope_bound": bool(self.scope), "voice": self.voice or None,
                "effective_on": self.effective_on or None, "confidential": self.confidential,
                "verified_ingress": self.verified, "uncertain_transcription": self.uncertain,
                "semantic_verdict": None}

    @classmethod
    def of(cls, origin: Origin, text: str, *, document: int | None = None, name: str = "",
           page: int | None = None, confidential: bool = False, verified: bool = False,
           effective_on: str = "", uncertain: bool = False, voice: str = "",
           scope: str = "", source_sha256: str = "", unit_kind: str = 'provided_text') -> Evidence:
        if source_sha256 and re.fullmatch(r"[0-9a-f]{64}", source_sha256) is None:
            raise ValueError("original source must have a lowercase SHA-256 digest")
        if unit_kind not in ('provided_text', 'extracted_page', 'article_text'):
            raise ValueError('unknown evidence unit kind')
        if unit_kind == 'extracted_page' and (type(page) is not int or page < 1):
            raise ValueError('an extracted page requires a positive page number')
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if origin == Origin.LEGAL_AUTHORITY and not effective_on:
            dates = set(_EFFECTIVE.findall(text))
            effective_on = next(iter(dates)) if len(dates) == 1 else ""
        identity = json.dumps([origin, scope, source_sha256, document, name, page, voice,
                               effective_on, confidential, verified, uncertain, unit_kind], ensure_ascii=False,
                              separators=(",", ":"))
        context = hashlib.sha256(identity.encode("utf-8")).hexdigest()
        source_id = f"{origin}:{context}:{digest}"
        return cls(origin, source_id, text, document, name, page, confidential, verified, effective_on,
                   uncertain, voice, scope, source_sha256, unit_kind)


@dataclass(frozen=True)
class EvidenceSet:
    items: tuple[Evidence, ...] = ()

    def text(self, *origins: Origin) -> str:
        return "\n".join(e.text for e in self.items if e.origin in origins and e.text)

    @property
    def case_text(self) -> str:
        return self.text(Origin.REQUEST, Origin.OPEN_DOCUMENT, Origin.CASE_DOCUMENT)

    @property
    def legal_text(self) -> str:
        return self.text(Origin.LEGAL_AUTHORITY)

    @property
    def all_text(self) -> str:
        return "\n".join(e.text for e in self.items if e.text)


EMPTY_EVIDENCE = EvidenceSet()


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
