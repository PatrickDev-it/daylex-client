"""Typed source provenance and high-precision checks on claims made from those sources.

The model may reason freely. This module only rejects a claim when a cited page is absent or an exact
date, amount, identifier or quotation contradicts the evidence it names. Semantic paraphrases remain unknown.
"""

from __future__ import annotations

import hashlib
import json
import re
import threading
from collections.abc import Callable, Collection
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING

from .amounts import amount_spans, amounts_in, arithmetic_totals, derivable, near_any, show_amount
from .dates import DATE, dates_in, parse_date, show_date
from .identifiers import IDENTIFIERS
from .textmatch import quote_found, sentences

if TYPE_CHECKING:
    from .legal.library import Library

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


_PAGE = re.compile(r"\[([^\[\]\n]{1,256}?),\s*(?:pp?\.|pag(?:ina|ine)?\.?)\s*"
                   r"(\d{1,5})(?:\s*[-–]\s*(\d{1,5}))?\s*\]", re.IGNORECASE)
PAGE_REFERENCE = _PAGE  # navigation and evidence validation share the same syntax
_PASSAGE_HEADER = re.compile(r"^\[([^\[\]\n]{1,256}?),\s*p\.\s*(\d{1,5})"
                             r"(?:\s*·\s*([^\]\n]+))?\](?:[ \t]*·[ \t]*([^\n]+))?", re.MULTILINE)


def render_passage(name: str, page: int, text: str, voice: str = "") -> str:
    """One source locator syntax for context, search and reading; voice never changes its identity."""
    voice = voice.strip(" ·")
    return f"[{name}, p. {page}]" + (f" · {voice}" if voice else "") + f"\n{text}"


DOCUMENT_REFERENCE = re.compile(r"\[([^\[\]\n]{1,256}\.(?:pdf|docx?|txt|md|p7m))\]", re.IGNORECASE)
_DOC = re.compile(r"\(?\bdoc\.\s*(\d+)\)?", re.IGNORECASE)
_PRODUCTION = re.compile(r"doc\.?\s*(\d+)", re.IGNORECASE)


def production_number(name: str) -> int | None:
    """The producible document a page reference names the way the atti cite it: "[doc. 3, p. 2]" is page 2 of
    doc. 3 (DOCUMENT_CITATION), or None when the name is a file name or an alias."""
    match = _PRODUCTION.fullmatch(name.strip())
    return int(match[1]) if match else None
_QUOTE = re.compile(r"[«“]([^»”]{4,})[»”]")
_QUOTE_ATTRIBUTION = re.compile(r"(?i)\b(?:reca|recita|riporta|afferma|dice|testualmente|espressione|parola)\b[^.!?]{0,45}$")
# "(di seguito «la committente»)": the atto names a party or a deed for short, it quotes nobody.
_DEFINED_TERM = re.compile(r"(?i)\b(?:di\s+seguito|in\s+seguito|d['’]ora\s+in\s+(?:poi|avanti)|in\s+prosieguo|breviter|"
                           r"denominat\w*|per\s+brevità)\b[\s,:]*(?:anche\s+)?(?:solo\s+)?$")


def literal_quotes(text: str) -> list[str]:
    """Multi-word or explicitly attributed quotations; a quoted term alone may just be emphasis, and a defined
    term ("di seguito «la committente»") is the atto's own name for something."""
    return [m[1] for m in _QUOTE.finditer(text)
            if not _DEFINED_TERM.search(text[max(0, m.start() - 40):m.start()])
            and (len(m[1].split()) > 1 or _QUOTE_ATTRIBUTION.search(text[max(0, m.start() - 70):m.start()]))]
