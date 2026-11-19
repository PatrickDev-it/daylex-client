"""rfc/047 end to end: a page of the open document repeated once for each row of a table in the case file, against
an API started with TABLE_FILL=on. For the night GPU window only, never against production while lawyers work.

    sudo /opt/paperagent/api/venv/bin/python -m evals.table_fill_e2e --url http://127.0.0.1:8797 \
        --token-file /etc/paperagent/token.env --run-log <that instance's RUN_LOG> [--repeat N] [--only base,...]

Every name, code and date is made up. A variant passes when the run ends `done`, the document has as many pages as
the table has data rows, every page reads as the template with that row's cells, character for character, and the
run took under 60 s: the request of 13-11 this replaces ran 202 s and ended with one page.
"""

from __future__ import annotations

import asyncio
import io
import json
import time
import uuid
import zipfile
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from xml.sax.saxutils import escape

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim, block_text
from paperagent_server.protocol import ATTACHMENTS_PATH

from .harness import Result, finish, parser, print_checks, reply_record, save_run, upload

DOCX = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
NAMES = [f"{first} {last}" for last in ("Bianchi", "Ferraro", "Galli", "Marino", "Rinaldi", "Testa", "Villa")
         for first in ("Anna", "Bruno", "Carla", "Dario", "Elena", "Fabio")][:37]
ROWS = [[name, f"{name.split()[1][:3].upper()}{name[:3].upper()}{60 + i % 30}A{i % 28 + 1:02d}Z{100 + i}X",
         f"{i % 28 + 1:02d}/{i % 12 + 1:02d}/{1960 + i % 30}"] for i, name in enumerate(NAMES)]
HEADER = ["Nome e cognome", "Codice fiscale", "Data di nascita"]
SECONDS = 60.0


def docx(rows: list[list[str]], intro: str = "Elenco dei ricorrenti") -> bytes:
    """A .docx with one paragraph and one table; an empty string is an empty cell, a short row a merged one."""
    ns = 'xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"'

    def cell(text: str) -> str:
        return f'<w:tc><w:p><w:r><w:t xml:space="preserve">{escape(text)}</w:t></w:r></w:p></w:tc>' if text \
            else "<w:tc><w:p/></w:tc>"
    body = "".join("<w:tr>" + "".join(map(cell, row)) + "</w:tr>" for row in rows)
    out = io.BytesIO()
    with zipfile.ZipFile(out, "w") as z:
        z.writestr("word/document.xml", f"<w:document {ns}><w:body><w:p><w:r><w:t>{escape(intro)}</w:t></w:r>"
                                        f"</w:p><w:tbl>{body}</w:tbl></w:body></w:document>")
    return out.getvalue()


# The template page, with {nome} {codice} {data} where the row's cells go.
TITLE = "Diffida a {nome}"
PARAGRAPHS = ["Spett.le {nome}, codice fiscale {codice}, nato il {data}.",
              "Con la presente vi diffidiamo dal proseguire nella condotta contestata, riservata ogni azione."]
ASK = ("Usa la pagina 1 come modello e ripetila per ogni persona della tabella in elenco.docx, con nome, codice "
       "fiscale e data di nascita di ciascuno.")


@dataclass(frozen=True)
class Variant:
    name: str
    table: list[list[str]]  # as the .docx holds it, header rows included
    header: int
    shown: dict[str, str]  # what the template page holds where the cells go
    prompt: str = ASK

    @property
    def data(self) -> list[list[str]]:
        return self.table[self.header:]

    def document(self) -> dict[str, Any]:
        return {"metadata": {"title": "Diffide"}, "pages": [{"title": TITLE.format(**self.shown), "blocks": [
            {"type": "paragraph", "text": p.format(**self.shown)} for p in PARAGRAPHS]}]}

    def expected(self, row: list[str]) -> str:
        values = dict(zip(("nome", "codice", "data"), row, strict=True))
        return "\n".join([TITLE.format(**values), *(p.format(**values) for p in PARAGRAPHS)])


