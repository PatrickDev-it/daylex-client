"""Client for the local llama-server (OpenAI-compatible wire format, loopback only)."""

from __future__ import annotations

import asyncio
import hashlib
import json
import re
from collections import OrderedDict
from collections.abc import AsyncIterator, Iterator
from contextlib import aclosing
from dataclasses import dataclass, field
from typing import Any

import httpx

from .config import Settings
from .italian import load as load_language_bias
from .italian import without_english

SAMPLING = {"temperature": 0.7, "top_p": 0.8, "top_k": 20, "min_p": 0.0}

TEMPLATE_TOKENS_PER_MESSAGE = 8
STEP_MARGIN_TOKENS = 64
TOOLS_TEMPLATE_FACTOR = 1.1
TOKEN_COUNT_CACHE_SIZE = 256


async def structured_tokens(llm: LlmClient, messages: list[dict[str, Any]], schema: dict[str, Any]) -> int:
    """Conservative budget of the actual structured request, including its system and schema.

    Grammar is not necessarily prompt text; counting it reserves room rather than underestimating it.
    This is a tokenizer-based estimate, not an exact render of llama-server's chat template.
    """
    payload = [json.dumps(message, ensure_ascii=False) for message in messages]
    payload.append(json.dumps(schema, ensure_ascii=False))
    return int(await llm.count_tokens(payload) * TOOLS_TEMPLATE_FACTOR)

CONNECT_TIMEOUT_S = 5.0
STREAM_READ_TIMEOUT_S = 300.0
WRITE_TIMEOUT_S = 30.0
POOL_TIMEOUT_S = 60.0
HEALTH_TIMEOUT_S = 3.0
TOKENIZE_TIMEOUT_S = 10.0
WARM_TIMEOUT_S = 120.0
SLOTS_TIMEOUT_S = 2.0
PROPS_WAIT_S = 600.0
PROPS_POLL_S = 2
PROPS_TIMEOUT_S = 5.0

# A tool call's arguments are handed on about every PROGRESS_CHARS as they stream: the document a call writes is shown
# while it is written (rfc/114), a few words at a time.
PROGRESS_CHARS = 96
# A generation caught in a loop writes one short unit over and over to max_tokens: "\n" thousands of times inside a
# tool call's text (the 9B, fix13 run_evals crea_incarico: four calls of 4096 tokens, nine minutes of a slot),
# "false," or "1," (Gemma 4 12B), backticks (Spark-X2.5-4B). On every completion of the three models' q8 runs (7,400),
# a last LOOP_WINDOW characters made of one unit of at most LOOP_UNIT appear in such loops and nowhere else.
LOOP_WINDOW = 400
LOOP_UNIT = 32
# A reply can also loop on whole paragraphs: the 9B wrote «Ma la relata dice…» and «No, la norma dice…» in turn, 379
# characters, thirty-two times to max_tokens (task_bench verifica_notifica, rfc/115: 144 s of a slot, and the text
# handed on). A unit of at most LOOP_PARAGRAPH written LOOP_TURNS times over at least LOOP_SPAN is one; a clause or
# a signature block a document repeats a few times is far from it.
LOOP_PARAGRAPH = 800
LOOP_TURNS = 4
LOOP_SPAN = 2400
_LOOP_PROBE = 48
NO_THINKING = {"enable_thinking": False}
# Asked without thinking, the 9B still reasons in its text now and then, and closes the reasoning with Qwen's tag
# before its answer. A stop on the tag (kept from the 27B, which wrote a second answer after it) cut the answer off
# and handed the reasoning on as the reply: «L'utente chiede un'analisi del ricorso… Devo citare il documento come
# [S1, p. N]…», 988 tokens the lawyer read as the analysis (13-12-2026). The answer is what follows the last tag.
THINK_END = "</think>"
# Most often it writes no tag and runs the reasoning into the answer: started on «L'utente chiede…» it ended the
# reasoning with the tag 2 times in 12. Its reasoning opens on the request or on its own task, in Italian or English,
# as its thinking does when allowed: «L'utente mi chiede», «Devo analizzare», «Il mio compito è», «The user is asking
# me», «The user wants me» (12 openings of 12 on the bench's calls, 14-12-2026); an answer opens on the matter. A text
# that opens so and runs PREAMBLE_CHARS with no call is closed and asked again, the prompt still in the slot's cache;
# a few words before a call are its preamble, and never shown.
REASONING_OPENING = re.compile(
    r"(?:ok(?:ay)?[,.!]?\s+)?(?:l['’]utente\s+(?:mi\s+)?(?:chiede|vuole|ha\s+chiesto|richiede)\b"
    r"|the\s+user\s+(?:is\s+asking|asks|wants|has\s+asked|is\s+requesting|requests)\b"
    r"|devo\s+(?:analizzare|esaminare|riassumere|rispondere|seguire|strutturare|citare)\b"
    r"|il\s+(?:mio\s+)?compito\s+(?:è|consiste)\b)", re.IGNORECASE)