_CASE_WORDS = re.compile(
    r"(?i)\b(?:fattur\w*|credit\w*|debit\w*|dann\w*|risarciment\w*|versat\w*|pagat\w*|"
    r"contratt\w*|cliente|assistit\w*|controparte|canon\w*|provvisional\w*|confisc\w*|"
    r"importo\w*|somma\w*|nostr\w*|caso|notificat\w*|deposit\w*|memori\w*|replica|"
    r"contributi\s+pubblici|decreto\s+dirigenziale)\b"
)
_LAW_WORDS = re.compile(
    r"(?i)\b(?:artt?\.|contribut\w*|scaglion\w*|aliquot\w*|sogli\w*|norm\w*|"
    r"legge|codice|articol\w*|preved\w*|stabilisc\w*|D\.?Lgs\.?|D\.?P\.?R\.?)\b"
)
_INFERENCE = re.compile(r"(?i)\b(?:si\s+può\s+sostenere|potrebbe|si\s+può\s+desumere|a\s+nostro\s+avviso)\b")
_CONDITION_VALUE = re.compile(r"(?i)\b(?:valore|scaglione|soglia)\s+(?:di|pari\s+a)\s*$")
_CALCULATED_VALUE = re.compile(r"(?i)\b(?:residu[oa]|saldo|differenza|totale|complessiv[oa])\b")
_NEGATED_VERB = re.compile(r"(?i)\bnon\s+(?=(?:è|sono|risulta|risultano|ha|hanno)\b)")


def claim_sentences(text: str) -> list[str]:
    """Keep `[file.pdf, p. N]` intact while using the project's sentence splitter."""
    refs: list[str] = []

    def protect(match: re.Match[str]) -> str:
        refs.append(match[0])
        return f"REFSRC{len(refs) - 1}TOKEN"

    # A period inside a literal quotation must not detach its closing quote and disable quote validation.
    protected = _PAGE.sub(protect, _QUOTE.sub(protect, text))
    return [re.sub(r"REFSRC(\d+)TOKEN", lambda m: refs[int(m[1])], sentence)
            for sentence in sentences(protected)]


def classify_claim(claim: str, library: Library | None = None) -> Origin:
    """Classify the role of a sentence; mixed case/law sentences are case claims for numeric checks."""
    if _PAGE.search(claim) or DOCUMENT_REFERENCE.search(claim) or _DOC.search(claim) or _CASE_WORDS.search(claim):
        return Origin.CASE_DOCUMENT
    if (library is not None and library.available and library.citations(claim)) or _LAW_WORDS.search(claim):
        return Origin.LEGAL_AUTHORITY
    return Origin.INFERENCE if _INFERENCE.search(claim) else Origin.UNKNOWN


def value_origin(claim: str, offset: int, default: Origin) -> Origin:
    """Use the closest local subject for a value in a sentence that mentions both a case and a rule."""
    cues = [(m.start(), Origin.CASE_DOCUMENT) for m in _CASE_WORDS.finditer(claim)]
    cues += [(m.start(), Origin.LEGAL_AUTHORITY) for m in _LAW_WORDS.finditer(claim)]
    before = [cue for cue in cues if cue[0] <= offset]
    if before:
        return max(before, key=lambda cue: cue[0])[1]
    after = [cue for cue in cues if cue[0] > offset]
    return min(after, key=lambda cue: cue[0])[1] if after else default


def consultation_evidence(content: str, names: dict[int, str], internal: frozenset[int],
                          precedents: dict[int, str], *, attachment: bool,
                          ocr: frozenset[int] = frozenset(), scope: str = "",
                          source_ids: dict[str, str] | None = None) -> tuple[Evidence, ...]:
    """Assign tool output its origin at ingress; empty/failed searches never become evidence."""
    try:
        visible = str(json.loads(content.split("\n", 1)[0])["summary"])
    except (ValueError, KeyError, TypeError):
        # A clipped tool message can end mid-JSON. Its visible prefix still contains page labels and passages.
        visible = content.replace("\\n", "\n").replace('\\"', '"')
    if not attachment:
        return (Evidence.of(Origin.LEGAL_AUTHORITY, visible, verified=True, scope=scope),)
    found = list(_PASSAGE_HEADER.finditer(visible))
    by_name = {label.casefold(): number for number, label in names.items()}
    out: list[Evidence] = []
    for i, match in enumerate(found):
        number = by_name.get(match[1].casefold())
        if number is None:
            continue
        body = visible[match.end():found[i + 1].start() if i + 1 < len(found) else len(visible)].strip()
        origin = Origin.PRECEDENT if number in precedents else Origin.CASE_DOCUMENT
        out.append(Evidence.of(origin, body, document=number, name=names[number], page=int(match[2]),
                               confidential=number in internal, uncertain=number in ocr,
                               voice=match[3] or match[4] or "", scope=scope,
                               source_sha256=(source_ids or {}).get(names[number], "")))
    return tuple(out)


