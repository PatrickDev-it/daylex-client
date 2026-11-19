"""What one run knows, what it changes as it goes and what it logs.

`Plan` is fixed at admission: the request as the model reads it and what the checks compare drafts with.
`RunState` is what the run changes: its messages, the calls the app applied, the critique's points, the matrices
and the flags that keep each second pass to once per run. `RunMetrics` is the telemetry, and the run log takes
only the numbers and names listed in `RunMetrics.entry`: what the lawyer wrote never reaches it.
"""

from __future__ import annotations

import asyncio
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from enum import StrEnum
from typing import TYPE_CHECKING, Any

from ..casefile.provenance import CaseFile, page_evidence
from ..kit.evidence import Evidence, EvidenceSet, Origin
from ..kit.llm import Completion
from .checks import Call, text_of
from .context import REQUEST_MARKER
from .playbooks import ATTO, PARERE, Playbook

if TYPE_CHECKING:
    from .situations import Say

# The shortest consultation answer worth a call (characters): with less room left, the tools that consult leave
# the model's list, and an answer is clipped to what is left (rfc/001).
CONSULT_MIN = 1500


class Phase(StrEnum):
    """What one call to the model is for, as the run log's `calls` names it. Every generation passes the scheduler
    with one (Scheduler.generate, structured, gather, first_structured): the one list of what a run spends on."""

    INTAKE = "intake"  # the intake filter, before admission (scope.IntentGate)
    LAW_QUERY = "law_query"  # the legal query plan (pipeline.retrieve_law)
    ANALYSIS = "analysis"  # the case analysis card
    MATRIX = "matrix"  # a precedent's matrix, one call per part
    CRITIQUE = "critique"  # a critique turn's checklist, and its verification on the document
    STEP = "step"  # a step of the tool loop that called tools
    REPLY = "reply"  # a step of the tool loop that answered without tools
    PAGE = "page"  # a step after a call cut at the output limit: the document a page at a time
    REPAIR = "repair"  # a step after a second pass sent the reply back
    PROVENANCE_REPAIR = "provenance_repair"  # the same, sent back by reply_provenance
    TARGETED_REPAIR = "targeted_repair"  # only the sentences reply_provenance contests, written again (rfc/046 C3)
    SUPPORT = "support"  # what the document attributes to a precedent, read on its pages
    NORMS = "norms"  # the norms card
    AUDIT = "audit"  # the semantic shadow audit
    CAPABILITY = "capability"  # the missing-capability check after an unknown tool
    VOICE = "voice"  # the voice's words (rfc/039), on the main model
    VOICE_CPU = "voice_cpu"  # the same, on the CPU model


class Outcome(StrEnum):
    """How a run ended, as the run log names it."""

    DISCONNECTED = "disconnected"  # the app went away before the run ended (the default)
    SUPERSEDED = "superseded"  # a new run on the same thread replaced it
    MODEL_ERROR = "model_error"
    CONTEXT_FULL = "context_full"
    ANALYSIS = "analysis"  # answered by the case analysis card
    PARTIAL = "partial"  # what was written stays; the last step failed or the context filled
    DONE = "done"
    STUCK = "stuck"
    DONE_IDLE = "done_idle"  # the edit was finished and the model only repeated it
    STEP_LIMIT = "step_limit"
    ADMISSION = "admission"  # refused or clarified before the main generation


