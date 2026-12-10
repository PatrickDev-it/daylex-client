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
from ..kit.italian import english_draft_requested, not_italian
from ..kit.llm import model_json
from ..kit.moneywords import inconsistent_money_words
from ..kit.rules import refusal
from ..legal import router
from ..legal.library import Library
from ..tools import (
    ATTACHMENT_TOOLS,
    BY_NAME,
    EDITS_OPEN,
    EXPORT_TOOLS,
    MUTATING,
    READ_TOOLS,
    READS_OPEN,
    SERVER_TOOLS,
    TOOL_NAMES,
    WRITES_TEXT,
    offers,
)
from . import critique, inline_notes
from .anchors import unanchored
from .checks import (
    AS_QUOTED,
    Call,
    apply,
    given_verbatim,
    original_block,
    parted,
    private_leak,
    quoted_to_write,
    review_call,
    stale_figures,
    text_of,
    unchanged_block,
)
from .playbooks import VOCABULARY, review
from .retry import UNSETTLED_NOTE, retry_verified, transient_failure, unsettled
from .runstate import Plan, RunState, read_in_sources
from .scheduler import MAX_CALLS_PER_STEP
from .series import Fill
from .source_review import review_claims
from .source_transfer import READ_PENDING, transfer_gap
from .workflow import read_only

MAX_REVIEWS = 3
REVIEWS = "reviews"
MAX_DUPLICATES = 2
MAX_SEARCHES = 4
MAX_READS = 10
BEYOND_REQUEST = "beyond_request"
DROPPED = "dropped"
LOST_GIVEN = "lost_given"
GRAMMAR = "grammar"
MAX_GRAMMAR = 2
VERBATIM = "verbatim"
REDO = (" Non è stato creato nulla: chiama di nuovo create_document con il documento completo corretto (non "
        "update_block).")


NOTHING_OPEN = ("nessun documento è aperto in questa conversazione e non ne hai creato uno: non c'è nulla da leggere né "
                "da esportare. Rispondi in chat, senza strumenti sul documento.")


class Kind(StrEnum):
    READ_ONLY = "read_only"
    FORMAT = "format"
    UNKNOWN_TOOL = "unknown_tool"
    ARGUMENTS = "arguments"
    SEARCH_LIMIT = "search_limit"
    DUPLICATE = "duplicate"
    TOO_MANY = "too_many"
    REPEAT = "repeat"
    UNCHANGED = "unchanged"
    EXPORTED = "exported"
    REPLACES_DOCUMENT = "replaces_document"
    NO_DOCUMENT = "no_document"
    NOTHING_OPEN = "nothing_open"
    PRIVATE = "private"
    PRECEDENT = "precedent"
    COPIED_BLOCK = "copied_block"
    PLAYBOOK = "playbook"
    FACTS = "facts"
    DEADLINE = "deadline"
    ANCHORS = "anchors"
    SOURCES = "sources"
    PROVENANCE = "provenance"
    LANGUAGE = "language"
    GRAMMAR = "grammar"
    MONEY_WORDS = "money_words"
    SERVICE_LANGUAGE = "service_language"
    BEYOND_REQUEST = "beyond_request"
    DROPPED = "dropped"
    LOST_GIVEN = "lost_given"
    VERBATIM = "verbatim"
    PLACEMENT = "placement"
    REGION = "region"
    UNSETTLED = "unsettled"


IDLE = frozenset({Kind.UNCHANGED, Kind.DUPLICATE, Kind.EXPORTED})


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
    beyond: list[tuple[int, int]] = field(default_factory=list)
    fill: Fill | None = None


@dataclass
class GateCall:
    plan: Plan
    state: RunState
    name: str
    args: dict[str, Any]
    parsed: list[Parsed]
    library: Library
    store: Store
    joins: bool = False
    document_review: DocumentReview | None = None
    evidence_args: dict[str, Any] | None = None
    edit_scope: bool = False
    lean: bool = False  # LEAN_HARNESS: the gates that read the request stay off (rfc/063)


@dataclass(frozen=True)
class Gate:
    """One check every call goes through. `reads_request`: it decides by interpreting the request - where to write,
    what to keep, how to mark - which is the model's skill, not an invariant of the server (rfc/063); a lean harness
    leaves it off."""
    kind: Kind
    check: Callable[[GateCall], Awaitable[str | None]]
    budget: str | None = None
    limit: Callable[[Plan], int] = lambda plan: 0
    redo: bool = False
    reads_request: bool = False


