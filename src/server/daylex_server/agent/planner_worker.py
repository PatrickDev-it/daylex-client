"""One systemd socket connection. Rebuild the cloud prompt exclusively from reviewed enum members."""

import asyncio
import json
import os
import sys
from pathlib import Path

from agent_providers import ANTHROPIC, GEMINI, OPENAI, Remote
from agent_providers.claude_code import ClaudeCodeLogin
from bounded_planner import Language, Planner, PlanningError, Prompted

from ..protocol import PlannerSelection
from .public_task import Action, Goal, WorkerReason

# A host profile names its provider by product name; each keeps the output budget and JSON switch it shipped with.
REMOTES = {"claude": (ANTHROPIC, 1024, False), "codex": (OPENAI, 2048, False), "gemini": (GEMINI, 2048, True)}
# What one planner call may take, in seconds: the deadline bounded_planner gives each call, which the transports
# carry too (rfc/080).
CALL_SECONDS = 45


class ProfileError(ValueError):
    """No usable planning profile for the holder on this host."""


def personal_login(model: str, config_dir: str, effort: str) -> Prompted:
    """The owner's own Claude Code login: a JSON-only system prompt and requests of at most 8 KiB."""
    return Prompted(ClaudeCodeLogin(model, config_dir, effort, "Produce only the requested JSON object.",
                                    "bounded-planner", 8192, timeout=CALL_SECONDS))


def owner_transport(profile_path: str, default_provider: str, personal_dir: str, holder: str,
                    selection: PlannerSelection | None = None) -> Prompted:
    # The empty key is the host token. The HTTP layer supplies the authenticated holder separately from sessionId.
    try:
        profiles = json.loads(Path(profile_path).read_text(encoding="utf-8"))
        profile = profiles[holder]
        if not isinstance(profile, dict):
            raise TypeError
        if profile.get("auth") == "personal" and not holder and profile.get("provider", "claude") == "claude":
            model = profile["model"]
            if not isinstance(model, str) or not model.strip():
                raise ValueError
            return personal_login(selection.model if selection else model, personal_dir,
                                  selection.effort if selection else profile.get("effort", "high"))
        if profile.get("auth", "api_key") != "api_key":
            raise ValueError
        key, model = profile["api_key"], profile["model"]
        if any(not isinstance(s, str) or not s.strip() for s in (key, model)):
            raise ValueError
        provider, budget, json_mode = REMOTES[profile.get("provider", default_provider)]
        return Prompted(Remote(provider, model, key, budget, json_mode, timeout=CALL_SECONDS))
    except (OSError, ValueError, KeyError, TypeError):
        raise ProfileError("Configura il profilo personale dell’orchestratore sul server.") from None


async def dispatch(request: dict, profiles: str, default_provider: str, personal_dir: str) -> str:
    holder, public = request["holder"], request["public"]
    if (not isinstance(holder, str) or set(request) not in ({"holder", "public"}, {"holder", "public", "selection"})
            or not isinstance(public, dict)):
        raise ValueError("invalid request")
    selection = PlannerSelection.model_validate(request["selection"]) if "selection" in request else None
    if set(public) in ({"receipts"}, {"receipts", "previous"}):
        from bounded_planner.reporting import ReceiptReport

        from .public_task import Receipt

        report = ReceiptReport.decode(public["receipts"], Receipt, public.get("previous"), language=Language.ITALIAN)
        if default_provider == "claude" and holder == "":
            selection = PlannerSelection(model="claude-opus-5-5", effort=selection.effort if selection else "high")
        send = owner_transport(profiles, default_provider, personal_dir, holder, selection)
        return json.dumps({"sentences": await report.compose(send)})
    if set(public) != {"goals", "actions", "required", "terminal"} or public["terminal"] != Action.DELIVER.value:
        raise ValueError("invalid request")
    for key, vocabulary in (("goals", Goal), ("actions", Action), ("required", Action)):
        if not isinstance(public[key], list) or len(public[key]) > len(vocabulary):
            raise ValueError("invalid codes")
    goals = tuple(map(Goal, public["goals"]))
    allowed, required = tuple(map(Action, public["actions"])), tuple(map(Action, public["required"]))
    transport = owner_transport(profiles, default_provider, personal_dir, holder, selection)
    plan = await Planner(Goal, Action, Action.DELIVER, Language.ITALIAN).plan(
        goals, transport, available=allowed, required=required)
    return json.dumps({"actions": plan.actions, "cover": plan.cover})


def main() -> None:
    """One reply line: the answer, or `{"error": reason}` with a reason safe to log (rfc/072). The unit sends stderr
    nowhere, so the API records the reason from this line."""
    try:
        raw = sys.stdin.buffer.readline(8193)
        if len(raw) > 8192 or not raw.endswith(b"\n"):
            raise ValueError
        request = json.loads(raw)
        if not os.environ.get("CREDENTIALS_DIRECTORY"):
            raise ProfileError
        profiles = Path(os.environ["CREDENTIALS_DIRECTORY"]) / "planner-profiles.json"
        reply = asyncio.run(dispatch(request, str(profiles), os.environ.get("PLANNER_PROVIDER", "claude"),
                                     os.environ.get("CLAUDE_CONFIG_DIR", "")))
    except PlanningError as error:
        reply = json.dumps({"error": error.reason})
    except ProfileError:
        reply = json.dumps({"error": WorkerReason.PROFILE})
    except (ValueError, TypeError, KeyError, OSError):
        reply = json.dumps({"error": WorkerReason.REQUEST})
    print(reply, flush=True)


if __name__ == "__main__":
    main()
