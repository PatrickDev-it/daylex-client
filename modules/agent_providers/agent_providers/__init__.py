"""One prompt in, one answer out, from any model provider, with the caller's own credential.

Every call opens a fresh client and closes it: no retries, no stored conversation, no tools. The caller names the
provider, the model, the credential and the deadline; nothing here reads the environment, a file or a keychain for
them, and a call that outlives its deadline is a failure. A failure is a `ProviderError` whose reason is safe to log:
provider payloads and credentials never travel in it, and it keeps no reference to the exception that caused it. An
answer the provider stopped before its end, or blocked, is a failure too: only a whole answer is ever returned.

`__all__` is the surface: these names and the `claude_code` submodule (the `claude-code` extra), which declares its
own; nothing else is a contract."""

from __future__ import annotations

import asyncio
import importlib.util
import ipaddress
import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType
from urllib.parse import urlsplit

__all__ = ["ANTHROPIC", "DEEPSEEK", "GEMINI", "OPENAI", "PROVIDERS", "Failure", "Model", "Provider", "ProviderError",
           "Remote", "Wire", "claude_code", "compatible"]

type Model = Callable[[str], Awaitable[str]]
"""Anything that answers one prompt: a `Remote`, a `claude_code.ClaudeCodeLogin`, or the caller's own fake."""


class Wire(StrEnum):
    """The request format a provider speaks, each sent through that vendor's official SDK."""

    ANTHROPIC_MESSAGES = "anthropic-messages"
    OPENAI_RESPONSES = "openai-responses"
    OPENAI_CHAT = "openai-chat"  # Chat Completions: the format most other providers and local servers also accept
    GEMINI = "gemini"


@dataclass(frozen=True)
class Provider:
    name: str
    wire: Wire
    base_url: str
    keyed: bool = True  # False for a server that takes no credential, such as one on the caller's own machine


ANTHROPIC = Provider("anthropic", Wire.ANTHROPIC_MESSAGES, "https://api.anthropic.com")
OPENAI = Provider("openai", Wire.OPENAI_RESPONSES, "https://api.openai.com/v1")
GEMINI = Provider("gemini", Wire.GEMINI, "https://generativelanguage.googleapis.com")
DEEPSEEK = Provider("deepseek", Wire.OPENAI_CHAT, "https://api.deepseek.com")
PROVIDERS = MappingProxyType({p.name: p for p in (ANTHROPIC, OPENAI, GEMINI, DEEPSEEK)})


def compatible(base_url: str, name: str = "compatible", *, keyed: bool = True) -> Provider:
    """Any server that accepts OpenAI's Chat Completions format at `base_url` (a hosted gateway, vLLM, llama.cpp,
    Ollama...). `keyed=False` for one that takes no credential. A key is never sent over plain `http://`, except to
    this machine."""
    if not base_url.startswith(("https://", "http://")):
        raise ValueError("base_url must be an http(s) URL")
    if keyed and base_url.startswith("http://") and not _loopback(urlsplit(base_url).hostname):
        raise ValueError("a key is sent only over https, or over http to this machine")
    return Provider(name, Wire.OPENAI_CHAT, base_url.rstrip("/"), keyed)


def _loopback(host: str | None) -> bool:
    """Whether `host` is this machine: `localhost` or a loopback address."""
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host or "").is_loopback
    except ValueError:
        return False


class Failure(StrEnum):
    CREDENTIAL = "credential"  # the provider refused the credential or its permissions (401, 403)
    RATE_LIMIT = "rate_limit"  # the provider asked to slow down or the quota is spent (429)
    UNAVAILABLE = "unavailable"  # anything else: network, provider error
    TIMEOUT = "timeout"  # the call outlived the deadline its caller gave
    EMPTY = "empty"  # the provider answered without text
    TRUNCATED = "truncated"  # the answer stopped before its end: output budget, context window, an unknown stop
    REFUSED = "refused"  # a provider filter blocked the prompt or the answer, or the model refused


class ProviderError(Exception):
    """Safe to report by its `reason`. The provider's own message is deliberately dropped."""

    def __init__(self, reason: Failure) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _failure(status: object) -> Failure:
    """What an HTTP status the provider answered says about the call."""
    if status in (401, 403):
        return Failure.CREDENTIAL
    if status == 429:
        return Failure.RATE_LIMIT
    return Failure.UNAVAILABLE


