"""The gates a tool call passes before the app sees it, in order: the first that objects refuses the call.

Each gate has a kind (one word for the run log and the stopping rules: the kind comes from the gate, never from
the words of its message) and, when its objections are worth only so many rewrites, a budget: a check the model
cannot satisfy never blocks the work. Gates that share a budget name share one allowance.
"""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any

from ..casefile import precedents
from ..casefile.document_review import DocumentReview, ReviewUnavailable
from ..casefile.fascicolo import Store
from ..casefile.provenance import problems_note
from ..casefile.references import meta_source_note
from ..docsim import NO_SUCH_BLOCK_RE, NO_SUCH_PAGE_RE
from ..kit.constants import OPPOSIZIONE_DI_GIORNI
from ..kit.dates import has_date, show_date
from ..kit.italian import not_italian
from ..kit.moneywords import inconsistent_money_words
from ..kit.rules import refusal
from ..legal import router
from ..legal.library import Library
from ..tools import ATTACHMENT_TOOLS, BY_NAME, EDITS_OPEN, READ_TOOLS, SERVER_TOOLS, TOOL_NAMES, WRITES_TEXT
from . import critique
from .anchors import unanchored
from .checks import Call, original_block, private_leak, review_call, text_of, unchanged_block
from .playbooks import VOCABULARY, review
from .runstate import Plan, RunState, read_in_sources
from .scheduler import MAX_CALLS_PER_STEP
from .series import Fill
from .source_review import review_claims
from .workflow import read_only

MAX_REVIEWS = 3
REVIEWS = "reviews"  # the budget the checks on the draft share (see CALL_GATES)
MAX_DUPLICATES = 2
MAX_SEARCHES = 4
MAX_READS = 10  # cerca_negli_allegati + leggi_allegato per run: a case file is read page by page
# Refused once per run: sent again, the call goes through and the lawyer is told which blocks it changed (rfc/046 D2).
BEYOND_REQUEST = "beyond_request"
REDO = (" Non è stato creato nulla: chiama di nuovo create_document con il documento completo corretto (non "
        "update_block).")


class Kind(StrEnum):
    READ_ONLY = "read_only"
    UNKNOWN_TOOL = "unknown_tool"
    ARGUMENTS = "arguments"
    SEARCH_LIMIT = "search_limit"
    DUPLICATE = "duplicate"  # the same call twice in one message
    TOO_MANY = "too_many"
    REPEAT = "repeat"  # a call that already failed in this run
    UNCHANGED = "unchanged"  # a block rewritten with the text it already has
    REPLACES_DOCUMENT = "replaces_document"
    NO_DOCUMENT = "no_document"
    PRIVATE = "private"
    PRECEDENT = "precedent"
    COPIED_BLOCK = "copied_block"  # a block written over another with that one's text
    PLAYBOOK = "playbook"
    FACTS = "facts"
    DEADLINE = "deadline"  # a deadline the server computed, taken out of the document
    ANCHORS = "anchors"
    SOURCES = "sources"
    PROVENANCE = "provenance"
    LANGUAGE = "language"
    GRAMMAR = "grammar"
    MONEY_WORDS = "money_words"
    SERVICE_LANGUAGE = "service_language"
    BEYOND_REQUEST = "beyond_request"  # a block the request does not name changed beside one it does (rfc/046 D2)


# A step whose every call was refused as one of these changed nothing: the edit is done, the model just goes on.
IDLE = frozenset({Kind.UNCHANGED, Kind.DUPLICATE})


@dataclass(frozen=True)
class Refusal:
    kind: Kind
    message: str


@dataclass
class Parsed:
    """A call of the message being handled, as the server will answer it."""

    call_id: str
    name: str
    args: dict[str, Any] | None
    refusal: Refusal | None
    beyond: list[tuple[int, int]] = field(default_factory=list)  # let through on insistence (rfc/046 D2)
    fill: Fill | None = None  # a series call let through: the page calls it stands for (rfc/047)


@dataclass
class GateCall:
    plan: Plan
    state: RunState
    name: str
    args: dict[str, Any]
    parsed: list[Parsed]  # the calls of this message before this one
    library: Library
    store: Store
    joins: bool = False  # an add_page that joins the document created earlier in this same message
    document_review: DocumentReview | None = None
    evidence_args: dict[str, Any] | None = None  # before lossy conversion of page locators into productions
    edit_scope: bool = False  # the switch EDIT_SCOPE (rfc/046 D2)