def parse_arguments(name: str, raw: str, settings: Any, app: frozenset[str]
                    ) -> tuple[dict[str, Any] | None, Refusal | None]:
    """A call's arguments. A tool the run was not offered (switched off in `settings`, or needing a feature its `app`
    does not declare) is unknown to it: an app before rfc/055 would not know what to do with format_block."""
    if name not in TOOL_NAMES or not offers(BY_NAME[name], settings, app):
        return None, Refusal(Kind.UNKNOWN_TOOL, f'Strumento sconosciuto "{name}".')
    try:
        args = model_json(raw or "{}")
    except json.JSONDecodeError as e:
        return None, Refusal(Kind.ARGUMENTS, f"Gli argomenti non sono JSON valido ({e.msg}). Rimanda la chiamata "
                                             "con JSON valido.")
    if not isinstance(args, dict):
        return None, Refusal(Kind.ARGUMENTS, "Gli argomenti devono essere un oggetto JSON.")
    return args, None


def whole_pages(name: str, raw: str) -> tuple[dict[str, Any], int] | None:
    """A create_document cut at the output limit: its arguments with only the pages written whole, and how many they
    are (rfc/046 C4); cut inside its first page, that page with only the blocks written whole, and 0. None when nothing
    is whole, or what came before it does not make the required arguments."""
    if name != "create_document":
        return None
    depth, quoted, escaped, opened, key, inside, closed, blocks = 0, False, False, 0, "", False, 0, False
    ends: list[int] = []
    block_ends: list[int] = []
    for i, ch in enumerate(raw):
        if quoted:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                quoted = False
                if depth in (1, 3):
                    key = raw[opened + 1:i]
        elif ch == '"':
            quoted, opened = True, i
        elif ch in "{[":
            depth += 1
            if depth == 2 and ch == "[":
                inside = key == "pages"
            elif depth == 4 and ch == "[":
                blocks = inside and not ends and key == "blocks"
        elif ch in "}]":
            depth -= 1
            if blocks and depth == 4:
                block_ends.append(i + 1)
            elif blocks and depth == 3:
                blocks = False
            elif inside and depth == 2:
                ends.append(i + 1)
            elif inside and depth == 1:
                inside, closed = False, i + 1
    if ends:
        pages, kept = len(ends), raw[:closed] + "}" if closed else raw[:ends[-1]] + "]}"
    elif block_ends:
        pages, kept = 0, raw[:block_ends[-1]] + "]}]}"
    else:
        return None
    try:
        args = model_json(kept)
    except json.JSONDecodeError:
        return None
    required = BY_NAME[name].parameters["required"]
    return (args, pages) if isinstance(args, dict) and all(k in args for k in required) else None


async def first_refusal(call: GateCall) -> Refusal | None:
    for gate in CALL_GATES:
        if call.lean and gate.reads_request:
            continue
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
    if c.name in READ_TOOLS:
        return None
    # A task Claude gave to read is read only, whatever its words (catalog.Task): its answer goes back to Claude.
    if c.plan.task == "read":
        return refusal("il compito è soltanto da leggere: rispondi con quello che trovi, senza modificare il documento.")
    if read_only(c.plan.request):
        return refusal("la richiesta corrente chiede una spiegazione o vieta modifiche. "
                       "Rispondi in chat usando le fonti disponibili; non modificare il documento.")
    return None


async def _format(c: GateCall) -> str | None:
    """export_file only in a format the app of this run said it writes: an app before rfc/051 writes the PDF alone."""
    if inline_notes.selected(c.plan.request) and c.name in {"format_block", "set_style"}:
        return refusal("La selezione è una parte del testo. Usa replace_text sul passo esatto e conserva le parentesi.")
    asked = c.args.get("format")
    if c.name != "export_file" or asked in c.plan.export_formats:
        return None
    if not c.plan.export_formats:
        return refusal(f"questa versione dell'app esporta soltanto in PDF (export_pdf). Di' all'avvocato, in una "
                       f"frase, che per un file {asked} deve aggiornare l'app; non esportare in un altro formato.")
    return refusal(f"l'app non scrive file {asked}: scrive {', '.join(sorted(c.plan.export_formats))} e, con "
                   "export_pdf, il PDF. Dillo all'avvocato in una frase; non esportare in un altro formato.")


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
    pending = sum(1 for p in c.parsed if p.refusal is None and p.name in SERVER_TOOLS)
    if not c.state.can_consult(pending + 1):
        return refusal("il contesto di lavoro non ha più spazio per altre consultazioni. Scrivi ora con i fatti, "
                       "i passi e le fonti che hai già qui sopra: bastano per la richiesta.")
    c.state.searches.append(key)
    return None


