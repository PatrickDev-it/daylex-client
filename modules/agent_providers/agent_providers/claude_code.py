"""A Claude model through the official Claude Agent SDK and the login already stored on this machine, in a clean,
tool-free child process.

Anthropic's Agent SDK documentation (read 2026-11-27): "Unless previously approved, Anthropic does not allow third
party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude
Agent SDK." Use this for the signed-in owner's own work, or with that approval; serve anyone else with `Remote` and
an API key.

The child only reports what the SDK said, as JSON; the parent judges it like any other answer, so a login error, a
spent quota or a cut answer is a `ProviderError` and never text. The child imports this package and the SDK from the
interpreter's own site-packages, where the `claude-code` extra installs both."""

from __future__ import annotations

__all__ = ["ClaudeCodeLogin"]

import asyncio
import json
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

from agent_providers import Failure, ProviderError, Wire, _failure, _stopped

# What the child inherits: enough to start and find its login, and none of the parent's keys, proxies, model
# overrides or hooks.
_ENV_KEPT = frozenset({"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                       "TMPDIR", "LANG", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"})
# The SDK's own error kinds that say more than the HTTP status; any other is judged by the status.
_LOGIN_ERRORS = {"authentication_failed": Failure.CREDENTIAL, "rate_limit": Failure.RATE_LIMIT,
                 "billing_error": Failure.RATE_LIMIT}


@dataclass(frozen=True)
class ClaudeCodeLogin:
    model: str
    config_dir: str = ""  # the Claude Code home holding the login; empty for the user's default one
    effort: str = "high"
    system_prompt: str = "Answer with only what the request asks for."
    client_app: str = "agent-providers"
    max_prompt_bytes: int = 65_536

    async def __call__(self, prompt: str) -> str:
        payload = prompt.encode("utf-8")
        if len(payload) > self.max_prompt_bytes:
            raise ValueError("prompt over max_prompt_bytes")
        env = {key: value for key, value in os.environ.items() if key.upper() in _ENV_KEPT}
        env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
        if self.config_dir:
            env["CLAUDE_CONFIG_DIR"] = self.config_dir
        with tempfile.TemporaryDirectory() as work:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-I", str(Path(__file__).resolve()), self.model, self.effort, self.system_prompt,
                self.client_app, str(self.max_prompt_bytes),
                cwd=work, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                output, _ = await process.communicate(payload)
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            if process.returncode:
                raise ProviderError(Failure.UNAVAILABLE)
        return _answer(output, self.model)


def _answer(output: bytes, model: str) -> str:
    """The child's report as the answer, or the `ProviderError` it amounts to. A report that is not one is
    UNAVAILABLE: the child stopped before the SDK answered."""
    try:
        report = json.loads(output)
        result, error, answered_by = report["result"], report["error"], report["model"]
        failed, status, stop, text = result["error"], result["status"], result["stop"], result["text"]
        if not (isinstance(text, str) and isinstance(answered_by, str) and isinstance(error, str | None)
                and isinstance(status, int | None) and isinstance(stop, str | None)):
            raise TypeError
    except (ValueError, KeyError, TypeError):
        raise ProviderError(Failure.UNAVAILABLE) from None
    if failed or error:
        raise ProviderError(_LOGIN_ERRORS.get(error) or _failure(status))
    if model.startswith("claude-") and answered_by.removesuffix("[1m]") != model:
        raise ProviderError(Failure.UNAVAILABLE)  # the login answered with a model other than the one asked for
    if failure := _stopped(Wire.ANTHROPIC_MESSAGES, stop):
        raise ProviderError(failure)
    if not text.strip():
        raise ProviderError(Failure.EMPTY)
    return text.strip()


async def _query(model: str, effort: str, system_prompt: str, client_app: str, prompt: str) -> dict:
    """What the SDK said, for the parent to judge: an error result's text never leaves the child."""
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query

    options = ClaudeAgentOptions(model=model, effort=effort, tools=[], permission_mode="dontAsk", setting_sources=[],
                                 strict_mcp_config=True, max_turns=1, client_app=client_app,
                                 system_prompt=system_prompt,
                                 extra_args={"safe-mode": None, "disable-slash-commands": None,
                                             "no-session-persistence": None, "no-chrome": None})
    report = {"model": "", "error": None, "result": None}
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage):
            if any(isinstance(block, TextBlock) for block in message.content):
                report["model"] = message.model
            report["error"] = message.error or report["error"]
        if isinstance(message, ResultMessage):
            report["result"] = {"error": message.is_error, "status": message.api_error_status,
                                "stop": message.stop_reason, "text": "" if message.is_error else message.result or ""}
    return report


if __name__ == "__main__":
    model, effort, system_prompt, client_app, limit = sys.argv[1:6]
    payload = sys.stdin.buffer.read(int(limit) + 1)
    if len(payload) > int(limit):
        sys.exit(1)
    report = asyncio.run(_query(model, effort, system_prompt, client_app, payload.decode("utf-8")))
    sys.stdout.buffer.write(json.dumps(report).encode("utf-8"))
