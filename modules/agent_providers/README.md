# agent-providers

This Python package sends one prompt to one model and returns its text answer, from any provider, with the
caller's own credential. Every call opens a fresh client and closes it: no retries, no stored conversation, no tools.
The caller names the provider, the model and the credential; nothing here reads the environment, a file or a keychain.

Install with `python -m pip install .` and add one extra per provider you use: `.[anthropic]`, `.[openai]`
(also for DeepSeek and any Chat Completions server), `.[gemini]`, or `.[claude-code]`.

```python
import asyncio
from agent_providers import ANTHROPIC, DEEPSEEK, GEMINI, OPENAI, ProviderError, Remote, compatible

async def label(photo_caption: str, model_id: str, key: str) -> str:
    model = Remote(GEMINI, model_id, key, max_output_tokens=256)
    try:
        return await model(f"Give one tag for this garden photo caption: {photo_caption}")
    except ProviderError as error:
        return f"untagged ({error.reason})"

local = Remote(compatible("http://127.0.0.1:8080/v1", "llama.cpp", keyed=False), "any-loaded-model")
asyncio.run(local("Summarize: the bus leaves at nine and returns at five."))
```

| Provider | Wire | SDK extra |
| --- | --- | --- |
| `ANTHROPIC` | Messages | `anthropic` |
| `OPENAI` | Responses, with `store=False` | `openai` |
| `GEMINI` | Generate Content | `gemini` |
| `DEEPSEEK` | Chat Completions | `openai` |
| `compatible(url)` | Chat Completions: gateways, vLLM, llama.cpp, Ollama | `openai` |

`json=True` asks for a JSON object where the wire has a switch for it (all but Anthropic's Messages, where the
prompt must ask for it). `max_output_tokens` bounds the answer.

Only a whole answer is returned. Every failure is a `ProviderError` whose `reason` is safe to log:
- `credential` (401 or 403) and `rate_limit` (429, or a spent quota);
- `unavailable` (network, provider error, missing SDK) and `empty`;
- `truncated`: the answer stopped before its end, on the output budget, the context window or a stop reason this
  package does not know yet;
- `refused`: a provider filter blocked the prompt or the answer, or the model refused.

Each wire's own stop reason decides between a whole answer, `truncated` and `refused`. A wire that gives none, as some
Chat Completions servers do, counts as whole. The provider's own message and the key never travel in the error, and
`repr` of a `Remote` hides the key. Cancellation propagates.

Anything `async (str) -> str` is a `Model`, so a consumer accepts `Remote`, `ClaudeCodeLogin` or its own test double.

`agent_providers.claude_code.ClaudeCodeLogin(model, config_dir)` reaches a Claude model through the official Claude
Agent SDK and the Claude Code login stored on the machine, in a child process with no tools, no settings, no MCP
servers, no session file and only a short allowlist of environment variables. Anthropic's terms, read 2026-11-27:
"Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or rate
limits for their products". Use it for the signed-in person's own work, or with that approval; serve anyone else
with `Remote` and an API key. A prompt over `max_prompt_bytes` is refused before the child starts. The child reports
what the SDK said and the parent judges it like any other answer: the login's errors, a spent quota and a cut answer
are each a `ProviderError`, and an error's text never leaves the child.

Run `python -m unittest discover -s tests` from this folder. The wire tests run only when the `anthropic`, `openai`
and `gemini` extras are installed: they send each request through the real SDK with the network replaced by a
recorded answer and check host, path, body, the absence of tools and, for OpenAI, `store=False`. They also check where
each SDK puts the reason an answer stopped. The child's tests run with the `claude-code` extra.

0.3.0 declares its surface: the package's `__all__` names its public names and the `claude_code` submodule, which
declares `ClaudeCodeLogin`. Importing the package still does not import `claude_code` or its SDK.

0.2.0 returns no answer that stopped before its end or was blocked: the new reasons are `truncated` and `refused`.
`ClaudeCodeLogin` raises `ProviderError` where it returned `""` for a login error and raised `RuntimeError` for a
failed child. A consumer that took a cut answer as text now gets the error instead.
