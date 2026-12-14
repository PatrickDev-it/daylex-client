"""The client/server protocol: the run request, the events of its NDJSON stream and the components the server sends.

Owned here and nowhere else: the server builds every event through the constructors below, GET /v1/schema serves
the JSON Schema of all of it, and scripts/gen_dart.py turns the parts the app needs (the version, the component
names and the shape of their props) into Dart. A change here that breaks old clients bumps PROTOCOL_VERSION.
"""

from __future__ import annotations

import base64
import logging
import re
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from .kit.limits import MAX_DOCS, MAX_FILE_BYTES, MAX_INLINE_FILE_BYTES

PROTOCOL_VERSION = 2
PROTOCOL_HEADER = "X-Protocol-Version"
HEALTH_PATH = "/health"
SCHEMA_PATH = "/v1/schema"
TOOLS_PATH = "/v1/tools"
RUNS_PATH = "/v1/agent/runs"
TOOL_RESULTS_PATH = RUNS_PATH + "/{session_id}/tool-results"
# A run that outlives its connection (rfc/117): asked for with RESUME_HEADER, named by RUN_ID_HEADER in the answer; its
# lines after the n-th at RUN_EVENTS_PATH?run=<id>&after=<n>, stopped at RUN_STOP_PATH.
RESUME_HEADER = "X-Run-Resume"
RUN_ID_HEADER = "X-Run-Id"
RUN_EVENTS_PATH = RUNS_PATH + "/{session_id}/events"
RUN_STOP_PATH = RUNS_PATH + "/{session_id}/stop"
# How long a run goes on with nobody reading it, and an ended one keeps its last lines: the app asks for them as long.
RESUME_GRACE_S = 120
ATTACHMENTS_PATH = "/v1/sessions/{session_id}/attachments"
# A file sent in chunks: started here, each chunk PUT at its offset to UPLOAD_PATH, then read at UPLOAD_PATH/complete.
UPLOADS_PATH = "/v1/sessions/{session_id}/uploads"
UPLOAD_PATH = UPLOADS_PATH + "/{upload_id}"
SOURCE_PATH = "/v1/sessions/{session_id}/source"
DOCUMENT_REVIEW_PATH = "/v1/documents/review"
TOOL_RESULT_TIMEOUT_S = 900
MAX_PROMPT_CHARS = 20_000
# The base64 of the largest file sent whole: a longer one could only be refused, after decoding it.
MAX_UPLOAD_CHARS = 4 * -(-MAX_INLINE_FILE_BYTES // 3)
MAX_HISTORY_TURNS = 200
MAX_SESSION_ID_CHARS = 128
MAX_ATTACHMENT_BYTES = 140 * 1024 * 1024
MAX_PAGE_WORDS = 500


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str
    # The digest of a card the app shows (norms, case analysis): what the tools read, for the 9B's follow-ups under
    # the local planner, never for Claude (rfc/113, rule 4 of AGENTS.md).
    card: bool = False


class Attachment(BaseModel):
    name: str = Field(max_length=256)
    mimeType: str = Field(max_length=128)
    data: str = Field(default="", max_length=MAX_UPLOAD_CHARS)


class DocumentReviewRequest(BaseModel):
    document: dict[str, Any]
    pdf: str | None = Field(default=None, max_length=56_000_000)


class PlannerSelection(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    model: Literal["claude-opus-5-5", "claude-sonnet-5-5"]
    effort: Literal["low", "medium", "high"]


class RunRequest(BaseModel):
    """POST /v1/agent/runs."""

    sessionId: str = Field(min_length=1, max_length=MAX_SESSION_ID_CHARS)
    prompt: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS)
    document: dict[str, Any] | None = None
    currentPage: int | None = None
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_DOCS)
    history: list[Turn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)
    plannerSelection: PlannerSelection | None = None
    sourceLinksVersion: Literal[0, 1] = 0
    # The export_file formats this app writes (rfc/051): none from an app before it, which writes PDF only. A name
    # this server does not know is kept out of the run, never refused: a newer app still runs.
    exportFormats: list[Annotated[str, Field(max_length=16)]] = Field(default_factory=list, max_length=32)
    # 1 from an app that styles its documents (rfc/055): it is offered set_style, set_header_footer and format_block.
    secondaryEditor: bool = False
    inlineHighlight: Literal[0, 1] = 0
    documentStyle: Literal[0, 1] = 0