PREAMBLE_CHARS = 400
REASONING_ATTEMPTS = 3
TOOL_MARKUP = "<tool_call>"
CHAT_PATH = "/v1/chat/completions"


class LlmError(Exception):
    pass


_SURROGATE = re.compile(r"\\u[dD][89a-fA-F][a-fA-F0-9]{2}|[\ud800-\udfff]")


def model_json(raw: str) -> Any:
    """Reject invalid Unicode in model values and keys before text reaches tools or the editor."""
    value = json.loads(raw)
    if _SURROGATE.search(raw):
        try:
            json.dumps(value, ensure_ascii=False).encode("utf-8")
        except UnicodeEncodeError as exc:
            raise json.JSONDecodeError("invalid Unicode in model output", raw, 0) from exc
    return value


def _wire_error(e: Exception) -> LlmError:
    """A transport failure or a malformed reply, as the one error type callers handle: this module is the only
    boundary with the model server, so nothing past it needs to know httpx or JSON."""
    return LlmError(f"model server unreachable or malformed reply ({type(e).__name__}: {e})")


@dataclass
class ToolCall:
    id: str
    name: str
    arguments: str = ""


@dataclass
class ToolStart:
    """The model began writing a tool call; its arguments are still streaming."""

    name: str


@dataclass
class ToolArgs:
    """The arguments of the tool call being written, so far (about every PROGRESS_CHARS, and whole once the call is):
    `index` is the call's place in its generation, so a new index is a new call."""

    name: str
    arguments: str
    index: int = 0


@dataclass(frozen=True)
class Timings:
    """llama-server's own clock for one completion: the prompt tokens it found in the slot's cache, and how long
    it took to read the rest of the prompt and to write the output."""

    cached_tokens: int
    prompt_ms: float
    predicted_ms: float


@dataclass
class Completion:
    text: str = ""
    tool_calls: list[ToolCall] = field(default_factory=list)
    finish_reason: str | None = None
    prompt_tokens: int = 0
    completion_tokens: int = 0
    timings: Timings | None = None
    looped: str = ""  # the unit a loop repeated, where the stream was closed on it
    reasoned: bool = False  # the model reasoned before a THINK_END: `text` is what it wrote after


def answer(text: str) -> str:
    """The model's text without the reasoning it wrote before a THINK_END: what follows the last one, or all of it."""
    _, tag, tail = text.rpartition(THINK_END)
    return tail.lstrip() if tag else text


async def served_vocab(http: httpx.AsyncClient) -> int:
    """The served model's vocabulary size (GET /v1/models, meta.n_vocab), 0 when the server does not say."""
    try:
        return int((await http.get("/v1/models")).json()["data"][0]["meta"]["n_vocab"])
    except (httpx.HTTPError, ValueError, KeyError, IndexError, TypeError):
        return 0


