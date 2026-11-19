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
from . import critique, support
from .anchors import unfinished_atto
from .checks import DROPS_NORMS, finish_note, text_of, writes, written_text
from .intents import asks_in_writing
from .pipeline import MAPPED_PRECEDENTS, Phases
from .repair import AMEND_SENTENCE_TOKENS, amend_message, amend_schema, contested_spans, reply_sentences, splice
from .runstate import Phase, Plan, Run, RunMetrics, RunState, read_in_sources
from .scheduler import background
from .semantic_audit import observe
from .source_review import review_claims

# A reply that says the attachments are not there ("non ho accesso", "fornisca i passi", "non è stato fornito
# alcun documento"), while the case file has them.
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
_NAMED_DOCS = 20  # attachments named in the re-read note
RELANGUAGE_NOTE = "La risposta non era in italiano: riscrivila interamente in italiano."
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
    """The reply goes back to the model with this note; the status says so to the lawyer."""

    note: str
    status: dict[str, Any]
    gap: bool = True  # a blank line before the next reply
    exhausted: bool = False  # never publish a candidate that still violates a hard invariant
    phase: Phase = Phase.REPAIR  # what the step it asks for is, in the run log


Check = Callable[[Phases, Run, Completion], AsyncIterator[dict[str, Any] | FollowUp]]


@dataclass(frozen=True)
class Hook:
    name: str
    check: Check


