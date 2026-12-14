"""What one run knows, what it changes as it goes and what it logs.

`Plan` is fixed at admission: the request as the model reads it and what the checks compare drafts with.
`RunState` is what the run changes: its messages, the calls the app applied, the critique's points, the matrices
and the flags that keep each second pass to once per run. `RunMetrics` is the telemetry, and the run log takes
only the numbers and names listed in `RunMetrics.entry`: what the user wrote never reaches it.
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
from ..kit.italian import english_draft_requested
from ..kit.llm import Completion
from .checks import Call, text_of
from .context import REQUEST_MARKER
from .playbooks import ATTO, Playbook
from .recipes import Brief, Task
from .workflow import read_only

if TYPE_CHECKING:
    from .situations import Say
    from .source_transfer import SourceField

CONSULT_MIN = 1500


class Phase(StrEnum):
    """What one call to the model is for, as the run log's `calls` names it. Every generation passes the scheduler
    with one (Scheduler.generate, structured, gather, first_structured): the one list of what a run spends on."""

    INTAKE = "intake"
    PREPARATION = "preparation"
    VALUES = "values"
    LAW_QUERY = "law_query"
    ANALYSIS = "analysis"
    MATRIX = "matrix"
    CRITIQUE = "critique"
    STEP = "step"
    REPLY = "reply"
    PAGE = "page"
    REPAIR = "repair"
    PROVENANCE_REPAIR = "provenance_repair"
    TARGETED_REPAIR = "targeted_repair"
    SUPPORT = "support"
    NORMS = "norms"
    AUDIT = "audit"
    PAIR_REVIEW = "pair_review"
    CAPABILITY = "capability"
    VOICE = "voice"
    VOICE_CPU = "voice_cpu"


class Outcome(StrEnum):
    """How a run ended, as the run log names it."""

    DISCONNECTED = "disconnected"
    SUPERSEDED = "superseded"
    MODEL_ERROR = "model_error"
    CONTEXT_FULL = "context_full"
    ANALYSIS = "analysis"
    PARTIAL = "partial"
    DONE = "done"
    STUCK = "stuck"
    DONE_IDLE = "done_idle"
    STEP_LIMIT = "step_limit"
    ADMISSION = "admission"
    WEB_UNVERIFIED = "web_unverified"


def place(session_id: str, lane: str = "") -> str:
    """The name a run's generations are placed under (Scheduler.slot): the conversation's, so each turn finds the
    slot that holds its prompt; a lane's own for tasks that run together, or each would take the other's."""
    return f"{session_id}#{lane}" if lane else session_id


@dataclass(frozen=True, kw_only=True)
class Plan:
    session_id: str
    history: list[dict[str, Any]]
    messages: list[dict[str, Any]]
    prompt_tokens: int
    trimmed: list[str]
    reading: bool = False
    app: frozenset[str] = frozenset()
    proceeds: bool = False
    edit_target: str = ""
    secondary_open: bool = False
    new_document: bool = False
    source_fields: tuple[SourceField, ...] = ()
    fields_only_note: bool = False
    field_replacement: dict[str, str] | None = None
    table_arguments: dict[str, Any] | None = None
    export_format: str = ""
    export_only: bool = False
    public_goals: tuple[str, ...] = ()
    # The kind of task Claude gave the 9B (rfc/113), None for a request of the lawyer's under the local planner.
    task: Task | None = None
    # That task as Claude made it (rfc/115): its recipe and Claude's `norme`, not the words, decide the run's phases.
    brief: Brief | None = None
    # Its lane of the conversation, for a task that runs beside others of the same call (rfc/115 §4): see `place`.
    lane: str = ""
    admission: Say | None = None
    preflight_metrics: dict[str, int | float] = field(default_factory=dict)
    preflight_calls: tuple[dict[str, Any], ...] = ()
    playbooks: list[Playbook] = field(default_factory=list)
    prompt: str = ""
    request: str = ""
    deadlines: tuple[date, ...] = ()
    document: dict[str, Any] | None = None
    today: str = ""
    sources: str = ""
    asked: str | None = None
    evidence: str = ""
    case_evidence: str = ""
    passages: str = ""
    doc_names: dict[int, str] = field(default_factory=dict)
    source_ids: dict[str, str] = field(default_factory=dict)
    source_units: dict[str, str] = field(default_factory=dict)
    source_links_version: int = 0
    export_formats: frozenset[str] = frozenset()
    anchors: list[tuple[int, str, list[str]]] = field(default_factory=list)
    internal: frozenset[int] = frozenset()
    ocr_docs: frozenset[int] = frozenset()
    source_conflicts: int = 0
    aliases: dict[str, int] = field(default_factory=dict)
    analysis: bool = False
    precedents: dict[int, str] = field(default_factory=dict)
    conversation: str = ""
    critique: str = ""
    degraded: tuple[str, ...] = ()

    @property
    def place(self) -> str:
        return place(self.session_id, self.lane)

    @property
    def known(self) -> str:
        """Everything the facts may come from, for the checks that ask "did anybody give this?"."""
        return f"{self.prompt}\n{self.evidence}" if self.evidence else self.prompt

    @property
    def asked_request(self) -> str:
        """The user's own words of this turn (`asked`), or the whole request when nothing was set apart from it."""
        return self.request if self.asked is None else self.asked

    @property
    def case_facts(self) -> str:
        """The attachments' text a fact of this case may come from: the precedents of other proceedings left out."""
        return self.case_evidence if self.precedents else self.evidence

    @property
    def is_atto(self) -> bool:
        return uses(self.playbooks, ATTO)

    @property
    def writable(self) -> bool:
        """Whether the run may change a document, the one definition: a task's kind under Claude, whatever its words
        (recipes.Task); else the request, unless it reads as a question, an explanation or a ban on changes."""
        if self.task is not None:
            return self.task is not Task.READ
        return not self.reading and not read_only(self.request)