@dataclass(frozen=True, kw_only=True)
class Plan:
    session_id: str
    history: list[dict[str, Any]]  # the earlier turns as the model reads them, after trimming
    messages: list[dict[str, Any]]  # system prompt, history, request: the run's first request to the model
    prompt_tokens: int
    trimmed: list[str]  # what left the request to fit the slot: "history", "attachments", "document", "sources"
    reading: bool = False
    proceeds: bool = False  # a bare order to go ahead on a line the chat holds: written work (intents.proceeds)
    admission: Say | None = None  # stopped before any generation or tools: the voice says why (rfc/039)
    preflight_metrics: dict[str, int | float] = field(default_factory=dict)
    preflight_calls: tuple[dict[str, Any], ...] = ()  # the intake filter's calls to the model (RunMetrics.calls)
    playbooks: list[Playbook] = field(default_factory=list)
    prompt: str = ""  # the request, and the deadlines the server computed from it: given facts for the checks
    request: str = ""  # the lawyer's words alone, as sent
    # The deadlines the server computed for this thread: the document keeps them unless the lawyer says the judge
    # set another term.
    deadlines: tuple[date, ...] = ()
    document: dict[str, Any] | None = None  # as the app sent it, for the checks
    today: str = ""
    sources: str = ""  # the verified sources put in the message: citing them is never "invented"
    asked: str | None = None  # the paragraphs that ask for the work, when a long request pastes a case file
    evidence: str = ""  # the text of the conversation's attachments: their facts are given, not invented
    case_evidence: str = ""  # the same text without precedents of other proceedings, for case-fact checks
    passages: str = ""  # the attachments' passages in the message, which leave it first when space runs out
    doc_names: dict[int, str] = field(default_factory=dict)  # the case file by number: "(doc. N)" in an atto
    source_ids: dict[str, str] = field(default_factory=dict)  # exact canonical name -> immutable uploaded-byte hash
    source_units: dict[str, str] = field(default_factory=dict)
    source_links_version: int = 0
    # The attached decision an atto opposes or appeals: (doc. N, kind, [court, R.G., amount]) it must state.
    anchors: list[tuple[int, str, list[str]]] = field(default_factory=list)
    internal: frozenset[int] = frozenset()  # the case file's own notes, by number: read, never produced
    ocr_docs: frozenset[int] = frozenset()  # documents with OCR text: exact transcription may be uncertain
    source_conflicts: int = 0  # exact clashes between passages from different case documents
    aliases: dict[str, int] = field(default_factory=dict)  # other names of a document kept once -> its number
    # "Trova i collegamenti, strategie di attacco e difesa": answered by the case analysis card (analysis.py).
    analysis: bool = False
    # The attached decisions of another trial, by number, with how to cite them (precedents.py).
    precedents: dict[int, str] = field(default_factory=dict)
    conversation: str = ""  # what the lawyer wrote in this thread, oldest first, this request last
    # "Hai dichiarato di aver corretto ... ma": the points of a critique, checked on the document (critique.py).
    critique: str = ""
    # What admission could not read and the run goes on without (the DEGRADED_* keys of admission.py), told to the
    # lawyer when the run starts and kept in the run log.
    degraded: tuple[str, ...] = ()

    @property
    def known(self) -> str:
        """Everything the facts may come from, for the checks that ask "did anybody give this?"."""
        return f"{self.prompt}\n{self.evidence}" if self.evidence else self.prompt

    @property
    def case_facts(self) -> str:
        """The attachments' text a fact of this case may come from: the precedents of other proceedings left out."""
        return self.case_evidence if self.precedents else self.evidence

    @property
    def is_atto(self) -> bool:
        return uses(self.playbooks, ATTO)

    @property
    def is_parere(self) -> bool:
        return uses(self.playbooks, PARERE)


def uses(playbooks: list[Playbook], playbook: Playbook) -> bool:
    return any(p.key == playbook.key for p in playbooks)


# What the document attributes to one precedent, checked on its pages (support.py): its label, the claims, the
# clashes with the matrix and the sentences that state a point of the trial without saying whose it is.
Support = tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]


