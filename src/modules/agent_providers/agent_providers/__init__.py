"""One prompt in, one answer out, from any model provider, with the caller's own credential.

Every call opens a fresh client and closes it: no retries, no stored conversation, no tools. The caller names the
provider, the model and the credential; nothing here reads the environment, a file or a keychain for them. A failure
is a `ProviderError` whose reason is safe to log: provider payloads and credentials never travel in it."""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from enum import StrEnum
from types import MappingProxyType

__all__ = ["ANTHROPIC", "DEEPSEEK", "GEMINI", "OPENAI", "PROVIDERS", "Failure", "Model", "Provider", "ProviderError",
           "Remote", "Wire", "compatible"]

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
    Ollama...). `keyed=False` for one that takes no credential."""
    if not base_url.startswith(("https://", "http://")):
        raise ValueError("base_url must be an http(s) URL")
    return Provider(name, Wire.OPENAI_CHAT, base_url.rstrip("/"), keyed)


class Failure(StrEnum):
    CREDENTIAL = "credential"  # the provider refused the credential or its permissions (401, 403)
    RATE_LIMIT = "rate_limit"  # the provider asked to slow down or the quota is spent (429)
    UNAVAILABLE = "unavailable"  # anything else: network, provider error, missing SDK
    EMPTY = "empty"  # the provider answered without text


class ProviderError(Exception):
    """Safe to report by its `reason`. The provider's own message is deliberately dropped."""

    def __init__(self, reason: Failure) -> None:
        super().__init__(reason.value)
        self.reason = reason


def _failure(error: Exception) -> Failure:
    status = getattr(error, "status_code", None) or getattr(error, "code", None)
    if status in (401, 403):
        return Failure.CREDENTIAL
    if status == 429:
        return Failure.RATE_LIMIT
    return Failure.UNAVAILABLE


@dataclass(frozen=True)
class Remote:
    """A provider's model reached over the network with one API key. `json` asks for a JSON object where the wire
    has a switch for it (Gemini, OpenAI); Anthropic's Messages has none, so the prompt must ask for it there."""

    provider: Provider
    model: str
    api_key: str = field(default="", repr=False)
    max_output_tokens: int = 2048
    json: bool = False

    def __post_init__(self) -> None:
        if not self.model.strip() or (self.provider.keyed and not self.api_key.strip()) or self.max_output_tokens < 1:
            raise ValueError("a model, a positive output budget and, for a keyed provider, an API key are required")

    async def __call__(self, prompt: str) -> str:
        try:
            text = await _SEND[self.provider.wire](self, prompt)
        except ProviderError:
            raise
        except Exception as error:  # noqa: BLE001 - an SDK exception can carry the provider's payload
            raise ProviderError(_failure(error)) from None
        if not text:
            raise ProviderError(Failure.EMPTY)
        return text


async def _anthropic(remote: Remote, prompt: str) -> str:
    from anthropic import AsyncAnthropic

    async with AsyncAnthropic(api_key=remote.api_key, base_url=remote.provider.base_url, max_retries=0) as client:
        result = await client.messages.create(model=remote.model, max_tokens=remote.max_output_tokens,
                                              messages=[{"role": "user", "content": prompt}])
        return "".join(block.text for block in result.content if block.type == "text")


async def _openai_responses(remote: Remote, prompt: str) -> str:
    from openai import AsyncOpenAI

    extra = {"text": {"format": {"type": "json_object"}}} if remote.json else {}
    async with AsyncOpenAI(api_key=remote.api_key, base_url=remote.provider.base_url, max_retries=0) as client:
        result = await client.responses.create(model=remote.model, input=prompt, store=False,
                                               max_output_tokens=remote.max_output_tokens, **extra)
        return result.output_text


async def _openai_chat(remote: Remote, prompt: str) -> str:
    from openai import AsyncOpenAI

    extra = {"response_format": {"type": "json_object"}} if remote.json else {}
    # A server that takes no key still needs a non-empty one in the SDK; it is never sent anywhere that checks it.
    async with AsyncOpenAI(api_key=remote.api_key or "none", base_url=remote.provider.base_url,
                           max_retries=0) as client:
        result = await client.chat.completions.create(model=remote.model, max_tokens=remote.max_output_tokens,
                                                      messages=[{"role": "user", "content": prompt}], **extra)
        return (result.choices[0].message.content or "") if result.choices else ""


async def _gemini(remote: Remote, prompt: str) -> str:
    from google import genai

    config = {"max_output_tokens": remote.max_output_tokens,
              **({"response_mime_type": "application/json"} if remote.json else {})}
    async with genai.Client(api_key=remote.api_key, vertexai=False,
                            http_options={"base_url": remote.provider.base_url}).aio as client:
        result = await client.models.generate_content(model=remote.model, contents=prompt, config=config)
        return result.text or ""


_SEND = {Wire.ANTHROPIC_MESSAGES: _anthropic, Wire.OPENAI_RESPONSES: _openai_responses, Wire.OPENAI_CHAT: _openai_chat,
         Wire.GEMINI: _gemini}