async def _relanguage(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    # The bias and the reminder make this rare; when it happens, one rewrite in Italian. A clause quoted in English is
    # the reply's evidence, not its language.
    if completion.finish_reason != "length" and not_italian(unquoted(completion.text)):
        yield FollowUp(RELANGUAGE_NOTE, protocol.status(Step.RELANGUAGE, "Riscrivo in italiano"))


async def _reread(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    # "Non ho accesso agli allegati" with the case file in the message: one more step, on the files.
    if run.plan.doc_names and _DENIES_FILES.search(completion.text):
        yield FollowUp(REREAD_NOTE.format(", ".join(list(run.plan.doc_names.values())[:_NAMED_DOCS])),
                       protocol.status(Step.REREAD, "Rileggo gli allegati"))


async def _in_writing(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    # "Fammi l'atto" answered with the atto argued in the chat and nothing written: one more step puts it in the
    # document (rfc/044). The whole reply is judged: read in the chat or not, the work is in no document. Never when
    # the run cannot write (reading, consultations closed the tool loop).
    plan, state = run.plan, run.state
    if plan.reading or state.answer_now or completion.finish_reason == "length" or writes(state.calls):
        return
    if asks_in_writing(plan.request) and critique.memo_in_chat(completion.text, text_of(plan.document)):
        yield FollowUp(IN_WRITING_NOTE, protocol.status(Step.SELF_CHECK, "Metto il lavoro nel documento"))
    elif plan.proceeds:
        # "Ok procedi" on a line discussed before, answered with a question or a comment and nothing written.
        yield FollowUp(GO_AHEAD_NOTE, protocol.status(Step.SELF_CHECK, "Metto il lavoro nel documento"))


async def _reply_money(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    if note := inconsistent_money_words(completion.text):
        yield FollowUp(note + " Correggi anche il riepilogo per l'utente.",
                       protocol.status(Step.REPLY_CHECK, "Verifico gli importi della risposta"))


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
    # One more step to fix what the checks found; the reply so far stays visible.
    plan, calls = run.plan, run.state.calls
    if completion.finish_reason == "length":
        return
    norms = await asyncio.to_thread(_missing_norms, phases.library, plan, run.state)
    finished = await asyncio.to_thread(finish_note, plan.prompt, plan.document, calls, plan.today, plan.asked,
                                       plan.case_facts, plan.request, norms, read_in_sources(plan, run.state),
                                       run.state.case_file)
    if note := "\n".join(n for n in (finished, unfinished_atto(plan, calls)) if n):
        yield FollowUp(note, protocol.status(Step.SELF_CHECK, "Controllo il lavoro"),
                       gap=bool(completion.text.strip()))


def _missing_norms(library: Library, plan: Plan, state: RunState) -> list[str]:
    """The norms the lawyer cited in the request ("interessi ex D.Lgs. 231/2002", "art. 1385 c.c.") that the
    document written in this run does not cite - unless the request names them to take them out."""
    asked = plan.request if plan.asked is None else plan.asked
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
    # "art. 3 del D.Lgs. 23/2015" missing says the act too: the act is not named twice.
    return [cited[key] for key in missing
            if not any(other != key and other.startswith("art. ") and other.endswith(f" {key}") for other in missing)]


async def _critique(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    # The critique, point by point, on the document as it now is: what is still wrong goes back once.
    state = run.state
    if completion.finish_reason == "length" or not state.checklist:
        return
    async with aclosing(phases.verify_critique(run)) as events:
        async for event in events:
            yield event
    if critique.open_points(state.checklist):
        yield FollowUp(critique.retry_note(state.checklist, critique.apply(run.plan.document, state.calls)),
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
    current = {(p, b): t for p, b, t in critique.located(critique.apply(plan.document, state.calls))}
    note = "\n".join(n for label, found, clashes, loose in state.support
                     if (n := support.retry_note(support.problems(found), clashes, loose, label, current)))
    if not plan.critique:
        # The ratio written in the abstract: its data are in the matrix, checked on the page.
        written = text_of(critique.apply(plan.document, state.calls))
        gaps = [(label, support.ratio_gaps(m, written), support.standard_gap(m, written))
                for index, label in list(plan.precedents.items())[:MAPPED_PRECEDENTS] if (m := state.matrices.get(index, {}))]
        metrics.ratio_gaps = sum(len(g) for _, g, _ in gaps)
        metrics.standard_gap = sum(s is not None for _, _, s in gaps)
        note = "\n".join(n for n in (note, *(support.gaps_note(g, label, s) for label, g, s in gaps)) if n)
    if note:
        state.norms_job.cancel()  # the document changes: the card is made on what it becomes
        state.norms_job = None
        yield FollowUp(note, protocol.status(Step.CLAIMS_RETRY,
                                             "Alcune affermazioni sulla sentenza non reggono: correggo"))


async def _claims(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    # "Ho corretto il blocco 2 di pagina 3" with no such call: one more step to do it or say so.
    plan, calls = run.plan, run.state.calls
    if completion.finish_reason == "length":
        return
    problems = critique.claim_problems(completion.text, calls, plan.document is not None,
                                       text_of(critique.apply(plan.document, calls)), unread(run, completion.text))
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


POST_REPLY_HOOKS: list[Hook] = [
    Hook("relanguage", _relanguage),
    Hook("reply_money", _reply_money),
    Hook("reply_provenance", _reply_provenance),
    Hook("reread", _reread),
    Hook("in_writing", _in_writing),
    Hook("self_check", _self_check),
    Hook("critique", _critique),
    Hook("precedent_claims", _precedent_claims),
    Hook("claims", _claims),
    Hook("semantic_shadow", _semantic_shadow),
]


INVARIANTS = frozenset({"reply_money", "reply_provenance"})
# The repairs the run log names apart: the provenance repair rewrites the whole reply (C3 measures it).
REPAIR_PHASES = {"reply_provenance": Phase.PROVENANCE_REPAIR}
# The passes that ask a model: never run on a reply still being written.
_ASK_A_MODEL = frozenset({"critique", "precedent_claims", "semantic_shadow"})
# The passes that judge a reply by the calls it did not make: never on a reply still being written, whose calls may
# follow its text.
_FINISHED = frozenset({"in_writing"})
# The passes that weigh the text as a whole (a share of English words): they judge only what the lawyer has not read
# yet (rfc/040), which the text already shown would otherwise outweigh.
_FRESH = frozenset({"relanguage"})


def unread(run: Run, text: str) -> str:
    """What of the run's reply `text` the lawyer has not read yet: all of it unless it goes on from what was shown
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
        if hook.name in run.state.followed_up and hook.name not in INVARIANTS:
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


async def follow_up(phases: Phases, run: Run, completion: Completion) -> AsyncIterator[dict[str, Any] | FollowUp]:
    """The hooks' events, then the FollowUp of the first that sends the reply back, if one does: counted, and
    exhausted when an invariant has already had its two repairs. A reply sent back leaves the evidence audit as it
    was: the card is never the one of a text the lawyer does not read."""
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
            yield replace(event.follow_up, phase=REPAIR_PHASES.get(event.hook, Phase.REPAIR))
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
                                                        phase=Phase.TARGETED_REPAIR)) as events:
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
        # The whole reply is written again, as if this repair had never been tried: the same budget of repairs.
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