async def model_server_props(url: str, wait_s: float = PROPS_WAIT_S) -> dict[str, Any]:
    """llama-server's GET /props once it has loaded the model (it answers 503 while loading, and at boot it may
    not listen yet), with the vocabulary size beside it as n_vocab: the language bias is ids of one vocabulary.
    Raises LlmError past `wait_s`: the service restarts and tries again."""
    deadline = asyncio.get_running_loop().time() + wait_s
    async with httpx.AsyncClient(base_url=url, timeout=PROPS_TIMEOUT_S, trust_env=False) as http:
        while True:
            try:
                response = await http.get("/props")
                if response.status_code == 200:
                    return {**response.json(), "n_vocab": await served_vocab(http)}
            except (httpx.HTTPError, ValueError):
                pass
            if asyncio.get_running_loop().time() > deadline:
                raise LlmError(f"llama-server non risponde su {url}/props dopo {wait_s:.0f}s")
            await asyncio.sleep(PROPS_POLL_S)


class LlmClient:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._token_counts: OrderedDict[bytes, int] = OrderedDict()
        self.language_bias = load_language_bias(settings.lang_bias, settings.n_vocab)
        self.english_bias = without_english(self.language_bias)
        self._http = httpx.AsyncClient(
            base_url=settings.llm_url,
            trust_env=False,
            timeout=httpx.Timeout(connect=CONNECT_TIMEOUT_S, read=STREAM_READ_TIMEOUT_S, write=WRITE_TIMEOUT_S,
                                   pool=POOL_TIMEOUT_S),
            limits=httpx.Limits(max_connections=settings.parallel * 2 + 4, max_keepalive_connections=settings.parallel),
        )

    async def close(self) -> None:
        await self._http.aclose()

    async def healthy(self) -> bool:
        """Checks the JSON body, not just the status: a loading server answers 503."""
        try:
            response = await self._http.get("/health", timeout=HEALTH_TIMEOUT_S)
            return response.status_code == 200 and response.json().get("status") == "ok"
        except (httpx.HTTPError, ValueError):
            return False

    async def count_tokens(self, texts: list[str]) -> int:
        content = "\n".join(texts)
        key = hashlib.sha256(content.encode()).digest()
        if key in self._token_counts:
            self._token_counts.move_to_end(key)
            return self._token_counts[key] + TEMPLATE_TOKENS_PER_MESSAGE * len(texts)
        try:
            response = await self._http.post("/tokenize", json={"content": content},
                                             timeout=TOKENIZE_TIMEOUT_S)
            response.raise_for_status()
            tokens = response.json()["tokens"]
            if not isinstance(tokens, list):
                raise TypeError("tokenize response has no token list")
            self._token_counts[key] = len(tokens)
            if len(self._token_counts) > TOKEN_COUNT_CACHE_SIZE:
                self._token_counts.popitem(last=False)
            return len(tokens) + TEMPLATE_TOKENS_PER_MESSAGE * len(texts)
        except (httpx.HTTPError, ValueError, KeyError, TypeError) as e:
            raise _wire_error(e) from e

    async def processing(self) -> set[int]:
        """The slots llama-server is generating in now (/slots): their numbers and no word of what they read."""
        try:
            response = await self._http.get("/slots", timeout=SLOTS_TIMEOUT_S)
            response.raise_for_status()
            return {int(slot["id"]) for slot in response.json() if slot.get("is_processing")}
        except (httpx.HTTPError, ValueError, KeyError, TypeError, AttributeError) as e:
            raise _wire_error(e) from e

    async def set_aside(self, slot: int) -> None:
        """Places a one-token request in `slot`. With --cache-ram, llama-server saves to RAM the prompt the slot held
        and loads it into whichever slot that prompt is asked in next: 13 000 tokens back in 0.65 s, against 5.3 s
        to read them again (production 9B, 12-12-2026, rfc/116)."""
        await self.warm(slot, [{"role": "user", "content": "OK"}], [])

    async def warm(self, slot: int, messages: list[dict[str, Any]], tools: list[dict[str, Any]]) -> None:
        """Computes the shared prefix into one slot, so no user pays for it cold."""
        payload = {
            "model": self._settings.model,
            "messages": messages,
            "tools": tools,
            "max_tokens": 1,
            "id_slot": slot,
            "cache_prompt": True,
            "chat_template_kwargs": NO_THINKING,
        }
        try:
            response = await self._http.post(CHAT_PATH, json=payload, timeout=WARM_TIMEOUT_S)
            response.raise_for_status()
        except httpx.HTTPError as e:
            raise _wire_error(e) from e

    async def stream(
        self,
        messages: list[dict[str, Any]],
        tools: list[dict[str, Any]],
        max_tokens: int,
        sampling: dict[str, Any] | None = None,
        schema: dict[str, Any] | None = None,
        tool_choice: str | None = None,
        slot: int | None = None,
    ) -> AsyncIterator[str | ToolStart | ToolArgs | Completion]:
        """Yields tool-call starts and arguments as they arrive, the text, then one final Completion.

        Free text is handed on whole once the model has finished, without the reasoning it wrote before a THINK_END
        (`answer`): until the end such a tag can still come and make reasoning of all that came before. A text that
        begins as reasoning (`reasoning_begins`) and no call follows is closed and asked again, from the prompt the
        slot holds; REASONING_ATTEMPTS such texts raise LlmError, and none of their words leaves. Under a schema the
        grammar leaves no room for reasoning, and the text comes as it is written.

        With a JSON schema the output is constrained to it (llama-server's grammar), with no tools. `tool_choice`
        "none" keeps the tools in the prompt (and so its cache) but parses no call (see TOOL_MARKUP).
        `slot` places the request in that model slot (id_slot), one the scheduler knows is free (rfc/116).
        `sampling` overrides the defaults, the language bias among them (`english_bias` for a document asked for in
        English).

        Closing the generator early (the app disconnected) closes the HTTP stream, and
        llama-server stops generating and frees the slot straight away.
        """
        payload = {
            "model": self._settings.model,
            "messages": messages,
            "stream": True,
            "max_tokens": max_tokens,
            "stream_options": {"include_usage": True},
            "chat_template_kwargs": NO_THINKING,
            "cache_prompt": True,
            **SAMPLING,
            **dict(self._settings.sampling),
            **({"logit_bias": self.language_bias} if self.language_bias else {}),
            **(sampling or {}),
        }
        if tools:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice
        if slot is not None:
            payload["id_slot"] = slot
        if schema is not None:
            payload["response_format"] = {"type": "json_schema", "json_schema": {"schema": schema}}
        held = schema is None
        reasoned = False
        for _ in range(REASONING_ATTEMPTS):
            result = Completion()
            calls: dict[int, ToolCall] = {}
            began: bool | None = None if held else False  # the text began as reasoning, once that can be told
            async with aclosing(self._generation(payload, result, calls)) as events:
                async for event in events:
                    if began is None and (calls or len(result.text) >= PREAMBLE_CHARS) and (
                            began := not calls and reasoning_begins(result.text)):
                        break
                    if not (held and isinstance(event, str)):
                        yield event
            if began is None:
                began = not calls and reasoning_begins(result.text)
            reasoned = reasoned or began or THINK_END in result.text
            if not began:
                break
        else:
            raise LlmError(f"the model began its text by reasoning {REASONING_ATTEMPTS} times")
        result.reasoned, result.text = reasoned, answer(result.text)
        if held and result.text:
            yield result.text
        if not result.looped:
            for event in _whole(calls):
                yield event
        result.tool_calls = [calls[i] for i in sorted(calls)]
        yield result

    async def _generation(self, payload: dict[str, Any], result: Completion,
                          calls: dict[int, ToolCall]) -> AsyncIterator[str | ToolStart | ToolArgs]:
        """One request to the model server, folded into `result` and `calls`: what it streams, as it streams."""
        chunks = 0
        try:
            async with self._http.stream("POST", CHAT_PATH, json=payload) as response:
                if response.status_code != 200:
                    body = (await response.aread()).decode("utf-8", "replace")[:500]
                    raise LlmError(f"model server returned {response.status_code}: {body}")
                async for line in response.aiter_lines():
                    if not line.startswith("data: "):
                        continue
                    data = line[6:].strip()
                    if data == "[DONE]":
                        break
                    for event in _apply_chunk(model_json(data), result, calls):
                        yield event
                    chunks += 1
                    # Closed on a loop, the stream ends as one cut at max_tokens does, sooner: its usage never
                    # comes, and the chunks read stand for the tokens written.
                    if unit := next(filter(None, map(looping, [result.text, *(c.arguments for c in calls.values())])),
                                    ""):
                        result.finish_reason, result.looped, result.completion_tokens = "length", unit, chunks
                        break
        except (httpx.HTTPError, ValueError) as e:
            raise _wire_error(e) from e