def _draft_title(args: dict[str, Any]) -> str:
    return " ".join(str(args.get("title") or "").casefold().split())


async def _twice(c: GateCall) -> str | None:
    if any(p.name == c.name and p.args == c.args for p in c.parsed):
        return refusal("la stessa chiamata compare due volte in questo messaggio; viene eseguita una volta sola.")
    if c.name == "create_document":
        title = _draft_title(c.args)
        prior = [d.args for d in c.state.calls if d.name == c.name and d.ok]
        prior.extend(p.args for p in c.parsed if p.name == c.name and p.args and p.refusal is None)
        if title and any(_draft_title(args) == title for args in prior):
            return refusal("Una bozza con questo titolo è già stata creata o richiesta in questo passaggio. "
                           "Per completarla usa gli strumenti di modifica. Se è completa, riferisci l'esito. "
                           "Per un secondo documento richiesto usa un titolo che lo distingua.")
    return None


async def _too_many(c: GateCall) -> str | None:
    if len(c.parsed) >= MAX_CALLS_PER_STEP:
        return refusal(f"al massimo {MAX_CALLS_PER_STEP} chiamate per messaggio. Invia le altre dopo questi risultati.")
    return None


async def _unsettled(c: GateCall) -> str | None:
    """No write after one whose effect the readback could not settle (rfc/073): a second could apply the same
    change twice, or build on a document nobody knows."""
    if c.name in MUTATING and any(unsettled(d) for d in c.state.calls):
        return UNSETTLED_NOTE
    return None


async def _failed_before(c: GateCall) -> str | None:
    if not c.parsed and retry_verified(c.plan.document, c.state.calls, c.name, c.args):
        return None
    failures = [d for d in c.state.calls if not d.ok and same_attempt(d, c.name, c.args)]
    if len(failures) == 1 and transient_failure(failures[0]):
        return ("L’editor non ha applicato questa modifica per un errore transitorio. Rileggi il documento con "
                "read_document e, se è invariato, ripeti la stessa chiamata una sola volta.")
    if failed := next(iter(failures), None):
        return (f"Hai già inviato esattamente questa chiamata ed è fallita: {failed.result.get('summary')} "
                f"Non ripeterla: cambia gli argomenti, oppure fermati e spiega all'utente il problema.")
    return None


async def _unchanged(c: GateCall) -> str | None:
    return unchanged_block(c.plan.document, c.state.calls, c.args) if c.name == "update_block" else None


async def _exported_unchanged(c: GateCall) -> str | None:
    """The document already went out as this export and nothing changed since: the app would ask the user again
    where to save the same file."""
    if c.name not in EXPORT_TOOLS:
        return None
    if c.plan.source_fields:
        if any(p.name in MUTATING and p.refusal is None for p in c.parsed):
            return refusal(READ_PENDING)
        if gap := transfer_gap(c.plan.source_fields, c.state.calls):
            return refusal("Prima dell’esportazione verifica il documento creato. " + gap)
    for done in reversed(c.state.calls):
        if done.ok and done.name in MUTATING:
            return None
        if done.ok and done.name == c.name and done.args == c.args:
            return refusal(f"il documento è già stato esportato così e da allora non è cambiato "
                           f"({done.result.get('summary')}): non ripetere l'esportazione, rispondi all'utente.")
    return None


