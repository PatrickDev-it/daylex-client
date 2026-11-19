"""Drives the agent API the way the app does, with N users at once.

    sudo /opt/paperagent/api/venv/bin/python scripts/smoke.py --users 8

Each simulated user starts a run, answers every tool call the way the app would (checking
the arguments against /v1/tools first, then running them on docsim, the app executor's twin),
and reports time to first output, total time and the tools the model chose. Run it with the
API's venv: the server package is installed there.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import time
import uuid
from typing import Any

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.protocol import HEALTH_PATH, TOOLS_PATH, Step

DOCUMENT = {
    "id": "doc-smoke",
    "metadata": {"title": "Proposta Q3", "subtitle": "Rinnovo piattaforma", "client": "Acme S.p.A.", "status": "draft"},
    "theme": {"accent": "#4A7CFF", "brandName": "Studio Rossi"},
    "pages": [
        {"id": "p1", "title": "Proposta Q3", "layout": "cover", "blocks": [
            {"id": "b1", "type": "heading", "text": "Proposta Q3", "level": 1},
            {"id": "b2", "type": "paragraph", "text": "Rinnovo della piattaforma e-commerce per Acme."},
        ]},
        {"id": "p2", "title": "Obiettivi", "layout": "standard", "blocks": [
            {"id": "b3", "type": "bullets", "items": ["Ridurre i tempi di caricamento", "Nuovo checkout", "Integrazione ERP"]},
            {"id": "b4", "type": "paragraph", "text": "Il progetto dura dodici settimane con rilasci ogni due settimane."},
        ]},
        {"id": "p3", "title": "Investimento", "layout": "standard", "blocks": [
            {"id": "b5", "type": "table", "columns": ["Fase", "Costo"], "rows": [["Analisi", "8.000 €"], ["Sviluppo", "42.000 €"]], "caption": ""},
        ]},
    ],
}

PROMPTS = [
    "Rendi la pagina 2 più premium e aggiungi un callout con il messaggio chiave.",
    "Cambia il titolo del documento in 'Proposta Q3 2026' e il colore accento in #1F6FEB.",
    "Aggiungi alla pagina 3 un blocco metrics con tre KPI del progetto.",
    "Riassumi in due frasi di cosa parla il documento.",
    "Scrivi un nuovo documento di una pagina: executive summary per un'azienda di pannelli solari.",
    "Nella pagina 3 aggiungi la fase 'Supporto' da 6.000 € alla tabella dei costi.",
    "Replace 'dodici settimane' with 'dieci settimane' everywhere.",
    "Metti la pagina 1 in layout premium e aggiungi il sottotitolo 'Offerta riservata'.",
]


def _check(args: dict[str, Any], spec: dict[str, Any]) -> list[str]:
    params = spec["parameters"]
    problems = [f"missing {key}" for key in params.get("required", []) if key not in args]
    problems += [f"unknown {key}" for key in args if key not in params.get("properties", {})]
    return problems


async def run_user(client: httpx.AsyncClient, specs: dict[str, Any], prompt: str) -> dict[str, Any]:
    # The user declines deletions, as the app's approval card lets them.
    app = DocSim(DOCUMENT, approve=False)
    problems: list[str] = []

    def execute(name: str, args: dict[str, Any]) -> dict[str, Any]:
        problems.extend(f"{name}: {p}" for p in _check(args, specs[name]))
        return app.execute(name, args)

    request = agent.body(f"smoke-{uuid.uuid4().hex[:8]}", prompt, DOCUMENT)
    request["currentPage"] = 2
    reply = await agent.run(client, request, execute)

    def earliest(*times: float | None) -> float | None:
        return min((t for t in times if t is not None), default=None)

    return {
        "prompt": prompt[:60],
        # What the user sees first: the reply's text or the line naming the edit being prepared.
        "feedbackS": earliest(reply.first_text, reply.first(lambda e: e.get("kind") == Step.TOOL_PREP)),
        "firstOutputS": earliest(reply.first_text, reply.first(lambda e: e["type"] == "tool_call")),
        "totalS": reply.seconds,
        "tools": [t.name for t in reply.tools],
        "argProblems": problems,
        "reply": reply.text[:160],
        "error": "; ".join(reply.errors) or None,
    }


async def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--url", help="default: this host's API, from /etc/paperagent")
    parser.add_argument("--token-file", help="default: /etc/paperagent/token.env")
    parser.add_argument("--users", type=int, default=1)
    options = parser.parse_args()
    async with agent.connect(options.url, options.token_file) as client:
        specs = {spec["name"]: spec for spec in (await client.get(TOOLS_PATH)).raise_for_status().json()}
        started = time.monotonic()
        prompts = [PROMPTS[i % len(PROMPTS)] for i in range(options.users)]
        results = await asyncio.gather(*(run_user(client, specs, p) for p in prompts))
        for result in results:
            print(json.dumps(result, ensure_ascii=False))
        # Not served at the public address (deploy/Caddyfile.in): only the API is.
        health = await client.get(HEALTH_PATH)
        print(json.dumps({"users": options.users, "wallS": round(time.monotonic() - started, 2),
                          "health": health.json() if health.is_success else None}))
    broken = [r for r in results if r["error"] or r["argProblems"]]
    return 1 if broken else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