def reasoning_begins(text: str) -> bool:
    """The model began its text by reasoning about the request (REASONING_OPENING) rather than answering it."""
    return REASONING_OPENING.match(text.lstrip()) is not None


def looping(out: str) -> str | None:
    """The unit the end of `out` repeats: one of at most LOOP_UNIT over the last LOOP_WINDOW characters, or one of at
    most LOOP_PARAGRAPH written LOOP_TURNS times over the last LOOP_SPAN at least."""
    tail = out[-LOOP_WINDOW:]
    if len(tail) < LOOP_WINDOW:
        return None
    if unit := next((tail[-k:] for k in range(1, LOOP_UNIT + 1) if tail[k:] == tail[:-k]), None):
        return unit
    # A longer unit ends wherever the text's last characters were written before: each such place is one to try.
    end = len(out) - _LOOP_PROBE
    at = out.rfind(out[end:], max(0, end - LOOP_PARAGRAPH), len(out) - 1)
    while at >= 0:
        k = end - at
        span = max(LOOP_SPAN, LOOP_TURNS * k)
        if k > LOOP_UNIT and len(out) >= span and out[k - span:] == out[-span:-k]:
            return out[-k:]
        at = out.rfind(out[end:], max(0, end - LOOP_PARAGRAPH), at + _LOOP_PROBE - 1)
    return None


