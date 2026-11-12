"""What the eval scripts against the live API share: the command line, the case file of a session, the output
folders, the report lines and the conversation loop. A script keeps only its case and its checks."""

from __future__ import annotations

import argparse
import asyncio
import base64
import json
import re
import time
from collections.abc import AsyncIterator, Awaitable, Callable, Iterable, Sequence
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim, block_text
from paperagent_server.protocol import ATTACHMENTS_PATH

OUT = Path(__file__).parent / "out"
# "p. 31", "pag. 31", "pp. 5", "pagina 31": the page a sentence cites.
CITES = re.compile(r"(?i)(?:\bp(?:ag|p)?\.|\bpagin[ae]\b)\s*(\d{1,3})\b")
Result = tuple[str, bool]  # what was looked for, and whether it held


def parser(repeat: bool = True) -> argparse.ArgumentParser:
    """The options every script has: where the API is and, for the end-to-end ones, how many times to run."""
    p = argparse.ArgumentParser()
    p.add_argument("--url", help="default: this host's API, from /etc/paperagent")
    p.add_argument("--token-file", help="default: /etc/paperagent/token.env")
    if repeat:
        p.add_argument("--repeat", type=int, default=1)
    return p


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def stamp() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def write_json(path: Path, data: Any) -> None:
    path.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")


def save_run(prefix: str, index: int, data: Any) -> None:
    """A run's raw result in evals/out, for review."""
    OUT.mkdir(parents=True, exist_ok=True)
    write_json(OUT / f"{prefix}-{stamp()}-{index}.json", data)


def save_provenance(folder: Path, server: Any) -> None:
    (folder / "provenance.json").write_text(json.dumps(server, indent=1), encoding="utf-8")


# -- the case file of a session -------------------------------------------------------------------------


async def upload(client: httpx.AsyncClient, session: str, name: str, mime: str, data: bytes) -> httpx.Response:
    return await client.post(ATTACHMENTS_PATH.format(session_id=session),
                             json={"name": name, "mimeType": mime, "data": b64(data)})


@asynccontextmanager
async def case_file(client: httpx.AsyncClient, session: str, files: Iterable[tuple[str, bytes]]) -> AsyncIterator[str]:
    """`session` with the PDFs attached, deleted again when the run ends."""
    try:
        for name, data in files:
            (await upload(client, session, name, "application/pdf", data)).raise_for_status()
        yield session
    finally:
        await client.delete(ATTACHMENTS_PATH.format(session_id=session))


# -- reading a run --------------------------------------------------------------------------------------


def reply_record(reply: agent.Reply, tool_chars: int = 120) -> dict[str, Any]:
    """The parts of a reply the checks and the reviewer look at."""
    return {"kinds": [s["kind"] for s in reply.statuses], "text": reply.text,
            "statuses": [agent.line(s) for s in reply.statuses], "errors": reply.errors,
            "tools": [f"{t.name}: {t.result['summary'][:tool_chars]}" for t in reply.tools],
            "seconds": reply.seconds}


def tool_trace(reply: agent.Reply, tool_line: Callable[[Any], str],
               status_line: Callable[[dict[str, Any]], str | None]) -> list[str]:
    """The tool calls and statuses of a reply in the order they happened, as the review lines."""
    tools = iter(reply.tools)
    lines: list[str] = []
    for _, event in reply.timeline:
        if event["type"] == "tool_call":
            lines.append(tool_line(next(tools)))
        elif event["type"] == "status" and (line := status_line(event)):
            lines.append(line)
    return lines


async def converse(client: httpx.AsyncClient, session: str, sim: DocSim, prompts: Sequence[str],
                   on_reply: Callable[[agent.Reply], None]) -> float:
    """The prompts one after the other in one session, each with the document and the history so far; stops at
    the first reply that is not a 200. Returns the seconds it took."""
    history: list[dict[str, str]] = []
    started = time.monotonic()
    for prompt in prompts:
        reply = await agent.run(client, agent.body(session, prompt, sim.doc, history=history), sim.execute)
        on_reply(reply)
        if reply.status_code != 200:
            break
        history += [{"role": "user", "text": prompt}, {"role": "assistant", "text": reply.text}]
    return round(time.monotonic() - started, 1)


