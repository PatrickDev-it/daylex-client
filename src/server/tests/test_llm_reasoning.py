"""Asked without thinking, the 9B still reasons in its text now and then, at times closing the reasoning with Qwen's tag
before its answer: the reasoning reached the lawyer as the analysis of an appeal (13-12-2026). Only the answer leaves
the model client, in the text it hands on and in the Completion; a text that opens as reasoning is asked again, and
the run log says which calls reasoned."""

from __future__ import annotations

import asyncio
import json
import re
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_llm_loops import _chunks
from test_runs import _settings

from daylex_server.agent.runstate import Phase, RunMetrics
from daylex_server.kit.llm import (
    PREAMBLE_CHARS,
    REASONING_ATTEMPTS,
    THINK_END,
    Completion,
    LlmClient,
    LlmError,
    ToolStart,
    reasoning_begins,
)

# The leaked reply's opening, and enough of its reasoning to run past PREAMBLE_CHARS.
REASONING = ("L'utente chiede un'analisi del ricorso allegato. Devo esaminare il documento e citarlo come [S1, p. N]. "
             "Le priorità finali: 1) citare la giurisprudenza; 2) specificare le misure cautelari. " * 3)
UNOPENED = "Per rispondere esamino il ricorso allegato e lo cito come [S1, p. N]; poi le priorità, in ordine. "
ANSWER = ("### Atto\n- Ricorso al TAR Lazio, notificato il 13/10/2026 [S1, p. 1].\n\n### Valutazione\n"
          "- Il primo motivo è il più solido [S1, p. 4].")
CALL = {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "leggi_documento", "arguments": "{}"}}]}


def _pieces(text: str) -> list[dict[str, Any]]:
    """`text` as the model streams it, a word and its spaces at a time."""
    return [{"content": word} for word in re.findall(r"\S+\s*", text)]


def _handed(tmp_path: Path, *attempts: list[dict[str, Any]], schema: dict[str, Any] | None = None
            ) -> tuple[list[Any], list[dict[str, Any]], list[tuple[int, int]]]:
    """Everything the client hands on when the model server streams `attempts` in turn (the last one again once they
    run out): what it handed on or the LlmError it raised, the requests, and each stream's events read of all."""
    sent: list[dict[str, Any]] = []
    read: list[list[int]] = []

    def reply(request: httpx.Request) -> httpx.Response:
        sent.append(json.loads(request.content))
        events = [f"{event}\n\n" for event in _chunks(attempts[min(len(sent), len(attempts)) - 1], "stop").split("\n\n")
                  if event]
        count = [0, len(events)]
        read.append(count)

        async def body() -> AsyncIterator[bytes]:
            for event in events:
                count[0] += 1
                yield event.encode()

        return httpx.Response(200, content=body())

    async def go() -> list[Any]:
        client = LlmClient(_settings(tmp_path))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(reply), base_url="http://unused")
        items: list[Any] = []
        try:
            async for item in client.stream([{"role": "user", "content": "x"}], [], 4096, schema=schema):
                items.append(item)
        except LlmError as e:
            items.append(e)
        finally:
            await client.close()
        return items

    return asyncio.run(go()), sent, [(done, of) for done, of in read]


def _texts(items: list[Any]) -> list[str]:
    return [item for item in items if isinstance(item, str)]


def test_the_reasoning_before_the_tag_never_leaves_the_client(tmp_path: Path) -> None:
    items, sent, _ = _handed(tmp_path, [*_pieces(UNOPENED), {"content": THINK_END}, {"content": "\n\n"},
                                        *_pieces(ANSWER)])
    assert _texts(items) == [ANSWER]
    assert (items[-1].text, items[-1].reasoned) == (ANSWER, True)
    assert THINK_END not in json.dumps(sent[0].get("stop") or [])  # the model writes on past the tag, to its answer


