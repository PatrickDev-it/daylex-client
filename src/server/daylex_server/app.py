"""HTTP API for the Daylex app.

  GET  /health                                   no auth; model + queue state, protocolVersion
  GET  /v1/schema                                the protocol as JSON Schema (requests, events, components)
  GET  /v1/tools                                 the document tools (app ToolSpec shape)
  POST /v1/agent/runs                            NDJSON stream of agent events
  POST /v1/agent/runs/{sessionId}/tool-results   {"callId": str, "result": {...}}
  GET  /v1/agent/runs/{sessionId}/events         ?run=&after=: a resumable run's lines after the n-th (rfc/117)
  POST /v1/agent/runs/{sessionId}/stop           {"run": str}
  POST   /v1/sessions/{sessionId}/attachments    {"name","mimeType","data"(base64)} -> the document's card
  GET    /v1/sessions/{sessionId}/attachments    the conversation's case file, one card per document
  DELETE /v1/sessions/{sessionId}/attachments[/{ref}]  one document (name or number), or all of them

Stream events, one JSON object per line, are defined in protocol.py. A client that sends X-Protocol-Version
must speak this server's version. Every /v1 request carries the host's token or a user's access key (access.py);
with a key, the sessionId is the holder's own: two users never reach each other's conversations.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import logging
import re
import secrets
import time
import traceback
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing, asynccontextmanager, contextmanager
from pathlib import Path
from typing import Any

from fastapi import APIRouter, Depends, FastAPI, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, JSONResponse, Response, StreamingResponse
from pydantic import Field
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from . import __version__, protocol
from .access import AccessKeys, digest, planner_holder
from .access import read as read_access_keys
from .agent.admission import PreflightError
from .agent.capability import CapabilityGate
from .agent.capacity import Capacity
from .agent.conductor import SERVICE_ERROR, Conductor
from .agent.feeds import Feeds
from .agent.runs import RunManager
from .agent.scheduler import Scheduler, pinging
from .agent.scope import is_clearly_unrelated
from .agent.situations import Say, Situation, preflight
from .agent.voice import VOICELESS
from .casefile.case_retrieval import CaseProvider
from .casefile.document_review import ReviewUnavailable
from .casefile.fascicolo import AttachmentError, Store, UploadOffset
from .fingerprint import source_sha
from .kit.config import Settings
from .kit.ingestion import IngestionBusy
from .kit.limits import UPLOAD_CHUNK_BYTES
from .kit.llm import LlmClient, model_server_props
from .legal.evidence import citation, verify_citation
from .legal.library import Library
from .legal.obligations import Obligation, StrictModel, evaluate
from .legal.retrieval import LegalProvider
from .legal.temporal import resolve
from .operations.operations import DeviceDenied, OperationsStore
from .operations.operations_api import AdministrativeBoundary, OperationsTiming
from .operations.operations_api import routes as operations_routes
from .operations_contract import AREA_HEADER, AREAS, CONSENT_HEADER, DEVICE_HEADER, DISCLOSURE_VERSION, PRESENCE_PATH
from .protocol import (
    ATTACHMENTS_PATH,
    DOCUMENT_REVIEW_PATH,
    HEALTH_PATH,
    MAX_SESSION_ID_CHARS,
    PROTOCOL_HEADER,
    PROTOCOL_VERSION,
    RESUME_HEADER,
    RUN_EVENTS_PATH,
    RUN_ID_HEADER,
    RUN_STOP_PATH,
    RUNS_PATH,
    SCHEMA_PATH,
    SOURCE_PATH,
    TOOL_RESULTS_PATH,
    TOOLS_PATH,
    DocumentReviewRequest,
    RunRequest,
    RunStopRequest,
    ToolResultRequest,
    UploadRequest,
    decode_file,
)
from .tools import APP_TOOLS, capability_catalog

log = logging.getLogger(__name__)
PURGE_INTERVAL_S = 6 * 3600


def _log_to_journal() -> None:
    """uvicorn sets up only its own loggers. The package's info lines (the configuration read at start, the
    purges) reach the journal too, without httpx's line for every llama-server request."""
    package = logging.getLogger("daylex_server")
    if not package.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)s:     %(name)s: %(message)s"))
        package.addHandler(handler)
        package.setLevel(logging.INFO)
        package.propagate = False


