"""Administrative transport and timing middleware; no access to document storage."""
from __future__ import annotations

import asyncio
import json
import logging
import secrets
import time
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .operations_contract import AREAS, PRESENCE_PATH, STATUS_PATH
from .protocol import RUNS_PATH

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "admin"
NO_CACHE = {"Cache-Control": "no-store", "X-Content-Type-Options": "nosniff",
            "Referrer-Policy": "no-referrer", "X-Frame-Options": "DENY"}


def administrator(request: Request, authorization: str = Header(default="")) -> None:
    configured = request.app.state.settings.admin_token
    scheme, _, token = authorization.partition(" ")
    if not configured or scheme.lower() != "bearer" or not secrets.compare_digest(token.encode(), configured.encode()):
        raise HTTPException(401, "Credenziale amministrativa non valida.", headers=NO_CACHE)
    if getattr(request.app.state, "operations", None) is None:
        raise HTTPException(503, "Supervisione non configurata.")


class Presence(BaseModel):
    model_config = ConfigDict(extra="forbid")
    area: str = Field(default="chat", max_length=32)
    platform: Literal["windows", "macos", "linux", "other"] = "other"
    version: str = Field(default="", max_length=40, pattern=r"^[0-9A-Za-z.+_-]*$")
    foreground: bool = True


class Maintenance(BaseModel):
    model_config = ConfigDict(extra="forbid")
    enabled: bool
    message: str = Field(default="", max_length=500)


class UserAction(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["revoke", "restore", "reset_device"]


def routes(caller) -> APIRouter:
    router = APIRouter()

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
        return result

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

    @router.get("/admin")
    def console():
        return FileResponse(STATIC / "index.html", headers={**NO_CACHE, "Content-Security-Policy":
            "default-src 'self'; script-src 'self'; style-src 'self'; font-src 'self'; "
            "connect-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'"})

    @router.get("/admin/{asset}")
    def asset(asset: str):
        if asset not in {"console.js", "console.css", "Inter-Regular.ttf", "Inter-SemiBold.ttf"}:
            raise HTTPException(404)
        return FileResponse(STATIC / asset, headers=NO_CACHE)

    return router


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