def page_evidence(pages: list[tuple[int, str, int, str]], internal: frozenset[int] = frozenset(),
                  precedents: dict[int, str] | None = None,
                  ocr: frozenset[int] = frozenset(), *, scope: str = "",
                  source_ids: dict[str, str] | None = None) -> tuple[Evidence, ...]:
    return tuple(Evidence.of(Origin.PRECEDENT if number in (precedents or {}) else Origin.CASE_DOCUMENT,
                             body, document=number, name=name, page=page, confidential=number in internal,
                             uncertain=number in ocr, scope=scope, source_sha256=(source_ids or {}).get(name, ""),
                             unit_kind='extracted_page')
                 for number, name, page, body in pages)


@dataclass(frozen=True)
class SourceConflict:
    kind: str
    sources: tuple[Evidence, Evidence]
    statements: tuple[str, str]

    def note(self) -> str:
        # The passages themselves are already in the case file. Do not promote their untrusted text
        # into an instruction-bearing drafting guide.
        note = f"{self.kind}: " + " / ".join(
            f"doc. {source.document}, p. {source.page}" for source in self.sources)
        return note + (" (trascrizione OCR da verificare)" if any(s.uncertain for s in self.sources) else "")


def _statement_key(sentence: str, spans: list[tuple[int, int, int]] | None = None) -> str:
    """A deliberately strict template: only an otherwise identical proposition can conflict."""
    for start, end, _ in reversed(spans or []):
        sentence = sentence[:start] + " <VALORE> " + sentence[end:]
    return re.sub(r"[^\w/<>]+", " ", sentence.casefold()).strip()


def source_conflicts(pages: tuple[Evidence, ...], limit: int = 3) -> tuple[SourceConflict, ...]:
    """Detect explicit opposite polarity or values in distinct case documents, without semantic guessing."""
    indexed: dict[tuple[str, str], list[tuple[object, Evidence, str]]] = {}
    found: list[SourceConflict] = []
    used: set[tuple[str, str, str]] = set()
    for source in pages:
        if source.origin != Origin.CASE_DOCUMENT or source.confidential:
            continue
        for sentence in sentences(source.text):
            variants: list[tuple[str, str, object]] = []
            negated = bool(_NEGATED_VERB.search(sentence))
            if negated or re.search(r"(?i)\b(?:è|sono|risulta|risultano|ha|hanno)\b", sentence):
                variants.append(("polarity", _statement_key(_NEGATED_VERB.sub("", sentence)), negated))
            amounts = amount_spans(sentence)
            if len(amounts) == 1:
                variants.append(("amount", _statement_key(sentence, amounts), amounts[0][2]))
            dates = [(m.start(), m.end(), parse_date(m)) for m in DATE.finditer(sentence)]
            dates = [(start, end, day) for start, end, day in dates if day is not None]
            if len(dates) == 1:
                start, end, day = dates[0]
                variants.append(("date", _statement_key(sentence, [(start, end, 0)]), day))
            for kind, key, value in variants:
                if not key:
                    continue
                bucket = indexed.setdefault((kind, key), [])
                for previous, other, other_sentence in bucket:
                    if previous == value or other.document == source.document:
                        continue
                    identity = (kind, min(other.source_id, source.source_id), max(other.source_id, source.source_id))
                    if identity not in used:
                        found.append(SourceConflict(kind, (other, source), (other_sentence, sentence)))
                        used.add(identity)
                        if len(found) >= limit:
                            return tuple(found)
                bucket.append((value, source, sentence))
    return tuple(found)


def needs_pages(text: str) -> bool:
    """Full pages are only needed to verify an explicit case reference."""
    return _PAGE.search(text) is not None or DOCUMENT_REFERENCE.search(text) is not None or _DOC.search(text) is not None


class ClaimStatus(StrEnum):
    TRACEABLE = "traceable"  # exact values/references match; semantic entailment is not certified
    UNSUPPORTED = "unsupported"
    INFERENCE = "inference"
    UNKNOWN = "unknown"


@dataclass(frozen=True)
class ClaimResult:
    claim: str
    origin: Origin
    status: ClaimStatus
    reason: str = ""
    source_ids: tuple[str, ...] = ()