_log_to_journal()


# The code this server runs, in /health: an eval report says what it measured.
SOURCE_SHA = source_sha(Path(__file__).parent)


def create_app(settings: Settings | None = None) -> FastAPI:
    """The API. With no `settings` the deploy env is read at start (a missing key stops it there, named); either
    way the model server's own figures are added then."""

    @asynccontextmanager
    async def lifespan(app: FastAPI) -> AsyncIterator[None]:
        base = settings or Settings.from_env()
        configured = base.with_model_server(await model_server_props(base.llm_url))
        log.info("llama-server %s: %s, %d slots x %d tokens", configured.llm_build, configured.model,
                 configured.parallel, configured.ctx_per_slot)
        app.state.settings = configured
        app.state.keys = AccessKeys(configured.access_keys)
        app.state.operations = OperationsStore(Path(configured.operations_db)) if configured.operations_db else None
        if app.state.operations:
            app.state.operations.import_accounts(read_access_keys(Path(configured.access_keys)))
            app.state.operations.interrupt_pending()
            app.state.operations.purge(days=configured.analytics_retention_days)
        llm = LlmClient(configured)
        small_llm = None
        small_scheduler = None
        if configured.capability_llm_url:
            small_settings = dataclasses.replace(configured, llm_url=configured.capability_llm_url,
                                                 model=configured.capability_model, lang_bias="", sampling=())
            small_settings = small_settings.with_model_server(await model_server_props(small_settings.llm_url))
            small_llm = LlmClient(small_settings)
            small_scheduler = Scheduler(small_settings, small_llm)
        partner_llm = None
        partner = None
        if configured.pair_roles and configured.partner_llm_url != configured.llm_url:
            partner_settings = dataclasses.replace(configured, llm_url=configured.partner_llm_url,
                                                   model=configured.partner_model,
                                                   lang_bias=configured.partner_lang_bias,
                                                   sampling=configured.partner_sampling)
            partner_settings = partner_settings.with_model_server(await model_server_props(partner_settings.llm_url))
            log.info("pair partner %s: %s, %d slots x %d tokens, roles %s", partner_settings.llm_build,
                     partner_settings.model, partner_settings.parallel, partner_settings.ctx_per_slot,
                     ",".join(sorted(configured.pair_roles)))
            partner_llm = LlmClient(partner_settings)
            partner = Scheduler(partner_settings, partner_llm)
        runs = RunManager(configured, llm, Library(configured.legal_db),
                          Store(configured.fascicoli_dir, configured.fascicolo_ttl_days),
                          intent_scheduler=small_scheduler, partner=partner)
        app.state.runs = runs
        runs.capability = CapabilityGate(runs.scheduler, small_scheduler, capability_catalog(configured))

        async def warm_up() -> None:
            if not await runs.warm_up():
                log.warning("warm-up failed: the first requests pay the shared prompt cold")

        async def purge() -> None:
            while True:
                try:
                    if removed := await runs.purge_case_files():
                        log.info("purged %d expired case files", removed)
                    if app.state.operations:
                        await asyncio.to_thread(app.state.operations.purge, days=configured.analytics_retention_days)
                except Exception:
                    log.exception("case-file purge failed")
                await asyncio.sleep(PURGE_INTERVAL_S)

        warming = asyncio.create_task(warm_up())
        purging = asyncio.create_task(purge())
        try:
            yield
        finally:
            warming.cancel()
            purging.cancel()
            await app.state.feeds.close()
            runs.close()
            await llm.close()
            if small_llm is not None:
                await small_llm.close()
            if partner_llm is not None:
                await partner_llm.close()

    app = FastAPI(title="Daylex", version=__version__, lifespan=lifespan, docs_url=None, redoc_url=None)
    app.state.capacity = Capacity()
    app.state.feeds = Feeds()
    app.state.bodies = BodyBudget(BODY_BUDGET_BYTES)
    app.state.review_capacity = Capacity(total=6, per_holder=2)
    app.add_middleware(BodyLimit)
    app.add_middleware(OperationsTiming)
    app.add_middleware(AdministrativeBoundary)
    app.include_router(router)
    app.include_router(operations_routes(caller))
    return app