def test_a_text_that_opens_as_reasoning_is_closed_and_asked_again(tmp_path: Path) -> None:
    items, sent, read = _handed(tmp_path, _pieces(REASONING), _pieces(ANSWER))
    assert _texts(items) == [ANSWER]
    assert (items[-1].text, items[-1].reasoned) == (ANSWER, True)
    assert len(sent) == 2 and sent[0] == sent[1]  # the same prompt, in the slot's cache
    done, of = read[0]
    assert done < of  # closed once PREAMBLE_CHARS were written, not at the end
    assert len(REASONING) > PREAMBLE_CHARS


def test_a_short_reasoning_that_ends_there_is_asked_again(tmp_path: Path) -> None:
    items, sent, _ = _handed(tmp_path, _pieces("L'utente mi chiede un riassunto della sentenza."), _pieces(ANSWER))
    assert (_texts(items), len(sent)) == ([ANSWER], 2)


def test_a_model_that_keeps_reasoning_raises_and_hands_on_none_of_it(tmp_path: Path) -> None:
    items, sent, _ = _handed(tmp_path, _pieces(REASONING))
    assert isinstance(items[-1], LlmError)
    assert (_texts(items), len(sent)) == ([], REASONING_ATTEMPTS)


def test_a_few_words_before_a_call_are_its_preamble(tmp_path: Path) -> None:
    items, sent, _ = _handed(tmp_path, [*_pieces("Devo esaminare il ricorso allegato."), CALL])
    assert len(sent) == 1
    assert [item.name for item in items if isinstance(item, ToolStart)] == ["leggi_documento"]
    assert ([call.name for call in items[-1].tool_calls], items[-1].reasoned) == (["leggi_documento"], False)


def test_a_reply_without_the_tag_is_handed_on_as_written(tmp_path: Path) -> None:
    items, sent, _ = _handed(tmp_path, _pieces(ANSWER))
    assert (_texts(items), len(sent)) == ([ANSWER], 1)
    assert (items[-1].text, items[-1].reasoned) == (ANSWER, False)


def test_text_under_a_schema_comes_as_it_is_written(tmp_path: Path) -> None:
    # The structured calls count the words while they come (Scheduler.structured); the grammar leaves no room to reason.
    body = '{"esito": "sì", "motivo": "la notifica è nei termini"}'
    pieces = [{"content": body[i:i + 8]} for i in range(0, len(body), 8)]
    items, _, _ = _handed(tmp_path, pieces, schema={"type": "object"})
    assert _texts(items) == [piece["content"] for piece in pieces]
    assert items[-1].text == body


# The openings of the 9B's reasoning on the bench's calls (14-12-2026), and answers that open on the matter.
@pytest.mark.parametrize(("text", "reasoning"), [
    ("L'utente chiede un'analisi del ricorso", True),
    ("L’utente mi chiede di riassumere la sentenza", True),
    ("Devo analizzare l'atto di citazione", True),
    ("Il compito è analizzare l'atto", True),
    ("Il mio compito è analizzare l'atto", True),
    ("The user is asking me to analyze", True),
    ("Okay, the user wants me to summarize", True),
    ("### Atto\n- Ricorso al TAR", False),
    ("La sentenza n. 4521/2025 del Tribunale", False),
    ("**Sentenza n. 4521/2025**", False),
    ("Devo precisare che il documento non indica la data", False),
    ("L'utente ha diritto di recesso entro quattordici giorni", False),
    ("The user shall not assign this licence", False),
    ("Il compito del consulente tecnico è", False),
])
def test_reasoning_is_told_by_its_opening(text: str, reasoning: bool) -> None:
    assert reasoning_begins(text) is reasoning


def test_the_run_log_marks_a_call_that_reasoned() -> None:
    metrics = RunMetrics()
    metrics.account(Completion(text=ANSWER, reasoned=True), Phase.STEP)
    metrics.account(Completion(text=ANSWER), Phase.STEP)
    assert [call.get("reasoned") for call in metrics.calls] == [True, None]
