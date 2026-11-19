"""Administrative transport and timing middleware; no access to document storage."""
from __future__ import annotations

import asyncio
import base64
import hashlib
import hmac
import json
import logging
import re
import secrets
import time
from collections import OrderedDict
from pathlib import Path
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, Response
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, field_validator, model_validator

from .. import goals, watchdog
from ..operations_contract import AREAS, PRESENCE_PATH, STATUS_PATH
from ..protocol import RUNS_PATH

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "admin_dist"
SESSION_COOKIE = '__Host-daylex-admin'
NO_CACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY",
            "X-Robots-Tag": "noindex, nofollow, nosnippet, noimageindex"}


def administrative_origin(request: Request) -> None:
    host = request.app.state.settings.admin_host
    if host and request.url.hostname != host:
        raise HTTPException(404, headers=NO_CACHE)


def administrator(request: Request, authorization: str = Header(default="")) -> None:
    administrative_origin(request)
    configured = request.app.state.settings.admin_token
    scheme, _, token = authorization.partition(" ")
    bearer = configured and scheme.lower() == 'bearer' and secrets.compare_digest(token.encode(), configured.encode())
    store = getattr(request.app.state, 'operations', None)
    cookie = request.cookies.get(SESSION_COOKIE, '')
    active = (request.headers.get('x-daylex-activity') == '1' or request.method in ('POST', 'PUT', 'PATCH')
              or request.url.path == '/admin')
    session = bool(configured and store and cookie and len(cookie) <= 128
                   and store.admin_session(session_hash(request, cookie)))
    if not bearer and not session:
        raise HTTPException(401, "Credenziale amministrativa non valida.", headers=NO_CACHE)
    if not bearer and request.method not in ('GET', 'HEAD', 'OPTIONS'):
        same_origin(request, required=True)
    if session and active:
        store.admin_session(session_hash(request, cookie), active=True)
        request.state.admin_session_cookie = cookie
    if getattr(request.app.state, "operations", None) is None:
        raise HTTPException(503, "Supervisione non configurata.")
    request.state.admin_authenticated = True


def session_hash(request: Request, value: str) -> str:
    # Rotating the admin credential also invalidates all previously issued sessions.
    return hmac.new(request.app.state.settings.admin_token.encode(), value.encode(), hashlib.sha256).hexdigest()


def same_origin(request: Request, *, required: bool = False) -> None:
    origin = request.headers.get('origin')
    host = request.app.state.settings.admin_host
    expected = f'https://{host}' if host else str(request.base_url).rstrip('/')
    if (required or origin) and origin != expected:
        raise HTTPException(403, 'Origine della richiesta non autorizzata.', headers=NO_CACHE)


class SessionLogin(BaseModel):
    model_config = ConfigDict(extra='forbid')
    key: str = Field(min_length=1, max_length=256)


class Presence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    area: str = Field(default="chat", max_length=32)
    platform: Literal["windows", "macos", "linux", "other"] = "other"
    version: str = Field(default="", max_length=40, pattern=r"^[0-9A-Za-z.+_-]*$")
    foreground: bool = True


def printable(value: str) -> str:
    if any(not c.isprintable() for c in value):
        raise ValueError('Rimuovi i caratteri non validi.')
    return value


class Maintenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    message: str = Field(default="", max_length=500)


class UserAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["revoke", "restore", "reset_device"]


