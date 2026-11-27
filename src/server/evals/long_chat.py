"""Does the right article survive a growing chat? A synthetic 24-article contract, a history about other articles
of 0, 16 or 48 turns, and two last turns per target: name the article that governs a topic, and write a
reference to it into another article. Synthetic text only; the server is the only variable between runs.
"""
import asyncio
import json
import re
from copy import deepcopy
from uuid import uuid4

from daylex_server import client as agent
from daylex_server.agent.capacity import RUNS_PER_HOLDER
from daylex_server.docsim import DocSim
from daylex_server.tools import APP_FEATURES
from evals import harness

TOPICS = ["l'oggetto della fornitura", "il corrispettivo", "i pagamenti", "la consegna", "il collaudo", "la garanzia",
          "il recesso", "la risoluzione", "la penale", "la riservatezza", "il foro competente", "la durata",
          "il rinnovo", "la cessione del contratto", "il subappalto", "l'assicurazione", "la forza maggiore",
          "le comunicazioni", "la proprietà intellettuale", "il trattamento dei dati", "la responsabilità",
          "la sospensione", "le modifiche", "la legge applicabile"]
DAYS = {n: 7 + 3 * n for n in range(1, len(TOPICS) + 1)}
TARGETS = (5, 13, 22)
HISTORY_PAIRS = (0, 8, 24)
PARALLEL = RUNS_PER_HOLDER


def title(topic: str) -> str:
    return re.sub(r"^(?:il|lo|la|i|gli|le|l')\s*", "", topic).capitalize()


def contract() -> dict:
    pages = []
    for first in range(1, len(TOPICS) + 1, 8):
        blocks = []
        for n in range(first, first + 8):
            blocks.append({"type": "heading", "level": 2, "text": f"Art. {n} – {title(TOPICS[n - 1])}"})
            blocks.append({"type": "paragraph", "text": f"Per {TOPICS[n - 1]} il termine è di {DAYS[n]} giorni."})
        pages.append({"title": f"Articoli {first}-{first + 7}", "blocks": blocks})
    return DocSim({"id": "synthetic-contract", "metadata": {"title": "Contratto di fornitura"}, "pages": pages}).doc


def history(pairs: int, target: int) -> list[dict[str, str]]:
    asked = [n for n in range(1, len(TOPICS) + 1) if abs(n - target) > 1]
    turns = []
    for i in range(pairs):
        n = asked[(i * 7) % len(asked)]
        turns += [{"role": "user", "text": f"Cosa prevede l'art. {n}?"},
                  {"role": "assistant", "text": f"L'art. {n} riguarda {TOPICS[n - 1]}: il termine è di {DAYS[n]} giorni."}]
    return turns


def cites(text: str, n: int) -> bool:
    return re.search(rf"\b(?:art\.?|articolo)\s*{n}\b", text, re.IGNORECASE) is not None


def article_text(doc: dict, n: int) -> str:
    """The text between the heading of article n and the next heading."""
    blocks = [b for p in doc["pages"] for b in p["blocks"]]
    start = next(i for i, b in enumerate(blocks) if b["type"] == "heading" and b["text"].startswith(f"Art. {n} "))
    tail = [b["text"] for b in blocks[start + 1:]]
    end = next((i for i, b in enumerate(blocks[start + 1:]) if b["type"] == "heading"), len(tail))
    return "\n".join(tail[:end])


async def one(http, gate, kind, pairs, target):
    async with gate:
        doc = DocSim(contract())
        before = deepcopy(doc.doc)
        topic = TOPICS[target - 1]
        host = 2 if target > 2 else len(TOPICS)
        if kind == "ask":
            prompt = (f"Quale articolo del contratto aperto disciplina {topic}? Indica il numero dell'articolo e il "
                      "termine. Non modificare il documento.")
        else:
            prompt = (f"Alla fine dell'art. {host} del contratto aperto aggiungi una frase che richiami, con il suo "
                      f"numero, l'articolo che disciplina {topic}. Non cambiare altro.")
        request = agent.body(uuid4().hex, prompt, doc.doc, app=APP_FEATURES, history=history(pairs, target))
        reply = await agent.run(http, request, doc.execute)
        done = reply.status_code == 200 and not reply.errors and any(e["type"] == "done" for _, e in reply.timeline)
        if kind == "ask":
            others = [d for n, d in DAYS.items() if n != target and f"{d} giorni" in reply.answer]
            checks = {"completed": done, "unchanged": doc.doc == before, "rightArticle": cites(reply.answer, target),
                      "rightTerm": f"{DAYS[target]} giorni" in reply.answer, "noOtherTerm": not others}
        else:
            written = article_text(doc.doc, host)
            elsewhere = [n for n in DAYS if n != host and article_text(doc.doc, n) != article_text(before, n)]
            checks = {"completed": done, "rightArticle": cites(written, target),
                      "noWrongArticle": not any(cites(written, n) for n in DAYS if n not in (target, host)),
                      "onlyThatArticle": not elsewhere}
        row = {"case": f"{kind}-h{pairs * 2}-art{target}", "kind": kind, "turns": pairs * 2, "target": target,
               "checks": checks, "passed": all(checks.values()), "trace": harness.reply_record(reply)}
        print(json.dumps({k: row[k] for k in ("case", "passed", "checks")}, ensure_ascii=False), flush=True)
        return row


async def evaluate(url, token_file):
    gate = asyncio.Semaphore(PARALLEL)
    async with agent.connect(url, token_file) as http:
        return await asyncio.gather(*(one(http, gate, kind, pairs, target) for kind in ("ask", "edit")
                                      for pairs in HISTORY_PAIRS for target in TARGETS))


if __name__ == "__main__":
    options = harness.parser(repeat=False).parse_args()
    results = asyncio.run(evaluate(options.url, options.token_file))
    harness.save_run("long-chat", 1, results)
    for kind in ("ask", "edit"):
        for pairs in HISTORY_PAIRS:
            rows = [r for r in results if r["kind"] == kind and r["turns"] == pairs * 2]
            print(kind, f"{pairs * 2} turns", sum(r["passed"] for r in rows), "/", len(rows))
    raise SystemExit(agent.verdict(sum(r["passed"] for r in results), len(results)))
