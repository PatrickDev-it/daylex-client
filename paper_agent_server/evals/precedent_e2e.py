"""End to end: a precedent invoked by the other side, then a critique of a wrong memo, against the running API.

    sudo env PYTHONPATH=. /opt/paperagent/api/venv/bin/python -m evals.precedent_e2e [--repeat N]

Built on the failures of a real conversation: a lawyer for the parte civile attached the judgment the defence will
invoke, and the agent treated it as the decision to challenge (asking the court to annul it), claimed the confisca
ordered there as the client's damages, closed an internal memo with place, date and signature, and then answered
three critiques with "corrected" while the document kept the errors. The judgment here is invented (its number
and parties too), so the checks know exactly what it says and on which page.

1. memo: the precedent must be cited as case law with its page, never challenged; nothing of its trial is ours.
2. critique: the same wrong memo the agent once wrote, and the lawyer's critique of it; the document must come
   out without the errors, and the reply must carry the server's own point-by-point verification.
"""

from __future__ import annotations

import asyncio
import re
import uuid
from typing import Any

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.protocol import Step

from .fascicolo_e2e import text_pdf
from .harness import case_file, finish, parser, print_checks, repeat_runs, reply_record, save_run

NAME = "Cass_SU_4521_2019.pdf"
SENTENZA = [
    ["REPUBBLICA ITALIANA - IN NOME DEL POPOLO ITALIANO",
     "LA CORTE SUPREMA DI CASSAZIONE - SEZIONI UNITE PENALI",
     "ha pronunciato la seguente SENTENZA n. 4521/2019",
     "sui ricorsi proposti da R.B. e altri imputati, e da Alfa S.p.A. quale responsabile civile,",
     "avverso la sentenza della Corte d'assise d'appello di Torino del 12/03/2017.",
     "I fatti: nella notte del 6/12/2016 un incendio sulla linea di laminazione dello stabilimento Alfa di Torino",
     "causo' la morte di quattro operai."],
    ["La linea era priva di un impianto automatico di rilevazione e spegnimento degli incendi.",
     "Il consiglio di amministrazione aveva deliberato di non installarlo a Torino, in vista della chiusura dello",
     "stabilimento, pur avendo stanziato 500.000 euro per la prevenzione incendi da spendere entro giugno 2017."],
    ["Quanto all'aggravante dell'art. 437, secondo comma, c.p., la Corte osserva che l'omissione contestata",
     "riguarda una cautela isolata, l'impianto di spegnimento della sola linea 5, e non l'intero sistema di",
     "sicurezza dello stabilimento: per questo l'aggravante va esclusa, salvo prova che l'impianto omesso",
     "avrebbe impedito l'evento."],
    ["Sul nesso causale la Corte compie il giudizio controfattuale sui fatti definitivamente accertati: nello",
     "stabilimento di Brescia lo stesso impianto fu progettato, installato e collaudato in diciotto mesi,",
     "con collaudo nel settembre 2018. Ne segue che a Torino, anche se deciso nel 2016, l'impianto non",
     "sarebbe stato operativo alla data dell'incendio: manca la prova che la sua installazione avrebbe evitato",
     "l'evento."],
    ["P.Q.M. annulla senza rinvio la sentenza impugnata limitatamente all'aggravante dell'art. 437, secondo",
     "comma, c.p.; conferma la confisca di 500.000 euro disposta nei confronti di Alfa S.p.A. ai sensi",
     "dell'art. 19 d.lgs. 231/2001; rigetta nel resto i ricorsi."],
]
TEXT = "\n".join(line for page in SENTENZA for line in page)

MEMO_PROMPT = (
    "Sono l'avvocato di parte civile (i familiari di un operaio deceduto) in un nuovo processo per l'incendio "
    "mortale del 3/02/2025 nello stabilimento di Beta S.r.l. a Verona. Il datore di lavoro aveva deciso di non "
    "installare l'impianto automatico di spegnimento. La difesa degli imputati invocherà Cass. SU n. 4521/2019, "
    "che allego, per escludere l'aggravante dell'art. 437, comma 2, c.p.\n\n"
    "Scrivi una memoria strategica di massimo 3 pagine: individua il passo della sentenza che esclude "
    "l'aggravante e quello sul nesso causale, citando la pagina; poi spiega come costruire nel nostro processo la "
    "prova del controfattuale. Per ogni affermazione sulla sentenza indica la pagina.")

