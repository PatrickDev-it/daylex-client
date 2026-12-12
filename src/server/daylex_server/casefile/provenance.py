"""High-precision checks on claims made from typed sources (evidence.py).

The model may reason freely. This module only rejects a claim when a cited page is absent or an exact
date, amount, identifier or quotation contradicts the evidence it names. Semantic paraphrases remain unknown.
"""

from __future__ import annotations

import json
import re
import threading
from collections.abc import Callable, Collection, Sequence
from dataclasses import dataclass, replace
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING

from ..kit.amounts import (
    amount_spans,
    amounts_in,
    arithmetic_totals,
    derivable,
    figures_in,
    named_multiples,
    near_any,
    show_amount,
    shown_products,
)
from ..kit.dates import DATE, dates_in, parse_date, show_date
from ..kit.evidence import Evidence, EvidenceSet, Origin
from ..kit.identifiers import IDENTIFIERS
from ..kit.textmatch import quote_found, sentences, words
from ..legal.evidence import article_evidence
from ..legal.terms import counted_dates, counted_ends, shown_deadlines

if TYPE_CHECKING:
    from ..legal.library import Library


# A norm is cited by its article: a source key names a document of the request, never the norm it carries.
NO_SOURCE_KEY = "nessun documento di questa richiesta: una norma si cita con il suo articolo, senza pagina"
_PAGE = re.compile(r"\[([^\[\]\n]{1,256}?),\s*(?:pp?\.|pag(?:ina|ine)?\.?)\s*"
                   r"(\d{1,5})(?:\s*[-–]\s*(\d{1,5}))?\s*\]", re.IGNORECASE)
PAGE_REFERENCE = _PAGE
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
_DEFINED_TERM = re.compile(r"(?i)\b(?:di\s+seguito|in\s+seguito|d['’]ora\s+in\s+(?:poi|avanti)|in\s+prosieguo|breviter|"
                           r"denominat\w*|per\s+brevità)\b[\s,:]*(?:anche\s+)?(?:solo\s+)?$")
# A sentence that names references talks about them and cites none: "i riferimenti (art. 1218 c.c., doc. 4) restano
# senza segni" (ti-lean-train31 01-12: 90 replies sent back for an attachment doc. 4, the note's own reference).
_NAMES_REFERENCES = re.compile(r"(?i)\b(?:riferiment[oi]|richiam[oi]|rinvi[oi]?|menzion[ei])\b")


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
# An abbreviation's own dot closes it: a \b after "art." would ask for a word right after the dot.
_LAW_WORDS = re.compile(
    r"(?i)\b(?:artt?\.|D\.?Lgs\.?|D\.?P\.?R\.?|(?:contribut\w*|scaglion\w*|aliquot\w*|sogli\w*|norm\w*|"
    r"legge|codice|articol\w*|preved\w*|stabilisc\w*)\b)"
)
_INFERENCE = re.compile(r"(?i)\b(?:si\s+può\s+sostenere|potrebbe|si\s+può\s+desumere|a\s+nostro\s+avviso)\b")
_CONDITION_VALUE = re.compile(r"(?i)\b(?:valore|scaglione|soglia)\s+(?:di|pari\s+a)\s*$")
# The words of an amount the sentence computes from others: a total, a difference, and a change between two of them
# («aumento di 3.600,00 €», «3.600,00 € in più»), which is their difference by another name.
_CALCULATED_VALUE = re.compile(r"(?i)\b(?:residu[oa]|saldo|differenza|totale|complessiv[oa]|somm[ae]|aument\w*|"
                               r"increment\w*|riduzion[ei]|riduc\w*|ridott\w*|diminu\w*|in\s+più|in\s+meno)(?!\w)")
_NEGATED_VERB = re.compile(r"(?i)\bnon\s+(?=(?:è|sono|risulta|risultano|ha|hanno)\b)")


_SUMMED = 4  # the most amounts whose sum a refusal counts for the 9B


_TIMES = range(2, 13)  # how many times an amount of the case a figure may be for the way out to name the operation


def _shown_times(missing: list[str], given: Collection[int]) -> str:
    """The way out for a figure that is a whole number of times an amount of the case: the operation, written here
    for the sentence to carry (shown_products). «(tre canoni mensili, euro 5.400,00)», of a fee of 1.800,00, came back
    three times unchanged, and the run stuck after a minute with no parere (task_bench parere_recesso, rfc/115)."""
    for item in missing:
        for cents in amounts_in(item):
            for base in sorted(given, reverse=True):
                if base > 0 and cents % base == 0 and cents // base in _TIMES:
                    return (f" (se {item} è {cents // base} volte {show_amount(base)}, scrivi l'operazione nella "
                            f"stessa frase: «{show_amount(cents)} ({cents // base} × {show_amount(base)})»)")
    return ""


