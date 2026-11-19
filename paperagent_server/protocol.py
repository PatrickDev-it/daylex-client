"""The client/server protocol: the run request, the events of its NDJSON stream and the components the server sends.

Owned here and nowhere else: the server builds every event through the constructors below, GET /v1/schema serves
the JSON Schema of all of it, and scripts/gen_dart.py turns the parts the app needs (the version, the component
names and the shape of their props) into Dart. A change here that breaks old clients bumps PROTOCOL_VERSION.
"""

from __future__ import annotations

import base64
import logging
from enum import StrEnum
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, ValidationError

from .kit.limits import MAX_DOCS

# Sent by the app in PROTOCOL_HEADER; a server that speaks another version refuses the request.
PROTOCOL_VERSION = 1
PROTOCOL_HEADER = "X-Protocol-Version"
# The endpoints (app.py serves them, client.py calls them); {session_id} is filled by the router or by `.format`.
HEALTH_PATH = "/health"
SCHEMA_PATH = "/v1/schema"
TOOLS_PATH = "/v1/tools"
RUNS_PATH = "/v1/agent/runs"
TOOL_RESULTS_PATH = RUNS_PATH + "/{session_id}/tool-results"
ATTACHMENTS_PATH = "/v1/sessions/{session_id}/attachments"
SOURCE_PATH = "/v1/sessions/{session_id}/source"
DOCUMENT_REVIEW_PATH = "/v1/documents/review"
# How long the server waits for the app's result of a tool call, an approval included; past it the run goes on
# without. The app lets an approval lapse a little before, so a late "yes" never runs what the server gave up on.
TOOL_RESULT_TIMEOUT_S = 900
# What one run request may carry: the app keeps within them rather than meet a 422.
MAX_PROMPT_CHARS = 20_000
MAX_HISTORY_TURNS = 200
MAX_SESSION_ID_CHARS = 128
# The files one request may carry, decoded, and what the app holds in memory at once: MAX_BODY_BYTES
# (deploy/api.env) must take them base64-encoded with the rest of the request (tests/test_config.py checks it).
MAX_ATTACHMENT_BYTES = 140 * 1024 * 1024
# What one page of a document holds: the app's PDF renderer lays each page on one A4 sheet, and the model's
# output budget per call fits about this much. The guides tell the model this number; it writes one page per call.
MAX_PAGE_WORDS = 500


# -- requests ----------------------------------------------------------------------------------------------------


class Turn(BaseModel):
    role: Literal["user", "assistant"]
    text: str


class Attachment(BaseModel):
    name: str = Field(max_length=256)
    mimeType: str = Field(max_length=128)
    data: str = ""


class DocumentReviewRequest(BaseModel):
    document: dict[str, Any]
    pdf: str | None = Field(default=None, max_length=56_000_000)


class RunRequest(BaseModel):
    """POST /v1/agent/runs."""

    sessionId: str = Field(min_length=1, max_length=MAX_SESSION_ID_CHARS)
    prompt: str = Field(min_length=1, max_length=MAX_PROMPT_CHARS)
    document: dict[str, Any] | None = None
    currentPage: int | None = None
    # Already uploaded files come by name only (data ""); the server has them in the case file.
    attachments: list[Attachment] = Field(default_factory=list, max_length=MAX_DOCS)
    history: list[Turn] = Field(default_factory=list, max_length=MAX_HISTORY_TURNS)
    sourceLinksVersion: Literal[0, 1] = 0  # optional opt-in; older apps retain their existing links


class ToolResultRequest(BaseModel):
    """POST /v1/agent/runs/{sessionId}/tool-results."""

    callId: str = Field(min_length=1, max_length=128)
    result: dict[str, Any]


class UploadRequest(BaseModel):
    """POST /v1/sessions/{sessionId}/attachments."""

    name: str = Field(min_length=1, max_length=256)
    mimeType: str = Field(default="", max_length=128)
    data: str = Field(min_length=1)


def decode_file(data: str) -> bytes:
    """The bytes of a base64 `data` field; raises ValueError (binascii.Error is one) when it is not base64."""
    return base64.b64decode(data, validate=False)


# -- status kinds ------------------------------------------------------------------------------------------------


