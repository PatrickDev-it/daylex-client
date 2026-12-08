"""Paired openings on public synthetic goals with and without a prior execution receipt."""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import re
from dataclasses import dataclass

from bounded_planner import Language, Planner, PlanningError, PublicTask

from daylex_server.agent.planner_worker import deadlines, personal_login
from daylex_server.agent.public_task import PLANNER_BUDGET, Action, Goal


@dataclass(frozen=True)
class DialogueExample:
    task: PublicTask
    prior_unconfirmed: bool
    terse: bool

    def prompt(self) -> str:
        state = "previous attempt received no confirmation" if self.prior_unconfirmed else "first request"
        # What the planner's own prompt sends: the vocabulary, not the language and the deadline a relay carries.
        codes = {key: self.task.codes()[key] for key in ("goals", "actions", "required", "terminal")}
        if self.terse:
            return ("Plan the shortest sufficient workflow using only supplied actions, all required actions, no "
                    "duplicates, terminal last. Return JSON with actions and cover. Write the cover as a short, "
                    "spoken Italian reply to the colleague beside you. Answer their immediate concern in about "
                    "fifteen words. Choose the next concrete step you can take. With an unconfirmed prior attempt, "
                    "make it clear that the result still needs checking. Keep their actual goal in view. Invent "
                    "nothing, promise no outcome. Avoid workflow jargon, translated status labels and reassuring "
                    "filler. No names, URLs or markup.\n" + json.dumps({"state": state, **codes}))
        return ("Plan a short workflow for the supplied ordered goals. Choose only allowed action codes, "
                "include all required actions, use each once and put the terminal action last. "
                "Reply in JSON with actions and cover. The cover is one short sentence in Italian for a colleague. "
                "Help the reader understand why your next step matters to their request. Choose your own phrasing. "
                "If a prior attempt is unconfirmed, acknowledge this and explain what you intend to check. "
                "No result is known yet. Use only the supplied facts. Do not infer private details, feelings or "
                "a guarantee of success. No names, URLs or markup.\n" + json.dumps({"state": state, **codes}))


def observed_shape(raw):
    """Describe rejected synthetic outputs without recording the provider payload."""
    if not raw:
        return {"json": False, "response_received": False}
    try:
        obj = json.loads(raw)
    except ValueError:
        return {"json": False, "response_received": True}
    if not isinstance(obj, dict) or not isinstance(obj.get("cover"), str):
        return {"json": True, "cover_string": False}
    cover = obj["cover"]
    return {"json": True, "cover_length": len(cover), "keys": sorted(obj),
            "punctuation": sorted({c for c in cover if re.match(r"[^\w\s]", c)})}


async def measure(model: str, effort: str, terse: bool):
    worker, provider = deadlines(PLANNER_BUDGET)
    planner = Planner(Goal, Action, Action.DELIVER, Language.ITALIAN, deadline=worker)
    send = personal_login(model, os.environ.get("CLAUDE_CONFIG_DIR", ""), effort, provider)
    goals = (Goal.DRAFT, Goal.COMPARE, Goal.REVISE, Goal.RESEARCH, Goal.SUMMARIZE, Goal.CALCULATE)
    required = {Goal.COMPARE: Action.COMPARE, Goal.RESEARCH: Action.SEARCH, Goal.CALCULATE: Action.CALCULATE}
    for index, goal in enumerate(goals):
        must = (required[goal],) if goal in required else ()
        allowed = (Action.EXTRACT, Action.OUTLINE, *must, Action.DELIVER)
        for retry in (False, True):
            async def candidate(public, *, prior=retry):
                return await send(DialogueExample(public, prior, terse))
            arms = (("current", send), ("terse" if terse else "candidate", candidate))
            for label, transport in (reversed(arms) if (index + retry) % 2 else arms):
                row = {"goal": goal.value, "retry": retry, "arm": label}
                raw = None
                async def observe(public, *, invoke=transport):
                    nonlocal raw
                    raw = await invoke(public)
                    return raw
                try:
                    plan = await planner.plan((goal,), observe, available=allowed, required=must)
                except PlanningError as exc:
                    row["error"] = type(exc).__name__
                    row["observed_shape"] = observed_shape(raw)
                else:
                    row.update(cover=plan.cover, actions=[action.value for action in plan.actions])
                print(json.dumps(row, ensure_ascii=False), flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model", default="claude-opus-5-5")
    parser.add_argument("--effort", default="high")
    parser.add_argument("--terse", action="store_true", help="Test a shorter, conversational instruction")
    args = parser.parse_args()
    asyncio.run(measure(args.model, args.effort, args.terse))


if __name__ == "__main__":
    main()