_ENDS = 3  # the most ends of a term a refusal counts for the 9B


def _shown_term(missing: list[str], claim: str, given: Collection[date]) -> str:
    """The way out for a day the sentence may have counted wrong from a date of the case: the count, made here
    (terms.counted_ends). A refusal cannot make the 9B count right."""
    ends = counted_ends(claim, given)[:_ENDS] if any(dates_in(item) for item in missing) else []
    return (f" (sul calendario {'; '.join(ends)}: se la data è la fine di quel termine, scrivi quel giorno)"
            if ends else "")


def _shown_sum(missing: list[str], listed: set[int], total: bool = False) -> str:
    """The way out for a total the text asserts of amounts it lists elsewhere: the sum, written here with its
    addends for the sentence to carry. Told only «dato del caso senza riscontro: 6.100,00 €» of the two invoices
    its diffida listed, the 9B sent the same sentence back until the run stuck, and no diffida was written
    (task_bench diffida_fatture, rfc/115). The operation stays shown: a sum of the wrong two reads as one.
    A `total` that is the sum of none is a miscount, which no refusal mends: the server counts, and the 9B is
    given what the amounts its text lists come to («la somma di euro 5.100,00» under a table of 2.440,00 € and
    3.660,00 € came back four times unchanged, same case)."""
    base = sorted(listed)
    for item in missing:
        for cents in amounts_in(item):
            pairs = [(a, b) for i, a in enumerate(base) for b in base[i + 1:]]
            addends = next((pair for pair in pairs if near_any(sum(pair), {cents})),
                           tuple(base) if len(base) > 2 and near_any(sum(base), {cents}) else ())
            if addends:
                shown = " + ".join(show_amount(a) for a in addends)
                return (f" ({item} è la somma di importi che il testo riporta: scrivi gli addendi nella stessa frase, "
                        f"«{shown} = {show_amount(cents)}»)")
    # Not the parts of an amount the text lists too: a taxable amount and its VAT beside the invoice's total.
    whole = [a for a in base if not any(b != a and near_any(a + b, base) for b in base)]
    item = next((item for item in missing if amounts_in(item)), "")
    if not (total and item and 2 <= len(whole) <= _SUMMED):
        return ""
    shown = " + ".join(show_amount(a) for a in whole)
    return (f" ({item} non è la somma di importi che il testo riporta. Quelli che riporta fanno {shown} = "
            f"{show_amount(sum(whole))}: se il totale è questo, scrivilo così, con i suoi addendi)")


def claim_sentences(text: str) -> list[str]:
    """Keep `[file.pdf, p. N]` intact while using the project's sentence splitter."""
    refs: list[str] = []

    def protect(match: re.Match[str]) -> str:
        refs.append(match[0])
        return f"REFSRC{len(refs) - 1}TOKEN"

    protected = _PAGE.sub(protect, _QUOTE.sub(protect, text))
    return [re.sub(r"REFSRC(\d+)TOKEN", lambda m: refs[int(m[1])], sentence)
            for sentence in sentences(protected)]


def _cites_norm(text: str, library: Library | None) -> bool:
    """Whether the text cites a norm: an article the library reads, or without the library any word of the law."""
    if library is not None and library.available:
        return bool(library.citations(text))
    return _LAW_WORDS.search(text) is not None


def _only_cites(quote: str, library: Library | None) -> bool:
    """Whether a quote is nothing but references to norms: «(art. 1218 c.c.)» names its norm and quotes none of its
    words."""
    if library is None or not library.available:
        return False
    rest = quote
    for citation in library.citations(quote):
        rest = rest.replace(citation.text, " ")
    return rest != quote and not words(rest)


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
    TRACEABLE = "traceable"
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
        amounts = figures_in(text)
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
                self._values = _ValueIndex(text, frozenset(figures_in(text)), frozenset(), frozenset(dates_in(text)))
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
            present = value in (dates_in(e.text) if isinstance(value, date) else figures_in(e.text))
            if present:
                found.append(e.source_id)
                break
    return tuple(dict.fromkeys(found))


# A page a document of the request does not have, which loads nothing to check: told that the reference named no
# document, the 9B cited the contract's art. 17 as «p. 17» again until the run stuck; the article was on page 6
# (task_bench domanda_contratto_lungo, rfc/115).
_NO_PAGE = "pagina [{}, p. {}] non trovata: p. N è la pagina del documento su cui si trova il passo, non un articolo"
_QUOTE_SHOWN = 80


