"""One systemd socket connection: one turn of the conversation with Claude (rfc/113 §5).

The API sends one line, `{"holder", "prompt", "selection"?}`: the turn as Claude reads it (catalog.brief). Claude
answers with the owner's own Claude Code login and the tools of the catalog; each call it makes goes back to the API
as `{"call": {"name", "input"}}`, and the API's `{"result": {"text", "error"}}` is what Claude reads of it. Claude's
text goes to the API as it writes it, a `{"text": piece}` line at a time (rfc/114). The last line is `{"reply": text}`,
or `{"error": reason}` with a reason safe to log (rfc/072). Without Claude there is no answer: the 9B never stands in
for it.
"""

import asyncio
import json
import os
import sys
from pathlib import Path

from agent_providers import ProviderError
from agent_providers.claude_code import ClaudeCodeLogin, Tool, ToolResult

from ..protocol import PlannerSelection
from .catalog import SYSTEM_PROMPT, TOOLS
from .public_task import LINE_BYTES, MAX_TURNS, PROMPT_BYTES, TURN_BUDGET, WORKER_MARGIN, WorkerReason


class ProfileError(ValueError):
    """No usable planning profile for the holder on this host."""


class Broken(Exception):
    """The API's side of the socket is gone, or answered a call with a line the worker does not accept."""


def login(profile_path: str, personal_dir: str, holder: str, selection: PlannerSelection | None) -> ClaudeCodeLogin:
    """The owner's own Claude Code login, for the host's holder (the empty one, access.planner_holder): the profile's
    model and effort, or those the app picked."""
    try:
        profile = json.loads(Path(profile_path).read_text(encoding="utf-8"))[holder]
        if (holder or not isinstance(profile, dict) or profile.get("auth") != "personal"
                or profile.get("provider", "claude") != "claude"):
            raise ValueError
        model, effort = (selection.model, selection.effort) if selection else (profile["model"],
                                                                                profile.get("effort", "high"))
        return ClaudeCodeLogin(model, personal_dir, effort, SYSTEM_PROMPT, "daylex-planner", PROMPT_BYTES,
                               timeout=TURN_BUDGET - WORKER_MARGIN)
    except (OSError, ValueError, KeyError, TypeError):
        raise ProfileError("Configura il profilo personale dell’orchestratore sul server.") from None


def _line(message: dict) -> None:
    sys.stdout.buffer.write(json.dumps(message, ensure_ascii=False).encode("utf-8") + b"\n")
    sys.stdout.buffer.flush()


def said(piece: str) -> None:
    """A piece of Claude's text, to the API as Claude writes it."""
    _line({"text": piece})


async def relay(name: str, arguments: dict) -> ToolResult:
    """One call, to the API and back: what Claude reads of it."""
    try:
        _line({"call": {"name": name, "input": arguments}})
        raw = await asyncio.get_running_loop().run_in_executor(None, sys.stdin.buffer.readline, LINE_BYTES + 1)
        result = json.loads(raw)["result"] if raw.endswith(b"\n") and len(raw) <= LINE_BYTES else None
    except (OSError, ValueError, KeyError, TypeError):
        raise Broken from None
    if not isinstance(result, dict) or not isinstance(result.get("text"), str) or not isinstance(result.get("error"), bool):
        raise Broken
    return ToolResult(result["text"], result["error"])


async def converse(request: dict, profiles: str, personal_dir: str) -> str:
    holder, prompt = request.get("holder"), request.get("prompt")
    if not isinstance(holder, str) or not isinstance(prompt, str) or not prompt.strip() or (
            set(request) - {"holder", "prompt", "selection"}):
        raise ValueError("invalid request")
    selection = PlannerSelection.model_validate(request["selection"]) if "selection" in request else None
    claude = login(profiles, personal_dir, holder, selection)
    tools = [Tool(t.name, t.description, t.input_schema) for t in TOOLS]
    return await claude.converse(prompt, tools, relay, max_turns=MAX_TURNS, on_text=said)


def main() -> None:
    try:
        raw = sys.stdin.buffer.readline(LINE_BYTES + 1)
        if len(raw) > LINE_BYTES or not raw.endswith(b"\n"):
            raise ValueError
        request = json.loads(raw)
        if not isinstance(request, dict):
            raise TypeError
        if not os.environ.get("CREDENTIALS_DIRECTORY"):
            raise ProfileError
        profiles = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "planner-profiles.json"
        reply = {"reply": asyncio.run(converse(request, str(profiles), os.environ.get("CLAUDE_CONFIG_DIR", "")))}
    except ProviderError as error:
        reply = {"error": error.reason}
    except ProfileError:
        reply = {"error": WorkerReason.PROFILE}
    except Broken:
        return
    except (ValueError, TypeError, KeyError, OSError):
        reply = {"error": WorkerReason.REQUEST}
    _line(reply)


if __name__ == "__main__":
    main()