class Account(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    first_name: str = Field(min_length=1, max_length=60)
    last_name: str = Field(min_length=1, max_length=60)
    email: str = Field(default="", max_length=254)
    organization: str = Field(default="", max_length=120)

    @field_validator('first_name', 'last_name', 'email', 'organization')
    @classmethod
    def printable(cls, value):
        return printable(value)

    @field_validator('email')
    @classmethod
    def email_format(cls, value):
        if value and ('@' not in value or ' ' in value or not all(value.rsplit('@', 1))):
            raise ValueError('Controlla l’indirizzo email.')
        return value


class AccountAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal['rotate', 'delete']


# The product explainer the administrators edit. These limits are the one definition: the console reads them from
# GET /v1/admin/workflow for its fields, and the body allowance below is what they add up to in practice.
WORKFLOW_PATH = '/v1/admin/workflow'
WORKFLOW_BYTES = 65_536
WORKFLOW_LIMITS = {'tracks': 6, 'steps': 20, 'checks': 10, 'trackTitle': 60, 'intro': 300, 'stepTitle': 80,
                   'text': 400, 'check': 200, 'coordinate': 20_000}
_ID = r'^[a-z0-9-]{1,40}$'
# A node of the map: '*' is Daylex at the centre, 'track' a track's hub, 'track/step' one of its steps.
_NODE = r'^(\*|[a-z0-9-]{1,40}(/[a-z0-9-]{1,40})?)$'
_Coordinate = Annotated[int, Field(ge=-WORKFLOW_LIMITS['coordinate'], le=WORKFLOW_LIMITS['coordinate'])]


class _Text(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)

    @field_validator('*')
    @classmethod
    def printable(cls, value):
        return printable(value) if isinstance(value, str) else value


class WorkflowCheck(_Text):
    kind: Literal['rule', 'model', 'person']
    text: str = Field(min_length=1, max_length=WORKFLOW_LIMITS['check'])


class WorkflowStep(_Text):
    id: str = Field(pattern=_ID)
    kind: Literal['person', 'guard', 'work', 'check', 'result']
    title: str = Field(min_length=1, max_length=WORKFLOW_LIMITS['stepTitle'])
    plain: str = Field(default='', max_length=WORKFLOW_LIMITS['text'])
    why: str = Field(default='', max_length=WORKFLOW_LIMITS['text'])
    checks: list[WorkflowCheck] = Field(default_factory=list, max_length=WORKFLOW_LIMITS['checks'])


class WorkflowTrack(_Text):
    id: str = Field(pattern=_ID)
    title: str = Field(min_length=1, max_length=WORKFLOW_LIMITS['trackTitle'])
    intro: str = Field(default='', max_length=WORKFLOW_LIMITS['intro'])
    steps: list[WorkflowStep] = Field(min_length=1, max_length=WORKFLOW_LIMITS['steps'])

    @field_validator('steps')
    @classmethod
    def distinct(cls, steps):
        if len({s.id for s in steps}) != len(steps):
            raise ValueError('Due passi hanno lo stesso identificativo.')
        return steps


class Workflow(_Text):
    version: Literal[1]
    tracks: list[WorkflowTrack] = Field(min_length=1, max_length=WORKFLOW_LIMITS['tracks'])
    # Where the administrators placed the map's nodes; a node without an entry keeps the place the console gives it.
    layout: dict[Annotated[str, StringConstraints(pattern=_NODE)], tuple[_Coordinate, _Coordinate]] = Field(
        default_factory=dict, max_length=1 + WORKFLOW_LIMITS['tracks'] * (1 + WORKFLOW_LIMITS['steps']))

    @field_validator('tracks')
    @classmethod
    def distinct(cls, tracks):
        if len({t.id for t in tracks}) != len(tracks):
            raise ValueError('Due percorsi hanno lo stesso identificativo.')
        return tracks

    @model_validator(mode='after')
    def placed(self):
        nodes = {'*'} | {t.id for t in self.tracks} | {f'{t.id}/{s.id}' for t in self.tracks for s in t.steps}
        if not set(self.layout) <= nodes:
            raise ValueError('La mappa indica un passo che non esiste.')
        return self


class WorkflowSave(BaseModel):
    model_config = ConfigDict(extra='forbid')
    revision: int = Field(ge=0)
    workflow: Workflow | None


def routes(caller) -> APIRouter:
    router = APIRouter()

    @router.post('/v1/admin/session')
    def login(body: SessionLogin, request: Request):
        administrative_origin(request)
        same_origin(request)
        configured = request.app.state.settings.admin_token
        if not configured or not secrets.compare_digest(body.key.encode(), configured.encode()):
            raise HTTPException(401, 'Credenziale amministrativa non valida.', headers=NO_CACHE)
        if getattr(request.app.state, 'operations', None) is None:
            raise HTTPException(503, 'Supervisione non configurata.', headers=NO_CACHE)
        value = secrets.token_urlsafe(32)
        request.app.state.operations.create_admin_session(session_hash(request, value))
        response = JSONResponse({'authenticated': True}, headers=NO_CACHE)
        response.set_cookie(SESSION_COOKIE, value, max_age=3600, secure=True, httponly=True,
                            samesite='strict', path='/')
        return response

    @router.put('/v1/admin/session', dependencies=[Depends(administrator)])
    def keep_alive():
        return {'authenticated': True}

    @router.get('/v1/admin/session', dependencies=[Depends(administrator)])
    def session_status():
        # Read-only authentication check: never renew idle time or expose state.
        return Response(status_code=204, headers=NO_CACHE)

    @router.delete('/v1/admin/session')
    def logout(request: Request):
        administrative_origin(request)
        same_origin(request, required=True)
        value = request.cookies.get(SESSION_COOKIE, '')
        if value:
            request.app.state.operations.revoke_admin_session(session_hash(request, value))
        response = JSONResponse({'authenticated': False}, headers=NO_CACHE)
        response.delete_cookie(SESSION_COOKIE, path='/', secure=True, httponly=True, samesite='strict')
        return response

    @router.get(STATUS_PATH)
    def status(request: Request):
        store = getattr(request.app.state, "operations", None)
        return {**(store.status() if store else {"schema": 1, "maintenance": False, "message": ""}),
                "capturePrompts": request.app.state.settings.capture_prompts,
                "retentionDays": request.app.state.settings.analytics_retention_days}

    @router.post(PRESENCE_PATH)
    def presence(body: Presence, request: Request, holder: str = Depends(caller)):
        if body.area not in AREAS:
            raise HTTPException(422, "Sezione non valida.")
        store = getattr(request.app.state, "operations", None)
        if store and holder:
            store.presence(request.state.key_hash, body.area, body.platform, body.version, body.foreground)
        return {"accepted": True, "holder": holder, **status(request)}

    @router.get("/v1/admin/overview", dependencies=[Depends(administrator)])
    def overview(request: Request, hours: int = Query(default=24, ge=1, le=24 * 365),
                 holder: str = Query(default="", max_length=60), area: str = Query(default="", max_length=32)):
        result = request.app.state.operations.snapshot(hours=hours, holder=holder, area=area)
        result["capturePrompts"] = request.app.state.settings.capture_prompts
        result["retentionDays"] = request.app.state.settings.analytics_retention_days
        result["deviceRequired"] = request.app.state.settings.device_required
        result["managedAccess"] = request.app.state.settings.managed_access
        return result

    @router.get("/v1/admin/goals", dependencies=[Depends(administrator)])
    def goals_report(request: Request):
        """Are the lawyers' runs finishing, how soon and how long, where the tokens go (the last 24 h and 7 d of the run
        log), and the watchdog's last round: numbers and names from fixed sets, never a text."""
        settings = request.app.state.settings
        return {**goals.report(settings.run_log), "watchdog": watchdog.read_state(settings.watchdog_state)}

    @router.post('/v1/admin/accounts', dependencies=[Depends(administrator)])
    def create_account(body: Account, request: Request):
        try:
            return request.app.state.operations.create_account(**body.model_dump())
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.post('/v1/admin/accounts/{ident}', dependencies=[Depends(administrator)])
    def account_action(ident: str, body: AccountAction, request: Request):
        try:
            return request.app.state.operations.account_action(ident, body.action)
        except KeyError as exc:
            raise HTTPException(404, 'Utente non trovato.') from exc

    @router.patch('/v1/admin/accounts/{ident}', dependencies=[Depends(administrator)])
    def update_account(ident: str, body: Account, request: Request):
        try:
            return request.app.state.operations.update_account(ident, **body.model_dump())
        except KeyError as exc:
            raise HTTPException(404, 'Utente non trovato.') from exc
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc

    @router.get('/v1/admin/conversation', dependencies=[Depends(administrator)])
    def conversation(request: Request, holder: str = Query(min_length=1, max_length=60),
                     session: str = Query(min_length=1, max_length=128)):
        return {'requests': request.app.state.operations.conversation(holder, session)}

    @router.post("/v1/admin/users/{key_hash}", dependencies=[Depends(administrator)])
    def manage(key_hash: str, body: UserAction, request: Request):
        try:
            request.app.state.operations.manage(key_hash, body.action)
        except KeyError as exc:
            raise HTTPException(404, "Utente non trovato.") from exc
        return {"accepted": True}

    @router.put("/v1/admin/maintenance", dependencies=[Depends(administrator)])
    def maintenance(body: Maintenance, request: Request):
        return request.app.state.operations.maintenance(body.enabled, body.message.strip())

    @router.get(WORKFLOW_PATH, dependencies=[Depends(administrator)])
    def workflow(request: Request):
        return {**request.app.state.operations.workflow(), 'limits': WORKFLOW_LIMITS}

    @router.put(WORKFLOW_PATH, dependencies=[Depends(administrator)])
    def save_workflow(body: WorkflowSave, request: Request):
        content = body.workflow.model_dump() if body.workflow else None
        try:
            saved = request.app.state.operations.save_workflow(body.revision, content)
        except ValueError as exc:
            raise HTTPException(409, str(exc)) from exc
        return {**saved, 'limits': WORKFLOW_LIMITS}

    @router.get("/admin", dependencies=[Depends(administrative_origin)])
    def console(request: Request):
        try:
            administrator(request, request.headers.get('authorization', ''))
        except HTTPException as exc:
            if exc.status_code != 401:
                raise
            html = (STATIC / 'login.html').read_text(encoding='utf-8-sig')
            def hashes(tag):
                return ' '.join("'sha256-" + base64.b64encode(hashlib.sha256(s.encode()).digest()).decode() + "'"
                                for s in re.findall(f'<{tag}>(.*?)</{tag}>', html, re.DOTALL))
            return HTMLResponse(html, headers={**NO_CACHE, 'Content-Security-Policy':
                f"default-src 'none'; script-src {hashes('script')}; style-src {hashes('style')}; "
                "connect-src 'self'; img-src data:; base-uri 'none'; frame-ancestors 'none'; form-action 'none'"})
        return FileResponse(STATIC / "index.html", headers={**NO_CACHE, "Content-Security-Policy":
            "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; img-src 'self' data:; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})

    @router.get("/admin/{asset}", dependencies=[Depends(administrator)])
    def asset(asset: str):
        manifest = json.loads((STATIC / 'manifest.json').read_text())
        pwa = manifest.get('pwa', {})
        asset = {'p.js': pwa.get('worker'), 'p.webmanifest': pwa.get('manifest')}.get(asset, asset)
        if not asset or not re.fullmatch(r'[0-9a-f]{16}\.(?:js|css|ttf|svg|woff2|png|webmanifest)', asset) or asset not in manifest['assets']:
            raise HTTPException(404)
        headers = dict(NO_CACHE)
        if asset == pwa.get('worker'):
            headers['Service-Worker-Allowed'] = '/'
            headers['Content-Security-Policy'] = "default-src 'none'; script-src 'self'; connect-src 'self'"
        media_type = 'application/manifest+json' if asset.endswith('.webmanifest') else None
        return FileResponse(STATIC / asset, headers=headers, media_type=media_type)

    return router


class AdministrativeBoundary:
    """Authenticate before body parsing; expose no validation or deployment detail anonymously."""
    def __init__(self, app):
        self.app = app
        self.attempts: OrderedDict[str, tuple[float, int]] = OrderedDict()

    async def __call__(self, scope, receive, send):
        if scope['type'] != 'http':
            return await self.app(scope, receive, send)
        path = scope['path']
        if not (path == '/admin' or path.startswith(('/admin/', '/v1/admin/'))):
            return await self.app(scope, receive, send)
        request = Request(scope)
        public = (path == '/admin' and scope['method'] in ('GET', 'HEAD')) or (
            path == '/v1/admin/session' and scope['method'] == 'POST')
        login = path == '/v1/admin/session' and scope['method'] == 'POST'
        async def reject(status):
            await JSONResponse({'detail': 'Accesso non disponibile.'}, status_code=status,
                               headers=NO_CACHE)(scope, receive, send)
        try:
            administrative_origin(request)
            if not public and not (path == '/v1/admin/session' and scope['method'] == 'DELETE'):
                administrator(request, request.headers.get('authorization', ''))
        except HTTPException as exc:
            return await reject(exc.status_code)
        ip = request.client.host if request.client else ''
        if login:
            now = time.monotonic()
            start, count = self.attempts.pop(ip, (now, 0))
            if now-start >= 300:
                start, count = now, 0
            self.attempts[ip] = (start, count+1)
            while len(self.attempts) > 1024:
                self.attempts.popitem(last=False)
            if count >= 8:
                return await reject(429)
        # Small admin forms never need the attachment API's much larger body allowance; the explainer, saved
        # whole, has its own bound, granted only to an administrator (checked above).
        original_receive = receive
        allowance = WORKFLOW_BYTES if path == WORKFLOW_PATH and scope['method'] == 'PUT' else 8192
        if scope['method'] in ('POST', 'PUT', 'PATCH', 'DELETE'):
            body = bytearray()
            while True:
                message = await original_receive()
                if message['type'] == 'http.disconnect':
                    return
                body.extend(message.get('body', b''))
                if len(body) > allowance:
                    return await reject(413)
                if not message.get('more_body', False):
                    break
            delivered = False
            async def replay():
                nonlocal delivered
                if not delivered:
                    delivered = True
                    return {'type': 'http.request', 'body': bytes(body), 'more_body': False}
                return await original_receive()
            receive = replay
        suppressed = False
        async def sanitized(message):
            nonlocal suppressed
            if message['type'] == 'http.response.start':
                if message['status'] >= 400 and (public or not scope.get('state', {}).get('admin_authenticated')):
                    suppressed = True
                    return await reject(message['status'])
                if login and message['status'] < 400:
                    self.attempts.pop(ip, None)
                message['headers'] = [(k, v) for k, v in message['headers']
                                      if k.lower() not in (b'server', b'x-powered-by', b'etag', b'last-modified')]
            if not suppressed:
                await send(message)
        await self.app(scope, receive, sanitized)


class OperationsTiming:
    """Measure until the last streamed byte; HTTP 200 alone is not agent success."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        started, status, outcome = time.perf_counter(), 500, "interrupted"
        stream_done = False
        async def observed(message):
            nonlocal status, outcome, stream_done
            if message["type"] == "http.response.start":
                status = message["status"]
                headers = list(message["headers"])
                if cookie := scope.get('state', {}).get('admin_session_cookie'):
                    renewal = Response()
                    renewal.set_cookie(SESSION_COOKIE, cookie, max_age=3600, secure=True, httponly=True,
                                       samesite='strict', path='/')
                    headers.extend((k, v) for k, v in renewal.raw_headers if k == b'set-cookie')
                if scope["path"] == "/admin" or scope["path"].startswith(("/admin/", "/v1/admin/")):
                    headers = [(k, v) for k, v in headers if k.lower() != b"x-robots-tag"]
                    headers.append((b"x-robots-tag", NO_CACHE["X-Robots-Tag"].encode()))
                if not any(k.lower() == b"cache-control" and b"no-store" in v.lower() for k, v in headers):
                    headers = [(k, v) for k, v in headers if k.lower() != b"cache-control"]
                    headers.append((b"cache-control", b"no-store"))
                message["headers"] = headers
            if message["type"] == "http.response.body":
                if scope["path"] == RUNS_PATH and status == 200:
                    for line in message.get("body", b"").splitlines():
                        try:
                            event = json.loads(line)
                        except (ValueError, UnicodeError):
                            continue
                        if isinstance(event, dict):
                            if event.get("type") == "error":
                                outcome = "error"
                            if event.get("type") == "done":
                                stream_done = True
                if not message.get("more_body", False):
                    if status >= 400:
                        outcome = "error"
                    elif outcome != "error":
                        outcome = "done" if scope["path"] != RUNS_PATH or stream_done else "interrupted"
            await send(message)
        try:
            await self.app(scope, receive, observed)
        except asyncio.CancelledError:
            outcome = "cancelled"
            raise
        finally:
            ident = scope.get("state", {}).get("operation_id")
            store = getattr(scope["app"].state, "operations", None)
            if ident and store:
                try:
                    await asyncio.shield(asyncio.to_thread(store.finish, ident, status,
                                                          time.perf_counter() - started, outcome))
                except Exception:
                    log.exception("could not finalize operational request %s", ident)
