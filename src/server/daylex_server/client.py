"""A client of the agent API, for the evals and the smoke test: one run, read to the end, every tool call answered.

Speaks protocol.py like the app does (the version header included), so the scripts that measure the server never
drift from what the app sends and reads.
"""

from __future__ import annotations

import asyncio
import json
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import httpx

from .kit.config import api_url, deploy_env, read_env_file
from .protocol import (
    HEALTH_PATH,
    PROTOCOL_HEADER,
    PROTOCOL_VERSION,
    RUNS_PATH,
    TOOL_RESULTS_PATH,
    Component,
    Step,
    findings_from_cards,
)

Execute = Callable[[str, dict[str, Any]], dict[str, Any]]


def token(path: str) -> str:
    """The API token from an env file (API_TOKEN=...), as deploy/install.sh writes it."""
    if value := read_env_file(Path(path)).get("API_TOKEN"):
        return value
    raise SystemExit(f"no API_TOKEN in {path}")


STREAMING = httpx.Timeout(30.0, read=None)


def connect(url: str | None = None, token_file: str | None = None,
            timeout: httpx.Timeout | float = STREAMING) -> httpx.AsyncClient:
    """The API on this host, as its env files in /etc/daylex describe it (port and token); `url` and
    `token_file` only to point elsewhere."""
    env = deploy_env() if url is None or token_file is None else {}
    bearer = token(token_file) if token_file else env["API_TOKEN"]
    return httpx.AsyncClient(base_url=url or api_url(env), timeout=timeout, headers={
        "Authorization": f"Bearer {bearer}", PROTOCOL_HEADER: str(PROTOCOL_VERSION)})


def verdict(passed: int, total: int) -> int:
    """An eval's exit code: 0 only when every check passed, so a script or a cron sees a regression."""
    return 0 if total and passed == total else 1


def describe(server: dict[str, Any]) -> str:
    """The provenance on one line, printed at the end of every eval."""
    return (f"server {server.get('version')} codice {server.get('source')} · {server.get('model')} llama "
            f"{server.get('llmBuild')} · {server.get('slots')} slot x {server.get('ctxPerSlot')} token")


async def provenance(http: httpx.AsyncClient) -> dict[str, Any]:
    """What an eval measured: the server's /health (code fingerprint, model, llama build, slots, context)."""
    health = (await http.get(HEALTH_PATH)).json()
    keys = ("version", "source", "model", "llmBuild", "slots", "ctxPerSlot", "protocolVersion", "legalSources",
            "languageBias")
    return {k: health.get(k) for k in keys}


def body(session: str, prompt: str, document: dict[str, Any] | None = None, *, on_page: bool = True,
         attachments: Iterable[dict[str, str]] = (), history: Iterable[dict[str, str]] = (),
         export_formats: Iterable[str] = (), app: Iterable[str] = ()) -> dict[str, Any]:
    """A run request; with a document the user is on its first page unless on_page is False. `export_formats`
    are those the app writes besides the PDF: none, as an app before rfc/051. `app` the features its app declares
    (tools.APP_FEATURES): none, as an app before rfc/055."""
    return {"sessionId": session, "prompt": prompt, "document": document,
            "currentPage": 1 if document and on_page else None, "attachments": list(attachments),
            "history": list(history), "exportFormats": list(export_formats), **{feature: 1 for feature in app}}


@dataclass
class ToolRun:
    name: str
    arguments: dict[str, Any]
    result: dict[str, Any]


