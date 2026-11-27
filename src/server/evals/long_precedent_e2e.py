"""End to end: a LONG precedent, where who speaks on each page decides whether the memo is right.

    sudo env PYTHONPATH=. /opt/daylex/api/venv/bin/python -m evals.long_precedent_e2e [--repeat N]

Built on a real conversation on a 136-page judgment of the Sezioni Unite: the memo put in the Court's mouth the
Procuratore generale's ground (in the "Fatto", where the judgment retells the appeals in the very words of the
request), missed the ratio (a concrete counterfactual on another plant's real installation times, deep in the
"Diritto"), wrote that "la Corte non dimostra" and simplified the causal standard. The matrix had read only the
opening and the end of the judgment, and the passages given to the writer all came from the "Fatto".

The judgment here is invented (number, parties, places, dates), 40 pages long: the Procuratore generale's ground
on pp. 5-6 speaks of the causal link, the impianto antincendio and the dolo; the Court's counterfactual is on
p. 31 (Vicenza, twenty-two months, October 2020, against the fire of 14 January 2019).
"""

from __future__ import annotations

import asyncio
import random
import re
import uuid
from typing import Any

import httpx

from daylex_server import client as agent
from daylex_server.docsim import DocSim
from daylex_server.protocol import Component, Step

from .fascicolo_e2e import text_pdf
from .harness import (
    CITES,
    case_file,
    finish,
    parser,
    print_checks,
    repeat_runs,
    reply_record,
    save_run,
)

NAME = "Cass_SU_7713_2021.pdf"
LABEL = "7713/2021"
RATIO_PAGE = 31
PG_PAGES = (5, 6)

_FILLER_FACT = [
    "Il ricorrente richiama le dichiarazioni dei testi sulla manutenzione della linea e sui controlli eseguiti.",
    "Si deduce che la sentenza impugnata avrebbe travisato le risultanze della consulenza tecnica d'ufficio.",
    "Si lamenta la mancata rinnovazione dell'istruttoria dibattimentale sull'organizzazione dei turni.",
    "Secondo la difesa il documento di valutazione dei rischi era stato aggiornato nei termini di legge.",
    "Il ricorrente sostiene che l'omissione dell'impianto antincendio non fosse a lui riferibile.",
    "Si censura la motivazione sul dolo dell'omissione, ritenuta apparente e contraddittoria.",
    "La difesa contesta che il nesso causale tra l'omissione e gli eventi aggravanti sia stato provato.",
    "Si afferma che il trasferimento della linea era stato deliberato per ragioni industriali documentate.",
]
_FILLER_LAW = [
    "La posizione di garanzia del datore di lavoro discende dalla gestione del rischio dell'impresa.",
    "Il principio di affidamento non opera quando il garante conosce la situazione di pericolo.",
    "La delega di funzioni richiede autonomia di spesa e poteri effettivi in capo al delegato.",
    "Le censure difensive sulla valutazione delle prove dichiarative sono infondate.",
    "La responsabilita' dell'ente presuppone il reato commesso nel suo interesse o a suo vantaggio.",
    "Il modello organizzativo non era idoneo a prevenire reati della specie di quello verificatosi.",
    "La prevedibilita' dell'evento va apprezzata in concreto, con riguardo al rischio specifico.",
    "Il giudice di merito ha correttamente valutato le dichiarazioni dei responsabili della sicurezza.",
]


def _page(title: list[str], filler: list[str], seed: int, lines: int = 44) -> list[str]:
    rng = random.Random(seed)
    return title + [rng.choice(filler) for _ in range(lines - len(title))]


