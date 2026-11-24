"""Tool-free inference transports. One explicit owner credential and one fresh SDK session per call."""

from dataclasses import dataclass, field
from enum import StrEnum

from . import PublicTask


class Provider(StrEnum):
    CLAUDE = "claude"
    CODEX = "codex"
    GEMINI = "gemini"


@dataclass(frozen=True)
class SdkTransport:
    provider: Provider
    model: str
    api_key: str = field(repr=False)

    async def __call__(self, public: PublicTask) -> str:
        prompt = public.prompt()
        if self.provider is Provider.CLAUDE:
            from anthropic import AsyncAnthropic

            async with AsyncAnthropic(api_key=self.api_key, base_url="https://api.anthropic.com", max_retries=0) as client:
                result = await client.messages.create(model=self.model, max_tokens=1024,
                                                      messages=[{"role": "user", "content": prompt}])
                return "".join(block.text for block in result.content if block.type == "text")
        if self.provider is Provider.CODEX:
            from openai import AsyncOpenAI

            async with AsyncOpenAI(api_key=self.api_key, base_url="https://api.openai.com/v1", max_retries=0) as client:
                result = await client.responses.create(model=self.model, input=prompt, store=False,
                                                       max_output_tokens=2048)
                return result.output_text
        if self.provider is Provider.GEMINI:
            from google import genai

            async with genai.Client(api_key=self.api_key, vertexai=False,
                                    http_options={"base_url": "https://generativelanguage.googleapis.com"}).aio as client:
                result = await client.models.generate_content(model=self.model, contents=prompt,
                    config={"response_mime_type": "application/json", "max_output_tokens": 2048})
                return result.text or ""
        raise ValueError("Unknown provider")