@dataclass
class Reply:
    """One run as the client saw it. Times are seconds from the request."""

    status_code: int = 200
    text: str = ""
    statuses: list[dict[str, Any]] = field(default_factory=list)
    ui: list[dict[str, Any]] = field(default_factory=list)
    evidence: list[dict[str, Any]] = field(default_factory=list)
    tools: list[ToolRun] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    timeline: list[tuple[float, dict[str, Any]]] = field(default_factory=list)
    first_event: float | None = None
    first_text: float | None = None
    seconds: float = 0.0
    retry_after: float | None = None

    def steps(self, kind: Step) -> list[dict[str, Any]]:
        return [s for s in self.statuses if s.get("kind") == kind]

    def saw(self, kind: Step) -> bool:
        return any(s.get("kind") == kind for s in self.statuses)

    def first(self, match: Callable[[dict[str, Any]], bool]) -> float | None:
        return next((at for at, event in self.timeline if match(event)), None)

    def cards(self, component: str) -> list[dict[str, Any]]:
        return [u["props"] for u in self.ui if u["component"] == component]

    @property
    def answer(self) -> str:
        """The substantive answer seen in the app, including the private card on a hybrid run."""
        findings = findings_from_cards(self.cards(Component.MATRIX))
        return self.text if findings is None else findings

    @property
    def history_text(self) -> str:
        """Keep the card digests alongside visible prose, as the app's conversationOf does."""
        digests = [event["props"]["digest"] for event in self.ui if event["props"].get("digest")]
        return "\n\n".join(part for part in [*digests, self.text] if part)


def line(status: dict[str, Any]) -> str:
    """A status as one line of a trace: the label, then the detail if any."""
    return status["label"] + (f" — {status['detail']}" if status.get("detail") else "")


# How long a run the server refused for full slots (429) is sent again before the refusal stands, in seconds.
BUSY_WAIT = 600.0


async def run(client: httpx.AsyncClient, request: dict[str, Any], execute: Execute, *,
              busy_wait: float = BUSY_WAIT) -> Reply:
    """Streams one run to its end, answering each tool call with execute. HTTP errors land in errors. A 429 means
    the server's slots were full and the run never started, so it is sent again after the Retry-After the server
    gave, for up to busy_wait seconds: a slot a finished run has not yet given back is not a result."""
    deadline = time.monotonic() + busy_wait
    while True:
        reply = await _run_once(client, request, execute)
        wait = reply.retry_after
        if reply.status_code != 429 or wait is None or time.monotonic() + wait >= deadline:
            return reply
        await asyncio.sleep(wait)


async def _run_once(client: httpx.AsyncClient, request: dict[str, Any], execute: Execute) -> Reply:
    reply = Reply()
    session = request["sessionId"]
    started = time.monotonic()
    async with client.stream("POST", RUNS_PATH, json=request, timeout=None) as response:
        reply.status_code = response.status_code
        if response.status_code != 200:
            reply.errors.append(f"HTTP {response.status_code}: {(await response.aread()).decode()[:300]}")
            reply.retry_after = _seconds(response.headers.get("Retry-After"))
            return reply
        async for raw in response.aiter_lines():
            if not raw:
                continue
            at = round(time.monotonic() - started, 2)
            if reply.first_event is None:
                reply.first_event = at
            event = json.loads(raw)
            kind = event["type"]
            if kind == "text":
                reply.text += event["text"]
                if reply.first_text is None:
                    reply.first_text = at
                continue
            if kind == "ping":
                continue
            reply.timeline.append((at, event))
            if kind == "status":
                reply.statuses.append(event)
            elif kind == "ui":
                reply.ui.append(event)
            elif kind == 'evidence':
                reply.evidence.append(event['audit'])
            elif kind == "tool_call":
                result = execute(event["name"], event["arguments"])
                reply.tools.append(ToolRun(event["name"], event["arguments"], result))
                await client.post(TOOL_RESULTS_PATH.format(session_id=session),
                                  json={"callId": event["id"], "result": result})
            elif kind == "error":
                reply.errors.append(event["message"])
            elif kind == "done":
                break
    reply.text = reply.text.strip()
    reply.seconds = round(time.monotonic() - started, 1)
    return reply


def _seconds(value: str | None) -> float | None:
    """A Retry-After in seconds; None when absent or a date, which this server never sends."""
    try:
        return max(0.0, float(value)) if value is not None else None
    except ValueError:
        return None


def refuse(summary: str) -> Execute:
    """An app with nothing open: every tool call it would run fails with summary."""
    return lambda name, args: {"ok": False, "summary": summary}
