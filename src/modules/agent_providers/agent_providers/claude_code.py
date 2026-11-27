"""A Claude model through the official Claude Agent SDK and the login already stored on this machine, in a clean,
tool-free child process.

Anthropic's Agent SDK documentation (read 2026-11-27): "Unless previously approved, Anthropic does not allow third
party developers to offer claude.ai login or rate limits for their products, including agents built on the Claude
Agent SDK." Use this for the signed-in owner's own work, or with that approval; serve anyone else with `Remote` and
an API key."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path

# What the child inherits: enough to start and find its login, and none of the parent's keys, proxies, model
# overrides or hooks.
_ENV_KEPT = frozenset({"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP",
                       "TMPDIR", "LANG", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"})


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
                raise RuntimeError("Claude Code could not complete the request")
            return output.decode("utf-8").strip()


async def _query(model: str, effort: str, system_prompt: str, client_app: str, prompt: str) -> str:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query

    options = ClaudeAgentOptions(model=model, effort=effort, tools=[], permission_mode="dontAsk", setting_sources=[],
                                 strict_mcp_config=True, max_turns=1, client_app=client_app,
                                 system_prompt=system_prompt,
                                 extra_args={"safe-mode": None, "disable-slash-commands": None,
                                             "no-session-persistence": None, "no-chrome": None})
    answer = ""
    response_model = ""
    async for message in query(prompt=prompt, options=options):
        if isinstance(message, AssistantMessage) and any(isinstance(block, TextBlock) for block in message.content):
            response_model = message.model
        if isinstance(message, ResultMessage) and not message.is_error:
            answer = message.result or ""
    if model.startswith("claude-") and response_model.removesuffix("[1m]") != model:
        raise RuntimeError("Unexpected cloud response model")
    return answer


if __name__ == "__main__":
    model, effort, system_prompt, client_app, limit = sys.argv[1:6]
    payload = sys.stdin.buffer.read(int(limit) + 1)
    if len(payload) > int(limit):
        sys.exit(1)
    answer = asyncio.run(_query(model, effort, system_prompt, client_app, payload.decode("utf-8")))
    sys.stdout.buffer.write(answer.encode("utf-8"))