TOO_LARGE = "Richiesta troppo grande."
KEY_REFUSED = "La chiave di accesso manca o non è valida: controllala nelle Impostazioni dell'app."
UNAUTHENTICATED_BODY_BYTES = 64 * 1024
# One file's upload: its base64, with room for its name and type. Refused at its declared length, before anything
# is read or decoded; the same for every caller, never a quota of one.
UPLOAD_BODY_BYTES = protocol.MAX_UPLOAD_CHARS + UNAUTHENTICATED_BODY_BYTES
# The large bodies the server holds at once, whoever sends them; a body past it waits BODY_WAIT_S for room, then is
# refused with 503 and the app retries. With the decoding and the reading of the files, about three times this in
# memory, within the service's MemoryMax=8G.
BODY_BUDGET_BYTES = 1024 * 1024 * 1024
BODY_WAIT_S = 60
BODY_POLL_S = 0.1
BUSY = "Il server sta ricevendo molti file: riprovo tra poco."


def _route(template: str) -> re.Pattern[str]:
    return re.compile(re.sub(r"\\{\w+\\}", "[^/]+", re.escape(template)) + "$")


_ONE_FILE, _ONE_CHUNK = _route(protocol.ATTACHMENTS_PATH), _route(protocol.UPLOAD_PATH)


def _route_body_bytes(method: str, path: str) -> int | None:
    """The routes that carry one file, each refused past its own size whatever MAX_BODY_BYTES allows."""
    if method == "POST" and _ONE_FILE.match(path):
        return UPLOAD_BODY_BYTES
    if method == "PUT" and _ONE_CHUNK.match(path):
        return UPLOAD_CHUNK_BYTES
    return None


class BodyBudget:
    """BODY_BUDGET_BYTES shared by every caller, never a quota of one: a user sending many files at once only waits
    behind the others. A body holds its share, its declared length or what of it arrived, until its answer starts."""

    def __init__(self, total: int) -> None:
        self.total = total
        self.taken = 0

    async def take(self, size: int, wait_s: float | None = None) -> int | None:
        """The bytes taken for a body of `size`, or None when no room came within `wait_s` (BODY_WAIT_S)."""
        size = min(size, self.total)
        deadline = time.monotonic() + (BODY_WAIT_S if wait_s is None else wait_s)
        while self.taken + size > self.total:
            if time.monotonic() >= deadline:
                return None
            await asyncio.sleep(BODY_POLL_S)
        self.taken += size
        return size

    def give(self, size: int) -> None:
        self.taken -= size


