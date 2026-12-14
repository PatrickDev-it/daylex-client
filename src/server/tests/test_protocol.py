"""The client/server protocol: one owner (protocol.py), the server and the clients built on it, the Dart generated
from it.

    python -m pytest tests/test_protocol.py
"""

from __future__ import annotations

import asyncio
import dataclasses
import importlib.util
import json
import re
from pathlib import Path
from typing import Any

import httpx
import pytest
from fastapi.testclient import TestClient
from test_config import deploy_env as _env

from daylex_server import app as api
from daylex_server import client, protocol
from daylex_server.casefile import analysis, matrix
from daylex_server.kit.config import Settings
from daylex_server.legal.library import Article
from daylex_server.protocol import EVENT, PROPS, QUIET_STEPS, Component, Step

ROOT = Path(__file__).resolve().parents[1]
PACKAGE = ROOT / "daylex_server"


def _generator() -> Any:
    spec = importlib.util.spec_from_file_location("gen_dart", ROOT / "scripts" / "gen_dart.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_app_pins_are_written_and_checked_from_the_server(tmp_path: Path) -> None:
    from daylex_server import docsim

    generator = _generator()
    cases, copy = generator.TOOL_CASES
    assert generator.check(tmp_path) == [f"{t.as_posix()}: missing"
                                         for t in [*generator.TARGETS, cases, generator.EXECUTOR]]
    generator.write(tmp_path)
    (tmp_path / cases).parent.mkdir(parents=True)
    (tmp_path / cases).write_bytes(copy.read_bytes())
    executor = tmp_path / generator.EXECUTOR
    executor.write_text("".join(f"'{t.replace('{n}', '${n + 1}')}'\n"
                                for t in (docsim.NO_SUCH_PAGE, docsim.NO_SUCH_BLOCK)), encoding="utf-8")
    assert generator.check(tmp_path) == []

    pin = next(iter(generator.TARGETS))
    (tmp_path / pin).write_bytes((tmp_path / pin).read_bytes() + b" ")
    (tmp_path / cases).write_bytes(copy.read_bytes() + b"\n")
    executor.write_text(executor.read_text(encoding="utf-8").replace("La pagina", "Pagina"), encoding="utf-8")
    assert generator.check(tmp_path) == [
        f"{pin.as_posix()}: stale",
        f"{cases.as_posix()}: differs from contract/tool_cases.json (the app's is the reference)",
        f"{generator.EXECUTOR.as_posix()}: no wording of {docsim.NO_SUCH_PAGE!r}"]


def test_events_are_built_only_through_the_protocol() -> None:
    for path in PACKAGE.rglob("*.py"):
        if path.name != "protocol.py":
            found = re.findall(r'\{"type": "(status|text|tool_call|ui|done|error|ping)"', path.read_text("utf-8"))
            assert not found, f"{path.name} builds {found} events by hand: use protocol.py"


def test_every_kind_the_server_uses_exists() -> None:
    used = {kind for path in PACKAGE.rglob("*.py") if path.name != "protocol.py"
            for kind in re.findall(r"\bStep\.([A-Z_]+)", path.read_text("utf-8"))}
    assert used <= {s.name for s in Step}
    assert used >= {s.name for s in Step}, "a kind no event uses: drop it or emit it"


@pytest.mark.parametrize("kind", list(Step))
def test_statuses_carry_their_kind_and_quietness(kind: Step) -> None:
    event = protocol.status(kind, "etichetta", "dettaglio")
    assert EVENT.validate_python(event).model_dump(mode="json") == event
    assert event["quiet"] == (kind in QUIET_STEPS)


def test_public_statuses_hide_internal_work_but_keep_material_limitations() -> None:
    assert set(protocol.ACTIVITY_BY_STEP) == set(Step)
    raw = protocol.status(Step.CONTEXT_TRIMMED, "Compatto il contesto", "token e matrice interna")
    shown = protocol.public_event(raw)
    assert raw["detail"] == "token e matrice interna"
    assert shown["label"] == "Esamino la richiesta" and shown["detail"] == "" and shown["quiet"]
    limitation = protocol.status(Step.DEGRADED, "Errore tecnico", "Un allegato non è stato letto.")
    shown = protocol.public_event(limitation)
    assert shown["detail"] == limitation["detail"] and not shown["quiet"]


def test_every_constructor_matches_the_event_models() -> None:
    props = matrix.card("Cass. 1/2020", {"decisione": [{"decisione": "rigetta", "pagina": 3}]}, [3])
    for event in (protocol.text("ciao"), protocol.tool_call("c1", "add_page", {"title": "x"}), protocol.DONE,
                  protocol.PING, protocol.error("guasto"), protocol.ui(Component.MATRIX, props)):
        assert EVENT.validate_python(event).model_dump(mode="json", exclude_unset=True) == event


ARTICLE = Article(act="c.c.", title="Codice civile", num="1495", label="Art. 1495", rubrica="Termini e condizioni "
                  "per l'azione", text="Il compratore decade dal diritto alla garanzia...", vigenza="vigente",
                  urn="urn:nir:stato:regio.decreto:1942-03-16;262")


def test_the_server_builders_match_the_component_props() -> None:
    norms = analysis.norms_props(
        [analysis.Norm(ARTICLE, "citata dall'avvocato")], [dataclasses.replace(ARTICLE, num="1490", label="Art. 1490")],
        {"norme": [{"norma": "art. 1495 c.c.", "sintesi": "decadenza", "collegamento": "PEC tardiva",
                    "perche": "vizi", "pertinenza": "dubbia"}],
         "scartate": [{"norma": "art. 1490 c.c.", "motivo": "non serve"}]})
    pages = [(1, "perizia.pdf", 2, "I pannelli presentano crepe diffuse. La consegna è avvenuta in ritardo.")]
    case = analysis.validate_analysis({
        "parti": {"assistito": "Beta", "controparte": "Alfa"},
        "collegamenti": [{"id": "C1", "grado": 2, "titolo": "Vizi", "effetto": "favorevole", "ragionamento": "vizi",
                          "elementi": [{"tipo": "fatto", "doc": 1, "pagina": 2, "testo": "crepe diffuse"},
                                       {"tipo": "fatto", "doc": 1, "pagina": 2, "testo": "consegna è avvenuta"}]}],
        "strategie": [{"parte": "assistito", "tipo": "difesa", "titolo": "Vizi", "mossa": "eccepire",
                       "collegamenti": ["C1"], "contromossa": "tardività"}]}, pages, "analizza", None)
    card = matrix.card("Cass. 1/2020", {"ratio": [{"perche": "nesso", "passo": "il nesso manca", "pagina": 7}],
                                        "cronologia": [{"data": "01/02/2020", "evento": "incendio", "pagina": 2}]},
                       [2, 7])
    assert case["links"] and norms and norms["discarded"]
    for component, props in ((Component.NORMS, norms), (Component.CASE_ANALYSIS, case), (Component.MATRIX, card)):
        PROPS[component].model_validate(props)


def test_the_schema_describes_the_whole_protocol() -> None:
    schema = json.loads(json.dumps(protocol.schema()))
    assert schema["protocolVersion"] == protocol.PROTOCOL_VERSION
    assert set(schema["components"]) == {c.value for c in Component}
    kinds = json.dumps(schema["event"])
    assert all(f'"{s.value}"' in kinds for s in Step)


def test_a_client_on_another_protocol_version_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    token = "t" * 40
    monkeypatch.setattr(api.app.state, "settings", Settings.from_env(_env(API_TOKEN=token)), raising=False)
    http = TestClient(api.app)
    auth = {"Authorization": f"Bearer {token}"}
    assert http.get("/v1/schema", headers=auth).status_code == 200
    assert http.get("/v1/schema", headers={**auth, protocol.PROTOCOL_HEADER: str(protocol.PROTOCOL_VERSION)}) \
        .status_code == 200
    refused = http.get("/v1/schema", headers={**auth, protocol.PROTOCOL_HEADER: "0"})
    assert refused.status_code == 409 and "aggiorna" in refused.json()["detail"]


def test_source_link_opt_in_header_does_not_require_a_new_request_field() -> None:
    from types import SimpleNamespace

    from starlette.requests import Request

    from daylex_server.agent.capacity import Capacity
    from daylex_server.agent.feeds import Feeds
    captured = []

    class Runs:
        async def prepare(self, request):
            captured.append(request)
            return object()

        async def execute(self, plan):
            yield protocol.DONE

    async def check():
        state = SimpleNamespace(runs=Runs(), settings=SimpleNamespace(intent_gate_mode='off'), capacity=Capacity(),
                                feeds=Feeds())
        request = Request({'type': 'http', 'method': 'POST', 'path': '/v1/agent/runs',
                           'headers': [(b'x-source-links-version', b'1')], 'app': SimpleNamespace(state=state)})
        response = await api.start_run(protocol.RunRequest(sessionId='s', prompt='Spiega il contratto'), request, '')
        async for _ in response.body_iterator:
            pass
        assert captured[0]['sourceLinksVersion'] == 1

    asyncio.run(check())


def test_the_shared_client_answers_tool_calls_and_reads_kinds() -> None:
    stream = [protocol.status(Step.THINKING, "Sto elaborando"), protocol.PING, protocol.text("Fatto"),
              protocol.tool_call("c1", "add_page", {"title": "Nuova"}),
              protocol.status(Step.DRAFT_REJECTED, "Rivedo la bozza", "manca il titolo"), protocol.DONE]
    answered: list[dict[str, Any]] = []
    versions: set[str | None] = set()

    def serve(request: httpx.Request) -> httpx.Response:
        versions.add(request.headers.get(protocol.PROTOCOL_HEADER))
        if request.url.path.endswith("/tool-results"):
            answered.append(json.loads(request.content))
            return httpx.Response(200, json={"accepted": True})
        return httpx.Response(200, content="".join(json.dumps(e) + "\n" for e in stream).encode())

    async def go() -> client.Reply:
        async with httpx.AsyncClient(base_url="http://agent", transport=httpx.MockTransport(serve), headers={
                protocol.PROTOCOL_HEADER: str(protocol.PROTOCOL_VERSION)}) as http:
            return await client.run(http, client.body("s1", "aggiungi una pagina"),
                                    lambda name, args: {"ok": True, "summary": f"{name} ok"})

    reply = asyncio.run(go())
    assert reply.text == "Fatto" and [t.name for t in reply.tools] == ["add_page"]
    assert answered == [{"callId": "c1", "result": {"ok": True, "summary": "add_page ok"}}]
    assert reply.saw(Step.DRAFT_REJECTED) and reply.steps(Step.DRAFT_REJECTED)[0]["detail"] == "manca il titolo"
    assert reply.first(lambda e: e.get("kind") == Step.THINKING) is not None
    assert versions == {str(protocol.PROTOCOL_VERSION)}


def test_the_shared_client_sends_a_run_again_while_the_slots_are_full() -> None:
    """A 429 on a run is the server saying its slots are full and nothing started (run_evals in fix9 lost 27 of 30
    scenarios to the slot a finished turn had not yet given back): the run is sent again after the Retry-After the
    server gave, and a refusal that outlasts the wait stands."""
    sent: list[str] = []

    def serve(busy: int) -> httpx.MockTransport:
        def answer(request: httpx.Request) -> httpx.Response:
            sent.append(request.url.path)
            if len(sent) <= busy:
                return httpx.Response(429, json={"detail": "occupato"}, headers={"Retry-After": "0"})
            return httpx.Response(200, content="".join(json.dumps(e) + "\n" for e in [
                protocol.text("Fatto"), protocol.DONE]).encode())
        return httpx.MockTransport(answer)

    async def go(busy: int, wait: float) -> client.Reply:
        sent.clear()
        async with httpx.AsyncClient(base_url="http://agent", transport=serve(busy)) as http:
            return await client.run(http, client.body("s1", "riassumi"), client.refuse("nessun documento"),
                                    busy_wait=wait)

    reply = asyncio.run(go(2, 60))
    assert (reply.status_code, reply.text, reply.errors, len(sent)) == (200, "Fatto", [], 3)
    refused = asyncio.run(go(2, 0))
    assert refused.status_code == 429 and refused.errors and len(sent) == 1