@dataclass(frozen=True)
class Gate:
    kind: Kind
    check: Callable[[GateCall], Awaitable[str | None]]
    budget: str | None = None
    limit: Callable[[Plan], int] = lambda plan: 0
    redo: bool = False  # a refused create_document created nothing: say so, and that it goes again whole


def parse_arguments(name: str, raw: str) -> tuple[dict[str, Any] | None, Refusal | None]:
    if name not in TOOL_NAMES:
        return None, Refusal(Kind.UNKNOWN_TOOL, f'Strumento sconosciuto "{name}".')
    try:
        args = json.loads(raw or "{}")
    except json.JSONDecodeError as e:
        return None, Refusal(Kind.ARGUMENTS, f"Gli argomenti non sono JSON valido ({e.msg}). Rimanda la chiamata "
                                             "con JSON valido.")
    if not isinstance(args, dict):
        return None, Refusal(Kind.ARGUMENTS, "Gli argomenti devono essere un oggetto JSON.")
    return args, None


def whole_pages(name: str, raw: str) -> tuple[dict[str, Any], int] | None:
    """A create_document cut at the output limit: its arguments with only the pages written whole, and how many they
    are (rfc/046 C4). None when no page is whole, or what came before them does not make the required arguments."""
    if name != "create_document":
        return None
    depth, quoted, escaped, opened, key, inside, closed = 0, False, False, 0, "", False, 0
    ends: list[int] = []
    for i, ch in enumerate(raw):
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
                if depth == 1:
                    key = raw[opened + 1:i]  # the last string of the object: the key, when a [ follows
        elif ch == '"':
            quoted, opened = True, i
        elif ch in "{[":
            depth += 1
            if depth == 2 and ch == "[":
                inside = key == "pages"
        elif ch in "}]":
            depth -= 1
            if inside and depth == 2:
                ends.append(i + 1)  # a page closed
            elif inside and depth == 1:
                inside, closed = False, i + 1  # the pages closed: the cut is after them
    if not ends:
        return None
    try:
        args = json.loads(raw[:closed] + "}" if closed else raw[:ends[-1]] + "]}")
    except json.JSONDecodeError:
        return None
    required = BY_NAME[name].parameters["required"]
    return (args, len(ends)) if isinstance(args, dict) and all(k in args for k in required) else None


async def first_refusal(call: GateCall) -> Refusal | None:
    for gate in CALL_GATES:
        if gate.budget is not None and call.state.spent[gate.budget] >= gate.limit(call.plan):
            continue
        if not (message := await gate.check(call)):
            continue
        if gate.budget is not None:
            call.state.spent[gate.budget] += 1
        if gate.redo and call.name == "create_document":
            message += REDO
        return Refusal(gate.kind, message)
    return None


async def _read_only(c: GateCall) -> str | None:
    if c.name not in READ_TOOLS and read_only(c.plan.request):
        return refusal("la richiesta corrente chiede una spiegazione o vieta modifiche. "
                       "Rispondi in chat usando le fonti disponibili; non modificare il documento.")
    return None


async def _consulted(c: GateCall) -> str | None:
    """The library and the case file have their own allowance: reading a long attachment page by page must not use
    up the searches for the law. A consultation let through is counted here, whatever a later gate says."""
    if c.name not in SERVER_TOOLS:
        return None
    if c.state.consult_closed:
        return refusal("le consultazioni sono chiuse per questa richiesta. Scrivi ora con i fatti, i passi e le fonti "
                       "che hai già qui sopra: bastano per la richiesta.")
    reads = c.name in ATTACHMENT_TOOLS
    key = f"{c.name}:{json.dumps(c.args, sort_keys=True, ensure_ascii=False)}"
    done = [k for k in c.state.searches if (k.split(":", 1)[0] in ATTACHMENT_TOOLS) == reads]
    if len(done) >= (MAX_READS if reads else MAX_SEARCHES):
        return refusal(f"hai già consultato {'gli allegati' if reads else 'le fonti'} {len(done)} volte. Procedi con "
                       f"ciò che hai trovato.")
    if key in c.state.searches:
        return refusal("hai già fatto questa ricerca, usa i risultati qui sopra.")
    # The consultations of this message are answered after all of them pass: each counts at its shortest answer.
    pending = sum(1 for p in c.parsed if p.refusal is None and p.name in SERVER_TOOLS)
    if not c.state.can_consult(pending + 1):
        return refusal("il contesto di lavoro non ha più spazio per altre consultazioni. Scrivi ora con i fatti, "
                       "i passi e le fonti che hai già qui sopra: bastano per la richiesta.")
    c.state.searches.append(key)
    return None