class BodyLimit:
    """MAX_BODY_BYTES (less on the routes of one file, _route_body_bytes), on the declared length and on the bytes
    actually received: a chunked request declares none. A large body waits for room in the BodyBudget.
    A large or undeclared body is read only for a known key. Pure ASGI, so a streamed response (the NDJSON of a
    run) passes through untouched."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        limit: int = scope["app"].state.settings.max_body_bytes
        most = _route_body_bytes(scope["method"], scope["path"])
        if most is not None:
            limit = min(limit, most)
        headers = Headers(scope=scope)
        length = headers.get("content-length")
        if length is not None and (not length.isdigit() or int(length) > limit):
            await JSONResponse({"detail": TOO_LARGE}, status_code=413)(scope, receive, send)
            return
        large = length is None or int(length) > UNAUTHENTICATED_BODY_BYTES
        if scope["method"] in ("POST", "PUT", "PATCH") and large and \
                _holder_of(Request(scope), headers.get("authorization", "")) is None:
            await JSONResponse({"detail": KEY_REFUSED}, status_code=401)(scope, receive, send)
            return
        # A declared body takes its length at the door; an undeclared one what has arrived, as it arrives.
        budget: BodyBudget | None = getattr(scope["app"].state, "bodies", None) \
            if large and scope["method"] in ("POST", "PUT", "PATCH") else None
        taken = 0
        if budget is not None:
            first = await budget.take(UNAUTHENTICATED_BODY_BYTES if length is None else int(length))
            if first is None:
                await JSONResponse({"detail": BUSY}, status_code=503, headers={"Retry-After": "5"})(scope, receive, send)
                return
            taken = first
        received = 0

        async def counted() -> Message:
            nonlocal received, taken
            message = await receive()
            received += len(message.get("body", b"")) if message["type"] == "http.request" else 0
            if received > limit:
                raise HTTPException(status_code=413, detail=TOO_LARGE)
            if budget is not None and received > taken:
                more = await budget.take(received - taken)
                if more is None:
                    raise HTTPException(status_code=503, detail=BUSY, headers={"Retry-After": "5"})
                taken += more
            return message

        async def answered(message: Message) -> None:
            nonlocal taken
            if message["type"] == "http.response.start" and budget is not None:
                budget.give(taken)
                taken = 0
            await send(message)

        try:
            await self.app(scope, counted, answered)
        finally:
            if budget is not None:
                budget.give(taken)


def _holder_of(request: Request, authorization: str) -> str | None:
    """"" for the host's own token, the holder's name for an access key, None for anything else."""
    scheme, _, token = authorization.partition(" ")
    if scheme.lower() != "bearer" or not token:
        return None
    if secrets.compare_digest(token.encode(), _settings(request).api_token.encode()):
        return ""
    store = getattr(request.app.state, "operations", None)
    if store:
        managed = store.key_holder(digest(token))
        if managed or _settings(request).managed_access:
            return managed
    return request.app.state.keys.holder(token)


def caller(request: Request, authorization: str = Header(default=""),
           protocol_version: str | None = Header(default=None, alias=PROTOCOL_HEADER)) -> str:
    """Who sends the request: "" for the host's own token, else the holder of the access key."""
    holder = _holder_of(request, authorization)
    if holder is None:
        raise HTTPException(status_code=401, detail=KEY_REFUSED)
    if protocol_version is not None and protocol_version != str(PROTOCOL_VERSION):
        raise HTTPException(status_code=409, detail="Questa versione dell'app non è compatibile con il server: "
                                                    "aggiornala.")
    store = getattr(request.app.state, "operations", None)
    if store and holder:
        key_hash = digest(authorization.partition(" ")[2])
        try:
            store.authorize(key_hash, holder, request.headers.get(DEVICE_HEADER, ""),
                            required=_settings(request).device_required)
        except DeviceDenied as exc:
            raise HTTPException(exc.status, str(exc)) from exc
        request.state.key_hash = key_hash
        area = request.headers.get(AREA_HEADER, "chat")
        area = area if area in AREAS else "chat"
        if request.url.path != PRESENCE_PATH and not hasattr(request.state, "operation_id"):
            request.state.operation_id = store.begin(key_hash, holder, area, request.method,
                                                    request.scope.get("route").path)
    if store and request.method == "POST" and (request.url.path in (RUNS_PATH, DOCUMENT_REVIEW_PATH)
                                                or request.url.path.endswith("/attachments")):
        status = store.status(holder)
        if status["maintenance"]:
            raise HTTPException(503, status["message"] or "Servizio in manutenzione. Riprova più tardi.",
                                headers={"Retry-After": "60"})
    return holder


def scoped(holder: str, session_id: str) -> str:
    """The session as the server keeps it: a key holder's own (access.valid_name forbids "/" in names)."""
    return f"{holder}/{session_id}" if holder else session_id


def _runs(request: Request) -> RunManager:
    return request.app.state.runs


def _settings(request: Request) -> Settings:
    return request.app.state.settings


@contextmanager
def _case_file_errors() -> Iterator[None]:
    """A refusal of the case file (a name, a size, a type) is the caller's to fix: 422 with its words."""
    try:
        yield
    except AttachmentError as e:
        raise HTTPException(status_code=422, detail=str(e)) from e
    except IngestionBusy as e:
        raise HTTPException(status_code=429, detail=str(e), headers={"Retry-After": "2"}) from e
    except LookupError as e:
        raise HTTPException(status_code=404, detail="Caricamento sconosciuto o scaduto: riparte da capo.") from e


router = APIRouter()


def _legal_library(request: Request) -> Library:
    library = _runs(request).library
    if not library.available:
        raise HTTPException(503, 'Fonti normative non disponibili')
    return library


class LegalResolution(StrictModel):
    act: str = Field(min_length=1, max_length=100)
    num: str = Field(min_length=1, max_length=40)
    as_of: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")


class LegalCitation(LegalResolution):
    quote: str = Field(default='', max_length=12000)
    start: int | None = Field(default=None, ge=0, strict=True)
    end: int | None = Field(default=None, ge=1, strict=True)