def uses(playbooks: list[Playbook], playbook: Playbook) -> bool:
    return any(p.key == playbook.key for p in playbooks)


Support = tuple[str, list[dict[str, Any]], list[dict[str, Any]], list[dict[str, Any]]]


@dataclass
class RunState:
    messages: list[dict[str, Any]]
    reading: bool = False
    app: frozenset[str] = frozenset()
    calls: list[Call] = field(default_factory=list)
    reply: list[str] = field(default_factory=list)
    checklist: list[dict[str, Any]] = field(default_factory=list)
    matrices: dict[int, dict[str, Any]] = field(default_factory=dict)
    matrix_note: str = ""
    support: list[Support] = field(default_factory=list)
    # The server's own accounts of the work (the critique's points, what the document attributes to a precedent):
    # the close of the reply, or under Claude a variable the outcome names (conductor.py).
    reports: list[str] = field(default_factory=list)
    resampled: int = 0
    split: bool = False
    salvaged: int = 0
    beyond_request: int = 0
    corrected: int = 0  # calls the server corrected beyond the tool's shapes (dispatch._fixed): not the model's own
    grammar_open: str = ""
    table_fill: dict[str, int] | None = None
    followed_up: set[str] = field(default_factory=set)
    repair_attempts: Counter[str] = field(default_factory=Counter)
    spent: Counter[str] = field(default_factory=Counter)
    refused: Counter[str] = field(default_factory=Counter)
    searches: list[str] = field(default_factory=list)
    consult_room: int | None = None
    consulted_chars: int = 0
    consult_closed: bool = False
    answer_now: bool = False
    consulted: list[Evidence] = field(default_factory=list)
    web_urls: set[str] = field(default_factory=set)
    web_searched: bool = False
    evidence_audit: dict[str, Any] = field(default_factory=dict)
    provenance_pages: tuple[Evidence, ...] | None = None
    case_file: CaseFile | None = None
    unfounded: set[str] = field(default_factory=set)
    clarification_requested: bool = False
    idle: int = 0
    looped: int = 0
    refused_last: frozenset[tuple[str, str, str]] = frozenset()
    writing: tuple[str, str, int] | None = None
    support_calls: int | None = None
    critique_calls: int | None = None
    revision_calls: int | None = None
    precedent_text: tuple[str, str] | None = None
    norms_job: asyncio.Task[list[dict[str, Any]]] | None = None
    english_draft: bool = False
    rerun: bool = False  # the run made again from the start after a failed one (pair retry, fallback)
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
        state = cls(messages=[*plan.messages[:-1], {**plan.messages[-1]}])
        state.reading = plan.reading
        state.app = plan.app
        state.english_draft = english_draft_requested(plan.request)
        return state

    def put_in_request(self, block: str, base: str) -> None:
        """`base` (the request as admitted, or leaner) with `block` before the user's words."""
        content = (base + "\n\n" + block) if REQUEST_MARKER not in base else \
            base.replace(REQUEST_MARKER, f"{block}\n\n{REQUEST_MARKER}", 1)
        self.messages[-1] = {**self.messages[-1], "content": content}


