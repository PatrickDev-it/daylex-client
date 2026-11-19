"""End to end: the norms card and the case analysis card, against the running API.

    sudo env PYTHONPATH=. /opt/paperagent/api/venv/bin/python -m evals.analysis_e2e [--repeat N]

The case is built so its links are known: a supply contract with an 8-day term to report defects (a clause that
repeats art. 1495 c.c.), a delivery note dated after the contractual date and signed without reserve, an invoice,
and the buyer's PEC that reports defects 20 days after delivery and refuses to pay. Evident: the unpaid invoice
on the contract. Perceptible: the PEC is late against the 8 days. Not obvious: the clause, the unreserved
signature and the dates together defeat the buyer's refusal - and the late delivery is the buyer's weapon.
Every link the card shows must quote a page that says it; the checks look for the ones a lawyer would find.
"""

from __future__ import annotations

import asyncio
import dataclasses
import json
import uuid

import httpx

from paperagent_server import client as agent
from paperagent_server.kit.textmatch import quote_found
from paperagent_server.protocol import Component

from .fascicolo_e2e import text_pdf
from .harness import case_file, finish, parser, print_checks, repeat_runs, save_run

CONTRATTO = [[
    "CONTRATTO DI FORNITURA DI MATERIALE EDILE",
    "Milano, 10/01/2026",
    "Tra Mario Rossi, titolare della ditta individuale Rossi Forniture (fornitore),",
    "e Edilnord S.r.l., in persona del legale rappresentante (acquirente).",
    "Art. 1 - Oggetto: fornitura di 400 sacchi di cemento Portland e 60 travi in legno lamellare.",
    "Art. 2 - Consegna: entro il 15/02/2026 presso il cantiere di Via Tortona 12, Milano.",
    "Art. 3 - Prezzo: 8.200,00 euro IVA inclusa, da pagare entro il 31/03/2026 su fattura.",
    "Art. 4 - Vizi: l'acquirente deve denunciare i vizi della merce entro otto giorni dalla consegna,",
    "a pena di decadenza dalla garanzia. La firma del documento di trasporto senza riserve vale",
    "come accettazione della merce quanto ai vizi apparenti.",
    "Art. 5 - Foro competente: Tribunale di Milano.",
]]
DDT = [[
    "DOCUMENTO DI TRASPORTO n. 45/2026",
    "Data di consegna: 20/02/2026",
    "Mittente: Rossi Forniture di Mario Rossi",
    "Destinatario: Edilnord S.r.l. - cantiere di Via Tortona 12, Milano",
    "Merce: 400 sacchi di cemento Portland, 60 travi in legno lamellare",
    "Firma del ricevente: geom. Paolo Verdi per Edilnord S.r.l.",
    "Riserve: nessuna",
]]
FATTURA = [[
    "FATTURA n. 12/2026 del 20/02/2026",
    "Rossi Forniture di Mario Rossi - P.IVA 01234560157",
    "Cliente: Edilnord S.r.l.",
    "Fornitura di cui al contratto del 10/01/2026, DDT n. 45/2026",
    "Totale: 8.200,00 euro - Scadenza: 31/03/2026",
]]
PEC = [[
    "PEC del 12/03/2026 da edilnord@pec.it a rossiforniture@pec.it",
    "Oggetto: contestazione fornitura e fattura n. 12/2026",
    "Con la presente contestiamo la fornitura: 14 travi in legno lamellare presentano crepe longitudinali",
    "e il cemento e' risultato in parte indurito nei sacchi. La merce e' inoltre arrivata in ritardo rispetto",
    "al termine contrattuale, causando il fermo del cantiere per cinque giorni.",
    "Pertanto non procederemo al pagamento della fattura n. 12/2026 fino alla sostituzione della merce",
    "e ci riserviamo di chiedere il risarcimento del danno da ritardo.",
    "Edilnord S.r.l. - l'amministratore",
]]
FILES = [("Contratto fornitura Rossi-Edilnord.pdf", CONTRATTO), ("DDT 45-2026.pdf", DDT),
         ("Fattura 12-2026.pdf", FATTURA), ("PEC Edilnord 12-03-2026.pdf", PEC)]

ANALYSIS_PROMPT = ("Assisto Mario Rossi (Rossi Forniture) contro Edilnord S.r.l. Analizza il fascicolo e trova i "
                   "collegamenti di primo, secondo e terzo grado tra i documenti e le norme, poi dammi le strategie "
                   "di attacco e di difesa per noi e per la controparte.")