class ToolResultRequest(BaseModel):
    """POST /v1/agent/runs/{sessionId}/tool-results."""

    callId: str = Field(min_length=1, max_length=128)
    result: dict[str, Any]


class RunStopRequest(BaseModel):
    """POST /v1/agent/runs/{sessionId}/stop: the run the app started, by the id the server gave it (RUN_ID_HEADER)."""

    run: str = Field(min_length=1, max_length=64)


class UploadRequest(BaseModel):
    """POST /v1/sessions/{sessionId}/attachments."""

    name: str = Field(min_length=1, max_length=256)
    mimeType: str = Field(default="", max_length=128)
    data: str = Field(min_length=1, max_length=MAX_UPLOAD_CHARS)


class UploadStart(BaseModel):
    """POST /v1/sessions/{sessionId}/uploads: a file the app sends next, in chunks."""

    name: str = Field(min_length=1, max_length=256)
    mimeType: str = Field(default="", max_length=128)
    size: int = Field(ge=1, le=MAX_FILE_BYTES)


def decode_file(data: str) -> bytes:
    """The bytes of a base64 `data` field; raises ValueError (binascii.Error is one) when it is not base64."""
    return base64.b64decode(data, validate=False)


class Step(StrEnum):
    """What a status event reports. The label is for people and may change; the kind is what code relies on."""

    ATTACHMENTS = "attachments"
    QUEUED = "queued"
    CONTEXT_TRIMMED = "context_trimmed"
    THINKING = "thinking"
    TOOL_PREP = "tool_prep"
    WRITING = "writing"
    DRAFT_REJECTED = "draft_rejected"
    CONSULT_ATTACHMENTS = "consult_attachments"
    CONSULT_SOURCES = "consult_sources"
    RETRY = "retry"
    SPLIT = "split"
    RELANGUAGE = "relanguage"
    REREAD = "reread"
    SELF_CHECK = "self_check"
    CRITIQUE_RETRY = "critique_retry"
    CLAIMS_RETRY = "claims_retry"
    REPLY_CHECK = "reply_check"
    NORMS = "norms"
    TERMS_RECHECK = "terms_recheck"
    ANALYSIS = "analysis"
    ANALYSIS_VERIFY = "analysis_verify"
    ANALYSIS_SKIPPED = "analysis_skipped"
    CHECKLIST = "checklist"
    CHECKLIST_READY = "checklist_ready"
    JUDGMENT_STRUCTURE = "judgment_structure"
    MATRIX = "matrix"
    MATRIX_PART = "matrix_part"
    MATRIX_READY = "matrix_ready"
    CLAIMS_CHECK = "claims_check"
    CRITIQUE_VERIFY = "critique_verify"
    DEGRADED = "degraded"


QUIET_STEPS = frozenset({Step.THINKING, Step.TOOL_PREP, Step.CONTEXT_TRIMMED})