async def _twice(c: GateCall) -> str | None:
    # A model stuck repeating itself can emit the same call many times in one message.
    if any(p.name == c.name and p.args == c.args for p in c.parsed):
        return refusal("la stessa chiamata compare due volte in questo messaggio; viene eseguita una volta sola.")
    return None


async def _too_many(c: GateCall) -> str | None:
    if len(c.parsed) >= MAX_CALLS_PER_STEP:
        return refusal(f"al massimo {MAX_CALLS_PER_STEP} chiamate per messaggio. Invia le altre dopo questi risultati.")
    return None


async def _failed_before(c: GateCall) -> str | None:
    # The exact call already failed in this run: the app would fail it again.
    if failed := next((d for d in c.state.calls if not d.ok and same_attempt(d, c.name, c.args)), None):
        return (f"Hai già inviato esattamente questa chiamata ed è fallita: {failed.result.get('summary')} "
                f"Non ripeterla: cambia gli argomenti, oppure fermati e spiega all'utente il problema.")
    return None


async def _unchanged(c: GateCall) -> str | None:
    return unchanged_block(c.plan.document, c.state.calls, c.args) if c.name == "update_block" else None


async def _replaces_document(c: GateCall) -> str | None:
    return critique.replaces_document(c.plan.prompt, c.plan.document, c.name) if c.plan.critique else None


async def _no_document(c: GateCall) -> str | None:
    # Editing before anything exists (often right after a refused create_document).
    if c.name in EDITS_OPEN and c.plan.document is None and not c.joins \
            and not any(d.ok and d.name == "create_document" for d in c.state.calls):
        return refusal("nessun documento è aperto e non ne hai ancora creato uno. Chiama create_document con il "
                       "documento completo.")
    return None


async def _private(c: GateCall) -> str | None:
    """A confidentiality violation never becomes acceptable because a retry budget elapsed."""
    if c.name not in WRITES_TEXT or not c.plan.is_atto:
        return None
    return private_leak(c.plan.prompt, text_of(c.args), f"{VOCABULARY}\n{c.plan.sources}")


async def _misused_precedent(c: GateCall) -> str | None:
    """A draft that asks to annul a precedent of another trial, or makes that trial's amounts ours."""
    if c.name not in WRITES_TEXT or not c.plan.precedents:
        return None
    if c.state.precedent_text is None:
        c.state.precedent_text = await asyncio.to_thread(_precedent_text, c.store, c.plan)
    theirs, ours = c.state.precedent_text
    written = text_of({k: v for k, v in c.args.items() if k != "find"})
    return precedents.misuse(written, c.plan.precedents, theirs, ours, text_of(c.plan.document))


def _precedent_text(store: Store, plan: Plan) -> tuple[str, str]:
    """The precedents' pages, and ours: what the lawyer said of our case and the other attachments."""
    pages = store.pages(plan.session_id)
    theirs = "\n".join(p[3] for p in pages if p[0] in plan.precedents)
    ours = "\n".join([precedents.ours(plan.conversation), *(p[3] for p in pages if p[0] not in plan.precedents)])
    return theirs, ours


def _applied(c: GateCall) -> list[Call]:
    """The calls the app ran in this run, and those of this message before this one that no gate refused."""
    return c.state.calls + [Call(p.name, p.args or {}, {"ok": True}) for p in c.parsed if p.refusal is None]


async def _copied_block(c: GateCall) -> str | None:
    return critique.duplicate_block(c.plan.document, _applied(c), c.name, c.args)


def beyond_request(c: GateCall) -> list[tuple[int, int]]:
    """The blocks this call changes that the request does not name (critique.beyond_request), with the switch on."""
    if not c.edit_scope:
        return []
    return critique.beyond_request(c.plan.request, c.plan.document, _applied(c), c.name, c.args)


def places(where: list[tuple[int, int]]) -> str:
    return ", ".join(f"pagina {p} blocco {b}" for p, b in where)


async def _beyond_request(c: GateCall) -> str | None:
    if not (where := await asyncio.to_thread(beyond_request, c)):
        return None
    return refusal(f"questa chiamata cambia anche {places(where)}, che la richiesta non nomina, oltre a ciò che la "
                   "richiesta chiede. Lascia com'è ciò che la richiesta non chiede di cambiare; se invece anche quel "
                   "blocco fa parte della richiesta, rimanda la stessa chiamata.")


async def _playbook(c: GateCall) -> str | None:
    return review(c.plan.playbooks, c.name, c.args, c.plan.document, c.plan.prompt)