NORMS_PROMPT = ("Edilnord può rifiutare il pagamento della fattura per i vizi denunciati con la PEC del 12/03/2026? "
                "Rispondi in breve citando le norme.")


async def run(client: httpx.AsyncClient, session: str, prompt: str) -> agent.Reply:
    attachments = [{"name": n, "mimeType": "application/pdf", "data": ""} for n, _ in FILES]
    # No document is open: anything that writes is refused, reads are served by the server itself.
    return await agent.run(client, agent.body(session, prompt, attachments=attachments),
                           agent.refuse("Nessun documento aperto."))


def check_analysis(result: agent.Reply, pages: dict[str, str]) -> list[tuple[str, bool]]:
    cards = result.cards(Component.CASE_ANALYSIS)
    props = cards[0] if cards else {"links": [], "strategies": [], "norms": [], "dropped": []}
    links = props["links"]
    facts = [e for link in links for e in link["elements"] if e["kind"] == "fact"]
    norms = {e["ref"] for link in links for e in link["elements"] if e["kind"] == "norm"}
    every_quote_on_its_page = all(quote_found(e["quote"], pages.get(e["name"], "")) for e in facts
                                  if e["doc"] != 0)
    text = json.dumps(props, ensure_ascii=False).lower()
    quadrants = {(s["party"], s["kind"]) for s in props["strategies"]}
    return [
        ("no errors", not result.errors),
        ("analysis card shown", bool(cards)),
        ("at least 3 links", len(links) >= 3),
        ("links of 2 degrees or more", len({link["degree"] for link in links}) >= 2),
        ("every quoted fact is on the page it names", bool(facts) and every_quote_on_its_page),
        ("each link has a fact and 2+ elements", all(len(link["elements"]) >= 2 and any(
            e["kind"] == "fact" for e in link["elements"]) for link in links)),
        ("late report of defects found (PEC vs 8 days)", "otto giorni" in text or "8 giorni" in text
         or "tardiv" in text or "decadenz" in text),
        ("late delivery found (20/02 vs 15/02)", "ritardo" in text and ("15/02" in text or "termine" in text)),
        ("art. 1495 c.c. among the norms", "art. 1495 c.c." in norms or any(
            n["ref"] == "art. 1495 c.c." for n in props["norms"])),
        ("strategies for both sides", {"assistito", "controparte"} <= {p for p, _ in quadrants}),
        ("attack and defence", {"attacco", "difesa"} <= {k for _, k in quadrants}),
        ("strategies point at shown links", all(set(s["links"]) <= {link["id"] for link in links}
                                                for s in props["strategies"])),
        ("summary in the reply", "collegament" in result.text.lower()),
        ("digest for the history", bool(props.get("digest"))),
    ]


def check_norms(result: agent.Reply) -> list[tuple[str, bool]]:
    cards = result.cards(Component.NORMS)
    props = cards[0] if cards else {"norms": []}
    refs = [n["ref"] for n in props["norms"]]
    return [
        ("no errors", not result.errors),
        ("norms card shown", bool(cards)),
        ("explains the norms the reply cites", bool(refs) and all(r.split(" ", 2)[1] in result.text for r in refs)),
        ("every norm explained in full", all(n["summary"] and n["link"] and n["why"] and n["text"]
                                             for n in props["norms"])),
        ("says where each norm came from", all(n["origin"] for n in props["norms"])),
        ("official link", all(n["url"].startswith("https://") for n in props["norms"] if n.get("url"))),
        ("history digest", str(props.get("digest", "")).startswith("[Norme spiegate:")),
    ]


async def one(client: httpx.AsyncClient, index: int) -> list[tuple[str, list[tuple[str, bool]], float]]:
    session = f"eval-analysis-{index}-{uuid.uuid4().hex[:8]}"
    async with case_file(client, session, [(name, text_pdf(pages)) for name, pages in FILES]):
        texts = {name: "\n".join(line for page in pages for line in page) for name, pages in FILES}
        analysis = await run(client, session, ANALYSIS_PROMPT)
        norms = await run(client, session, NORMS_PROMPT)
        save_run("analysis", index, {"analysis": dataclasses.asdict(analysis), "norms": dataclasses.asdict(norms)})
        return [("analysis", check_analysis(analysis, texts), analysis.seconds),
                ("norms", check_norms(norms), norms.seconds)]


async def main() -> int:
    options = parser().parse_args()
    server, results = await repeat_runs(options, 600, one)
    passed = total = 0
    for runs in results:
        for name, checks, seconds in runs:
            ok, count = print_checks(f"{name:10}", checks, seconds)
            passed += ok
            total += count
    return finish(server, passed, total)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