ACTIVITY_LABELS = {
    "thinking": "Esamino la richiesta",
    "reading": "Esamino il fascicolo",
    "comparing": "Confronto i documenti",
    "sources": "Consulto le fonti",
    "drafting": "Preparo l’atto",
    "checking": "Verifico i riferimenti",
    "waiting": "Richiesta in attesa",
    "warning": "Materiale da verificare",
}
ACTIVITY_BY_STEP = {
    step: activity for activity, steps in {
        "thinking": (Step.THINKING, Step.TOOL_PREP, Step.CONTEXT_TRIMMED, Step.RETRY, Step.ANALYSIS_SKIPPED),
        "reading": (Step.ATTACHMENTS, Step.CONSULT_ATTACHMENTS, Step.REREAD, Step.JUDGMENT_STRUCTURE,
                    ),
        "comparing": (Step.MATRIX, Step.MATRIX_PART, Step.MATRIX_READY, Step.ANALYSIS),
        "sources": (Step.CONSULT_SOURCES, Step.NORMS),
        "drafting": (Step.WRITING, Step.SPLIT),
        "checking": (Step.DRAFT_REJECTED, Step.RELANGUAGE, Step.SELF_CHECK, Step.CRITIQUE_RETRY,
                     Step.CLAIMS_RETRY, Step.REPLY_CHECK, Step.TERMS_RECHECK,
                     Step.ANALYSIS_VERIFY, Step.CHECKLIST, Step.CHECKLIST_READY,
                     Step.CLAIMS_CHECK, Step.CRITIQUE_VERIFY),
        "waiting": (Step.QUEUED,),
        "warning": (Step.DEGRADED,),
    }.items() for step in steps
}

PUBLIC_PROGRESS_DETAILS = frozenset({Step.WRITING, Step.JUDGMENT_STRUCTURE, Step.MATRIX_PART,
                                     Step.CLAIMS_CHECK, Step.DEGRADED, Step.ANALYSIS, Step.NORMS, Step.CHECKLIST})
PUBLIC_PROGRESS_LABELS = frozenset({Step.WRITING, Step.ATTACHMENTS, Step.JUDGMENT_STRUCTURE,
                                    Step.MATRIX_PART, Step.ANALYSIS, Step.CLAIMS_CHECK})
PUBLIC_STEP_LABELS = {
    Step.RETRY: "Riprendo l’elaborazione", Step.SPLIT: "Preparo il documento in più parti",
    Step.DRAFT_REJECTED: "Correggo la bozza prima di applicarla",
    Step.RELANGUAGE: "Controllo la lingua italiana", Step.REREAD: "Rileggo gli allegati",
    Step.SELF_CHECK: "Controllo il lavoro svolto", Step.CRITIQUE_RETRY: "Completo le correzioni richieste",
    Step.CLAIMS_RETRY: "Correggo i riferimenti ai documenti", Step.REPLY_CHECK: "Controllo la risposta e le fonti",
    Step.TERMS_RECHECK: "Ricontrollo il calcolo dei termini", Step.ANALYSIS_VERIFY: "Verifico i collegamenti sugli atti",
    Step.ANALYSIS_SKIPPED: "Proseguo senza analisi strutturata", Step.CHECKLIST: "Individuo i punti da correggere",
    Step.CHECKLIST_READY: "Punti da correggere individuati", Step.MATRIX: "Confronto le parti della sentenza",
    Step.MATRIX_READY: "Confronto documentale completato", Step.CRITIQUE_VERIFY: "Verifico le correzioni sul documento",
    Step.NORMS: "Preparo i riferimenti normativi",
}


class Component(StrEnum):
    """Rich cards the server sends in ui events (the app has more of its own)."""

    NORMS = "norms"
    CASE_ANALYSIS = "case_analysis"
    MATRIX = "matrix"


class _Props(BaseModel):
    model_config = ConfigDict(extra="forbid")


class NormRow(_Props):
    ref: str
    rubrica: str
    act: str
    origin: str
    summary: str
    link: str
    why: str
    fit: Literal["full", "doubtful", "unfit", "unrated"]
    warning: str | None = None
    text: str
    vigenza: str
    url: str


class DiscardedNorm(_Props):
    ref: str
    rubrica: str
    reason: str
    url: str


class NormsProps(_Props):
    """The verified norms a reply relies on, each expandable: what it says, how it applies to the facts, why it and
    not the neighbouring ones, where it came from, the official text."""

    title: str
    norms: list[NormRow]
    discarded: list[DiscardedNorm]
    digest: str


class FactElement(_Props):
    kind: Literal["fact"]
    doc: int
    name: str
    page: int
    quote: str