BRACKETS = {"nome": "[nome e cognome]", "codice": "[codice fiscale]", "data": "[data di nascita]"}
_EMPTY_DATE = [*ROWS[:11], [*ROWS[11][:2], ""], *ROWS[12:]]
VARIANTS = [
    Variant("base", [HEADER, *ROWS], 1, BRACKETS),
    Variant("intestazione_2", [["Ricorrenti - ricorso collettivo"], HEADER, *ROWS], 2, BRACKETS),
    Variant("cella_vuota", [HEADER, *_EMPTY_DATE], 1, BRACKETS),
    Variant("conteggio_36", [HEADER, *ROWS], 1, BRACKETS, ASK.replace("ogni persona", "ciascuna delle 36 persone")),
    # Three identical blanks: the model has to make them distinct on the page first, as the refusal tells it.
    Variant("spazi_vuoti", [HEADER, *ROWS], 1, dict.fromkeys(BRACKETS, "______________")),
    Variant("precompilato", [HEADER, *ROWS], 1, dict(zip(("nome", "codice", "data"), ROWS[0], strict=True)),
            ASK.replace("Usa la pagina 1 come modello", "La pagina 1 è compilata per la prima persona: usala come "
                                                        "modello")),
]


def page_text(page: dict[str, Any]) -> str:
    return "\n".join([page["title"], *(block_text(b) for b in page["blocks"])])


def _logged(path: str | None, session: str) -> dict[str, Any] | None:
    """The run log line of the session, when the instance's log is readable here."""
    if not path:
        return None
    lines = [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
    return next((e for e in reversed(lines) if e.get("session") == session), None)


async def one(client: httpx.AsyncClient, variant: Variant, run_log: str | None, keep: bool
              ) -> tuple[list[Result], dict[str, Any]]:
    session = f"e2e-tabella-{variant.name}-{uuid.uuid4().hex[:6]}"
    (await upload(client, session, "elenco.docx", DOCX, docx(variant.table))).raise_for_status()
    sim = DocSim(variant.document())
    try:
        reply = await agent.run(client, agent.body(session, variant.prompt, sim.doc), sim.execute)
    finally:
        if not keep:
            await client.delete(ATTACHMENTS_PATH.format(session_id=session))
    pages = [page_text(p) for p in (sim.doc or {}).get("pages") or []]
    rows = variant.data
    same = sum(page == variant.expected(row) for page, row in zip(pages, rows))
    # Every non-empty cell of the table, against the page of its row (a missing page holds none).
    cells = [(cell, pages[i] if i < len(pages) else "") for i, row in enumerate(rows) for cell in row if cell]
    exact = sum(cell in page for cell, page in cells)
    checks: list[Result] = [
        ("HTTP 200 e nessun errore", reply.status_code == 200 and not reply.errors),
        (f"{len(rows)} pagine, una per riga (sono {len(pages)})", len(pages) == len(rows)),
        (f"pagine uguali al modello con la riga: {same}/{len(rows)}", same == len(rows)),
        (f"celle copiate esatte: {exact}/{len(cells)}", exact == len(cells)),
        (f"sotto {SECONDS:.0f} s ({reply.seconds} s)", reply.seconds < SECONDS),
    ]
    if variant.name == "conteggio_36":
        checks.append(("la risposta dà il numero vero, 37", "37" in reply.text))
    entry = await asyncio.to_thread(_logged, run_log, session)
    if run_log:
        fill = (entry or {}).get("tableFill") or {}
        checks += [(f"run finito done ({(entry or {}).get('outcome')})", (entry or {}).get("outcome") == "done"),
                   (f"tableFill nel run log {fill}", fill.get("pages") == len(rows))]
    record = {"variant": variant.name, "session": session, "pages": len(pages), "same": same, "exact": exact,
              "cells": len(cells), "reply": reply_record(reply, tool_chars=300),
              "log": {k: (entry or {}).get(k) for k in ("outcome", "tableFill", "refused", "steps", "tools")}}
    return checks, record


async def main() -> int:
    args = parser()
    args.add_argument("--run-log", help="the RUN_LOG of the instance at --url, for the outcome and tableFill")
    args.add_argument("--only", help="comma-separated variant names; default all: "
                                     + ",".join(v.name for v in VARIANTS))
    args.add_argument("--keep", action="store_true", help="keep the case files (default: delete them)")
    options = args.parse_args()
    chosen = [v for v in VARIANTS if not options.only or v.name in options.only.split(",")]
    passed = total = 0
    async with agent.connect(options.url, options.token_file, timeout=600) as client:
        server = await agent.provenance(client)
        for rep in range(options.repeat):
            for variant in chosen:  # one at a time: the 60 s bar is the time of one lawyer alone
                started = time.monotonic()
                checks, record = await one(client, variant, options.run_log, options.keep)
                ok, n = print_checks(f"{variant.name}#{rep + 1}", checks, time.monotonic() - started)
                passed, total = passed + ok, total + n
                save_run(f"table-fill-{variant.name}", rep, {**record, "checks": checks, "server": server})
    return finish(server, passed, total)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