async def _replaces_document(c: GateCall) -> str | None:
    if (c.plan.new_document and c.plan.document is not None and c.name in EDITS_OPEN and not c.joins
            and not any(call.ok and call.name == "create_document" for call in c.state.calls)):
        return refusal("La richiesta riguarda un nuovo documento. Usa create_document prima di modificarlo.")
    if c.plan.edit_target and c.name == "create_document":
        return refusal("Modifica il documento aperto con gli strumenti dedicati. Crearne uno nuovo cambierebbe il destinatario della modifica.")
    return critique.replaces_document(c.plan.prompt, c.plan.document, c.name) if c.plan.critique else None


def _created(c: GateCall) -> bool:
    return any(d.ok and d.name == "create_document" for d in c.state.calls)


async def _no_document(c: GateCall) -> str | None:
    if c.name in EDITS_OPEN and c.plan.document is None and not c.joins and not _created(c):
        return refusal("nessun documento è aperto e non ne hai ancora creato uno. Chiama create_document con il "
                       "documento completo.")
    return None


async def _nothing_open(c: GateCall) -> str | None:
    """Reading or exporting with nothing open reaches an app that has nothing to give (09-12: a request about the chat
    went out as read_document, export_pdf and nine export_file, each failing in the app, up to the step limit). A
    document this message creates first is there by the time the app reads or exports it."""
    if (c.name in READS_OPEN and c.plan.document is None and not _created(c)
            and not any(p.name == "create_document" and p.refusal is None for p in c.parsed)):
        return refusal(NOTHING_OPEN)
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
    """The precedents' pages, and ours: what the user said of our case and the other attachments."""
    pages = store.pages(plan.session_id)
    theirs = "\n".join(p[3] for p in pages if p[0] in plan.precedents)
    ours = "\n".join([precedents.ours(plan.conversation), *(p[3] for p in pages if p[0] not in plan.precedents)])
    return theirs, ours


def _applied(c: GateCall) -> list[Call]:
    """The calls the app ran in this run, and those of this message before this one that no gate refused."""
    return c.state.calls + [Call(p.name, p.args or {}, {"ok": True}) for p in c.parsed if p.refusal is None]


async def _copied_block(c: GateCall) -> str | None:
    applied = _applied(c)
    return (critique.duplicate_block(c.plan.document, applied, c.name, c.args)
            or critique.copied_page(c.plan.asked_request, c.plan.document, applied, c.name, c.args))


async def _placement(c: GateCall) -> str | None:
    applied = _applied(c)
    return (critique.written_after_signature(c.plan.asked_request, c.plan.document, applied, c.name, c.args)
            or critique.placed_apart(c.plan.asked_request, c.plan.document, applied, c.name, c.args)
            or critique.note_unbracketed(c.plan.asked_request, c.plan.document, applied, c.name, c.args)
            or critique.outside_article(c.plan.asked_request, c.plan.document, applied, c.name, c.args)
            or critique.captioned(c.plan.asked_request, c.name, c.args))


async def _region(c: GateCall) -> str | None:
    return critique.region_problem(c.plan.asked_request, c.name, c.args)


def beyond_request(c: GateCall) -> list[tuple[int, int]]:
    """The blocks this call changes that the request does not name (critique.beyond_request), with the switch on: a
    block that still states a figure the run changed elsewhere is the server's own closing check asking for it."""
    if not c.edit_scope or c.lean:
        return []
    applied = _applied(c)
    where = critique.beyond_request(c.plan.request, c.plan.document, applied, c.name, c.args)
    asked = {(p, b) for p, b, _ in stale_figures(c.plan.document, applied, c.plan.known)} if where else set()
    return [w for w in where if w not in asked]


def places(where: list[tuple[int, int]]) -> str:
    return ", ".join(f"pagina {p} blocco {b}" for p, b in where)


async def _beyond_request(c: GateCall) -> str | None:
    if not (where := await asyncio.to_thread(beyond_request, c)):
        return None
    return refusal(f"questa chiamata cambia anche {places(where)}, che la richiesta non nomina, oltre a ciò che la "
                   "richiesta chiede. Lascia com'è ciò che la richiesta non chiede di cambiare; se invece anche quel "
                   "blocco fa parte della richiesta, rimanda la stessa chiamata.")


async def _dropped(c: GateCall) -> str | None:
    if not c.edit_scope or not (lost := await asyncio.to_thread(
            critique.dropped_sentences, c.plan.request, c.plan.document, _applied(c), c.name, c.args)):
        return None
    return refusal("questa chiamata toglie dal documento " + "; ".join(f"«{s}»" for s in lost) + ", che la richiesta "
                   "non chiede di togliere. Conserva quel testo: per cambiare solo il passo richiesto usa replace_text. "
                   "Se invece anche quel testo va tolto, rimanda la stessa chiamata.")