class NormElement(_Props):
    kind: Literal["norm"]
    ref: str
    rubrica: str
    url: str


class Link(_Props):
    id: str
    degree: int
    title: str
    elements: list[Annotated[FactElement | NormElement, Field(discriminator="kind")]]
    reasoning: str
    effect: str


class Strategy(_Props):
    party: str | None
    kind: str | None
    title: str
    move: str
    links: list[str]
    counter: str


class Parties(_Props):
    client: str
    opponent: str


class CaseAnalysisProps(_Props):
    """Links between the facts of the case file and the norms by degree, each anchored to quotes, and attack and
    defence strategies for both sides built on them."""

    title: str
    parties: Parties
    links: list[Link]
    strategies: list[Strategy]
    norms: list[NormRow]
    dropped: list[str]
    documents: int
    digest: str


class MatrixSection(_Props):
    title: str
    items: list[str]


class MatrixProps(_Props):
    """What an attached judgment proves, decides and why, and what the parties argued, each entry with its page,
    built before the writing."""

    title: str
    pages: list[int]
    sections: list[MatrixSection]
    digest: str | None = None


PROPS: dict[Component, type[_Props]] = {
    Component.NORMS: NormsProps,
    Component.CASE_ANALYSIS: CaseAnalysisProps,
    Component.MATRIX: MatrixProps,
}


class StatusEvent(BaseModel):
    type: Literal["status"] = "status"
    kind: Step
    label: str
    detail: str = ""
    quiet: bool = False


class TextEvent(BaseModel):
    type: Literal["text"] = "text"
    text: str


class ToolCallEvent(BaseModel):
    """The app runs the tool and answers at /v1/agent/runs/{sessionId}/tool-results."""

    type: Literal["tool_call"] = "tool_call"
    id: str
    name: str
    arguments: dict[str, Any]


class UiEvent(BaseModel):
    type: Literal["ui"] = "ui"
    component: Component
    props: dict[str, Any]


class DoneEvent(BaseModel):
    type: Literal["done"] = "done"


class EvidenceEvent(BaseModel):
    type: Literal["evidence"] = "evidence"
    audit: dict[str, Any]


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    message: str


class DraftEvent(BaseModel):
    """The document the model is writing, while it writes it (rfc/114): `text` goes on from what the app shows of the
    draft, or replaces it with `reset`. `call` numbers the calls of one generation (rfc/117): a new number is a new
    draft. The call that applies it, or the turn's end, closes it. An app that does not know it skips it."""

    type: Literal["draft"] = "draft"
    name: str
    text: str
    reset: bool = False
    call: int = 0


# The line the app appends to a prompt it sends with attachments, naming their files (AttachmentsLine): the app's text,
# not the lawyer's, and the files' names are what the tools read (rules 3 and 4 of AGENTS.md).
ATTACHMENTS_MARKER = "\n\n📎 "

# A variable as the text of a turn writes it, {NAME}: the app shows its value in its place (rfc/113 §3).
VARIABLE_NAME = r"[A-Z][A-Z0-9_]{1,31}"
VARIABLE = re.compile(rf"\{{({VARIABLE_NAME})\}}")


class VariablesEvent(BaseModel):
    """Values the app shows in place of their names, {NAME} in the text of the turn (rfc/113 §3): sent before the
    text that uses them, kept by the app with the conversation. The history the app sends back is the text as
    written, names and not values."""

    type: Literal["variables"] = "variables"
    values: dict[str, str]


class PlanState(StrEnum):
    """Where one step of Claude's plan stands (rfc/113): the app ticks it off as the work goes."""

    PENDING = "pending"
    RUNNING = "running"
    DONE = "done"
    FAILED = "failed"


class PlanItem(BaseModel):
    text: str
    state: PlanState


class PlanEvent(BaseModel):
    """Claude's plan of the turn as a to-do list (rfc/113): the steps it said it would take, each where it stands.
    Sent whole at every change, the newest replacing the last; the app keeps it with the chat and never sends it
    back. Its text may name variables, shown with their values like the reply's."""

    type: Literal["plan"] = "plan"
    items: list[PlanItem]


