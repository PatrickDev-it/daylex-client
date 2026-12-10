"""The second passes after a reply with no tool calls, in order: the first that finds something sends the reply
back with a note. Editorial checks retry once; provenance and numeric invariants recheck every candidate
and stop publication after two unsuccessful repairs. While a reply is written, `probe` runs the same passes on what
is written so far (rfc/040), recording nothing.
"""

from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import AsyncIterator, Callable
from contextlib import aclosing
from dataclasses import dataclass, replace
from typing import Any

from .. import protocol
from ..casefile.provenance import problems_note
from ..casefile.references import meta_source_note
from ..kit.italian import not_italian, unquoted
from ..kit.llm import Completion, LlmError
from ..kit.moneywords import inconsistent_money_words
from ..kit.rules import system_note
from ..legal import router
from ..legal.library import Library
from ..protocol import Step
from . import articles, critique, inline_notes, pair, support
from .anchors import unfinished_atto
from .catalog import Task
from .checks import DROPS_NORMS, Call, apply, edits, finish_note, text_of, writes, written_text
from .intents import asks_in_writing
from .pipeline import MAPPED_PRECEDENTS, Phases
from .repair import AMEND_SENTENCE_TOKENS, amend_message, amend_schema, contested_spans, reply_sentences, splice
from .runstate import Phase, Plan, Run, RunMetrics, RunState, read_in_sources
from .scheduler import background
from .semantic_audit import observe
from .source_review import review_claims

_FILES = r"(?:allegat|document|fascicol|file\b|pdf\b|passi\b|estratt)"
_DENIES_FILES = re.compile(
    rf"(?i)(?:senza|non\s+(?:ho|abbiamo|dispongo|posso))\s+(?:aver\s+|avere\s+)?(?:accesso|accedere|a\s+disposizione)"
    rf"[^.\n]{{0,40}}?{_FILES}"
    rf"|non\s+(?:mi\s+)?(?:è|sono)\s+stat[oiae]\s+(?:fornit|allegat|trasmess|inviat)\w*[^.\n]{{0,30}}?{_FILES}"
    rf"|{_FILES}\w*[^.\n]{{0,30}}?non\s+(?:mi\s+)?(?:è|sono)\s+stat[oiae]\s+(?:fornit|allegat|trasmess|inviat)"
    rf"|(?:fornire|fornisca|fornirmi|incollare|incolli|condividere|condivida)\s+(?:i\s+|il\s+|gli\s+|le\s+|l')?"
    rf"(?:passi|testo|contenut|document|allegat|estratt)")
REREAD_NOTE = system_note("gli allegati SONO disponibili e già letti: {}. I loro passi sono nel messaggio della "
                          "richiesta e gli strumenti cerca_negli_allegati e leggi_allegato li consultano per intero. "
                          "Non dire che mancano: cerca ora nel fascicolo ciò che serve e rispondi alla richiesta sul "
                          "loro contenuto.")
_NAMED_DOCS = 20
RELANGUAGE_NOTE = "La risposta non era in italiano: riscrivila interamente in italiano."
ARTICLES_NOTE = ("Un numero di articolo non è quello che le intestazioni del documento aperto danno a quell'argomento: "
                 "{}.")
IN_WRITING_NOTE = system_note("l'avvocato ha chiesto il lavoro per iscritto e la risposta lo ha scritto solo in chat: "
                              "nessun documento è stato creato. Crealo ora con gli strumenti (create_document), con "
                              "il testo completo nelle sue sezioni, senza chiedere conferma: un dato che manca va come "
                              "segnaposto ([data], [importo]). In chat lascia solo un riepilogo di 1-3 frasi.")
GO_AHEAD_NOTE = system_note("l'avvocato ha dato l'ordine di procedere sulla linea discussa nei turni precedenti e "
                            "nessun documento è stato scritto. Scrivilo ora con gli strumenti (create_document, o "
                            "le modifiche sul documento aperto), sviluppando quella linea con il testo completo, "
                            "senza chiedere quale atto o conferma: un dato che manca va come segnaposto ([data], "
                            "[importo]). In chat lascia solo un riepilogo di 1-3 frasi.")