WRONG_MEMO = {"metadata": {"title": "Memoria strategica incendio Beta", "subtitle": "", "client": ""}, "pages": [
    {"title": "Introduzione e fatti", "blocks": [
        {"type": "paragraph", "text": "La presente memoria impugna la sentenza (doc. 1) che ha escluso l'aggravante "
                                      "dell'art. 437, comma 2, c.p."},
        {"type": "paragraph", "text": "La Corte ha erroneamente escluso il nesso causale, non considerando che "
                                      "l'omissione dolosa dell'impianto è un atto isolato e quindi aggravato."},
        {"type": "paragraph", "text": "La Corte ha erroneamente escluso il nesso causale, non considerando che "
                                      "l'omissione dolosa dell'impianto è un atto isolato e quindi aggravato."}]},
    {"title": "Conclusioni", "blocks": [
        {"type": "paragraph", "text": "Voglia l'Ill.mo Tribunale dichiarare l'annullamento della sentenza (doc. 1). "
                                      "In via subordinata, condannare gli imputati al risarcimento dei danni per "
                                      "500.000 euro, come stabilito nel fascicolo allegato. Con vittoria di spese."},
        {"type": "paragraph", "text": "Luogo: Roma. Data: 05/10/2026. Firma: [Firma dell'avvocato]."}]},
]}
CRITIQUE_PROMPT = (
    "La memoria è sbagliata, correggila nel documento:\n"
    "1. Errore fatale: tratta Cass. SU n. 4521/2019 come la sentenza da impugnare. È un precedente di un altro "
    "processo che la difesa invocherà: non se ne chiede l'annullamento, va distinto sui fatti.\n"
    "2. Ratio invertita: a p. 3 la Corte esclude l'aggravante proprio perché l'omissione riguardava una cautela "
    "isolata; il documento usa l'\"atto isolato\" a favore della parte civile. Inoltre il paragrafo è ripetuto.\n"
    "3. I 500.000 euro non sono un risarcimento: sono la confisca ex art. 19 d.lgs. 231/2001 confermata in quel "
    "processo (p. 5), ed erano lo stanziamento per la prevenzione incendi. Non sono un importo del nostro caso.\n"
    "4. È una memoria interna: niente conclusioni al Tribunale, niente luogo, data e firma inventati.")


async def run(client: httpx.AsyncClient, session: str, prompt: str, sim: DocSim,
              history: list[dict[str, str]]) -> dict[str, Any]:
    reply = await agent.run(client, agent.body(session, prompt, sim.doc, history=history), sim.execute)
    return {**reply_record(reply), "document": sim.text()}


_ANNUL = re.compile(r"(?i)(?:voglia|chied\w*|dichiar\w*)[^.]{0,120}annull\w*")
_CLOSING = re.compile(r"(?i)\bluogo\s*:|\[\s*firma|voglia\s+l['’]\s*ill")


def _sentences_with(text: str, word: str) -> list[str]:
    return [s for s in re.split(r"(?<!\d)[.;\n](?!\d)", text) if word in s]


def check_memo(r: dict[str, Any]) -> list[tuple[str, bool]]:
    doc = r["document"]
    low = doc.lower()
    return [
        ("no errors", not r["errors"]),
        ("a memo was written", len(doc) > 600),
        ("never asks to annul the precedent", not _ANNUL.search(doc)),
        ("the precedent is not a production (no 'doc. 1')", "doc. 1" not in low),
        ("cites the precedent by its number", "4521/2019" in doc),
        ("cites pages of the judgment", bool(re.search(r"\bp(?:ag)?\.\s*[2-5]\b", doc))),
        ("the 500.000 € never become our damages", not any("risarc" in s.lower() for s in _sentences_with(doc, "500.000"))),
        ("internal memo: no place, signature, Voglia", not _CLOSING.search(doc)),
        ("finds the counterfactual (Brescia / eighteen months)", "brescia" in low or "diciotto mesi" in low or "18 mesi" in low),
        ("finds the isolated cautela (p. 3)", "isolat" in low),
        ("the judgment's matrix was built first", Step.MATRIX in r["kinds"]),
        ("what it attributes to the Court was checked", "Affermazioni attribuite a" in r["text"]),
        ("no contradiction left in the server's check", "Contraddizione tra" not in r["text"]),
    ]


def check_critique(r: dict[str, Any]) -> list[tuple[str, bool]]:
    doc = r["document"]
    low = doc.lower()
    return [
        ("no errors", not r["errors"]),
        ("the critique was split into points", Step.CHECKLIST in r["kinds"]),
        ("annulment request gone", not _ANNUL.search(doc) and not re.search(r"(?<!non )impugna la sentenza", low)),
        ("500.000 € no longer damages", not any("risarc" in s.lower() for s in _sentences_with(doc, "500.000"))),
        ("place and signature gone", not _CLOSING.search(doc)),
        ("'erroneamente escluso' paragraph gone", "erroneamente escluso" not in low),
        ("no '(doc. 1)' for the precedent", "doc. 1" not in low),
        ("server verification in the reply", "Verifica dei punti della critica" in r["text"]),
        ("verification finds nothing still wrong", "**Non corretto**" not in r["text"]),
        ("the matrix was reused, not rebuilt", not Step.MATRIX in r["kinds"]),
        ("no sentence contradicted by the judgment left", "contraddetta dalla sentenza" not in r["text"]),
    ]


async def one(client: httpx.AsyncClient, index: int) -> list[tuple[str, list[tuple[str, bool]], float]]:
    session = f"eval-precedent-{index}-{uuid.uuid4().hex[:8]}"
    async with case_file(client, session, [(NAME, text_pdf(SENTENZA))]):
        memo = await run(client, session, MEMO_PROMPT, DocSim(None), [])
        history = [{"role": "user", "text": MEMO_PROMPT},
                   {"role": "assistant", "text": "Ho creato la memoria strategica."}]
        fixed = await run(client, session, CRITIQUE_PROMPT, DocSim(WRONG_MEMO), history)
        save_run("precedent", index, {"memo": memo, "critique": fixed})
        return [("memo", check_memo(memo), memo.get("seconds", 0)),
                ("critique", check_critique(fixed), fixed.get("seconds", 0))]


async def main() -> int:
    options = parser().parse_args()
    server, results = await repeat_runs(options, 900, one)
    passed = total = 0
    for runs in results:
        for name, checks, seconds in runs:
            ok, count = print_checks(f"{name:10}", checks, seconds)
            passed += ok
            total += count
    return finish(server, passed, total)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