# -- the document as a reader sees it -------------------------------------------------------------------


def render(sim: DocSim) -> str:
    if not sim.doc:
        return "_(no document)_"
    meta = sim.doc["metadata"]
    out = [f"**{meta.get('title')}** — {meta.get('subtitle', '')} · cliente: {meta.get('client', '')} · "
           f"stato: {meta.get('status')}"]
    for n, page in enumerate(sim.doc["pages"], 1):
        out.append(f"\n--- pagina {n}: {page['title']} ({page['layout']}) ---")
        for block in page["blocks"]:
            kind = block["type"]
            if kind == "heading":
                out.append("#" * (block["level"] + 1) + " " + block["text"])
            elif kind == "bullets":
                out += [f"- {item}" for item in block["items"]]
            elif kind == "table":
                out.append("| " + " | ".join(block["columns"]) + " |")
                out += ["| " + " | ".join(row) + " |" for row in block["rows"]]
                if block["caption"]:
                    out.append(f"_{block['caption']}_")
            elif kind == "callout":
                out.append(f"> **{block['title']}** {block['text']}")
            elif kind == "quote":
                out.append(f"> “{block['text']}” — {block['author']}")
            else:
                out.append(block_text(block) or "⚠️ EMPTY BLOCK")
    return "\n".join(out)


def run_report(name: str, passed: int, total: int, seconds: float, turns: Sequence[str], results: Sequence[Result],
               sections: str, problems: Sequence[str], sim: DocSim) -> str:
    """The Markdown of one scenario run: the questions, the checks, `sections` (already headed "## ..."), the
    problems if any and the final document."""
    return (f"# {name} — {passed}/{total} in {seconds}s\n\n"
            + "\n".join(f"**Turn {i + 1}:** {p}" for i, p in enumerate(turns))
            + "\n\n## Checks\n" + "\n".join(f"- {'✅' if ok else '❌'} {label}" for label, ok in results)
            + sections
            + ("\n\n## Errors\n" + "\n".join(problems) if problems else "")
            + "\n\n## Final document\n" + render(sim) + "\n")


# -- the console ----------------------------------------------------------------------------------------


def count_ok(checks: Sequence[Result]) -> int:
    return sum(1 for _, good in checks if good)


def print_failed(labels: Iterable[str]) -> None:
    for label in labels:
        print(f"       ❌ {label}")


def print_problems(problems: Iterable[str]) -> None:
    for problem in problems:
        print(f"       ⚠ {problem[:160]}")


def print_checks(name: str, checks: Sequence[Result], seconds: float, extra: str = "") -> tuple[int, int]:
    """One PASS/FAIL line with the checks that failed under it. Returns (passed, total)."""
    ok = count_ok(checks)
    print(f"{'PASS' if ok == len(checks) else 'FAIL'} {name} {ok}/{len(checks)} {seconds:6.1f}s{extra}")
    print_failed(label for label, good in checks if not good)
    return ok, len(checks)


async def repeat_runs(options: argparse.Namespace, timeout: float,
                      one: Callable[[httpx.AsyncClient, int], Awaitable[Any]]) -> tuple[Any, list[Any]]:
    """`one(client, index)` run `--repeat` times at once against the API: (its provenance, the results)."""
    async with agent.connect(options.url, options.token_file, timeout=timeout) as client:
        server = await agent.provenance(client)
        return server, await asyncio.gather(*(one(client, i) for i in range(options.repeat)))


def finish(server: Any, passed: int, total: int) -> int:
    """The closing lines of an end-to-end run, and its exit code."""
    print(f"\nchecks {passed}/{total}")
    print(agent.describe(server))
    return agent.verdict(passed, total)