def read_in_sources(plan: Plan, state: RunState) -> EvidenceSet:
    """The run's evidence by origin. Prompt strings stay on Plan for the unchanged model/client contract."""
    initial = (
        Evidence.of(Origin.REQUEST, plan.prompt, scope=plan.session_id),
        Evidence.of(Origin.REQUEST, plan.conversation, scope=plan.session_id),
        Evidence.of(Origin.REQUEST, f"OGGI: {plan.today}" if plan.today else "", scope=plan.session_id),
        Evidence.of(Origin.OPEN_DOCUMENT, text_of(plan.document), scope=plan.session_id),
        Evidence.of(Origin.CASE_DOCUMENT, plan.case_facts, scope=plan.session_id),
        Evidence.of(Origin.LEGAL_AUTHORITY, plan.sources, verified=True, scope=plan.session_id),
    )
    return EvidenceSet(tuple(e for e in (*initial, *state.consulted) if e.text))


def _ms(value: float | None) -> int | None:
    return None if value is None else round(value)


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
    degraded: list[str] = field(default_factory=list)
    steps: int = 0
    prompt_tokens: int = 0
    completion_tokens: int = 0
    tools: Counter[str] = field(default_factory=Counter)
    analysis: dict[str, int] | None = None
    critique: dict[str, int] | str | None = None
    critique_open: int | None = None
    matrix: dict[str, int] | str | None = None
    matrix_room: str | None = None
    support: list[dict[str, int]] | None = None
    ratio_gaps: int | None = None
    standard_gap: int | None = None
    norms: int | str | None = None
    norms_rewritten: bool = False
    targeted_repair: dict[str, int] | None = None
    claims: list[str] | None = None
    first_text_s: float | None = None
    streamed: int | None = None
    held: list[str] | None = None
    narration_shown: int | None = None
    source_conflicts: int = 0
    legal_retrieval: dict[str, int] | None = None
    semantic_audit: dict[str, int] | None = None
    pair: dict[str, int] | None = None
    preflight: dict[str, int | float | str] = field(default_factory=dict)  # a str only for a reason safe to log
    cached_tokens: int | None = None
    prompt_ms: float | None = None
    predicted_ms: float | None = None
    calls: list[dict[str, Any]] = field(default_factory=list)

    def account(self, completion: Completion, phase: Phase, wall_ms: float | None = None,
                slot: int | None = None) -> None:
        """One call of the model, counted: `slot` is where it was placed, to tell from the log which calls shared
        the model server and whether they wrote side by side (rfc/116)."""
        self.prompt_tokens += completion.prompt_tokens
        self.completion_tokens += completion.completion_tokens
        call: dict[str, Any] = {"phase": Phase.REPLY if phase is Phase.STEP and not completion.tool_calls else phase,
                                "promptN": completion.prompt_tokens, "genN": completion.completion_tokens,
                                "capped": completion.finish_reason == "length",
                                **({"looped": True} if completion.looped else {}),
                                **({"reasoned": True} if completion.reasoned else {})}
        if (t := completion.timings) is not None:
            self.cached_tokens = (self.cached_tokens or 0) + t.cached_tokens
            self.prompt_ms = (self.prompt_ms or 0.0) + t.prompt_ms
            self.predicted_ms = (self.predicted_ms or 0.0) + t.predicted_ms
            call |= {"cachedN": t.cached_tokens, "promptMs": round(t.prompt_ms), "genMs": round(t.predicted_ms)}
        if wall_ms is not None:
            call["wallMs"] = round(wall_ms)
        if slot is not None:
            call["slot"] = slot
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
            "beyondRequest": state.beyond_request, "corrected": state.corrected, "tableFill": state.table_fill,
            "idle": state.idle,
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
            "pair": self.pair,
            "legalRetrieval": self.legal_retrieval,
            "preflight": self.preflight,
            "promptMs": _ms(self.prompt_ms), "predictedMs": _ms(self.predicted_ms),
            "calls": self.calls, "phaseTotals": phase_totals(self.calls),
        }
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
