import asyncio
from typing import Any

from paperagent_server.agent.capability import CapabilityGate
from paperagent_server.kit.llm import LlmError


class ScriptedScheduler:
    def __init__(self, decision: str, reason: str = "") -> None:
        self.decision = decision
        self.reason = reason
        self.messages: list[dict[str, str]] = []

    async def structured(self, messages: list[dict[str, str]], schema: dict[str, Any],
                         max_tokens: int, metrics: Any, sampling: Any = None, *, phase: Any):
        self.messages = messages
        assert max_tokens == 128 and schema["additionalProperties"] is False
        yield {"type": "json", "data": {"decision": self.decision, "reason": self.reason}}


def test_capability_decision_uses_live_tool_catalog_and_returns_the_reason() -> None:
    model = ScriptedScheduler("unsupported", "manca uno strumento per creare file Excel")
    reply = asyncio.run(CapabilityGate(model).refusal({"prompt": "Prepara il bilancio in Excel"}))  # type: ignore[arg-type]
    assert reply == "manca uno strumento per creare file Excel"  # the voice writes the reply (rfc/039)
    assert "export_pdf" in model.messages[0]["content"]
    assert "export_xlsx" not in model.messages[0]["content"]


def test_uncertain_decision_does_not_block_a_legal_request() -> None:
    model = ScriptedScheduler("uncertain")
    assert asyncio.run(CapabilityGate(model).refusal({"prompt": "Analizza questo contratto"})) is None  # type: ignore[arg-type]


def test_failed_small_model_falls_back_to_main_model() -> None:
    class BrokenScheduler:
        async def structured(self, messages: Any, schema: Any, max_tokens: int, metrics: Any, sampling: Any = None,
                             *, phase: Any):
            raise LlmError("unavailable")
            yield  # pragma: no cover

    main = ScriptedScheduler("unsupported", "manca uno strumento per creare fogli di calcolo")
    reply = asyncio.run(CapabilityGate(main, BrokenScheduler()).refusal({"prompt": "Crea un foglio di calcolo"}))  # type: ignore[arg-type]
    assert reply == "manca uno strumento per creare fogli di calcolo"


def test_an_unsupported_decision_without_a_reason_still_refuses() -> None:
    assert asyncio.run(CapabilityGate(ScriptedScheduler("unsupported")).refusal({"prompt": "Prenota"})) == ""  # type: ignore[arg-type]
