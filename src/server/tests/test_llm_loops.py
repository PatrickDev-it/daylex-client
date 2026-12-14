"""A generation caught in a loop is closed where the loop shows, and ends as a cut at max_tokens does: the loops the
q8 runs measured (the 9B's "\\n" in a tool call, Gemma 4 12B's "false,", Spark-X2.5-4B's backticks) are caught, and
text that merely repeats itself a while is not."""

from __future__ import annotations

import asyncio
import json
from pathlib import Path
from typing import Any

import httpx
import pytest
from test_runs import _settings

from daylex_server.kit.llm import (
    LOOP_PARAGRAPH,
    LOOP_SPAN,
    LOOP_UNIT,
    LOOP_WINDOW,
    PROGRESS_CHARS,
    Completion,
    LlmClient,
    ToolArgs,
    looping,
)

PROSE = ("Il conduttore è tenuto al pagamento del canone nei termini convenuti. In difetto, il locatore potrà agire "
         "per la risoluzione del contratto ai sensi dell'art. 1453 c.c., salvo il risarcimento del maggior danno. ")


@pytest.mark.parametrize("loop", ["\\n", "false,", "1,", "`\\\"", " costs, interest, damages, legal"])
def test_a_unit_repeated_over_the_window_is_a_loop(loop: str) -> None:
    assert looping(PROSE + loop * (LOOP_WINDOW // len(loop) + 2)) is not None
    assert looping(PROSE + loop * (LOOP_WINDOW // len(loop) // 2)) is None


def test_text_that_repeats_itself_is_not_a_loop() -> None:
    assert looping(PROSE * 8) is None
    signature = "Luogo e data ____________________\n\nFirma del cliente ________________________________\n"
    assert looping(PROSE + signature * 3) is None
    assert looping("x" * (LOOP_WINDOW - 1)) is None


def test_paragraphs_written_in_turn_over_and_over_are_a_loop() -> None:
    # task_bench verifica_notifica (rfc/115): two paragraphs in turn, 379 characters, to max_tokens.
    turn = ("Ma la relata dice che la notifica è avvenuta il 25/03/2026, quindi dopo i 60 giorni dalla pronuncia del "
            "decreto.\n\nNo, la norma dice che il decreto diventa inefficace se non è notificato nel termine di "
            "sessanta giorni dalla pronuncia.\n\n")
    assert LOOP_UNIT < len(turn) <= LOOP_PARAGRAPH
    unit = looping(PROSE + turn * (LOOP_SPAN // len(turn) + 2))
    assert unit is not None and len(unit) == len(turn) and unit in turn * 2
    assert looping(PROSE + turn * (LOOP_SPAN // len(turn) - 1)) is None
    assert looping(turn * 3 + PROSE + turn * 3) is None


def _chunks(pieces: list[dict[str, Any]], finish: str) -> str:
    events = [{"choices": [{"delta": piece}]} for piece in pieces]
    events += [{"choices": [{"delta": {}, "finish_reason": finish}]},
               {"choices": [], "usage": {"prompt_tokens": 9, "completion_tokens": len(pieces)}}]
    return "".join(f"data: {json.dumps(e)}\n\n" for e in events) + "data: [DONE]\n\n"


def _streamed(tmp_path: Path, body: str) -> Completion:
    async def go() -> Completion:
        client = LlmClient(_settings(tmp_path))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body)),
                                         base_url="http://unused")
        try:
            return [item async for item in client.stream([{"role": "user", "content": "x"}], [], 4096)][-1]
        finally:
            await client.close()
    return asyncio.run(go())


def test_a_tool_call_caught_in_a_loop_ends_there_as_a_cut(tmp_path: Path) -> None:
    # fix13 run_evals crea_incarico: four create_document and update_page calls ran "\n" to 4096 tokens.
    start = {"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "create_document",
                                                                  "arguments": '{"title":"Lettera","pages":[{"blocks":'}}]}
    loop = [{"tool_calls": [{"index": 0, "function": {"arguments": "\\n"}}]}] * 3000
    done = _streamed(tmp_path, _chunks([start, *loop], "tool_calls"))
    assert (done.finish_reason, done.looped) == ("length", "\\n")
    assert len(done.tool_calls[0].arguments) < 60 + 2 * LOOP_WINDOW
    assert done.completion_tokens < 2 * LOOP_WINDOW


def test_a_reply_that_never_loops_is_read_to_its_end(tmp_path: Path) -> None:
    pieces = [{"content": word + " "} for word in (PROSE * 6).split()]
    done = _streamed(tmp_path, _chunks(pieces, "stop"))
    assert (done.finish_reason, done.looped, done.completion_tokens) == ("stop", "", len(pieces))


def test_a_tool_call_is_handed_on_whole_to_its_last_character(tmp_path: Path) -> None:
    # rfc/117: the last characters of a call, fewer than PROGRESS_CHARS, were never shown in its draft; and the first
    # of two calls only up to its last hand-on.
    first = '{"page": 1, "content": {"type": "paragraph", "text": "' + "a" * PROGRESS_CHARS + ' fine uno"}}'
    second = '{"page": 2, "content": {"type": "paragraph", "text": "due"}}'
    pieces = [{"tool_calls": [{"index": 0, "id": "c1", "function": {"name": "update_block", "arguments": ""}}]},
              *({"tool_calls": [{"index": 0, "function": {"arguments": first[i:i + 10]}}]}
                for i in range(0, len(first), 10)),
              {"tool_calls": [{"index": 1, "id": "c2", "function": {"name": "update_block", "arguments": second}}]}]

    async def go() -> list[Any]:
        client = LlmClient(_settings(tmp_path))
        await client._http.aclose()
        body = _chunks(pieces, "tool_calls")
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, text=body)),
                                         base_url="http://unused")
        try:
            return [item async for item in client.stream([{"role": "user", "content": "x"}], [], 4096)]
        finally:
            await client.close()

    handed = [item for item in asyncio.run(go()) if isinstance(item, ToolArgs)]
    assert [a.index for a in handed if a.arguments == first] == [0]
    assert handed[-1] == ToolArgs("update_block", second, 1)
    assert handed.index(next(a for a in handed if a.index == 1)) > handed.index(ToolArgs("update_block", first, 0))