def _deadline(seconds: float) -> float:
    """`seconds` when it is a finite positive number: the one rule for the `timeout` of every transport."""
    if not 0 < seconds < math.inf:
        raise ValueError("timeout must be a positive number of seconds")
    return seconds


def _require(module: str, extra: str) -> None:
    """Raise now, as the configuration error it is, when the SDK a transport sends through is not installed: a caller
    retries an outage, and only an install fixes this."""
    try:
        found = importlib.util.find_spec(module) is not None
    except ModuleNotFoundError:  # a parent package is missing: google, for google.genai
        found = False
    if not found:
        raise ImportError(f"{module} is not installed: python -m pip install 'agent-providers[{extra}]'")


# The stop reasons each wire gives a whole answer. A stop no wire lists is TRUNCATED unless `_STOPPED` names it, so
# a reason a provider adds later fails visibly until it is classified here; a missing one is whole, as a Chat
# Completions server may omit it.
_WHOLE = {
    Wire.ANTHROPIC_MESSAGES: frozenset({"end_turn", "stop_sequence"}),
    Wire.OPENAI_RESPONSES: frozenset({"completed"}),
    Wire.OPENAI_CHAT: frozenset({"stop"}),
    Wire.GEMINI: frozenset({"STOP", "FINISH_REASON_UNSPECIFIED"}),
}
_STOPPED = {
    "refusal": Failure.REFUSED,  # Anthropic's stop reason; OpenAI's refusal parts, which its senders report as this
    "content_filter": Failure.REFUSED,  # OpenAI: Responses' incomplete reason and Chat's finish reason
    "failed": Failure.UNAVAILABLE,  # OpenAI Responses' status
    "cancelled": Failure.UNAVAILABLE,
    **dict.fromkeys(("SAFETY", "RECITATION", "LANGUAGE", "BLOCKLIST", "PROHIBITED_CONTENT", "SPII", "IMAGE_SAFETY",
                     "IMAGE_PROHIBITED_CONTENT", "IMAGE_RECITATION"), Failure.REFUSED),  # Gemini
}


def _stopped(wire: Wire, stop: object) -> Failure | None:
    """None when `stop`, the wire's own stop reason, says the answer is whole; else the failure it amounts to."""
    stop = getattr(stop, "value", stop)
    if stop is None or stop in _WHOLE[wire]:
        return None
    return _STOPPED.get(stop, Failure.TRUNCATED)


def _judge(wire: Wire, stop: object, text: str) -> str:
    """The answer, stripped at both ends, when it is whole and not blank; else the `ProviderError` it amounts to. The
    one rule of every transport: a blank answer is EMPTY whoever gave it."""
    if failure := _stopped(wire, stop):
        raise ProviderError(failure)
    if not (text := text.strip()):
        raise ProviderError(Failure.EMPTY)
    return text


@dataclass(frozen=True)
class Remote:
    """A provider's model reached over the network with one API key. `json` asks for a JSON object where the wire
    has a switch for it (Gemini, OpenAI); Anthropic's Messages has none, so the prompt must ask for it there.
    `timeout` is the whole call's deadline in seconds, the caller's to give: the call then fails as TIMEOUT."""

    provider: Provider
    model: str
    api_key: str = field(default="", repr=False)
    max_output_tokens: int = 2048
    json: bool = False
    timeout: float = field(kw_only=True)

    def __post_init__(self) -> None:
        if not self.model.strip() or (self.provider.keyed and not self.api_key.strip()) or self.max_output_tokens < 1:
            raise ValueError("a model, a positive output budget and, for a keyed provider, an API key are required")
        _deadline(self.timeout)
        _require(*_SDK[self.provider.wire])

    async def __call__(self, prompt: str) -> str:
        # The failure is raised after the `except`, never inside it: raised there, its `__context__` would hold the SDK
        # exception, and with it the request and the key in its headers.
        failure = None
        try:
            async with asyncio.timeout(self.timeout):
                text, stop = await _SEND[self.provider.wire](self, prompt)
        except ProviderError:
            raise
        except TimeoutError:
            failure = Failure.TIMEOUT
        except Exception as error:  # noqa: BLE001 - an SDK exception can carry the provider's payload
            failure = _failure(getattr(error, "status_code", None) or getattr(error, "code", None))
        if failure:
            raise ProviderError(failure)
        return _judge(self.provider.wire, stop, text)