@dataclass(frozen=True)
class FollowUp:
    """The reply goes back to the model with this note; the status says so to the user."""

    note: str
    status: dict[str, Any]
    gap: bool = True
    exhausted: bool = False
    phase: Phase = Phase.REPAIR
    revises: bool = False


Check = Callable[[Phases, Run, Completion], AsyncIterator[dict[str, Any] | FollowUp]]


@dataclass(frozen=True)
class Hook:
    name: str
    check: Check


async def _relanguage(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    if completion.finish_reason != "length" and not_italian(unquoted(completion.text)):
        yield FollowUp(RELANGUAGE_NOTE, protocol.status(Step.RELANGUAGE, "Riscrivo in italiano"))


async def _reread(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    if run.plan.doc_names and _DENIES_FILES.search(completion.text):
        yield FollowUp(REREAD_NOTE.format(", ".join(list(run.plan.doc_names.values())[:_NAMED_DOCS])),
                       protocol.status(Step.REREAD, "Rileggo gli allegati"))


async def _in_writing(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    plan, state = run.plan, run.state
    if plan.reading or state.answer_now or completion.finish_reason == "length" or writes(state.calls):
        return
    if asks_in_writing(plan.request) and critique.memo_in_chat(completion.text, text_of(plan.document)):
        yield FollowUp(IN_WRITING_NOTE, protocol.status(Step.SELF_CHECK, "Metto il lavoro nel documento"))
    elif plan.proceeds:
        yield FollowUp(GO_AHEAD_NOTE, protocol.status(Step.SELF_CHECK, "Metto il lavoro nel documento"))


async def _reply_money(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    if note := inconsistent_money_words(completion.text):
        yield FollowUp(note + " Correggi anche il riepilogo per l'utente.",
                       protocol.status(Step.REPLY_CHECK, "Verifico gli importi della risposta"))


async def _reply_articles(phases: Phases, run: Run,
                          completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    """An article number the reply took from the chat, not from the open document's headings."""
    if wrong := articles.misnumbered(completion.text, run.plan.document):
        yield FollowUp(ARTICLES_NOTE.format("; ".join(wrong)) + " Riscrivi la risposta con quei numeri.",
                       protocol.status(Step.REPLY_CHECK, "Verifico i numeri degli articoli"))


async def provenance_note(phases: Phases, run: Run, text: str) -> str | None:
    """What reply_provenance finds in `text`: a source named by its kind, a claim no source holds, a norm the
    library does not verify. None when nothing."""
    note = meta_source_note(text)
    if note is None:
        results = await review_claims(text, run.plan, run.state, phases.store, phases.library)
        note = problems_note(results)
    if note is None:
        known = f"{run.plan.known}\n{text_of(run.plan.document)}\n{run.plan.sources}"
        note = await asyncio.to_thread(router.audit, phases.library, known, text, reply=True)
    return note or None


async def _reply_provenance(phases: Phases, run: Run,
                            completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    if not completion.text.strip():
        return
    if note := await provenance_note(phases, run, completion.text):
        yield FollowUp(note, protocol.status(Step.REPLY_CHECK, "Verifico la provenienza delle affermazioni"))


async def _self_check(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    plan, calls = run.plan, run.state.calls
    if completion.finish_reason == "length":
        return
    # A lean harness (rfc/063) checks what holds whatever was asked; what the request asks is the model's to read.
    lean = phases.admission.settings.lean_harness
    norms = [] if lean else await asyncio.to_thread(_missing_norms, phases.library, plan, run.state)
    finished = await asyncio.to_thread(finish_note, plan.prompt, plan.document, calls, plan.today, plan.asked,
                                       plan.case_facts, plan.request, norms, read_in_sources(plan, run.state),
                                       run.state.case_file, lean)
    notes = (finished,) if lean else (finished, unfinished_atto(plan, calls), *_as_asked(plan, calls))
    if note := "\n".join(n for n in notes if n):
        yield FollowUp(note, protocol.status(Step.SELF_CHECK, "Controllo il lavoro"),
                       gap=bool(completion.text.strip()))


def _as_asked(plan: Plan, calls: list[Call]) -> tuple[str | None, str | None]:
    """The articles the request designates, misnumbered, and its notes in parentheses not yet marked as it asks."""
    # A number written in the document is held to the document as this run left it: a renumbering is no error. The
    # articles the request designates are numbers to keep, whose subject is to be given.
    after = apply(plan.document, calls) if writes(calls) else None
    asked = {h.key for h in articles.designated(plan.asked_request, articles.headings(after))} if after else set()
    wrong = articles.misnumbered(written_text(calls), after, asked) if after else []
    misnumbered = ARTICLES_NOTE.format("; ".join(wrong)) + " Correggi il documento come indicato." if wrong else None
    marks = inline_notes.unmarked(plan.asked_request, after) if after else []
    unmarked = ("CONTROLLO PRIMA DI CHIUDERE - gli appunti tra parentesi non sono ancora come la richiesta chiede: "
                + "; ".join(marks) + ". Cambia solo i segni, non il testo.") if marks else None
    return misnumbered, unmarked


def _missing_norms(library: Library, plan: Plan, state: RunState) -> list[str]:
    """The norms the user cited in the request ("interessi ex D.Lgs. 231/2002", "art. 1385 c.c.") that the
    document written in this run does not cite - unless the request names them to take them out."""
    asked = plan.asked_request
    if not asked or not writes(state.calls) or DROPS_NORMS.search(asked) or not library.available:
        return []
    try:
        cited = library.norms_in(asked)
        if not cited:
            return []
        have = library.norms_in(f"{text_of(plan.document)}\n{written_text(state.calls)}")
    except Exception:
        logging.getLogger(__name__).exception("norms of the request unreadable")
        return []
    missing = [key for key in cited if key not in have]
    return [cited[key] for key in missing
            if not any(other != key and other.startswith("art. ") and other.endswith(f" {key}") for other in missing)]


async def _critique(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    state = run.state
    if completion.finish_reason == "length" or not state.checklist:
        return
    async with aclosing(phases.verify_critique(run)) as events:
        async for event in events:
            yield event
    if critique.open_points(state.checklist):
        yield FollowUp(critique.retry_note(state.checklist, apply(run.plan.document, state.calls)),
                       protocol.status(Step.CRITIQUE_RETRY, "Alcuni punti della critica non sono corretti: riprendo"))


async def _precedent_claims(phases: Phases, run: Run,
                            completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    """What the document attributes to a precedent, checked on its pages; the norms card is prepared meanwhile."""
    plan, state, metrics = run.plan, run.state, run.metrics
    if completion.finish_reason == "length" or not plan.precedents or not writes(state.calls):
        return
    if state.norms_job is None:
        state.norms_job = background(phases.explain(run, completion.text, list(state.calls)))
    async with aclosing(phases.check_support(run)) as events:
        async for event in events:
            yield event
    current = {(p, b): t for p, b, t in critique.located(apply(plan.document, state.calls))}
    note = "\n".join(n for label, found, clashes, loose in state.support
                     if (n := support.retry_note(support.problems(found), clashes, loose, label, current)))
    if not plan.critique:
        written = text_of(apply(plan.document, state.calls))
        gaps = [(label, support.ratio_gaps(m, written), support.standard_gap(m, written))
                for index, label in list(plan.precedents.items())[:MAPPED_PRECEDENTS] if (m := state.matrices.get(index, {}))]
        metrics.ratio_gaps = sum(len(g) for _, g, _ in gaps)
        metrics.standard_gap = sum(s is not None for _, _, s in gaps)
        note = "\n".join(n for n in (note, *(support.gaps_note(g, label, s) for label, g, s in gaps)) if n)
    if note:
        state.norms_job.cancel()
        state.norms_job = None
        yield FollowUp(note, protocol.status(Step.CLAIMS_RETRY,
                                             "Alcune affermazioni sulla sentenza non reggono: correggo"))


async def _claims(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    plan, calls = run.plan, run.state.calls
    if completion.finish_reason == "length":
        return
    problems = critique.claim_problems(completion.text, calls, plan.document is not None,
                                       text_of(apply(plan.document, calls)), unread(run, completion.text))
    if note := critique.claims_problems_note(problems):
        run.metrics.claims = sorted(problems)
        yield FollowUp(note, protocol.status(Step.REPLY_CHECK, "Confronto la risposta con le modifiche fatte"))


async def _semantic_shadow(phases: Phases, run: Run,
                           completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    if phases.admission.settings.semantic_audit_mode != "shadow" or completion.finish_reason == "length":
        return
    async with aclosing(observe(phases.scheduler, run, completion.text)) as events:
        async for event in events:
            yield event


async def _pair_review(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    """The pair's second model holds the work against the request (pair.review): what stands of it goes back."""
    second = phases.pair
    if second is None or "review" not in second.roles or completion.finish_reason == "length":
        return
    found: list[pair.Finding] = []
    async with aclosing(pair.review(second.sides(run.state.rerun)[1], run, completion.text, found)) as events:
        async for event in events:
            yield event
    if found:
        yield FollowUp(pair.note(found), protocol.status(Step.SELF_CHECK, "Correggo i punti di un secondo controllo"),
                       revises=pair.revises(found))


POST_REPLY_HOOKS: list[Hook] = [
    Hook("relanguage", _relanguage),
    Hook("reply_money", _reply_money),
    Hook("reply_articles", _reply_articles),
    Hook("reply_provenance", _reply_provenance),
    Hook("reread", _reread),
    Hook("in_writing", _in_writing),
    Hook("self_check", _self_check),
    Hook("critique", _critique),
    Hook("precedent_claims", _precedent_claims),
    Hook("claims", _claims),
    Hook("pair_review", _pair_review),
    Hook("semantic_shadow", _semantic_shadow),
]


INVARIANTS = frozenset({"reply_money", "reply_provenance"})
# The passes that judge only the chat text. Under Claude a task that writes or edits hands no text on (conductor.py:
# its outcome is the document's facts), so they judge what nobody reads and would end good work as incomplete.
CHAT_ONLY = frozenset({"relanguage", "reply_money", "reply_articles", "reply_provenance", "claims"})
# The passes whose note asks for the document to change: a reply after one of them that says the document was changed
# is held to the edits made since (runs.py), never to those of the first pass. The pair's review asks for it only on
# a requirement the document does not meet, and says so on its own FollowUp (pair.revises).
REVISIONS = frozenset({"in_writing", "self_check", "critique", "precedent_claims"})
# The server's own closing check, answered with edits, judges the document once more: what the repair left undone is
# still the run's (fix13 run_evals relazione_anonimizza: the repair replaced one of the names it was given, and the
# run ended with the other in the document).
_JUDGED_AGAIN = frozenset({"self_check"})
MAX_JUDGED = 2
REPAIR_PHASES = {"reply_provenance": Phase.PROVENANCE_REPAIR}
_ASK_A_MODEL = frozenset({"critique", "precedent_claims", "pair_review", "semantic_shadow"})
_FINISHED = frozenset({"in_writing"})
_FRESH = frozenset({"relanguage"})


def unread(run: Run, text: str) -> str:
    """What of the run's reply `text` the user has not read yet: all of it unless it goes on from what was shown
    (rfc/040). A repair can change only this part."""
    return text.removeprefix("".join(run.state.reply))


@dataclass(frozen=True)
class Found:
    """The pass that sends a reply back, and its FollowUp: counted by `follow_up`, never by a probe."""

    hook: str
    follow_up: FollowUp


async def _passes(phases: Phases, run: Run, completion: Completion,
                  probing: bool = False) -> AsyncIterator[dict[str, Any] | Found]:
    for hook in POST_REPLY_HOOKS:
        if hook.name in run.state.followed_up and hook.name not in INVARIANTS and not _again(run, hook.name):
            continue
        if hook.name in CHAT_ONLY and run.plan.task in (Task.WRITE, Task.EDIT):
            continue
        if probing and (hook.name in _ASK_A_MODEL or hook.name in _FINISHED):
            continue
        judged = replace(completion, text=unread(run, completion.text)) if hook.name in _FRESH else completion
        async with aclosing(hook.check(phases, run, judged)) as events:
            async for event in events:
                if isinstance(event, FollowUp):
                    yield Found(hook.name, event)
                    return
                yield event


def _again(run: Run, name: str) -> bool:
    state = run.state
    return (name in _JUDGED_AGAIN and state.repair_attempts[name] < MAX_JUDGED and state.revision_calls is not None
            and bool(edits(state.calls[state.revision_calls:])))


async def follow_up(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    """The hooks' events, then the FollowUp of the first that sends the reply back, if one does: counted, and
    exhausted when an invariant has already had its two repairs. A reply sent back leaves the evidence audit as it
    was: the card is never the one of a text the user does not read."""
    audit = run.state.evidence_audit
    async with aclosing(_passes(phases, run, completion)) as events:
        async for event in events:
            if not isinstance(event, Found):
                yield event
                continue
            run.state.evidence_audit = audit
            if event.hook in INVARIANTS and run.state.repair_attempts[event.hook] >= 2:
                yield FollowUp(event.follow_up.note, event.follow_up.status, exhausted=True)
                return
            run.state.followed_up.add(event.hook)
            run.state.repair_attempts[event.hook] += 1
            yield replace(event.follow_up, phase=REPAIR_PHASES.get(event.hook, Phase.REPAIR),
                          revises=event.hook in REVISIONS or event.follow_up.revises)
            return


async def amend(phases: Phases, run: Run, completion: Completion, whole: str,
                into: dict[str, Completion]) -> AsyncIterator[dict[str, Any]]:
    """A reply reply_provenance sent back, repaired in the sentences that fail the same check on their own
    (rfc/046 C3): only they go to the model, and its sentences take their place. The reply so amended passes every
    check again and is put in `into`; else nothing changes and the whole reply is written again, as before."""
    state = run.state
    text = unread(run, whole)
    if not text.strip() or not completion.text.endswith(text):
        return
    audit = state.evidence_audit
    notes = [await provenance_note(phases, run, text[start:end]) for start, end in reply_sentences(text)]
    state.evidence_audit = audit
    if (spans := contested_spans(text, [note is not None for note in notes])) is None:
        return
    issues = [note for note in notes if note is not None]
    tried = run.metrics.targeted_repair = {**(run.metrics.targeted_repair or {"tried": 0, "passed": 0, "sentences": 0})}
    tried["tried"] += 1
    tried["sentences"] += len(spans)
    messages = [*state.messages, {"role": "user", "content": amend_message(
        run.plan, [(text[start:end], issue) for (start, end), issue in zip(spans, issues, strict=True)])}]
    data: dict[str, Any] = {}
    try:
        async with aclosing(phases.scheduler.structured(messages, amend_schema(len(spans)),
                                                        AMEND_SENTENCE_TOKENS * len(spans), run.metrics,
                                                        phase=Phase.TARGETED_REPAIR,
                                                        english_draft=state.english_draft)) as events:
            async for event in events:
                if event["type"] == "json":
                    data = event["data"]
                else:
                    yield event
    except LlmError:
        logging.getLogger(__name__).warning("targeted repair failed: the whole reply is written again")
        return
    amended = splice(text, spans, list(data.get("frasi") or [""] * len(spans)))
    candidate = replace(completion, text=completion.text[:len(completion.text) - len(text)] + amended)
    followed, attempts = set(state.followed_up), state.repair_attempts.copy()
    again = None
    async with aclosing(follow_up(phases, run, replace(candidate, text=whole[:len(whole) - len(text)] + amended))
                        ) as events:
        async for event in events:
            if isinstance(event, FollowUp):
                again = event
            else:
                yield event
    if again is not None:
        state.followed_up, state.repair_attempts = followed, attempts
        return
    tried["passed"] += 1
    into["completion"] = candidate


async def probe(phases: Phases, run: Run, text: str) -> str | None:
    """The pass that would send back a reply that so far says `text`, or None: nothing is counted or shown, and the
    passes that ask a model are left to the end. The evidence audit stays the one of the text last passed."""
    audit = run.state.evidence_audit
    async with aclosing(_passes(phases, replace(run, metrics=RunMetrics()), Completion(text=text),
                                probing=True)) as events:
        async for event in events:
            if isinstance(event, Found):
                run.state.evidence_audit = audit
                return event.hook
    return None
