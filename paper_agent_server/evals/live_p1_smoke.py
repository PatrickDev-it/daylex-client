"""A synthetic, non-editing request through the public production API."""

from __future__ import annotations

import asyncio
import json

from paperagent_server import client as agent

from .run_evals import play
from .scenarios import SCENARIOS


async def main() -> None:
    scenario = next(s for s in SCENARIOS if s.key == "diffida_domanda")
    async with agent.connect("https://api.daylex.it", "/etc/paperagent/token.env") as client:
        sim, run, _ = await play(client, scenario, 0)
    checks = [(label, bool(check(sim, run))) for label, check in scenario.checks]
    print(json.dumps({"checks": checks, "seconds": run.seconds, "errors": run.errors,
                      "reply": run.reply}, ensure_ascii=False))
    if not all(ok for _, ok in checks):
        raise SystemExit(1)


if __name__ == "__main__":
    asyncio.run(main())
