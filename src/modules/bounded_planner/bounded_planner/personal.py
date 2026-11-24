"""Run the Claude Agent SDK for the signed-in owner in a clean, tool-free child process."""

from __future__ import annotations

import asyncio
import os
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from . import PublicTask


@dataclass(frozen=True)
class PersonalClaude:
    model: str
    config_dir: str = ""
    effort: str = "high"

    async def __call__(self, public: PublicTask) -> str:
        # Do not inherit API keys, proxies, model overrides, the host service token or arbitrary hooks.
        names = {"PATH", "HOME", "USERPROFILE", "SYSTEMROOT", "WINDIR", "APPDATA", "LOCALAPPDATA",
                 "TEMP", "TMP", "TMPDIR", "LANG", "DBUS_SESSION_BUS_ADDRESS", "XDG_RUNTIME_DIR"}
        env = {key: value for key, value in os.environ.items() if key.upper() in names}
        env.update(CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1", DISABLE_AUTOUPDATER="1")
        if self.config_dir:
            env["CLAUDE_CONFIG_DIR"] = self.config_dir
        with tempfile.TemporaryDirectory() as work:
            process = await asyncio.create_subprocess_exec(
                sys.executable, "-I", str(Path(__file__).resolve()), self.model, self.effort,
                cwd=work, env=env, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.DEVNULL,
            )
            try:
                output, _ = await process.communicate(public.prompt().encode("utf-8"))
            finally:
                if process.returncode is None:
                    process.kill()
                    await process.wait()
            if process.returncode:
                raise RuntimeError("Claude Code could not complete the request")
            return output.decode("utf-8").strip()


async def _query(model: str, effort: str, prompt: str) -> str:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, ResultMessage, TextBlock, query

    options = ClaudeAgentOptions(model=model, effort=effort, tools=[], permission_mode="dontAsk", setting_sources=[],
                                 strict_mcp_config=True, max_turns=1, client_app="bounded-planner",
                                 system_prompt="Produce only the requested JSON object.",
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
    payload = sys.stdin.buffer.read(8193)
    if len(payload) > 8192:
        sys.exit(1)
    answer = asyncio.run(_query(sys.argv[1], sys.argv[2], payload.decode("utf-8")))
    sys.stdout.buffer.write(answer.encode("utf-8"))
