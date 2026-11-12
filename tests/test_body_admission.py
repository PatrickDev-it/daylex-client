"""A large body is read only for a known key (2026-11-12: 110 MB sent with no key were read in full before the 401;
the port is public, so anyone could make the server buffer 200 MB requests)."""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from test_config import deploy_env

from paperagent_server import app as api
from paperagent_server.access import AccessKeys
from paperagent_server.config import Settings

TOKEN = "t" * 40  # deploy_env's API_TOKEN


def _drive(method: str, headers: dict[str, str]) -> tuple[int | None, int, bool]:
    """The middleware in front of a route that reads its body: (status sent by the middleware, body chunks the
    server pulled, whether the route was reached)."""
    pulled = 0
    reached = False

    async def receive() -> dict[str, Any]:
        nonlocal pulled
        pulled += 1
        return {"type": "http.request", "body": b"x" * 1000, "more_body": False}

    async def route(scope: Any, receive: Any, send: Any) -> None:
        nonlocal reached
        reached = True
        await receive()

    sent: list[dict[str, Any]] = []

    async def send(message: dict[str, Any]) -> None:
        sent.append(message)

    scope = {"type": "http", "method": method, "path": "/v1/sessions/s1/attachments", "query_string": b"",
             "headers": [(k.lower().encode(), v.encode()) for k, v in headers.items()], "app": api.app}
    asyncio.run(api.BodyLimit(route)(scope, receive, send))
    status = next((m["status"] for m in sent if m["type"] == "http.response.start"), None)
    return status, pulled, reached


@pytest.fixture(autouse=True)
def _server(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(deploy_env()), raising=False)
    monkeypatch.setattr(api.app.state, "keys", AccessKeys("none"), raising=False)


def test_a_large_body_without_a_known_key_is_refused_before_a_byte_is_read() -> None:
    big = str(api.UNAUTHENTICATED_BODY_BYTES + 1)
    for headers in ({"content-length": big}, {"content-length": big, "authorization": "Bearer dlx_unknown"},
                    {"transfer-encoding": "chunked"}):
        assert _drive("POST", headers) == (401, 0, False), headers


def test_a_known_key_a_small_body_and_a_bodiless_request_reach_the_route() -> None:
    big = str(api.UNAUTHENTICATED_BODY_BYTES + 1)
    assert _drive("POST", {"content-length": big, "authorization": f"Bearer {TOKEN}"}) == (None, 1, True)
    # The admin console's small JSON is the route's to judge, with its own token.
    assert _drive("PUT", {"content-length": "200"}) == (None, 1, True)
    assert _drive("GET", {}) == (None, 1, True)


def test_the_early_refusal_says_what_the_route_says() -> None:
    """The app shows the server's "detail": refused early or by the route, the lawyer reads the same sentence."""
    from fastapi.testclient import TestClient

    http = TestClient(api.app)
    early = http.post("/v1/sessions/s1/attachments", content=b" " * (api.UNAUTHENTICATED_BODY_BYTES + 1))
    late = http.get("/v1/tools")
    assert early.status_code == late.status_code == 401 and early.json() == late.json()