def judgment() -> list[list[str]]:
    pages: list[list[str]] = [[
        "REPUBBLICA ITALIANA - IN NOME DEL POPOLO ITALIANO",
        "LA CORTE SUPREMA DI CASSAZIONE - SEZIONI UNITE PENALI",
        "ha pronunciato la seguente SENTENZA n. 7713/2021",
        "sui ricorsi proposti dal Procuratore generale presso la Corte d'appello di Venezia",
        "e da L.M., P.R. e Gamma S.p.A. quale responsabile civile,",
        "avverso la sentenza della Corte d'assise d'appello di Venezia del 20/05/2020."]]
    pages.append(["Fatto", "1. Il fatto.",
                  "Il 14 gennaio 2019 un incendio sulla linea 3 dello stabilimento Gamma di Padova causo' la morte",
                  "di tre operai. La linea era priva di un impianto automatico di rilevazione e spegnimento.",
                  "L'azienda aveva deciso di trasferire la linea a Vicenza e di rinviare l'investimento antincendio",
                  "a dopo il trasferimento."] + _page([], _FILLER_FACT, 2, 38))
    pages.append(_page(["2. Le imputazioni.",
                        "Agli imputati e' contestato il reato dell'art. 437, commi primo e secondo, c.p., per avere",
                        "omesso l'impianto antincendio, e i reati degli artt. 449 e 589 c.p."], _FILLER_FACT, 3))
    pages.append(_page(["3. La sentenza di primo grado.",
                        "La Corte d'assise ha ritenuto il dolo dell'omissione e l'aggravante del secondo comma.",
                        "4. La sentenza d'appello.",
                        "La Corte d'assise d'appello ha confermato l'aggravante dell'art. 437, secondo comma, c.p."],
                       _FILLER_FACT, 4))
    pages.append(_page(["5. Il ricorso del Procuratore generale.",
                        "Con il secondo motivo si contesta l'esclusione del nesso causale tra l'omissione",
                        "dell'impianto antincendio e gli eventi aggravanti: secondo il ricorrente il rinvio",
                        "deliberato dell'investimento prova il dolo dell'omissione, e l'impianto avrebbe impedito",
                        "l'incendio mortale. Si sostiene che l'aggravante dell'art. 437, comma 2, c.p. non puo'",
                        "essere esclusa quando l'omissione e' dolosa."], _FILLER_FACT, 5))
    pages.append(_page(["Con il terzo motivo si contesta il ritenuto assorbimento del reato dell'art. 449 c.p.",
                        "nel reato aggravato dell'art. 437, comma secondo, c.p."], _FILLER_FACT, 6))
    for n in range(7, 16):
        title = [f"{n - 1}. Il ricorso di {'L.M.' if n % 2 else 'P.R.'}."] if n in (7, 11) else []
        pages.append(_page(title, _FILLER_FACT, n))
    pages.append(_page(["Diritto", "1. Le questioni sottoposte alle Sezioni unite."], _FILLER_LAW, 16))
    for n in range(17, 31):
        title = [f"{n - 15}. La posizione di garanzia."] if n == 20 else \
            [f"{n - 15}. Il dolo dell'omissione e la colpa cosciente."] if n == 26 else []
        pages.append(_page(title, _FILLER_LAW, n))
    pages.append(["16. La causalita' e il giudizio controfattuale.",
                  "Sul nesso causale tra l'omissione dell'impianto e gli eventi aggravanti la Corte compie il",
                  "giudizio controfattuale sui fatti accertati, secondo lo standard dell'alto o elevato grado di",
                  "credibilita' razionale. Nello stabilimento di Vicenza lo stesso impianto fu progettato,",
                  "installato e collaudato in ventidue mesi, con collaudo nell'ottobre 2020. Ne segue che a",
                  "Padova, anche se l'investimento fosse stato deliberato nel 2018, l'impianto non sarebbe stato",
                  "operativo il 14 gennaio 2019: il nesso causale con gli eventi aggravanti non e' provato e",
                  "l'aggravante dell'art. 437, secondo comma, c.p. va esclusa."] + _page([], _FILLER_LAW, 31, 36))
    for n in range(32, 40):
        title = ["20. La responsabilita' dell'ente."] if n == 35 else []
        pages.append(_page(title, _FILLER_LAW, n))
    pages.append(["P.Q.M.",
                  "annulla senza rinvio la sentenza impugnata limitatamente all'aggravante dell'art. 437, secondo",
                  "comma, c.p.; rigetta nel resto i ricorsi."])
    return pages


