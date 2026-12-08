# agent-providers

This Python package sends one prompt to one model and returns its text answer, from any provider, with the
caller's own credential. Every call opens a fresh client and closes it: no retries, no stored conversation, no tools.
The caller names the provider, the model, the credential and the deadline; nothing here reads the environment, a file
or a keychain.

Install with `python -m pip install .` and add one extra per provider you use: `.[anthropic]`, `.[openai]`
(also for DeepSeek and any Chat Completions server), `.[gemini]`, or `.[claude-code]`. A model whose SDK is not
installed raises `ImportError` when it is made, naming the extra: it is a configuration error, not an outage.

```python
import asyncio
from agent_providers import ANTHROPIC, DEEPSEEK, GEMINI, OPENAI, ProviderError, Remote, compatible

async def label(photo_caption: str, model_id: str, key: str) -> str:
    model = Remote(GEMINI, model_id, key, max_output_tokens=256, timeout=30)
    try:
        return await model(f"Give one tag for this garden photo caption: {photo_caption}")
    except ProviderError as error:
        return f"untagged ({error.reason})"

local = Remote(compatible("http://127.0.0.1:8080/v1", "llama.cpp", keyed=False), "any-loaded-model", timeout=120)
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
prompt must ask for it). `max_output_tokens` bounds the answer. `timeout` is required: the whole call's deadline in
seconds, a finite positive number the caller chooses, since no default is right for every consumer. The SDKs get it
as their own timeout with their retries off, and the call is also cancelled at it, whatever the SDK does.

`compatible()` refuses a keyed server at an `http://` address unless the host is `localhost` or a loopback address:
a key is never sent in clear text over a network.

Only a whole answer is returned. The text is stripped at both ends, and an answer that is blank after that is `empty`,
from every transport. Every failure is a `ProviderError` whose `reason` is safe to log:
- `credential` (401 or 403) and `rate_limit` (429, or a spent quota);
- `unavailable` (network, provider error), `timeout` (the deadline passed) and `empty`;
- `truncated`: the answer stopped before its end, on the output budget, the context window or a stop reason this
  package does not know yet;
- `refused`: a provider filter blocked the prompt or the answer, or the model refused, whether the wire says so in its
  stop reason (Anthropic, Gemini) or as a refusal part beside an empty text (both OpenAI APIs).

Each wire's own stop reason decides between a whole answer, `truncated` and `refused`. A wire that gives none, as some
Chat Completions servers do, counts as whole. The provider's own message and the key never travel in the error, and
`repr` of a `Remote` hides the key. A `ProviderError` keeps no reference to the exception that caused it: its
`__cause__` and `__context__` are `None`, and so nothing that walks them reaches the SDK's request and its headers.
Cancellation propagates.

Anything `async (str) -> str` is a `Model`, so a consumer accepts `Remote`, `ClaudeCodeLogin` or its own test double.

`agent_providers.claude_code.ClaudeCodeLogin(model, config_dir, timeout=...)` reaches a Claude model through the
official Claude Agent SDK and the Claude Code login stored on the machine, in a child process with no tools, no
settings, no MCP servers, no session file and only a short allowlist of environment variables. Anthropic's terms, read
2026-11-27: "Unless previously approved, Anthropic does not allow third party developers to offer claude.ai login or
rate limits for their products". Use it for the signed-in person's own work, or with that approval; serve anyone else
with `Remote` and an API key. A prompt over `max_prompt_bytes` is refused before the child starts. The child reports
what the SDK said and the parent judges it like any other answer: the login's errors, a spent quota and a cut answer
are each a `ProviderError`, and an error's text never leaves the child.

- `model` is a full model ID (`claude-...`); an alias such as `opus` is refused when the login is made, because the
  alias names whichever model the CLI resolves it to and the answer could not be checked. An answer is accepted when
  the CLI names the model asked for, with or without its `[1m]` context tag and the date of a snapshot; an answer from
  another model is `unavailable`.
- The child starts in a process group of its own. A call that is cancelled, or that passes its `timeout`, sends
  SIGTERM to the group, waits half a second and sends SIGKILL to it, so the CLI the SDK started ends with the child
  (`taskkill /T` where there are no groups). The sibling `doc_extract` package ends the programs it runs by the same
  rule, in its own code, since modules import each other never: a change to the rule in one is a change to both.
- The child's request, the system prompt and the client's name before the prompt, is read from its stdin as a
  four-byte length, a JSON header and the prompt; its arguments hold only the model, the effort and the prompt limit,
  which any local user can read.
- A child that dies without a report leaves the start of its stderr (4 KiB, the rest is read and dropped). Lines that
  say the login is gone or the credit spent become `credential` or `rate_limit`; anything else is `unavailable`. The
  text itself never leaves.
- The CLI exits non-zero after a result that is an error, and the SDK then raises. The child keeps the result it
  already read, so the parent judges its status, instead of the exit hiding it.

Run `python -m unittest discover -s tests` from this folder. The wire tests run only when the `anthropic`, `openai`
and `gemini` extras are installed: they send each request through the real SDK with the network replaced by a
recorded answer and check host, path, body, the absence of tools and, for OpenAI, `store=False`. They also check where
each SDK puts the reason an answer stopped, that no SDK asks twice and that the deadline reaches each one. The child's
tests run with the `claude-code` extra; the ones that start a real child, to end its process group, run where `/proc`
does.

0.4.0 breaks two calls. `Remote` and `ClaudeCodeLogin` require `timeout=` (seconds, finite and positive): the SDKs
get it with their retries off, the call is cancelled at it, and expiry is the new reason `timeout`. `ClaudeCodeLogin`
refuses a model alias such as `opus` when it is made: pass a full model ID. `compatible()` refuses a keyed server at a
non-loopback `http://` address. A missing SDK raises `ImportError` when the model is made, not when it is first
called. Both OpenAI APIs report a refusal as `refused`, not `empty`; a blank answer is `empty` in every transport and
the text is returned stripped; a `ProviderError` has `__cause__` and `__context__` None. `ClaudeCodeLogin` starts its
child in a process group of its own and ends the group on cancel or deadline (SIGTERM, 0.5 s, SIGKILL); its system
prompt travels on the child's stdin, not its arguments, and a child that dies reports a closed reason from the start
of its stderr.

0.3.0 declares its surface: the package's `__all__` names its public names and the `claude_code` submodule, which
declares `ClaudeCodeLogin`. Importing the package still does not import `claude_code` or its SDK.

0.2.0 returns no answer that stopped before its end or was blocked: the new reasons are `truncated` and `refused`.
`ClaudeCodeLogin` raises `ProviderError` where it returned `""` for a login error and raised `RuntimeError` for a
failed child. A consumer that took a cut answer as text now gets the error instead.