class SearchRequest(StrictModel):
    query: str = Field(min_length=1, max_length=12000)
    limit: int = Field(default=8, ge=1, le=40)
    mode: str = Field(default='', pattern=r'^(|bm25|dense|rrf|rerank)$')


class LegalSearch(SearchRequest):
    as_of: str = Field(default='', max_length=10)
    acts: list[str] = Field(default_factory=list, max_length=40)


@router.post('/v1/sessions/{session_id}/search', dependencies=[Depends(caller)])
def case_search(session_id: str, body: SearchRequest, request: Request, holder: str = Depends(caller)) -> dict:
    if not 1 <= len(session_id) <= MAX_SESSION_ID_CHARS:
        raise HTTPException(422, 'sessionId non valido')
    try:
        result = CaseProvider(_runs(request)._case_files(), scoped(holder, session_id)).retrieve(
            body.query, mode=body.mode, limit=body.limit)
        return {**result.record(), 'texts': {item.id: item.text for item in result.items}}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


class CaseCitation(StrictModel):
    source_sha256: str = Field(pattern=r'^[a-f0-9]{64}$')
    page: int = Field(ge=1, le=5000)
    quote: str = Field(default='', max_length=12000)
    start: int | None = Field(default=None, ge=0, strict=True)
    end: int | None = Field(default=None, ge=1, strict=True)
    expected_id: str = Field(default='', pattern=r'^(|citation:[a-f0-9]{64})$')


@router.post('/v1/sessions/{session_id}/citations', dependencies=[Depends(caller)])
def case_citation(session_id: str, body: CaseCitation, request: Request, holder: str = Depends(caller)) -> dict:
    try:
        result = _runs(request)._case_files().citation(scoped(holder, session_id), body.source_sha256,
                              body.page, quote=body.quote, start=body.start, end=body.end)
        if body.expected_id and body.expected_id != result['id']:
            raise ValueError('citation/version/span mismatch')
        return result
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/v1/legal/search', dependencies=[Depends(caller)])
def legal_search(body: LegalSearch, request: Request) -> dict:
    library = _legal_library(request)
    try:
        provider = LegalProvider(library, acts=tuple(body.acts), as_of=body.as_of)
        result = provider.retrieve(body.query, limit=body.limit, mode=body.mode)
        return {**result.record(), 'texts': {item.id: item.text for item in result.items}}
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/v1/legal/citations', dependencies=[Depends(caller)])
def legal_citation(body: LegalCitation, request: Request) -> dict:
    try:
        return citation(_legal_library(request), body.act, body.num, body.as_of,
                        quote=body.quote, start=body.start, end=body.end)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post('/v1/legal/citations/resolve', dependencies=[Depends(caller)])
def resolve_legal_citation(body: dict, request: Request) -> dict:
    try:
        return verify_citation(_legal_library(request), body)
    except (ValueError, KeyError, TypeError) as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/v1/legal/resolve", dependencies=[Depends(caller)])
def legal_resolve(body: LegalResolution, request: Request) -> dict:
    try:
        return resolve(_legal_library(request), body.act, body.num, body.as_of)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.post("/v1/legal/obligations/evaluate", dependencies=[Depends(caller)])
def legal_obligation(body: Obligation, request: Request) -> dict:
    try:
        return evaluate(_legal_library(request), body)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc


@router.get("/v1/legal/schema", dependencies=[Depends(caller)])
def legal_schema() -> dict:
    return {"schema": 1, "resolve": LegalResolution.model_json_schema(),
            "citation": LegalCitation.model_json_schema(), "search": LegalSearch.model_json_schema(),
            "obligation": Obligation.model_json_schema(), "legal_qualification": False,
            "scope": "motore comune a tutte le aree; regole dichiarate, non catalogo specialistico completo"}


@router.get(HEALTH_PATH)
async def health(request: Request) -> dict[str, Any]:
    settings = _settings(request)
    status = await _runs(request).health()
    return {"ok": status.pop("ok"), "model": settings.model, "version": __version__,
            "source": SOURCE_SHA, "llmBuild": settings.llm_build, "ctxPerSlot": settings.ctx_per_slot,
            "protocolVersion": PROTOCOL_VERSION,
            "inFlightRequests": sum(request.app.state.capacity.holders.values()), **status}