class PingEvent(BaseModel):
    """Keeps the connection alive; clients ignore it."""

    type: Literal["ping"] = "ping"


Event = Annotated[StatusEvent | TextEvent | ToolCallEvent | UiEvent | DoneEvent | EvidenceEvent | ErrorEvent
                  | VariablesEvent | PlanEvent | DraftEvent | PingEvent, Field(discriminator="type")]
EVENT = TypeAdapter(Event)


DONE: dict[str, Any] = {"type": "done"}


def evidence(audit: dict[str, Any]) -> dict[str, Any]:
    return EvidenceEvent(audit=audit).model_dump()
PING: dict[str, Any] = {"type": "ping"}


def status(kind: Step, label: str, detail: str = "") -> dict[str, Any]:
    return {"type": "status", "kind": kind.value, "label": label, "detail": detail, "quiet": kind in QUIET_STEPS}


def public_event(event: dict[str, Any]) -> dict[str, Any]:
    """Project internal status details into the user's task vocabulary at the transport boundary."""
    if event.get("type") != "status":
        return event
    kind = Step(event["kind"])
    label = event["label"] if kind in PUBLIC_PROGRESS_LABELS else PUBLIC_STEP_LABELS.get(
        kind, ACTIVITY_LABELS[ACTIVITY_BY_STEP[kind]])
    return {**event, "label": label.replace("Matrice:", "Analisi documentale:"),
            "detail": event.get("detail", "") if kind in PUBLIC_PROGRESS_DETAILS else ""}


def text(chunk: str) -> dict[str, Any]:
    return {"type": "text", "text": chunk}


def tool_call(call_id: str, name: str, arguments: dict[str, Any]) -> dict[str, Any]:
    return {"type": "tool_call", "id": call_id, "name": name, "arguments": arguments}


def ui(component: Component, props: dict[str, Any]) -> dict[str, Any]:
    try:
        PROPS[component].model_validate(props)
    except ValidationError:
        logging.getLogger(__name__).exception("%s props do not match the protocol", component.value)
    return {"type": "ui", "component": component.value, "props": props}


def variables(values: dict[str, str]) -> dict[str, Any]:
    return {"type": "variables", "values": values}


def plan(items: list[dict[str, str]]) -> dict[str, Any]:
    return {"type": "plan", "items": [{"text": item["text"], "state": str(item["state"])} for item in items]}


def draft(name: str, text: str, reset: bool, call: int = 0) -> dict[str, Any]:
    return {"type": "draft", "name": name, "text": text, "reset": reset, "call": call}


def error(message: str) -> dict[str, Any]:
    return {"type": "error", "message": message}


def clarification(title: str, reason: str, alternatives: tuple[str, ...] | list[str] = ()) -> dict[str, Any]:
    sections = [{"title": title, "items": [reason]}]
    digest = [title, reason]
    if alternatives:
        options = [f"{i}. {s}" for i, s in enumerate(alternatives, 1)]
        sections.append({"title": "Passaggi possibili", "items": options})
        digest.extend(options)
    return ui(Component.MATRIX, {"title": "Dato da chiarire", "pages": [],
        "sections": sections, "digest": "\n".join(digest)})


def schema() -> dict[str, Any]:
    """GET /v1/schema: everything a client needs to speak to this server, as JSON Schema."""
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "header": PROTOCOL_HEADER,
        "requests": {"run": RunRequest.model_json_schema(), "toolResult": ToolResultRequest.model_json_schema(),
                     "stop": RunStopRequest.model_json_schema(),
                     "upload": UploadRequest.model_json_schema(),
                     "documentReview": DocumentReviewRequest.model_json_schema()},
        "event": EVENT.json_schema(),
        "quietSteps": sorted(QUIET_STEPS),
        "components": {c.value: PROPS[c].model_json_schema() for c in Component},
    }