def _apply_chunk(chunk: dict[str, Any], result: Completion,
                 calls: dict[int, ToolCall]) -> Iterator[str | ToolStart | ToolArgs]:
    """One streamed chunk folded into the completion and the calls being written; yields what the app can show."""
    if "error" in chunk:
        raise LlmError(str(chunk["error"]))
    usage = chunk.get("usage")
    if usage:
        result.prompt_tokens = usage.get("prompt_tokens", 0)
        result.completion_tokens = usage.get("completion_tokens", 0)
    if "timings" in chunk:
        result.timings = _timings(chunk["timings"])
    for choice in chunk.get("choices") or []:
        delta = choice.get("delta") or {}
        text = delta.get("content")
        if text:
            result.text += text
            yield text
        for part in delta.get("tool_calls") or []:
            index = part.get("index", 0)
            if index not in calls:
                yield from _whole(calls)  # the call before this one is written whole
            call = calls.setdefault(index, ToolCall(id="", name=""))
            call.id = part.get("id") or call.id
            function = part.get("function") or {}
            if function.get("name") and not call.name:
                call.name = function["name"]
                yield ToolStart(call.name)
            before = len(call.arguments)
            call.arguments += function.get("arguments") or ""
            if call.name and len(call.arguments) // PROGRESS_CHARS > before // PROGRESS_CHARS:
                yield ToolArgs(call.name, call.arguments, index)
        if choice.get("finish_reason"):
            result.finish_reason = choice["finish_reason"]


def _whole(calls: dict[int, ToolCall]) -> Iterator[ToolArgs]:
    """The last call's arguments as written to their end: what it wrote after its last PROGRESS_CHARS is shown too
    (rfc/117). Handed on again when nothing came after, which the readers of ToolArgs take as no change."""
    if calls and (call := calls[index := max(calls)]).name and call.arguments:
        yield ToolArgs(call.name, call.arguments, index)


def _timings(raw: Any) -> Timings | None:
    """The three timings the run log keeps; anything that is not a number is not kept (the log holds no text)."""
    if not isinstance(raw, dict):
        return None
    values = [raw.get(key) for key in ("cache_n", "prompt_ms", "predicted_ms")]
    if not all(isinstance(v, int | float) and not isinstance(v, bool) for v in values):
        return None
    return Timings(int(values[0]), float(values[1]), float(values[2]))