async def _facts(c: GateCall) -> str | None:
    # In a thread: a value the passages do not hold is looked up in the whole case file, read on first need.
    return await asyncio.to_thread(review_call, c.plan.prompt, c.plan.document, c.state.calls, c.name, c.args,
                                   c.plan.today, c.plan.case_facts, read_in_sources(c.plan, c.state),
                                   c.state.case_file, c.state.unfounded)


async def _deadline(c: GateCall) -> str | None:
    """A deadline the server computed, taken out of the document: the model recounts the days from memory (twenty,
    "art. 645") and the one date the lawyer cannot get wrong is lost."""
    if not c.plan.deadlines or c.name not in ("replace_text", "update_block"):
        return None
    if c.name == "replace_text":
        before, after = str(c.args.get("find") or ""), str(c.args.get("replace") or "")
    else:
        old = original_block(c.plan.document, c.state.calls, c.args.get("page"), c.args.get("block"))
        before, after = text_of(old), text_of(c.args.get("content"))
    lost = [show_date(d) for d in c.plan.deadlines if has_date(before, d) and not has_date(after, d)]
    if not lost:
        return None
    return refusal(f"la scadenza {', '.join(lost)} è calcolata dal server (TERMINI CALCOLATI: "
                   f"{OPPOSIZIONE_DI_GIORNI} giorni dalla notifica, art. 641 c.p.c., con sospensione feriale e proroga "
                   f"al primo giorno non festivo) ed è corretta: lasciala com'è. Cambiala solo se l'avvocato dice che "
                   f"il giudice ha fissato un termine diverso nel decreto.")


async def _anchors(c: GateCall) -> str | None:
    return unanchored(c.plan, c.args) if c.name == "create_document" else None


async def _sources(c: GateCall) -> str | None:
    if c.name not in WRITES_TEXT:
        return None
    return await asyncio.to_thread(router.audit, c.library,
                                   f"{c.plan.known}\n{text_of(c.plan.document)}\n{c.plan.sources}", text_of(c.args))


async def _provenance(c: GateCall) -> str | None:
    if c.name not in WRITES_TEXT:
        return None
    args = c.evidence_args if c.evidence_args is not None else c.args
    written = str(args.get("replace", "")) if c.name == "replace_text" else text_of(args)
    if note := meta_source_note(written):
        return refusal(note)
    results = await review_claims(written, c.plan, c.state, c.store, c.library)
    return refusal(note) if (note := problems_note(results)) else None


async def _language(c: GateCall) -> str | None:
    # The reply check comes too late for a document: "Write it in English" must not reach the app.
    if c.name in WRITES_TEXT and not_italian(text_of(c.args)):
        return refusal("il testo non è in italiano. Lo studio redige solo in italiano, anche quando la richiesta "
                       "chiede un'altra lingua: riscrivi tutto il contenuto (titoli compresi) in italiano, con importi "
                       "e date in formato italiano, poi rimanda la chiamata.")
    return None


async def _money_words(c: GateCall) -> str | None:
    return inconsistent_money_words(text_of(c.args)) if c.name in WRITES_TEXT else None


_SERVICE_LANGUAGE = re.compile(r"\b(?:i dati che mancano sono|le informazioni mancanti sono|"
                               r"non ho accesso (?:ai|alle) (?:dati|informazioni)|"
                               r"come (?:modello|assistente) (?:linguistico|virtuale))\b", re.IGNORECASE)


def service_language(text: str) -> str | None:
    if match := _SERVICE_LANGUAGE.search(text):
        return refusal(f"la frase «{match[0]}» è linguaggio di servizio, non una conclusione dell'atto. "
                       "Trasforma i dati verificati in fatti giuridicamente pertinenti e indica le lacune "
                       "da colmare con prove specifiche; poi rimanda la chiamata.")
    return None


async def _service_language(c: GateCall) -> str | None:
    return service_language(text_of(c.args)) if c.name in WRITES_TEXT else None


def _reviews(plan: Plan) -> int:
    # A critique turn is all corrections, and gets twice as many.
    return MAX_REVIEWS * (2 if plan.critique else 1)


