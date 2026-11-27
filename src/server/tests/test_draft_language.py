"""A document asked for in English is written without the push away from English words.

Measured 2026-11-27 (eval richiesta_in_inglese): under the whole language bias the 9B wrote an English letter
avoiding "the" ("I am writing in name and on behalf of") and then repeated a list of nouns to the output cap. The
run decides the language once, from the request; the scripts Italian never writes stay banned either way.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
from pathlib import Path
from typing import Any

import httpx
from test_runs import ScriptedModel, _run, _settings

from daylex_server.kit.italian import BANNED, ENGLISH, without_english
from daylex_server.kit.llm import LlmClient

BIAS = [[11, BANNED], [12, ENGLISH], [13, BANNED]]


def test_an_english_draft_keeps_the_script_bans_and_drops_the_english_push():
    assert without_english(BIAS) == [[11, BANNED], [13, BANNED]]
    assert without_english([]) == []


def test_sampling_replaces_the_language_bias_on_the_wire(tmp_path: Path) -> None:
    built = tmp_path / "bias.json"
    built.write_text(json.dumps({"bias": BIAS}), encoding="utf-8")
    sent: list[dict[str, Any]] = []

    def chat(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        return httpx.Response(200, text="data: [DONE]\n\n")

    async def go() -> None:
        client = LlmClient(dataclasses.replace(_settings(tmp_path), lang_bias=str(built)))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(chat), base_url="http://unused")
        try:
            for sampling in (None, {"logit_bias": client.english_bias}):
                async for _ in client.stream([{"role": "user", "content": "x"}], [], 8, sampling=sampling):
                    pass
        finally:
            await client.close()
    asyncio.run(go())
    assert sent[0]["logit_bias"] == BIAS
    assert sent[1]["logit_bias"] == [[11, BANNED], [13, BANNED]]
    assert sent[0]["temperature"] == sent[1]["temperature"]


class Sampled(ScriptedModel):
    """The scripted model, with the sampling each request carried."""

    def __init__(self, script: list[tuple[Any, ...]]) -> None:
        super().__init__(script)
        self.english_bias = [[11, BANNED]]
        self.samplings: list[dict[str, Any] | None] = []

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):  # type: ignore[no-untyped-def]
        self.samplings.append(sampling)
        async for item in super().stream(messages, tools, max_tokens, sampling, schema, tool_choice, slot):
            yield item


def test_a_run_asked_in_english_writes_every_step_without_the_english_push(tmp_path: Path) -> None:
    _, _, model = _run(tmp_path, "Write me a short memo in English on late payment.",
                       [("text", "The debtor owes the amount stated in the invoice.")], model_type=Sampled)
    assert model.samplings and all(s and s["logit_bias"] == [[11, BANNED]] for s in model.samplings)


def test_a_run_in_italian_keeps_the_model_bias(tmp_path: Path) -> None:
    _, _, model = _run(tmp_path, "Scrivi una breve nota sul ritardo nel pagamento.",
                       [("text", "Il debitore deve la somma indicata in fattura.")], model_type=Sampled)
    assert model.samplings and all(not s or "logit_bias" not in s for s in model.samplings)