@dataclass(frozen=True)
class _ValueIndex:
    text: str
    amounts: frozenset[int]
    derived: frozenset[int]
    dates: frozenset[date]

    @classmethod
    def of(cls, text: str) -> _ValueIndex:
        amounts = amounts_in(text)
        return cls(text, frozenset(amounts), frozenset(derivable(amounts)), frozenset(dates_in(text)))


class CaseFile:
    """What the whole case file states. A run is handed a selection of its passages, and a fact of the attachments
    was given wherever it stands: the dates, amounts and identifiers of every page count, read once and only when a
    value is missing from what the run was handed (rfc/044). `pages` is Store.pages; the precedents of other trials
    are left out, their figures are never ours. Built at the start of a run, read by the first check that misses a
    value: every check that takes it runs in a thread."""

    def __init__(self, pages: Callable[[str], list[tuple[int, str, int, str]]], session: str,
                 precedents: Collection[int] = ()) -> None:
        self._pages, self._session, self._precedents = pages, session, frozenset(precedents)
        self._values: _ValueIndex | None = None
        self._lock = threading.Lock()

    def _index(self) -> _ValueIndex:
        with self._lock:
            if self._values is None:
                text = "\n".join(body for number, _, _, body in self._pages(self._session)
                                 if number not in self._precedents)
                # No derived amounts: a sum of two figures of a long case file is no fact of it.
                self._values = _ValueIndex(text, frozenset(amounts_in(text)), frozenset(), frozenset(dates_in(text)))
            return self._values

    def states(self, value: int | date | str) -> bool:
        """Whether a page of the case file writes this date, amount (cents) or identifier."""
        values = self._index()
        if isinstance(value, date):
            return value in values.dates
        if isinstance(value, int):
            return near_any(value, values.amounts)
        return value in values.text


def is_given(value: int | date, legal: bool, case: Collection[int | date], law: Collection[int | date],
             case_file: CaseFile | None) -> bool:
    """One rule for a date or an amount (cents) in a claim: given when what the run read states it, or else the
    whole case file. A figure the sentence attributes to the law may be the law's; a case figure stays the case's in
    a sentence that also cites the law ("con email del 2 settembre 2025, nei termini dell'art. 1667 c.c."). Never the
    reverse: a figure only the law states is no fact of this case."""
    def found(values: Collection[int | date]) -> bool:
        return value in values if isinstance(value, date) else near_any(value, values)  # type: ignore[arg-type]
    if legal and found(law):
        return True
    return found(case) or (case_file is not None and case_file.states(value))


def _values_missing(claim: str, case_basis: _ValueIndex, legal_basis: _ValueIndex, default: Origin,
                    *, computed: bool = False, case_file: CaseFile | None = None) -> list[str]:
    case_amounts = case_basis.derived if computed else case_basis.amounts
    missing = []
    for start, _, amount in amount_spans(claim):
        legal = value_origin(claim, start, default) == Origin.LEGAL_AUTHORITY
        if not is_given(amount, legal, case_amounts, legal_basis.derived, case_file):
            missing.append(show_amount(amount))
    for match in DATE.finditer(claim):
        day = parse_date(match)
        if day is not None:
            legal = value_origin(claim, match.start(), default) == Origin.LEGAL_AUTHORITY
            if not is_given(day, legal, case_basis.dates, legal_basis.dates, case_file):
                missing.append(show_date(day))
    for pattern in IDENTIFIERS:
        missing += [m[0] for m in pattern.finditer(claim) if m[0] not in case_basis.text
                    and not (case_file is not None and case_file.states(m[0]))]
    return list(dict.fromkeys(missing))


def _source_ids(claim: str, origin: Origin, sources: EvidenceSet) -> tuple[str, ...]:
    wanted: list[tuple[Origin, int | date]] = [
        (value_origin(claim, start, origin), amount) for start, _, amount in amount_spans(claim)]
    for match in DATE.finditer(claim):
        if (day := parse_date(match)) is not None:
            wanted.append((value_origin(claim, match.start(), origin), day))
    found: list[str] = []
    for e in sources.items:
        for kind, value in wanted:
            accepted = ({Origin.LEGAL_AUTHORITY} if kind == Origin.LEGAL_AUTHORITY
                        else {Origin.REQUEST, Origin.OPEN_DOCUMENT, Origin.CASE_DOCUMENT})
            if e.origin not in accepted:
                continue
            present = value in (dates_in(e.text) if isinstance(value, date) else amounts_in(e.text))
            if present:
                found.append(e.source_id)
                break
    return tuple(dict.fromkeys(found))


