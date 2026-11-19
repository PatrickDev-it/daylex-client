"""The API refuses unmistakably unrelated requests before touching the model or case file."""

import asyncio
import json
from types import SimpleNamespace

from paperagent_server import protocol
from paperagent_server.agent.capacity import Capacity
from paperagent_server.agent.scope import is_clearly_unrelated
from paperagent_server.app import start_run
from paperagent_server.protocol import RunRequest


def test_obvious_nonlegal_request_is_refused_without_context() -> None:
    assert is_clearly_unrelated({"prompt": "Scrivimi la ricetta della carbonara e una poesia sul mare."})
    assert not is_clearly_unrelated({"prompt": "Redigi un parere sul contratto di ristorazione."})
    assert is_clearly_unrelated({"prompt": "Scrivi una poesia", "document": {"pages": []}})
    assert is_clearly_unrelated({"prompt": "Scrivi una poesia", "history": [{"role": "user", "text": "atto"}]})


def test_refusal_is_a_normal_stream_without_model_or_upload() -> None:
    from test_voice import StubVoice

    class ForbiddenRuns:
        voice = StubVoice()  # the refusal is written by the voice (rfc/039), never by the agent

        def __getattr__(self, name: str) -> None:
            raise AssertionError(f"run manager called: {name}")

    async def run() -> list[dict[str, object]]:
        request = SimpleNamespace(headers={}, app=SimpleNamespace(state=SimpleNamespace(runs=ForbiddenRuns())))
        response = await start_run(
            RunRequest(sessionId="s1", prompt="Scrivimi la ricetta della carbonara."), request, holder="lawyer"
        )
        return [json.loads(chunk) async for chunk in response.body_iterator]

    assert asyncio.run(run()) == [{"type": "text", "text": "[out_of_scope]"}, {"type": "done"}]


def test_capability_checker_does_not_replace_the_main_agent() -> None:
    class ForbiddenGate:
        async def refusal(self, request: dict[str, object]) -> str:
            raise AssertionError("capability checker ran before the main agent")

    class Runs:
        async def prepare(self, request: dict[str, object]) -> str:
            assert request["prompt"] == "Fammi un file Excel"
            return "plan"

        async def execute(self, plan: str):
            assert plan == "plan"
            yield {"type": "text", "text": "Non posso creare file Excel con i miei strumenti."}
            yield {"type": "done"}

    async def run() -> list[dict[str, object]]:
        request = SimpleNamespace(headers={}, app=SimpleNamespace(state=SimpleNamespace(
            runs=Runs(), capability=ForbiddenGate(), capacity=Capacity())))
        response = await start_run(RunRequest(sessionId="s1", prompt="Fammi un file Excel"), request, holder="lawyer")
        return [json.loads(chunk) async for chunk in response.body_iterator]

    assert asyncio.run(run()) == [
        {"type": "text", "text": "Non posso creare file Excel con i miei strumenti."},
        {"type": "done"},
    ]


def test_the_actual_http_stream_projects_internal_statuses() -> None:
    class Runs:
        async def prepare(self, request):
            return "plan"

        async def execute(self, plan):
            yield protocol.status(protocol.Step.CONTEXT_TRIMMED, "Compatto il contesto", "token privati")
            yield protocol.status(protocol.Step.DEGRADED, "Errore interno", "Un allegato non è leggibile.")
            yield protocol.text("Risposta utile.")
            yield protocol.DONE

    async def run():
        request = SimpleNamespace(headers={}, app=SimpleNamespace(state=SimpleNamespace(runs=Runs(), capacity=Capacity())))
        response = await start_run(RunRequest(sessionId="s", prompt="Verifica gli allegati"), request, holder="")
        return [json.loads(chunk) async for chunk in response.body_iterator]

    events = asyncio.run(run())
    assert events[0]["label"] == "Esamino la richiesta" and events[0]["detail"] == ""
    assert events[1]["detail"] == "Un allegato non è leggibile."