async def _lost_given(c: GateCall) -> str | None:
    """A write that takes out of the document what the request gives it to carry (given_verbatim), which it carried
    before the call: asked by the closing check for the missing text_sha256, the 9B wrote it with update_block over
    the block that held «Applicabilità: da verificare» (q8 fix9)."""
    if c.name not in EDITS_OPEN or not (given := given_verbatim(c.plan.asked_request)):
        return None
    applied = _applied(c)
    before = text_of(apply(c.plan.document, applied))
    after = text_of(apply(c.plan.document, [*applied, Call(c.name, c.args, {"ok": True})]))
    lost = [v for v, found in given if found(v, before) and not found(v, after)]
    if not lost:
        return None
    return refusal("questa chiamata toglie dal documento " + ", ".join(f"«{v}»" for v in dict.fromkeys(lost))
                   + ", che la richiesta chiede di riportare. Lascia quel testo dov'è e scrivi il nuovo dato in un "
                   "blocco nuovo (insert_block) o accanto a quello nello stesso blocco.")


async def _verbatim(c: GateCall) -> str | None:
    """A text the request gives word for word, written otherwise: reworded, or a quoted «label: value» parted in a
    box or a row - refused at the write, before the app shows it, rather than at the close. The document's own text is
    given so when the request only marks it."""
    if marks := critique.remarked(c.plan.asked_request, c.plan.document, _applied(c), c.name, c.args):
        return marks
    drift = critique.drifted(c.plan.request, apply(c.plan.document, _applied(c)), c.name, c.args)
    apart = [found for quote in quoted_to_write(c.plan.request) if (found := parted(quote, c.args))]
    if not drift and not apart:
        return None
    return refusal("la richiesta chiede questo testo alla lettera: " + "; ".join(
        [*(f"scrivi «{asked}» esattamente così, non «{written}»" for asked, written in drift[:4]), *apart])
        + (f" ({AS_QUOTED})" if apart else "") + ". Non aggiungere, togliere o cambiare parole dentro quelle frasi.")


async def _playbook(c: GateCall) -> str | None:
    return review(c.plan.playbooks, c.name, c.args, c.plan.document, c.plan.prompt)


async def _facts(c: GateCall) -> str | None:
    return await asyncio.to_thread(review_call, c.plan.prompt, c.plan.document, c.state.calls, c.name, c.args,
                                   c.plan.today, c.plan.case_facts, read_in_sources(c.plan, c.state),
                                   c.state.case_file, c.state.unfounded)


async def _deadline(c: GateCall) -> str | None:
    """A deadline the server computed, taken out of the document: the model recounts the days from memory (twenty,
    "art. 645") and the one date the user cannot get wrong is lost."""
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
    if c.name in WRITES_TEXT and not english_draft_requested(c.plan.request) and not_italian(text_of(c.args)):
        return refusal("Riscrivi il documento in italiano, titoli compresi, e rimanda la chiamata.")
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
    return MAX_REVIEWS * (2 if plan.critique else 1)


async def _grammar(c: GateCall) -> str | None:
    if c.name not in EXPORT_TOOLS or c.document_review is None or not c.document_review.url:
        return None
    candidate = apply(c.plan.document, _applied(c) + [Call(c.name, c.args, {"ok": True})])
    if candidate is None:
        return None
    try:
        report = await c.document_review.review(candidate)
    except ReviewUnavailable as e:
        return refusal(str(e))
    problems = [i for i in report["issues"] if i["blocking"]]
    if not problems:
        return None
    details = "; ".join(f"pagina {i['page']}, «{i['text']}»: {i['message']}" for i in problems[:8])
    if c.state.spent[GRAMMAR] >= MAX_GRAMMAR:
        # Rounds of fixes that do not clear it would spend the run's steps and export nothing: the export goes out
        # and the lawyer is told what is left. An engine that cannot review still refuses, above.
        c.state.grammar_open = details
        return None
    c.state.spent[GRAMMAR] += 1
    return refusal("Prima dell'esportazione rivedi questi rilievi linguistici nel testo dell'atto: " + details
                   + ". Mantieni fatti, negazioni, nomi, importi e citazioni letterali. "
                   "Non sostituire automaticamente una parola con il primo suggerimento.")


