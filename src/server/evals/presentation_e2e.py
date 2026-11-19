"""Measure the lawyer-facing transcript on an isolated API before the presentation release."""

from __future__ import annotations

import asyncio
import json
import subprocess
import uuid
from pathlib import Path

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.protocol import ACTIVITY_LABELS, Step

from .harness import render
from .scenarios import SCENARIOS
from .staged_ab import PYTHON, service_env, wait_health

ROOT = Path("/tmp/daylex-chat-eval")
STAGED = ROOT / "staged"
PORT = 8794


async def evaluate() -> dict:
    rows = []
    async with agent.connect(f"http://127.0.0.1:{PORT}", "/etc/paperagent/token.env") as client:
        provenance = await agent.provenance(client)
        for key in ("diffida_domanda", "nota_cliente_semplice"):
            scenario = next(s for s in SCENARIOS if s.key == key)
            sim = DocSim(scenario.document)
            reply = await agent.run(client, agent.body("presentation-" + uuid.uuid4().hex[:12],
                                    scenario.turns[0], sim.doc), sim.execute)
            rows.append({"case": key, "seconds": reply.seconds, "firstEvent": reply.first_event,
                         "firstText": reply.first_text, "reply": reply.text, "errors": reply.errors,
                         "statuses": reply.statuses, "document": render(sim),
                         "tools": [t.name for t in reply.tools]})
            assert all(s["label"] in ACTIVITY_LABELS.values() for s in reply.statuses)
            assert all(not s.get("detail") for s in reply.statuses if s.get("kind") != Step.DEGRADED)
    return {"health": provenance, "rows": rows}


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    env = service_env("presentation", PORT)
    env.update({"PYTHONPATH": str(STAGED), "RUN_LOG": str(ROOT / "runs.jsonl"),
                "FASCICOLI_DIR": str(ROOT / "cases"), "ACCESS_KEYS": str(ROOT / "no-access-keys"),
                "SEMANTIC_AUDIT_MODE": "off"})
    Path(env["FASCICOLI_DIR"]).mkdir(parents=True, exist_ok=True)
    with (ROOT / "api.log").open("wb") as log:
        process = subprocess.Popen([PYTHON, "-m", "uvicorn", "paperagent_server.app:app",
                                    "--host", "127.0.0.1", "--port", str(PORT), "--no-access-log"],
                                   cwd=STAGED, env=env, stdout=log, stderr=log)
        try:
            wait_health(PORT, process)
            result = asyncio.run(evaluate())
            (ROOT / "results.json").write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
            for row in result["rows"]:
                print(row["case"], row["seconds"], "s; first event", row["firstEvent"],
                      "; statuses", sorted({s["label"] for s in row["statuses"]}), flush=True)
                if row["errors"]:
                    raise RuntimeError(row["errors"])
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