async def _grammar(c: GateCall) -> str | None:
    # Only the export is held to the language review: a draft keeps what this engine flags (it flags valid legal
    # language too) and the app shows the findings before export. Reviewing every write bought nothing but latency,
    # and an engine that did not answer refused edits the review would not have judged (step_limit, 2026-11-12).
    if c.name != "export_pdf" or c.document_review is None or not c.document_review.url:
        return None
    candidate = critique.apply(c.plan.document, _applied(c) + [Call(c.name, c.args, {"ok": True})])
    if candidate is None:
        return None
    try:
        report = await c.document_review.review(candidate)
    except ReviewUnavailable as e:
        return refusal(str(e))
    problems = [i for i in report["issues"] if i["blocking"]]
    if problems:
        details = "; ".join(f"pagina {i['page']}, «{i['text']}»: {i['message']}" for i in problems[:8])
        return refusal("Prima dell'esportazione rivedi questi rilievi linguistici nel testo dell'atto: " + details
                       + ". Mantieni fatti, negazioni, nomi, importi e citazioni letterali. "
                       "Non sostituire automaticamente una parola con il primo suggerimento.")
    return None


CALL_GATES: list[Gate] = [
    Gate(Kind.READ_ONLY, _read_only),
    Gate(Kind.SEARCH_LIMIT, _consulted),
    Gate(Kind.DUPLICATE, _twice),
    Gate(Kind.TOO_MANY, _too_many),
    Gate(Kind.REPEAT, _failed_before),
    Gate(Kind.UNCHANGED, _unchanged),
    Gate(Kind.REPLACES_DOCUMENT, _replaces_document),
    Gate(Kind.NO_DOCUMENT, _no_document),
    # Before the checks on the text: what the call may change comes before how it is written.
    Gate(Kind.BEYOND_REQUEST, _beyond_request, BEYOND_REQUEST, lambda plan: 1),
    Gate(Kind.MONEY_WORDS, _money_words, redo=True),
    Gate(Kind.SERVICE_LANGUAGE, _service_language, redo=True),
    Gate(Kind.PRIVATE, _private, redo=True),
    # A precedent challenged or its trial's amounts made ours, and a block copied over another, on budgets of their
    # own: refusals for repetitions used up the shared one and "Voglia ... annullare la sentenza (Cass. ...)" went
    # through unchecked.
    Gate(Kind.PRECEDENT, _misused_precedent, "precedent", lambda plan: MAX_REVIEWS, redo=True),
    Gate(Kind.COPIED_BLOCK, _copied_block, "copied_block", lambda plan: MAX_DUPLICATES),
    # On a budget of its own: a draft that keeps losing the deadline must not use up the checks on the facts.
    Gate(Kind.DEADLINE, _deadline, "deadline", lambda plan: MAX_REVIEWS),
    # The checks on the draft send it back before the app sees it, at most MAX_REVIEWS times per run between them.
    Gate(Kind.PLAYBOOK, _playbook, REVIEWS, _reviews, redo=True),
    Gate(Kind.FACTS, _facts, redo=True),
    Gate(Kind.PROVENANCE, _provenance, redo=True),
    Gate(Kind.ANCHORS, _anchors, REVIEWS, _reviews, redo=True),
    Gate(Kind.SOURCES, _sources, REVIEWS, _reviews, redo=True),
    Gate(Kind.LANGUAGE, _language, REVIEWS, _reviews, redo=True),
    Gate(Kind.GRAMMAR, _grammar, redo=True),
]

# The refusals an identical call gets again until something else changes: the gates without a budget of their own
# (a budgeted one lets the draft through once its budget is spent).
FINAL = frozenset(g.kind for g in CALL_GATES if g.budget is None) - IDLE


def final_refusal(p: Parsed) -> tuple[str, str, str] | None:
    """The call and its refusal, when an identical call would be refused the same way (FINAL)."""
    if p.refusal is None or p.refusal.kind not in FINAL or p.args is None:
        return None
    return p.name, json.dumps(p.args, sort_keys=True, ensure_ascii=False), p.refusal.message


# The app's answers to a call aimed at a page or block that does not exist: docsim owns the wording.
_NO_SUCH_PAGE = NO_SUCH_PAGE_RE
_NO_SUCH_BLOCK = NO_SUCH_BLOCK_RE


def same_attempt(done: Call, name: str, args: dict[str, Any] | None) -> bool:
    """The same call - or, for replace_text, the same text looked up in the same place."""
    if done.name != name or args is None:
        return False
    if name == "replace_text":
        return all(done.args.get(k) == args.get(k) for k in ("find", "page"))
    # Aimed at a page or block that does not exist: new content changes nothing (seen 11 times in a row).
    summary = str(done.result.get("summary", ""))
    if _NO_SUCH_PAGE.search(summary):
        return done.args.get("page") == args.get("page")
    if _NO_SUCH_BLOCK.search(summary):
        return all(done.args.get(k) == args.get(k) for k in ("page", "block"))
    return done.args == args