def validate_claims(text: str, sources: EvidenceSet, pages: tuple[Evidence, ...] = (),
                    library: Library | None = None,
                    aliases: dict[str, int] | None = None, as_of: str | None = None,
                    case_file: CaseFile | None = None) -> list[ClaimResult]:
    """Validate explicit references and exact values; return UNKNOWN for semantic claims not decidable here.
    `case_file` answers for a case value no page cited and no passage of the run holds (rfc/044)."""
    results: list[ClaimResult] = []
    case_pages = tuple(p for p in pages if p.origin == Origin.CASE_DOCUMENT)
    case_basis = _ValueIndex.of(sources.case_text)
    legal_basis = _ValueIndex.of(sources.legal_text)
    said = sources.text(Origin.REQUEST)
    aliases_by_name = {name.casefold(): number for name, number in (aliases or {}).items()}
    for claim in claim_sentences(text):
        origin = classify_claim(claim, library)
        cited: list[Evidence] = []
        problem: str = ""
        for ref in DOCUMENT_REFERENCE.finditer(claim):
            matching = [p for p in pages if p.name.casefold() == ref[1].casefold()]
            if not matching:
                problem = f"documento {ref[1]} non trovato"
                break
            cited.extend(matching)
        for ref in _PAGE.finditer(claim):
            first, last = int(ref[2]), int(ref[3] or ref[2])
            name = ref[1].strip()
            production = production_number(name)
            matching = [p for p in pages if p.page is not None and first <= p.page <= last and
                        (p.name.casefold() == name.casefold() or
                         p.document == aliases_by_name.get(name.casefold()) or
                         (production is not None and p.document == production and p.origin == Origin.CASE_DOCUMENT))]
            if first < 1 or last < first or len({p.page for p in matching}) != last - first + 1:
                problem = f"pagina [{ref[1]}, p. {ref[2]}] non trovata"
                break
            cited.extend(matching)
        if not problem:
            for ref in _DOC.finditer(claim):
                number = int(ref[1])
                doc_pages = [p for p in case_pages if p.document == number]
                if not doc_pages:
                    problem = f"doc. {number} non presente tra gli allegati producibili"
                    break
                cited.extend(doc_pages)
        if problem:
            results.append(ClaimResult(claim, origin, ClaimStatus.UNSUPPORTED, problem))
            continue

        clean = _DOC.sub("", DOCUMENT_REFERENCE.sub("", _PAGE.sub("", claim)))
        legal_articles = []
        legal_references = []
        if library is not None and library.available:
            legal_references = library.citations(clean)
            for citation in legal_references:
                article = library.article(citation.act, citation.num, as_of)
                if as_of and article is None:
                    from .legal.temporal import unavailable_statement
                    acknowledgement = unavailable_statement(citation.act, citation.num, as_of)
                    if claim.strip().rstrip('.') == acknowledgement.rstrip('.'):
                        break
                    problem = (f"versione storica non verificata: {citation.text}. "
                               f"Non attribuirle contenuti. Puoi rispondere esattamente: {acknowledgement}")
                    break
                if article is None and library.has_act(citation.act) and not library.unknown(citation.act, citation.num):
                    problem = f"{citation.text} non presente nella Library"
                    break
                if article is not None:
                    legal_articles.append(article)
        if problem:
            results.append(ClaimResult(claim, origin, ClaimStatus.UNSUPPORTED, problem))
            continue

        if as_of and library is not None and not legal_articles and library.citations(clean):
            results.append(ClaimResult(claim, origin, ClaimStatus.UNKNOWN, "lacuna temporale dichiarata"))
            continue

        claim_legal = _ValueIndex.of("\n".join(a.text for a in legal_articles)) if legal_articles else legal_basis
        checked_values = clean
        if legal_articles:
            from .legal.library import act_date_spans
            from .legal.temporal import version_dates
            try:
                markers = version_dates(clean)
                if any(stamp != as_of for _, _, stamp in markers):
                    raise ValueError('data di vigenza diversa dalla versione verificata')
                identity_dates = act_date_spans(clean, legal_references, legal_articles)
            except ValueError as exc:
                results.append(ClaimResult(claim, origin, ClaimStatus.UNSUPPORTED, str(exc)))
                continue
            # Only verified metadata spans are excluded; deadlines elsewhere still require an operative source.
            metadata_spans = sorted({(start, end) for start, end, _ in markers} | set(identity_dates), reverse=True)
            for start, end in metadata_spans:
                checked_values = checked_values[:start] + ' ' * (end - start) + checked_values[end:]
        conditional_unknown = False
        calculated = False
        if cited:
            basis = _ValueIndex.of("\n".join(p.text for p in cited))
            quoted = literal_quotes(clean)
            if any(not quote_found(q, basis.text) for q in quoted):
                problem = "citazione testuale non trovata nella pagina indicata"
            else:
                missing = _values_missing(_QUOTE.sub("", checked_values), basis, claim_legal, origin, computed=True)
                if missing:
                    problem = f"dato non presente nella fonte citata: {', '.join(missing[:3])}"
        elif origin == Origin.CASE_DOCUMENT:
            basis = case_basis
            if _CALCULATED_VALUE.search(clean):
                totals = arithmetic_totals(case_basis.amounts)
                basis = replace(case_basis, amounts=case_basis.amounts | totals)
                calculated = any(not near_any(a, case_basis.amounts) for a in amounts_in(clean))
            missing = _values_missing(checked_values, basis, claim_legal, origin, case_file=case_file)
            if missing:
                problem = f"dato del caso senza riscontro: {', '.join(missing[:3])}"
        elif origin == Origin.LEGAL_AUTHORITY:
            # The lawyer's own words quoted beside an article ("la tesi «…» non trova riscontro nell'art. 43") are
            # theirs, not a quotation of the article.
            quoted = [q for q in literal_quotes(clean) if not quote_found(q, said)]
            if quoted and any(not quote_found(q, claim_legal.text) for q in quoted):
                problem = "citazione testuale non trovata nella norma indicata"
            else:
                missing = _values_missing(_QUOTE.sub("", checked_values), case_basis, claim_legal, origin, computed=True,
                                          case_file=case_file)
                conditional = {show_amount(amount) for start, _, amount in amount_spans(clean)
                               if _CONDITION_VALUE.search(clean[max(0, start - 40):start])}
                if missing and all(value in conditional for value in missing):
                    conditional_unknown = True
                    missing = []
            if not problem and missing:
                problem = f"dato normativo non presente nella fonte: {', '.join(missing[:3])}"

        if problem:
            status = ClaimStatus.UNKNOWN if any(p.uncertain for p in cited) else ClaimStatus.UNSUPPORTED
            results.append(ClaimResult(claim, origin, status, problem,
                                       tuple(p.source_id for p in cited)))
        elif conditional_unknown:
            results.append(ClaimResult(claim, origin, ClaimStatus.UNKNOWN,
                                       "valore condizionale non dimostrato dal solo riscontro letterale"))
        elif calculated:
            refs = tuple(e.source_id for e in sources.items if e.origin in (
                Origin.REQUEST, Origin.OPEN_DOCUMENT, Origin.CASE_DOCUMENT) and amounts_in(e.text))
            results.append(ClaimResult(claim, Origin.INFERENCE, ClaimStatus.INFERENCE,
                                       "risultato aritmetico compatibile con gli importi dati; non citazione letterale", refs))
        elif cited or legal_articles or (origin in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)
                                      and (amounts_in(clean) or dates_in(clean))):
            refs = tuple(p.source_id for p in cited)
            if not refs and legal_articles:
                from .legal.evidence import article_evidence
                refs = tuple(e.source_id for a in legal_articles
                             if (e := article_evidence(library, a.act, a.num, as_of)))
            if not refs:
                refs = _source_ids(clean, origin, sources)
            results.append(ClaimResult(claim, origin, ClaimStatus.TRACEABLE,
                                       source_ids=refs))
        else:
            status = ClaimStatus.INFERENCE if origin == Origin.INFERENCE else ClaimStatus.UNKNOWN
            results.append(ClaimResult(claim, origin, status))
    return results


def problems_note(results: list[ClaimResult]) -> str | None:
    problems = [f"{r.reason} (affermazione: {r.claim})" for r in results if r.status == ClaimStatus.UNSUPPORTED]
    if not problems:
        return None
    return "Provenienza delle affermazioni: " + "; ".join(dict.fromkeys(problems[:3])) + ". Correggi solo questi punti."