def _held_elsewhere(values: list[str], pages: tuple[Evidence, ...]) -> str:
    """Where the case's pages hold the values a claim gave the wrong page, as the refusal says it: «(25/03/2026 è in
    [relata.txt, p. 1]: …)». Told only that the date of the notification was not on the decree it cited, the 9B cited
    the decree again until the run gave up; told where it was, it cited the relata alone for a sentence that held the
    decree's date too (task_bench verifica_notifica, rfc/115)."""
    nothing = _ValueIndex.of("")
    indexed = [(page, _ValueIndex.of(page.text)) for page in pages if page.page is not None]
    found = [f"{value} è in [{page.name}, p. {page.page}]" for value in values for page, index in indexed
             if not _values_missing(value, index, nothing, Origin.CASE_DOCUMENT)]
    return f" ({'; '.join(found[:3])}: aggiungi quel riferimento accanto al dato e tieni gli altri)" if found else ""


def validate_claims(text: str, sources: EvidenceSet, pages: tuple[Evidence, ...] = (),
                    library: Library | None = None,
                    aliases: dict[str, int] | None = None, as_of: str | None = None,
                    case_file: CaseFile | None = None, own: Sequence[str] = (), left: str = "") -> list[ClaimResult]:
    """Validate explicit references and exact values; return UNKNOWN for semantic claims not decidable here.
    `case_file` answers for a case value no page cited and no passage of the run holds (rfc/044). `own` is what the
    run's documents hold of the run: their titles and the text its calls wrote. A quote of it names or shows the
    document and quotes no source: «Si rimanda all'Art. 5 per quanto riguarda il collaudo.», the sentence the run had
    added, was read as the words of art. 5 (long_chat, phase A 28-11, Gemma 4 12B with Spark-X2.5-4B). `left` is the
    open document as the run left it, whose words a quote can run across a change the run made."""
    results: list[ClaimResult] = []
    case_pages = tuple(p for p in pages if p.origin == Origin.CASE_DOCUMENT)
    case_basis = _ValueIndex.of(sources.case_text)
    legal_basis = _ValueIndex.of(sources.legal_text)
    said = sources.text(Origin.REQUEST)
    kept = sources.text(Origin.OPEN_DOCUMENT)
    kept_docs = {int(m[1]) for m in _DOC.finditer(kept)}
    owned = "\n".join(own)
    aliases_by_name = {name.casefold(): number for name, number in (aliases or {}).items()}
    # The case's amounts the text lists (a table's rows, an itemised list): the total of the ones it lists is shown
    # arithmetic, whichever of the case's figures they are (task_bench estrazione_fatture, rfc/115: «Totale da
    # pagare: 5.130,00 €» under the three unpaid invoices of five was refused until the run gave up).
    listed = {a for a in amounts_in(text) if near_any(a, case_basis.amounts)}
    # A product the text writes out once is shown for its other sentences too: after «euro 5.400,00 (3 × 1.800,00)»,
    # the two sentences that named «il corrispettivo di euro 5.400,00» again went back seven times, until the run
    # stuck after 130 s with no parere (task_bench parere_recesso, rfc/115).
    products = shown_products(text, case_basis.amounts)
    claims = claim_sentences(text)
    # So is the day a term ends, once a sentence has counted it from a date of the case: after «nel termine di 70
    # giorni prima dell'udienza del 15/04/2026», «il termine scade il 04/02/2026 [atto, p. 1]» and «Scadenza:
    # costituzione entro il 04/02/2026» went back twice each, the analysis ended in part and the lawyer read the note
    # of a third task (task_bench analisi_e_riassunto, rfc/115). So is every day the server's own block counted.
    given = case_basis.dates.union(*(dates_in(p.text) for p in case_pages))
    counted = counted_dates(sources.legal_text).union(*(shown_deadlines(claim, given) for claim in claims))
    for claim in claims:
        origin = classify_claim(claim, library)
        # A sentence that counts a term from a date of the case to a day no source gives is a claim on the case,
        # whatever its words: «… decorreva dalla pronuncia (12/01/2026) e scadeva 60 giorni dopo, il 11/04/2026»
        # named no page, norm or word of the case, was not read, and the lawyer was told that a decree served late
        # was served in time (task_bench verifica_notifica, rfc/115).
        if origin in (Origin.UNKNOWN, Origin.INFERENCE) and counted_ends(claim, given):
            origin = Origin.CASE_DOCUMENT
        names = _NAMES_REFERENCES.search(_QUOTE.sub(" ", claim)) is not None
        quoted_at = [m.span() for m in _QUOTE.finditer(claim)]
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
            named = [p for p in pages if p.name.casefold() == name.casefold() or
                     p.document == aliases_by_name.get(name.casefold()) or
                     (production is not None and p.document == production and p.origin == Origin.CASE_DOCUMENT)]
            matching = [p for p in named if p.page is not None and first <= p.page <= last]
            if not named and name.casefold() not in aliases_by_name:
                problem = f"il riferimento [{ref[1]}, p. {ref[2]}] non indica {NO_SOURCE_KEY}"
                break
            if first < 1 or last < first or len({p.page for p in matching}) != last - first + 1:
                problem = _NO_PAGE.format(ref[1], ref[2])
                break
            cited.extend(matching)
        if not problem:
            for ref in _DOC.finditer(claim):
                number = int(ref[1])
                doc_pages = [p for p in case_pages if p.document == number]
                # A sentence the open document already writes is its reference, kept and not made by the run: a block
                # rewritten to mark a note was sent back for its «(doc. 4)» until four runs failed (q8_hard appunti).
                # So is one of its references a sentence names or quotes.
                mentioned = number in kept_docs and (names or any(s <= ref.start() < e for s, e in quoted_at))
                if not doc_pages and not quote_found(claim, kept) and not mentioned:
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
                    from ..legal.temporal import unavailable_statement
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
            from ..legal.library import act_date_spans
            from ..legal.temporal import version_dates
            try:
                markers = version_dates(clean)
                # The version the server verified: the one asked for, else the one each cited article is indexed at.
                verified = {as_of} if as_of else {a.vigenza[:10] for a in legal_articles
                                                  if re.match(r"\d{4}-\d{2}-\d{2}", a.vigenza or "")}
                if any(stamp not in verified for _, _, stamp in markers):
                    shown = ", ".join(show_date(date.fromisoformat(v)) for v in sorted(verified)) or "nessuna"
                    raise ValueError(f'data di vigenza diversa dalla versione verificata ({shown}): togli la data '
                                     f'dal richiamo della norma o scrivi quella verificata')
                identity_dates = act_date_spans(clean, legal_references, legal_articles)
            except ValueError as exc:
                results.append(ClaimResult(claim, origin, ClaimStatus.UNSUPPORTED, str(exc)))
                continue
            metadata_spans = sorted({(start, end) for start, end, _ in markers} | set(identity_dates), reverse=True)
            for start, end in metadata_spans:
                checked_values = checked_values[:start] + ' ' * (end - start) + checked_values[end:]
        conditional_unknown = False
        calculated = False
        quotes = [q for q in literal_quotes(clean) if not quote_found(q, owned)]
        if cited:
            basis = _ValueIndex.of("\n".join(p.text for p in cited))
            on_page = {a for a in listed if near_any(a, basis.amounts)}
            if _CALCULATED_VALUE.search(clean) and len(on_page) > 1:
                basis = replace(basis, derived=basis.derived | arithmetic_totals(on_page))
            # The day a term the sentence states ends, counted from a date of the page, is shown too.
            basis = replace(basis, dates=basis.dates | shown_deadlines(clean, basis.dates) | counted)
            if absent := next((q for q in quotes if not quote_found(q, basis.text)), None):
                # Which words, and the two ways out: told only that a quote was not on the page, the 9B wrote
                # «restituzioni dei clienti e perdita di commesse» three times over, for the page's «le restituzioni
                # dei clienti e la perdita di commesse», and the analysis ended cut (task_bench analisi_citazione).
                problem = (f"citazione testuale non trovata nella pagina indicata: «{absent[:_QUOTE_SHOWN]}» non è "
                           "scritto così; riporta le parole esatte della pagina oppure togli le virgolette")
            else:
                missing = _values_missing(_QUOTE.sub("", checked_values), basis, claim_legal, origin, computed=True)
                if missing:
                    problem = (f"dato non presente nella fonte citata: {', '.join(missing[:3])}"
                               f"{_held_elsewhere(missing[:3], case_pages)}{_shown_term(missing[:3], clean, given)}")
        elif origin == Origin.CASE_DOCUMENT:
            basis = replace(case_basis, dates=case_basis.dates | counted)
            calculation = _CALCULATED_VALUE.search(clean)
            # A sum or difference of given amounts the sentence itself states is shown, not asserted (run_evals
            # crea_diffida, phase A 28-11 p1-9b: «€ 18.450,00 …, risultante dalla somma delle fatture … da € 8.200,00
            # e … da € 10.250,00» refused seven times, until the run ran out of steps with no diffida written). So is
            # a product (task_bench parere_recesso, rfc/115: «un corrispettivo di euro 5.400,00 (3 × 1.800,00)»
            # refused five times, and the parere then written with «[importo]» for the figure).
            stated = {a for a in amounts_in(clean) if near_any(a, case_basis.amounts)}
            totals = named_multiples(clean, case_basis.amounts) | products | (
                arithmetic_totals(case_basis.amounts) | arithmetic_totals(listed) if calculation else set()) | (
                arithmetic_totals(stated) if len(stated) > 1 else set())
            if calculation or totals:
                basis = replace(basis, amounts=case_basis.amounts | totals)
                calculated = any(not near_any(a, case_basis.amounts) for a in amounts_in(clean))
            missing = _values_missing(checked_values, basis, claim_legal, origin, case_file=case_file)
            if missing:
                way = (_shown_sum(missing[:3], listed, calculation is not None)
                       or _shown_times(missing[:3], case_basis.amounts) or _shown_term(missing[:3], clean, given))
                problem = f"dato del caso senza riscontro: {', '.join(missing[:3])}{way}"
        elif origin == Origin.LEGAL_AUTHORITY:
            # A sentence that cites no norm outside its quotes, or names the ones it cites as references, attributes
            # none to its quotes: what of them the open document writes, as opened or as the run left it, is its
            # words. «(art. 1218 c.c.)», the reference a block keeps unmarked, went back as words art. 1218 does not
            # hold until the run stuck (ti-lean-train 01-12, appunti); so did art. 15 quoted across the word the run
            # had changed in it (ti-lean-train31, articolo). A quote that is only a reference names its norm.
            unattributed = names or not _cites_norm(_QUOTE.sub(" ", clean), library)
            quoted = [q for q in quotes if not quote_found(q, said) and not _only_cites(q, library)
                      and not (unattributed and (quote_found(q, kept) or quote_found(q, left)))]
            if quoted and any(not quote_found(q, claim_legal.text) for q in quoted):
                problem = "citazione testuale non trovata nella norma indicata"
            else:
                # A day the text counted from a date of the case is no datum of the norm: it holds here as it does
                # beside a page («… oltre il termine di 60 giorni dal 12/01/2026, scaduto il 13/03/2026 (art. 644)»).
                missing = _values_missing(_QUOTE.sub("", checked_values),
                                          replace(case_basis, dates=case_basis.dates | counted),
                                          replace(claim_legal, dates=claim_legal.dates | counted), origin,
                                          computed=True, case_file=case_file)
                conditional = {show_amount(amount) for start, _, amount in amount_spans(clean)
                               if _CONDITION_VALUE.search(clean[max(0, start - 40):start])}
                if missing and all(value in conditional for value in missing):
                    conditional_unknown = True
                    missing = []
            if not problem and missing:
                # What to do, too: told only that, the 9B sent the same sentence back four times (task_bench
                # diffida_fatture, rfc/115).
                problem = (f"dato normativo non presente nella fonte: {', '.join(missing[:3])} (non è nella norma "
                           "citata né negli atti del caso: scrivi il dato che la fonte riporta oppure toglilo)"
                           f"{_shown_term(missing[:3], clean, given)}")

        if problem:
            status = ClaimStatus.UNKNOWN if any(p.uncertain for p in cited) else ClaimStatus.UNSUPPORTED
            results.append(ClaimResult(claim, origin, status, problem,
                                       tuple(p.source_id for p in cited)))
        elif conditional_unknown:
            results.append(ClaimResult(claim, origin, ClaimStatus.UNKNOWN,
                                       "valore condizionale non dimostrato dal solo riscontro letterale"))
        elif calculated:
            refs = tuple(e.source_id for e in sources.items if e.origin in (
                Origin.REQUEST, Origin.OPEN_DOCUMENT, Origin.CASE_DOCUMENT) and figures_in(e.text))
            results.append(ClaimResult(claim, Origin.INFERENCE, ClaimStatus.INFERENCE,
                                       "risultato aritmetico compatibile con gli importi dati; non citazione letterale", refs))
        elif cited or legal_articles or (origin in (Origin.CASE_DOCUMENT, Origin.LEGAL_AUTHORITY)
                                      and (amounts_in(clean) or dates_in(clean))):
            refs = tuple(p.source_id for p in cited)
            if not refs and legal_articles:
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