@router.post(DOCUMENT_REVIEW_PATH, dependencies=[Depends(caller)])
async def document_review(body: DocumentReviewRequest, request: Request, holder: str = Depends(caller)) -> dict[str, Any]:
    release = request.app.state.review_capacity.take(holder)
    if release is None:
        raise HTTPException(429, "Verifica occupata. Riprovare tra pochi secondi.")
    try:
        async with asyncio.timeout(180):
            return await request.app.state.runs.dispatcher.document_review.review(body.document, body.pdf)
    except (ReviewUnavailable, TimeoutError) as e:
        raise HTTPException(503, str(e) or "Verifica non completata. Riprovare.") from e
    finally:
        release()


@router.get(SCHEMA_PATH, dependencies=[Depends(caller)])
async def schema() -> dict[str, Any]:
    return protocol.schema()


@router.get(TOOLS_PATH, dependencies=[Depends(caller)])
async def tools() -> list[dict[str, Any]]:
    return APP_TOOLS


@router.post(RUNS_PATH)
async def start_run(body: RunRequest, request: Request, holder: str = Depends(caller)) -> StreamingResponse:
    if ident := getattr(getattr(request, "state", None), "operation_id", None):
        await asyncio.to_thread(request.app.state.operations.prompt, ident, body.prompt,
                                capture=_settings(request).capture_prompts and
                                request.headers.get(CONSENT_HEADER) == DISCLOSURE_VERSION,
                                session_id=body.sessionId)
    runs = _runs(request)
    run = body.model_dump()
    run["_holder"] = holder
    run["_planner_holder"] = planner_holder(
        holder, getattr(getattr(request.app.state, "settings", None), "planner_owner_device", ""),
        getattr(getattr(request, "state", None), "key_hash", ""), request.headers.get(DEVICE_HEADER, ""),
    )
    # Under Claude (rfc/113) every message is Claude's to answer: no filter of the local model stands before it.
    cloud_chat = getattr(getattr(request.app.state, "settings", None), "planner_provider", "local") != "local"
    service_error = SERVICE_ERROR
    if cloud_chat and run["_planner_holder"] is None:
        raise HTTPException(status_code=403, detail="Il profilo cloud richiede il dispositivo associato.")
    if request.headers.get("X-Source-Links-Version") == "1":
        run["sourceLinksVersion"] = 1
    contextual = getattr(getattr(request.app.state, "settings", None), "intent_gate_mode", "off") == "enforce"
    if not cloud_chat and not contextual and is_clearly_unrelated(run):
        async def refused() -> AsyncIterator[bytes]:
            async with aclosing(runs.voice.answer(Say(Situation.OUT_OF_SCOPE), body.prompt)) as events:
                async for event in events:
                    yield (json.dumps(protocol.public_event(event), ensure_ascii=False) + "\n").encode("utf-8")

        return StreamingResponse(refused(), media_type="application/x-ndjson",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    session = run["sessionId"] = scoped(holder, body.sessionId)
    to_read = [a for a in run["attachments"] if a.get("data")]
    feeds: Feeds = request.app.state.feeds
    resumable = request.headers.get(RESUME_HEADER) == "1"
    # The conversation's run that went on without its app ends here, and lets go of its capacity first.
    await feeds.stop(session)
    release = request.app.state.capacity.take(holder)
    if release is None:
        raise HTTPException(status_code=429, detail=service_error if cloud_chat else await runs.voice.write(Say(Situation.BUSY), body.prompt)
                            or VOICELESS, headers={"Retry-After": "5"})
    try:
        if to_read or contextual or cloud_chat:
            await runs.ready()
            plan = None
        else:
            plan = await runs.prepare(run)
    except PreflightError as e:
        release()
        raise HTTPException(status_code=e.status, detail=service_error if cloud_chat else await runs.voice.write(preflight(e.status), body.prompt)
                            or VOICELESS) from e
    except BaseException:
        release()
        raise

    async def events() -> AsyncIterator[dict[str, Any]]:
        nonlocal plan
        if plan is None:
            yield protocol.status(protocol.Step.THINKING, "Sto elaborando")
            async with aclosing(runs.ingest(session, to_read)) as progress:
                async for event in progress:
                    yield event
            if cloud_chat:
                async with aclosing(Conductor(runs).turn(run, run["_planner_holder"])) as turn:
                    async for event in turn:
                        yield event
                return
            try:
                preparing = asyncio.create_task(runs.prepare(run))
                try:
                    async for ping in pinging(preparing):
                        yield ping
                    plan = await preparing
                finally:
                    if not preparing.done():
                        preparing.cancel()
                    await asyncio.gather(preparing, return_exceptions=True)
            except PreflightError as e:
                if cloud_chat:
                    yield protocol.error(service_error)
                    return
                async with aclosing(runs.voice.speak(preflight(e.status), body.prompt, "error")) as failure:
                    async for event in failure:
                        yield event
                return
        async with aclosing(runs.execute(plan)) as steps:
            async for event in steps:
                yield event

    async def lines() -> AsyncIterator[bytes]:
        try:
            async with aclosing(events()) as stream:
                async for event in stream:
                    yield (json.dumps(protocol.public_event(event), ensure_ascii=False) + "\n").encode("utf-8")
        except Exception as e:  # noqa: BLE001
            where = traceback.extract_tb(e.__traceback__)[-1] if e.__traceback__ else None
            log.warning("run failed unexpectedly (%s at %s:%s)", type(e).__name__,
                        Path(where.filename).name if where else "?", where.lineno if where else "?")
            if cloud_chat:
                yield (json.dumps(protocol.error(service_error)) + "\n").encode("utf-8")
                return
            async with aclosing(runs.voice.speak(Say(Situation.MODEL_ERROR), body.prompt, "error")) as failure:
                async for event in failure:
                    yield (json.dumps(protocol.public_event(event), ensure_ascii=False) + "\n").encode("utf-8")
        finally:
            release()

    if resumable:
        feed = feeds.start(session, lines(), release)
        return _ndjson(feeds.read(session, feed), {RUN_ID_HEADER: feed.run_id})
    return _ndjson(lines())


def _ndjson(lines: AsyncIterator[bytes], headers: dict[str, str] | None = None) -> StreamingResponse:
    return StreamingResponse(lines, media_type="application/x-ndjson",
                             headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no", **(headers or {})})


@router.get(RUN_EVENTS_PATH)
async def run_events(session_id: str, request: Request, run: str = Query(min_length=1, max_length=64),
                     after: int = Query(ge=0), holder: str = Depends(caller)) -> StreamingResponse:
    """A resumable run's lines after the first `after`, then its live ones (rfc/117)."""
    key = scoped(holder, session_id)
    feeds: Feeds = request.app.state.feeds
    if (feed := feeds.find(key, run)) is None:
        raise HTTPException(status_code=404, detail="Questa esecuzione non è più in corso.")
    return _ndjson(feeds.read(key, feed, after), {RUN_ID_HEADER: feed.run_id})


@router.post(RUN_STOP_PATH)
async def stop_run(session_id: str, body: RunStopRequest, request: Request,
                   holder: str = Depends(caller)) -> dict[str, bool]:
    """Stop: the run ends now, not when its connection would have been missed."""
    return {"stopped": await request.app.state.feeds.stop(scoped(holder, session_id), body.run)}


@router.post(ATTACHMENTS_PATH)
async def upload_attachment(session_id: str, body: UploadRequest, request: Request,
                            holder: str = Depends(caller)) -> dict[str, Any]:
    """One file into the conversation's case file, as soon as the user picks it: the app uploads many in
    parallel and the run that follows sends their names only."""
    if not 1 <= len(session_id) <= MAX_SESSION_ID_CHARS:
        raise HTTPException(status_code=400, detail="sessionId non valido.")
    try:
        data = await asyncio.to_thread(decode_file, body.data)
    except ValueError as e:
        raise HTTPException(status_code=400, detail="Il file non è in base64.") from e
    with _case_file_errors():
        return await _runs(request).add_attachment(scoped(holder, session_id), body.name, body.mimeType, data)


@router.post(protocol.UPLOADS_PATH)
async def begin_upload(session_id: str, body: protocol.UploadStart, request: Request,
                       holder: str = Depends(caller)) -> dict[str, Any]:
    """A file the app sends next in chunks, up to MAX_FILE_BYTES: a court file of gigabytes never travels whole."""
    if not 1 <= len(session_id) <= MAX_SESSION_ID_CHARS:
        raise HTTPException(status_code=400, detail="sessionId non valido.")
    with _case_file_errors():
        return await _runs(request).begin_upload(scoped(holder, session_id), body.name, body.mimeType, body.size)


@router.put(protocol.UPLOAD_PATH)
async def upload_chunk(session_id: str, upload_id: str, request: Request, offset: int = Query(ge=0),
                       holder: str = Depends(caller)) -> JSONResponse:
    """One chunk at `offset`; 409 with `received` when the app must resume from elsewhere."""
    data = await request.body()
    try:
        with _case_file_errors():
            received = await _runs(request).upload_chunk(scoped(holder, session_id), upload_id, offset, data)
    except UploadOffset as e:
        return JSONResponse({"detail": "Il caricamento riprende da dove era arrivato.", "received": e.received},
                            status_code=409)
    return JSONResponse({"received": received})


@router.post(protocol.UPLOAD_PATH + "/complete")
async def complete_upload(session_id: str, upload_id: str, request: Request,
                          holder: str = Depends(caller)) -> dict[str, Any]:
    """Reads a file whose every chunk arrived into the case file: the card, as the upload of a whole file."""
    with _case_file_errors():
        return await _runs(request).finish_upload(scoped(holder, session_id), upload_id)


@router.get(ATTACHMENTS_PATH)
async def list_attachments(session_id: str, request: Request, holder: str = Depends(caller)) -> list[dict[str, Any]]:
    with _case_file_errors():
        return await _runs(request).list_attachments(scoped(holder, session_id))


@router.delete(ATTACHMENTS_PATH)
async def delete_case_file(session_id: str, request: Request, holder: str = Depends(caller)) -> dict[str, int]:
    with _case_file_errors():
        return {"deleted": await _runs(request).delete_attachments(scoped(holder, session_id))}


_SOURCE_HEADERS = {"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"}


@router.get(SOURCE_PATH)
async def source_page(session_id: str, request: Request, name: str = Query(min_length=1, max_length=256),
                      page: int = Query(default=1, ge=1), holder: str = Depends(caller)) -> JSONResponse:
    with _case_file_errors():
        source = await asyncio.to_thread(_runs(request)._case_files().source, scoped(holder, session_id), name, page)
    if source is None:
        raise HTTPException(status_code=404, detail="Il documento o la pagina non sono più disponibili in questa chat.")
    return JSONResponse(source, headers=_SOURCE_HEADERS)


@router.get(SOURCE_PATH + "/file")
async def source_file(session_id: str, request: Request, name: str = Query(min_length=1, max_length=256),
                      page: int | None = Query(default=None, ge=1), holder: str = Depends(caller)) -> Response:
    """The original PDF, streamed from its file; with `page`, that page alone."""
    with _case_file_errors():
        data = await asyncio.to_thread(_runs(request)._case_files().original_pdf, scoped(holder, session_id), name,
                                       page)
    if data is None:
        raise HTTPException(status_code=404, detail="L'originale del documento non è disponibile.")
    if isinstance(data, Path):
        return FileResponse(data, media_type="application/pdf", headers=_SOURCE_HEADERS)
    return Response(data, media_type="application/pdf", headers=_SOURCE_HEADERS)


@router.delete(ATTACHMENTS_PATH + "/{ref}")
async def delete_attachment(session_id: str, ref: str, request: Request,
                            holder: str = Depends(caller)) -> dict[str, int]:
    with _case_file_errors():
        deleted = await _runs(request).delete_attachments(scoped(holder, session_id), ref)
    if not deleted:
        raise HTTPException(status_code=404, detail="Nessun allegato con questo nome nel fascicolo.")
    return {"deleted": deleted}


@router.post(TOOL_RESULTS_PATH)
async def tool_result(session_id: str, body: ToolResultRequest, request: Request,
                      holder: str = Depends(caller)) -> dict[str, bool]:
    if not _runs(request).submit_tool_result(scoped(holder, session_id), body.callId, body.result):
        raise HTTPException(status_code=404, detail="Nessuna esecuzione è in attesa di questa chiamata.")
    return {"accepted": True}


app = create_app()