# Each sender returns the answer's text and the wire's own reason for stopping, which `_judge` alone judges. Each hands
# the SDK the caller's deadline and no retries, so that the deadline is the whole call; `Remote` also enforces it.
type _Answer = tuple[str, object]


async def _anthropic(remote: Remote, prompt: str) -> _Answer:
    from anthropic import AsyncAnthropic

    async with AsyncAnthropic(api_key=remote.api_key, base_url=remote.provider.base_url, max_retries=0,
                              timeout=remote.timeout) as client:
        result = await client.messages.create(model=remote.model, max_tokens=remote.max_output_tokens,
                                              messages=[{"role": "user", "content": prompt}])
        return "".join(block.text for block in result.content if block.type == "text"), result.stop_reason


async def _openai_responses(remote: Remote, prompt: str) -> _Answer:
    from openai import AsyncOpenAI

    extra = {"text": {"format": {"type": "json_object"}}} if remote.json else {}
    async with AsyncOpenAI(api_key=remote.api_key, base_url=remote.provider.base_url, max_retries=0,
                           timeout=remote.timeout) as client:
        result = await client.responses.create(model=remote.model, input=prompt, store=False,
                                               max_output_tokens=remote.max_output_tokens, **extra)
        # A refusal is a part of the message beside the text, under a normal status: it stops the answer as Anthropic's.
        if any(part.type == "refusal" for item in result.output if item.type == "message" for part in item.content):
            return "", "refusal"
        # An incomplete response says why in its details; without them it is cut all the same.
        details = result.incomplete_details if result.status == "incomplete" else None
        return result.output_text, (details.reason if details and details.reason else result.status)


async def _openai_chat(remote: Remote, prompt: str) -> _Answer:
    from openai import AsyncOpenAI

    extra = {"response_format": {"type": "json_object"}} if remote.json else {}
    # A server that takes no key still needs a non-empty one in the SDK; it is never sent anywhere that checks it.
    async with AsyncOpenAI(api_key=remote.api_key or "none", base_url=remote.provider.base_url, max_retries=0,
                           timeout=remote.timeout) as client:
        result = await client.chat.completions.create(model=remote.model, max_tokens=remote.max_output_tokens,
                                                      messages=[{"role": "user", "content": prompt}], **extra)
        if not result.choices:
            return "", None
        choice = result.choices[0]
        if choice.message.refusal:  # it comes beside an empty content, under a normal finish reason
            return "", "refusal"
        return choice.message.content or "", choice.finish_reason


async def _gemini(remote: Remote, prompt: str) -> _Answer:
    from google import genai

    config = {"max_output_tokens": remote.max_output_tokens,
              **({"response_mime_type": "application/json"} if remote.json else {})}
    # Gemini's timeout is in milliseconds; it retries only when given retry options, which it is not.
    options = {"base_url": remote.provider.base_url, "timeout": math.ceil(remote.timeout * 1000)}
    async with genai.Client(api_key=remote.api_key, vertexai=False, http_options=options).aio as client:
        result = await client.models.generate_content(model=remote.model, contents=prompt, config=config)
        if result.prompt_feedback and result.prompt_feedback.block_reason:
            raise ProviderError(Failure.REFUSED)  # the prompt itself was blocked: no candidate exists
        stop = result.candidates[0].finish_reason if result.candidates else None
        return result.text or "", stop


_SEND = {Wire.ANTHROPIC_MESSAGES: _anthropic, Wire.OPENAI_RESPONSES: _openai_responses, Wire.OPENAI_CHAT: _openai_chat,
         Wire.GEMINI: _gemini}
# The module each wire's SDK is imported from, and the extra that installs it.
_SDK = {Wire.ANTHROPIC_MESSAGES: ("anthropic", "anthropic"), Wire.OPENAI_RESPONSES: ("openai", "openai"),
        Wire.OPENAI_CHAT: ("openai", "openai"), Wire.GEMINI: ("google.genai", "gemini")}