class Step(StrEnum):
    """What a status event reports. The label is for people and may change; the kind is what code relies on."""

    ATTACHMENTS = "attachments"                  # reading the files sent with the run, with progress
    QUEUED = "queued"                            # waiting for a free model slot
    CONTEXT_TRIMMED = "context_trimmed"          # older context was shortened to fit
    THINKING = "thinking"                        # heartbeat while the model works (quiet)
    TOOL_PREP = "tool_prep"                      # the model started a tool call (quiet)
    WRITING = "writing"                          # what a tool call is writing so far, with the word count
    DRAFT_REJECTED = "draft_rejected"            # a tool call failed the checks; detail is the reason
    CONSULT_ATTACHMENTS = "consult_attachments"  # searching or reading the case file
    CONSULT_SOURCES = "consult_sources"          # searching the legal library
    RETRY = "retry"                              # the model's step failed and is tried again
    SPLIT = "split"                              # a document too long for one call is written in parts
    RELANGUAGE = "relanguage"                    # the reply was not Italian and is rewritten
    REREAD = "reread"                            # the reply ignored the attachments and is redone
    SELF_CHECK = "self_check"                    # the model is asked to check its work
    CRITIQUE_RETRY = "critique_retry"            # points of the critique are still open
    CLAIMS_RETRY = "claims_retry"                # claims about a judgment did not hold
    REPLY_CHECK = "reply_check"                  # the reply is compared with the edits made
    NORMS = "norms"                              # explaining the norms the reply used
    TERMS_RECHECK = "terms_recheck"              # a term computation is checked again
    ANALYSIS = "analysis"                        # linking the case file's facts to norms
    ANALYSIS_VERIFY = "analysis_verify"          # checking every link against the documents
    ANALYSIS_SKIPPED = "analysis_skipped"        # the structured analysis failed; plain answer follows
    CHECKLIST = "checklist"                      # splitting a critique into points
    CHECKLIST_READY = "checklist_ready"          # the points to fix; detail lists them
    JUDGMENT_STRUCTURE = "judgment_structure"    # the sections of an attached judgment
    MATRIX = "matrix"                            # building a judgment's matrix
    MATRIX_PART = "matrix_part"                  # one part of the matrix read
    MATRIX_READY = "matrix_ready"                # the matrix is built
    CLAIMS_CHECK = "claims_check"                # checking what the document attributes to a judgment
    CRITIQUE_VERIFY = "critique_verify"          # checking every point of the critique on the document
    DEGRADED = "degraded"                        # the run goes on without something it needs; detail says what


# Connection/model heartbeats do not create another operation in the conversation.
QUIET_STEPS = frozenset({Step.THINKING, Step.TOOL_PREP, Step.CONTEXT_TRIMMED})

# One presentation vocabulary, also generated into Dart. Kinds remain diagnostic identities.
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

# Operational counts/locations are safe to show; rejection instructions and internal prompts are not.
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


# -- components --------------------------------------------------------------------------------------------------


class Component(StrEnum):
    """Rich cards the server sends in ui events (the app has more of its own)."""

    NORMS = "norms"
    CASE_ANALYSIS = "case_analysis"
    MATRIX = "matrix"


class _Props(BaseModel):
    # Forbid: a field the builders add without declaring it here fails the tests instead of reaching the app unseen.
    model_config = ConfigDict(extra="forbid")


class NormRow(_Props):
    ref: str
    rubrica: str
    act: str
    origin: str
    summary: str
    link: str
    why: str
    # "unrated": the reading gave no judgement - never shown as "pertinente".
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
    degree: int  # 1 evident, 2 perceptible, 3 not obvious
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


PROPS: dict[Component, type[_Props]] = {
    Component.NORMS: NormsProps,
    Component.CASE_ANALYSIS: CaseAnalysisProps,
    Component.MATRIX: MatrixProps,
}


# -- events ------------------------------------------------------------------------------------------------------


class StatusEvent(BaseModel):
    type: Literal["status"] = "status"
    kind: Step
    label: str
    detail: str = ""
    quiet: bool = False  # derived from kind (QUIET_STEPS), so a client can show it without knowing every kind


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
    props: dict[str, Any]  # shaped by PROPS[component]


class DoneEvent(BaseModel):
    type: Literal["done"] = "done"


class EvidenceEvent(BaseModel):
    type: Literal["evidence"] = "evidence"
    audit: dict[str, Any]


class ErrorEvent(BaseModel):
    type: Literal["error"] = "error"
    message: str


class PingEvent(BaseModel):
    """Keeps the connection alive; clients ignore it."""

    type: Literal["ping"] = "ping"


Event = Annotated[StatusEvent | TextEvent | ToolCallEvent | UiEvent | DoneEvent | EvidenceEvent | ErrorEvent | PingEvent,
                  Field(discriminator="type")]
EVENT = TypeAdapter(Event)


# The constructors the server builds its events with: plain dicts, ready for json.dumps.

DONE: dict[str, Any] = {"type": "done"}


def evidence(audit: dict[str, Any]) -> dict[str, Any]:
    return EvidenceEvent(audit=audit).model_dump()
PING: dict[str, Any] = {"type": "ping"}


def status(kind: Step, label: str, detail: str = "") -> dict[str, Any]:
    return {"type": "status", "kind": kind.value, "label": label, "detail": detail, "quiet": kind in QUIET_STEPS}


def public_event(event: dict[str, Any]) -> dict[str, Any]:
    """Project internal status details into the lawyer's task vocabulary at the transport boundary."""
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
        # Sent all the same: the app renders what it can, and the log says where the builder and the schema split.
        logging.getLogger(__name__).exception("%s props do not match the protocol", component.value)
    return {"type": "ui", "component": component.value, "props": props}


def error(message: str) -> dict[str, Any]:
    return {"type": "error", "message": message}


def schema() -> dict[str, Any]:
    """GET /v1/schema: everything a client needs to speak to this server, as JSON Schema."""
    return {
        "protocolVersion": PROTOCOL_VERSION,
        "header": PROTOCOL_HEADER,
        "requests": {"run": RunRequest.model_json_schema(), "toolResult": ToolResultRequest.model_json_schema(),
                     "upload": UploadRequest.model_json_schema(),
                     "documentReview": DocumentReviewRequest.model_json_schema()},
        "event": EVENT.json_schema(),
        "quietSteps": sorted(QUIET_STEPS),
        "components": {c.value: PROPS[c].model_json_schema() for c in Component},
    }
