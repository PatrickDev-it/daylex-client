"""Read-only synthetic check through the published TLS API, including its presentation boundary."""

from __future__ import annotations

import asyncio
import json
import uuid

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.protocol import ACTIVITY_LABELS, Step

from .scenarios import SCENARIOS


async def main() -> None:
    scenario = next(s for s in SCENARIOS if s.key == "diffida_domanda")
    sim = DocSim(scenario.document)
    async with agent.connect("https://api.daylex.it", "/etc/paperagent/token.env") as client:
        reply = await agent.run(client, agent.body("chat-smoke-" + uuid.uuid4().hex[:12],
                                scenario.turns[0], sim.doc), sim.execute)
    assert reply.status_code == 200 and not reply.errors
    assert all(s["label"] in ACTIVITY_LABELS.values() for s in reply.statuses)
    assert all(not s.get("detail") for s in reply.statuses if s.get("kind") != Step.DEGRADED)
    assert all(value in reply.text for value in ("18.450", "12/2026", "19/2026"))
    assert not reply.tools
    print(json.dumps({"passed": True, "seconds": reply.seconds, "firstEvent": reply.first_event,
                      "firstText": reply.first_text, "statuses": reply.statuses, "reply": reply.text},
                     ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