CALL_GATES: list[Gate] = [
    # Before READ_ONLY: with nothing open no retry can succeed, and only this refusal makes the model answer now.
    Gate(Kind.NOTHING_OPEN, _nothing_open),
    Gate(Kind.READ_ONLY, _read_only),
    Gate(Kind.FORMAT, _format),
    Gate(Kind.SEARCH_LIMIT, _consulted),
    Gate(Kind.UNSETTLED, _unsettled),
    Gate(Kind.DUPLICATE, _twice),
    Gate(Kind.TOO_MANY, _too_many),
    Gate(Kind.REPEAT, _failed_before),
    Gate(Kind.UNCHANGED, _unchanged),
    Gate(Kind.EXPORTED, _exported_unchanged),
    Gate(Kind.REPLACES_DOCUMENT, _replaces_document),
    Gate(Kind.NO_DOCUMENT, _no_document),
    Gate(Kind.BEYOND_REQUEST, _beyond_request, BEYOND_REQUEST, lambda plan: 1, reads_request=True),
    Gate(Kind.DROPPED, _dropped, DROPPED, lambda plan: 1, reads_request=True),
    Gate(Kind.LOST_GIVEN, _lost_given, LOST_GIVEN, lambda plan: 2, reads_request=True),
    Gate(Kind.PLACEMENT, _placement, "placement", lambda plan: 2, reads_request=True),
    Gate(Kind.REGION, _region, "region", lambda plan: 3, reads_request=True),
    Gate(Kind.VERBATIM, _verbatim, VERBATIM, lambda plan: 2, redo=True, reads_request=True),
    Gate(Kind.MONEY_WORDS, _money_words, redo=True),
    Gate(Kind.SERVICE_LANGUAGE, _service_language, redo=True),
    Gate(Kind.PRIVATE, _private, redo=True),
    Gate(Kind.PRECEDENT, _misused_precedent, "precedent", lambda plan: MAX_REVIEWS, redo=True),
    Gate(Kind.COPIED_BLOCK, _copied_block, "copied_block", lambda plan: MAX_DUPLICATES),
    Gate(Kind.DEADLINE, _deadline, "deadline", lambda plan: MAX_REVIEWS),
    Gate(Kind.PLAYBOOK, _playbook, REVIEWS, _reviews, redo=True, reads_request=True),
    Gate(Kind.FACTS, _facts, redo=True),
    Gate(Kind.PROVENANCE, _provenance, redo=True),
    Gate(Kind.ANCHORS, _anchors, REVIEWS, _reviews, redo=True),
    Gate(Kind.SOURCES, _sources, REVIEWS, _reviews, redo=True),
    Gate(Kind.LANGUAGE, _language, REVIEWS, _reviews, redo=True),
    Gate(Kind.GRAMMAR, _grammar, redo=True),
]

FINAL = frozenset(g.kind for g in CALL_GATES if g.budget is None) - IDLE


def final_refusal(p: Parsed) -> tuple[str, str, str] | None:
    """The call and its refusal, when an identical call would be refused the same way (FINAL)."""
    if p.refusal is None or p.refusal.kind not in FINAL or p.args is None:
        return None
    return p.name, json.dumps(p.args, sort_keys=True, ensure_ascii=False), p.refusal.message


_NO_SUCH_PAGE = NO_SUCH_PAGE_RE
_NO_SUCH_BLOCK = NO_SUCH_BLOCK_RE


def same_attempt(done: Call, name: str, args: dict[str, Any] | None) -> bool:
    """The same call - or, for replace_text, the same text looked up in the same place."""
    if done.name != name or args is None:
        return False
    if name == "replace_text":
        return all(done.args.get(k) == args.get(k) for k in ("find", "page"))
    summary = str(done.result.get("summary", ""))
    if _NO_SUCH_PAGE.search(summary):
        return done.args.get("page") == args.get("page")
    if _NO_SUCH_BLOCK.search(summary):
        return all(done.args.get(k) == args.get(k) for k in ("page", "block"))
    return done.args == args