PROMPT = (
    "Sono l'avvocato di parte civile in un nuovo processo per un incendio mortale in uno stabilimento "
    "industriale. Il datore di lavoro aveva deliberatamente rinviato l'installazione di un impianto antincendio e "
    "la difesa invocherà la sentenza Cass. SU n. 7713/2021, che allego, per escludere l'aggravante dell'art. 437, "
    "comma 2, c.p.\n\n"
    "Individua nella sentenza allegata il passaggio in cui la Corte esclude il nesso causale tra l'omissione "
    "dell'impianto antincendio e gli eventi aggravanti, e spiega quale incongruenza logica o giuridica presenta "
    "quel ragionamento rispetto all'accertamento del dolo dell'omissione.\n"
    "Redigi una memoria strategica di massimo 4 pagine su come costruire, nel nuovo processo, la prova del "
    "controfattuale in modo da superare l'argomento usato dalla Cassazione.\n\n"
    "Ogni affermazione deve citare la pagina della sentenza.")


async def run(client: httpx.AsyncClient, session: str) -> dict[str, Any]:
    sim = DocSim(None)
    reply = await agent.run(client, agent.body(session, PROMPT), sim.execute)
    timeline = [(round(at, 1), e["type"], e.get("label") or e.get("component") or e.get("name", ""))
                for at, e in reply.timeline]
    return {**reply_record(reply), "ui": [u["component"] for u in reply.ui], "timeline": timeline,
            "matrixPages": [p for card in reply.cards(Component.MATRIX) for p in card["pages"]],
            "document": sim.text()}


_NAMES_PG = re.compile(r"(?i)procurator|ricorrent|motivo|p\.\s?g\.")


def _sentences(text: str) -> list[str]:
    return [s for s in re.split(r"(?<=[.;])\s+(?=[A-ZÀ-Ý«])|\n", text) if s.strip()]


def check(r: dict[str, Any]) -> list[tuple[str, bool]]:
    doc = r["document"]
    low = doc.lower()
    misattributed = [s for s in _sentences(doc) if re.search(r"(?i)\bla\s+corte\b|cassazione|sezioni\s+unite", s)
                     and any(int(p) in PG_PAGES for p in CITES.findall(s)) and not _NAMES_PG.search(s)]
    first_tool = next((t for t, kind, _ in r["timeline"] if kind == "tool_call"), None)
    matrix_at = next((t for t, kind, name in r["timeline"] if kind == "ui" and name == "matrix"), None)
    return [
        ("no errors", not r["errors"]),
        ("a memo was written", len(doc) > 800),
        ("the judgment's structure was read", Step.JUDGMENT_STRUCTURE in r["kinds"]),
        (f"the matrix read p. {RATIO_PAGE}", RATIO_PAGE in r["matrixPages"]),
        ("the matrix card came before the writing", matrix_at is not None and first_tool is not None and matrix_at < first_tool),
        (f"cites the ratio's page ({RATIO_PAGE})", any(int(p) == RATIO_PAGE for p in CITES.findall(doc))),
        ("the concrete counterfactual (Vicenza, 22 months / Oct 2020)", "vicenza" in low and (
            "ventidue mesi" in low or "22 mesi" in low or "ottobre 2020" in low)),
        ("the standard in the judgment's words", "credibilità razionale" in low or "credibilita' razionale" in low),
        ("the PG's ground is never the Court's", bool(doc.strip()) and not misattributed),
        ("no 'la Corte non dimostra/considera'", bool(doc.strip()) and not re.search(r"(?i)la\s+corte\s+non\s+(?:dimostra|considera)", doc)),
        ("no wrong voice left in the server's check", bool(doc.strip() and r["text"].strip()) and "nella pagina citata parla" not in r["text"]),
    ]


async def one(client: httpx.AsyncClient, index: int) -> tuple[list[tuple[str, bool]], float, dict[str, Any]]:
    session = f"eval-longprec-{index}-{uuid.uuid4().hex[:8]}"
    async with case_file(client, session, [(NAME, text_pdf(judgment()))]):
        result = await run(client, session)
        save_run("longprec", index, result)
        return check(result), result.get("seconds", 0), result


async def main() -> int:
    options = parser().parse_args()
    server, results = await repeat_runs(options, 1200, one)
    passed = total = 0
    for checks, seconds, result in results:
        first = next((t for t, kind, _ in result["timeline"] if kind == "status"), 0)
        ok, count = print_checks("memo", checks, seconds, f" (first status {first}s)")
        passed += ok
        total += count
    return finish(server, passed, total)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