@dataclass
class RunState:
    messages: list[dict[str, Any]]
    reading: bool = False
    calls: list[Call] = field(default_factory=list)  # the app's calls this run, with their results
    reply: list[str] = field(default_factory=list)  # the text shown, for the norms card
    checklist: list[dict[str, Any]] = field(default_factory=list)  # the critique's points (critique.py)
    matrices: dict[int, dict[str, Any]] = field(default_factory=dict)  # each precedent's matrix (matrix.py)
    matrix_note: str = ""  # the matrices as put in the request: the first thing to leave it when space runs out
    support: list[Support] = field(default_factory=list)
    resampled: int = 0  # steps sampled again after a tool call the model server refused
    split: bool = False  # a call cut at the output limit: the work goes on page by page
    salvaged: int = 0  # pages of a call cut at the output limit kept because written whole (rfc/046 C4)
    beyond_request: int = 0  # edits let through on insistence, beyond the blocks the request names (rfc/046 D2)
    table_fill: dict[str, int] | None = None  # the last series' counts: rows, pages, skipped, empty (rfc/047)
    followed_up: set[str] = field(default_factory=set)  # the second passes (hooks.py) already sent back
    repair_attempts: Counter[str] = field(default_factory=Counter)
    spent: Counter[str] = field(default_factory=Counter)  # each gate budget drawn (gates.py)
    refused: Counter[str] = field(default_factory=Counter)  # refusals by kind
    searches: list[str] = field(default_factory=list)  # "tool:arguments" of each consultation: content, not logged
    # Characters of consultation results the slot holds beside the request and the writing (None: no limit), and
    # those already read: a model that reads page after page fills the slot before it writes a word.
    consult_room: int | None = None
    consulted_chars: int = 0
    # The consultations refused again and again: the model asks on, so the tools that consult leave its list.
    consult_closed: bool = False
    # Asked for again after they closed, the consultations end the tool loop: the next steps offer no tool call and
    # the model answers with what it read (seen live: 19 refused searches, then a stop with nothing said).
    answer_now: bool = False
    # Successful consultations, typed at the tool boundary: a legal figure cannot become a case fact.
    consulted: list[Evidence] = field(default_factory=list)
    evidence_audit: dict[str, Any] = field(default_factory=dict)  # latest reviewed output; never written to logs
    provenance_pages: tuple[Evidence, ...] | None = None  # one snapshot for every draft/reply check in this run
    case_file: CaseFile | None = None  # the whole case file behind every value check (rfc/044), None: no attachment
    unfounded: set[str] = field(default_factory=set)  # the values the facts check sent back (checks.resent_unfounded)
    idle: int = 0  # steps in a row that only re-sent what the document already says
    looped: int = 0  # steps in a row that only re-sent calls the step before had refused for good (gates.FINAL)
    refused_last: frozenset[tuple[str, str, str]] = frozenset()  # the last step's final refusals, by call
    writing: tuple[str, str, int] | None = None  # the progress line last shown while a call is written
    support_calls: int | None = None  # len(calls) when the precedents' claims were last checked
    critique_calls: int | None = None  # len(calls) when the critique's points were last judged
    precedent_text: tuple[str, str] | None = None  # (the precedents' pages, ours), read once per run
    norms_job: asyncio.Task[list[dict[str, Any]]] | None = None  # the norms card, prepared alongside a check
    outcome: Outcome = Outcome.DISCONNECTED

    def consult_left(self) -> int | None:
        """Characters the consultations may still fill, None when the slot sets no limit."""
        return None if self.consult_room is None else self.consult_room - self.consulted_chars

    def cache_provenance_pages(self, plan: Plan, pages: list[tuple[int, str, int, str]]) -> tuple[Evidence, ...]:
        """One case-page snapshot for this run, loaded off the event loop by the caller."""
        if self.provenance_pages is None:
            self.provenance_pages = page_evidence(pages, plan.internal, plan.precedents, plan.ocr_docs,
                                                 scope=plan.session_id, source_ids=plan.source_ids)
        return self.provenance_pages

    def can_consult(self, answers: int = 1) -> bool:
        """Whether `answers` more consultations fit, each at its shortest (CONSULT_MIN): longer ones are clipped."""
        left = self.consult_left()
        return left is None or left >= answers * CONSULT_MIN

    def consult_budget(self, budget: int) -> int:
        """The length a consultation's answer may take: `budget`, or what is left of the room (never under half
        CONSULT_MIN, for the later answers of a message already let through)."""
        left = self.consult_left()
        return budget if left is None else max(CONSULT_MIN // 2, min(budget, left))

    @classmethod
    def start(cls, plan: Plan) -> RunState:
        # The request is copied: the checklist and the matrices are put in this run's copy, never in the plan.
        state = cls(messages=[*plan.messages[:-1], {**plan.messages[-1]}])
        state.reading = plan.reading
        return state

    def put_in_request(self, block: str, base: str) -> None:
        """`base` (the request as admitted, or leaner) with `block` before the lawyer's words."""
        content = (base + "\n\n" + block) if REQUEST_MARKER not in base else \
            base.replace(REQUEST_MARKER, f"{block}\n\n{REQUEST_MARKER}", 1)
        self.messages[-1] = {**self.messages[-1], "content": content}


def read_in_sources(plan: Plan, state: RunState) -> EvidenceSet:
    """The run's evidence by origin. Prompt strings stay on Plan for the unchanged model/client contract."""
    initial = (
        Evidence.of(Origin.REQUEST, plan.prompt, scope=plan.session_id),
        # What the lawyer wrote earlier in this chat is given, not invented: "la notifica è del 3 marzo", then
        # "ok, fammi l'atto".
        Evidence.of(Origin.REQUEST, plan.conversation, scope=plan.session_id),
        # The server gives the day ("OGGI"): "oggi è il 15/11/2026, siamo nel termine" is not an invented date.
        Evidence.of(Origin.REQUEST, f"OGGI: {plan.today}" if plan.today else "", scope=plan.session_id),
        Evidence.of(Origin.OPEN_DOCUMENT, text_of(plan.document), scope=plan.session_id),
        Evidence.of(Origin.CASE_DOCUMENT, plan.case_facts, scope=plan.session_id),
        Evidence.of(Origin.LEGAL_AUTHORITY, plan.sources, verified=True, scope=plan.session_id),
    )
    return EvidenceSet(tuple(e for e in (*initial, *state.consulted) if e.text))


def _ms(value: float | None) -> int | None:
    return None if value is None else round(value)


# One call's numbers, as `calls` and `phaseTotals` name them: tokens read (of which found in the slot's cache),
# tokens written, llama-server's milliseconds to read and to write, and the wall time in the slot.
CALL_NUMBERS = ("promptN", "cachedN", "genN", "promptMs", "genMs", "wallMs")


def phase_totals(calls: list[dict[str, Any]]) -> dict[str, dict[str, int]]:
    """Per phase: how many calls, those cut at the output limit or failed, and the sums of CALL_NUMBERS."""
    totals: dict[str, dict[str, int]] = {}
    for call in calls:
        row = totals.setdefault(call["phase"], {"calls": 0})
        row["calls"] += 1
        for key in ("capped", "failed", *CALL_NUMBERS):
            if call.get(key):
                row[key] = row.get(key, 0) + int(call[key])
    return totals


@dataclass
class RunMetrics:
    """Telemetry: numbers, and names from fixed sets. `entry` is the whitelist the run log writes."""

    trimmed: list[str] = field(default_factory=list)
    degraded: list[str] = field(default_factory=list)  # names from admission.DEGRADED
    steps: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tools: Counter[str] = field(default_factory=Counter)  # tool names
    analysis: dict[str, int] | None = None
    critique: dict[str, int] | str | None = None  # the checklist's size, or "failed"
    critique_open: int | None = None
    matrix: dict[str, int] | str | None = None  # entries per precedent (by doc. number), or "failed"
    matrix_room: str | None = None  # "full", "no_passages", "short", "dropped"
    support: list[dict[str, int]] | None = None
    ratio_gaps: int | None = None
    standard_gap: int | None = None
    norms: int | str | None = None  # norms explained, or "failed"
    norms_rewritten: bool = False
    targeted_repair: dict[str, int] | None = None  # tried, passed, sentences (rfc/046 C3)
    claims: list[str] | None = None  # which parts of the reply check (critique.claim_problems) sent it back
    first_text_s: float | None = None  # seconds from the run's start to its first text event
    streamed: int | None = None  # text events sent while the model was still writing (rfc/040)
    held: list[str] | None = None  # per step whose rest was held for the whole reply's checks, the check that did
    narration_shown: int | None = None  # steps whose shown text was followed by a tool call
    source_conflicts: int = 0
    legal_retrieval: dict[str, int] | None = None  # counts only, never queries or source text
    semantic_audit: dict[str, int] | None = None  # shadow only; no source or answer text in logs
    preflight: dict[str, int | float] = field(default_factory=dict)
    # llama-server's timings summed over the run's completions; None while no completion brought them
    cached_tokens: int | None = None
    prompt_ms: float | None = None
    predicted_ms: float | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)  # one per call to the model, numbers and its Phase

    def account(self, completion: Completion, phase: Phase, wall_ms: float | None = None) -> None:
        self.prompt_tokens += completion.prompt_tokens
        self.completion_tokens += completion.completion_tokens
        call: dict[str, Any] = {"phase": Phase.REPLY if phase is Phase.STEP and not completion.tool_calls else phase,
                                "promptN": completion.prompt_tokens, "genN": completion.completion_tokens,
                                "capped": completion.finish_reason == "length"}
        if (t := completion.timings) is not None:
            self.cached_tokens = (self.cached_tokens or 0) + t.cached_tokens
            self.prompt_ms = (self.prompt_ms or 0.0) + t.prompt_ms
            self.predicted_ms = (self.predicted_ms or 0.0) + t.predicted_ms
            call |= {"cachedN": t.cached_tokens, "promptMs": round(t.prompt_ms), "genMs": round(t.predicted_ms)}
        if wall_ms is not None:
            call["wallMs"] = round(wall_ms)
        self.calls.append(call)

    def failed(self, phase: Phase, wall_ms: float) -> None:
        """A call the model server ended in an error (a tool call that does not parse, a dropped stream): its time
        is spent all the same, and only the wall clock knows it."""
        self.calls.append({"phase": phase, "failed": True, "wallMs": round(wall_ms)})

    def capped(self) -> None:
        """The last call was cut at the output limit, as its error said (a tool call cut mid-arguments)."""
        if self.calls:
            self.calls[-1]["capped"] = True

    def entry(self, state: RunState) -> dict[str, Any]:
        fields: dict[str, Any] = {
            "steps": self.steps, "promptTokens": self.prompt_tokens, "completionTokens": self.completion_tokens,
            "trimmed": self.trimmed, "degraded": self.degraded, "tools": dict(self.tools),
            "searches": len(state.searches),
            "resampled": state.resampled, "split": state.split, "salvaged": state.salvaged,
            "beyondRequest": state.beyond_request, "tableFill": state.table_fill, "idle": state.idle,
            "followUps": sorted(state.followed_up), "refused": dict(state.refused), "budgets": dict(state.spent),
            "repairAttempts": dict(state.repair_attempts),
            "analysis": self.analysis, "critique": self.critique, "critiqueOpen": self.critique_open,
            "matrix": self.matrix, "matrixRoom": self.matrix_room, "support": self.support,
            "ratioGaps": self.ratio_gaps, "standardGap": self.standard_gap, "norms": self.norms,
            "normsRewritten": self.norms_rewritten, "targetedRepair": self.targeted_repair, "claims": self.claims,
            "cachedTokens": self.cached_tokens,
            "firstTextS": self.first_text_s, "streamed": self.streamed, "held": self.held,
            "narrationShown": self.narration_shown, "answerNow": state.answer_now,
            "sourceConflicts": self.source_conflicts,
            "semanticAudit": self.semantic_audit,
            "legalRetrieval": self.legal_retrieval,
            "preflight": self.preflight,
            "promptMs": _ms(self.prompt_ms), "predictedMs": _ms(self.predicted_ms),
            "calls": self.calls, "phaseTotals": phase_totals(self.calls),
        }
        # What did not happen in this run stays out of its line; a zero is a measure and stays in.
        return {k: v for k, v in fields.items() if v is not None and v is not False and v != [] and v != {}}


@dataclass
class Session:
    """The thread's current run and the app results it waits for."""

    run_id: str
    pending: dict[str, asyncio.Future[dict[str, Any]]] = field(default_factory=dict)

    def release(self) -> None:
        for future in self.pending.values():
            if not future.done():
                future.cancel()
        self.pending.clear()


@dataclass
class Run:
    plan: Plan
    state: RunState
    metrics: RunMetrics
    session: Session
