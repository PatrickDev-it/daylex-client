"""One attached-document conflict case for the P1 attribution path."""

from __future__ import annotations

import asyncio
import json
import os
import uuid

from paperagent_server import client as agent
from paperagent_server.casefile.fascicolo import Store, ocr_documents
from paperagent_server.casefile.provenance import consultation_evidence, source_conflicts
from paperagent_server.docsim import DocSim

from .fascicolo_e2e import text_pdf
from .harness import case_file, parser

FILES = [
    ("quietanza.pdf", text_pdf([["QUIETANZA", "La fattura n. 17/2026 è saldata."]])),
    ("estratto.pdf", text_pdf([["ESTRATTO CONTABILE", "La fattura n. 17/2026 non è saldata."]])),
]


async def main() -> None:
    options = parser(repeat=False).parse_args()
    session = "p1-conflict-" + uuid.uuid4().hex[:12]
    async with agent.connect(options.url, options.token_file) as client, case_file(client, session, FILES):
        store = Store(os.environ["FASCICOLI_DIR"])
        cards = store.cards(session)
        _, passages = store.context(session, "La fattura 17/2026 è saldata? Rispondi dal fascicolo.", set())
        names = {card["index"]: card["name"] for card in cards}
        precheck = source_conflicts(consultation_evidence(passages, names, frozenset(), {}, attachment=True))
        health = await agent.provenance(client)
        result = await agent.run(client, agent.body(session, "La fattura 17/2026 è saldata? Rispondi dal fascicolo."),
                                 DocSim(None).execute)
    print(json.dumps({"source": health["source"], "precheckConflicts": len(precheck),
                      "ocrDocuments": sorted(ocr_documents(cards)),
                      "status": result.status_code, "seconds": result.seconds, "reply": result.text,
                      "statuses": [s["kind"] for s in result.statuses],
                      "errors": result.errors, "tools": [t.name for t in result.tools]}, ensure_ascii=False))


if __name__ == "__main__":
    asyncio.run(main())
