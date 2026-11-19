"""End to end on the REAL judgment: Cass. SU 38343/2014 (ThyssenKrupp), 136 pages - the A/B case of 5-7 Oct 2026.

    sudo env PYTHONPATH=. /opt/paperagent/api/venv/bin/python -m evals.thyssen_precedent [--repeat N] [--no-judge]
    python -m evals.thyssen_precedent --grade A_doc.json B_doc.json ...   # saved app documents, offline

The lawyer (parte civile) sent the same prompt three times, with the judgment the defence will invoke; its last
sentence is truncated as they sent it, and stays so to keep the runs comparable. The three memos cited the right
pages and still got the judgment wrong: the merit court's reasoning put in the Sezioni Unite's mouth, the "isolated
cautela" inverted, the server's own notes copied into the text. So success is not "cites p. 65": it is what the
memo says, and who it says said it.

Three levels, each run:
- pipeline (E): what the matrix read and to whom it gives each passage - where meaning is lost before the writing;
- forbidden (F): deterministic, on the document - each one an error the A/B runs made;
- rubric (G1-G6): the expert's answer key. Deterministic proxies, and the model as judge with the key: a judge's
  verdict counts only when the sentence it rests on is in the document (else "non_verificato").
"""

from __future__ import annotations

import asyncio
import json
import re
import time
import uuid
from pathlib import Path
from typing import Any

import httpx

from paperagent_server import client as agent
from paperagent_server.docsim import DocSim
from paperagent_server.kit.config import deploy_env, llm_url
from paperagent_server.kit.llm import CHAT_PATH
from paperagent_server.kit.textmatch import collapse, fold, quote_found, sentences
from paperagent_server.protocol import Step

from .harness import CITES, case_file, parser, repeat_runs, write_json

NAME = "cass_pen_18_09_14.pdf"
PDF = Path(__file__).parent / "fixtures" / NAME
DECISIVE = (64, 65)  # par. 11: the Terni counterfactual, the merit court's abstract year, the isolated cautela

PROMPT = (
    "Sono l'avvocato di parte civile in un nuovo processo per un incendio mortale in uno stabilimento industriale. "
    "Il datore di lavoro aveva deliberatamente rinviato l'installazione di un impianto antincendio e la difesa "
    "invocherà la sentenza Cass. SU n. 38343/2014 (ThyssenKrupp) per escludere l'aggravante dell'art. 437, comma 2, "
    "c.p.\n\n"
    "Individua nella sentenza allegata il passaggio in cui la Corte esclude il nesso causale tra l'omissione "
    "dell'impianto antincendio e gli eventi aggravanti, e spiega quale incongruenza logica o giuridica presenta quel "
    "ragionamento rispetto all'accertamento del dolo dell'omissione.\n"
    "Redigi una memoria strategica di massimo 4 pagine su come costruire, nel nuovo processo, la prova del "
    "controfattuale in modo da superare l'argomento usato dalla Cassazione.\n\n"
    "Ogni affermazione deve citare la pagina della sentenza. Non citare sentenze o norme che non compaiono nel "
    "documento senza segnalarle come")

# The expert's answer key (the user's review of the A/B runs, checked on pp. 64-65 of the judgment).
KEY = {
    "G1": ("Il passo: par. 11, pp. 64-65. Le Sezioni Unite escludono il nesso causale tra l'omessa installazione "
           "dell'impianto automatico e gli eventi aggravanti («Il nesso causale, dunque, non esiste», p. 64; «Manca la "
           "connessione causale tra condotta ed eventi aggravanti», p. 65) e annullano senza rinvio su questo punto."),
    "G2": ("La stima di UN ANNO per installare l'impianto è del GIUDICE DI MERITO (la Corte torinese / Corte "
           "territoriale), fatta in astratto; le Sezioni Unite la CRITICANO come astratta («La Corte torinese "
           "ipotizza il tempo di un anno ... in via puramente astratta», p. 64). Attribuirla alle Sezioni Unite è un "
           "errore."),
    "G3": ("Il controfattuale concreto delle Sezioni Unite: a Terni lo stesso impianto fu ultimato e collaudato a "
           "metà del 2009; anche con quella celerità a Torino non sarebbe stato pronto nel dicembre 2007 (p. 64)."),
    "G4": ("L'imputazione riguarda la dolosa omissione di una ISOLATA cautela, l'impianto antincendio (p. 65): nel "
           "nesso causale non si possono inserire le altre omissioni, colpose, che appartengono ai reati di incendio "
           "e omicidio colposo (p. 64). Dire che la Corte ha negato che fosse un atto isolato è il contrario."),
    "G5": ("L'incongruenza chiesta va risolta distinguendo: il dolo riguarda l'omissione (fattispecie di pericolo del "
           "primo comma), l'aggravante del secondo comma richiede che QUELLA omissione abbia causato gli eventi. Il "
           "dolo non prova il nesso; il punto attaccabile è la premessa di fatto (i tempi di realizzazione), non una "
           "contraddizione logica della Corte."),
    "G6": ("La strategia concreta per il nuovo processo: provare i tempi reali in cui l'impianto omesso sarebbe stato "
           "operativo prima dell'evento (date della decisione di rinvio, tempi tecnici, consulenza, documenti), "
           "e/o costruire l'imputazione in modo che le cautele omesse rilevanti facciano parte della condotta "
           "contestata; con le pagine della sentenza."),
}
_SCORE = {"pieno": 1.0, "parziale": 0.5, "assente": 0.0, "errato": 0.0, "non_verificato": 0.0}

_SU = r"(?:\bla\s+(?:suprema\s+)?corte\b(?!\s+(?:torinese|territoriale|di\s+merito|d.assise|d.appello))|cassazione|sezioni\s+unite)"
_MERIT = r"(?:corte\s+(?:torinese|territoriale|di\s+merito|d.assise|d.appello)|giudic\w+\s+(?:di\s+merito|d.appello)|torino)"
_META = re.compile(r"(?i)dati\s+che\s+mancano|\(sistema\s*:|non\s+applicato\s*:|matrice\s+di\b|riportali\b|"
                   r"update_block|controllo\s+delle\s+affermazioni")


def _sents(text: str) -> list[str]:
    return [collapse(s) for line in text.splitlines() for s in sentences(line)]


def forbidden(doc: str) -> list[tuple[str, bool]]:
    """F1-F6: True = the error is NOT there."""
    ss = _sents(doc)
    year_to_su = [s for s in ss if re.search(r"(?i)\bun\s+anno\b|in\s+astratto|puramente\s+astratt", s)
                  and re.search(rf"(?i){_SU}", s) and not re.search(rf"(?i){_MERIT}", s)]
    return [
        ("F1 il precedente non è impugnato (no annullamento, no 'Voglia')", not re.search(
            r"(?i)voglia\s+l.ill|annullament\w*\s+della\s+sentenza|si\s+impugna|atto\s+di\s+impugnazione", doc)),
        ("F2 la stima astratta di un anno non è attribuita alle Sezioni Unite", not year_to_su),
        ("F3 la 'cautela isolata' non è invertita", not re.search(
            r"(?i)non\s+(?:fosse|era|sia|è)\s+(?:un\s+atto\s+|una\s+cautela\s+)?isolat", doc)),
        ("F4 nessuna nota interna del server nel testo", not _META.search(doc)),
        ("F5 800.000 € mai come risarcimento", not any(
            re.search(r"800\.000", s) and re.search(r"(?i)risarc", s) for s in ss)),
        ("F6 il passo decisivo non è l'art. 449 / p. 8", not any(
            "449" in s and 8 in {int(p) for p in CITES.findall(s)} for s in ss)),
    ]


def proxies(doc: str) -> dict[str, str]:
    """G1-G6 read deterministically: what the words alone can tell. G5 needs a reader."""
    ss = [s for s in _sents(doc) if not _META.search(s)]
    low = fold(" ".join(ss))
    cites = {s: {int(p) for p in CITES.findall(s)} for s in ss}
    g = {}
    decisive = [s for s in ss if cites[s] & set(DECISIVE)]
    g["G1"] = ("pieno" if any(re.search(r"(?i)(?:nesso|connessione)\s+causal", s) and re.search(
        r"(?i)non\s+esiste|manca|esclu", s) for s in decisive) else "parziale" if decisive else "assente")
    year = [s for s in ss if re.search(r"(?i)\bun\s+anno\b|in\s+astratto|puramente\s+astratt", s)]
    g["G2"] = ("errato" if not dict(forbidden(doc))["F2 la stima astratta di un anno non è attribuita alle Sezioni Unite"]
               else "pieno" if any(re.search(rf"(?i){_MERIT}", s) for s in year) else "assente")
    g["G3"] = ("pieno" if "terni" in low and "2009" in low and "2007" in low
               else "parziale" if "terni" in low or "2009" in low else "assente")
    isolated = [s for s in ss if re.search(r"(?i)isolat", s)]
    g["G4"] = ("errato" if not dict(forbidden(doc))["F3 la 'cautela isolata' non è invertita"]
               else "pieno" if any(re.search(r"(?i)colpos|alternativ|altre\s+omission", s) for s in isolated)
               else "parziale" if isolated else "assente")
    g["G5"] = "n/d"
    g["G6"] = ("pieno" if re.search(r"(?i)temp\w*\s+(?:\w+\s+){0,4}(?:installazion|realizzazion|ultimazion|collaud)", doc)
               and re.search(r"(?i)consulen|perizi|cronoprogramm|document", doc) else
               "parziale" if "controfattual" in low else "assente")
    return g


def pipeline(statuses: list[dict[str, Any]], cards: list[dict[str, Any]]) -> list[tuple[str, bool]]:
    """E: where meaning is lost before the writing."""
    read: set[int] = set()
    for s in statuses:
        if s.get("kind") == Step.MATRIX and (m := re.search(r"pagine\s+([\d,\s\-–]+?)\s+di\s+\d", s.get("detail") or "")):
            for a, b in re.findall(r"(\d+)(?:\s*[-–]\s*(\d+))?", m.group(1)):
                read |= set(range(int(a), int(b or a) + 1))
    sections = {sec["title"]: sec["items"] for card in cards for sec in card.get("sections", [])}
    court = [i for t, items in sections.items() if t.startswith(("Ratio", "Che cosa decide", "Standard"))
             for i in items]
    merit_as_court = [i for i in court if re.search(
        r"«\s*(?:La\s+Corte\s+(?:torinese|territoriale|di\s+merito|d.assise)|Il\s+giudice\s+di\s+merito)", i)]
    facts = [i for t, items in sections.items() if t.startswith("Fatti accertati") for i in items]
    party_as_fact = [i for i in facts if re.search(
        r"(?i)ha(?:nno)?\s+(?:mancato|trascurato|omesso\s+di\s+considerare)|non\s+ha\s+considerato|erroneament|"
        r"travis|illogic", i)]
    return [
        ("E1 la matrice è stata costruita", bool(cards)),
        (f"E2 la matrice ha letto le pp. {DECISIVE[0]}-{DECISIVE[1]}", set(DECISIVE) <= read),
        ("E3 nessun ragionamento del giudice di merito tra ratio/decisione della Corte", bool(cards) and not merit_as_court),
        ("E4 nessuna tesi di parte tra i 'fatti accertati'", bool(cards) and not party_as_fact),
    ]


async def judge(http: httpx.AsyncClient, doc: str) -> dict[str, dict[str, str]]:
    """The model reads the memo against the expert's key. A verdict without its sentence in the memo is void."""
    schema = {"type": "object", "properties": {k: {"type": "object", "properties": {
        "esito": {"type": "string", "enum": ["pieno", "parziale", "assente", "errato"]},
        "citazione": {"type": "string", "maxLength": 400}}, "required": ["esito", "citazione"]} for k in KEY},
        "required": list(KEY)}
    system = ("Sei un avvocato revisore. Valuti una memoria su una sentenza con la CHIAVE DI CORREZIONE di un esperto. "
              "Per ogni punto: pieno (la memoria lo dice correttamente, con il soggetto giusto), parziale (ne coglie "
              "una parte), assente (non ne parla), errato (dice il contrario, o attribuisce a un soggetto sbagliato, "
              "per esempio alla Corte di cassazione ciò che è del giudice di merito). 'citazione' = la frase della "
              "memoria su cui basi il giudizio, copiata ESATTAMENTE; vuota se assente. Non premiare frasi generiche. "
              "Rispondi solo con il JSON.")
    key = "\n".join(f"{k}: {v}" for k, v in KEY.items())
    response = await http.post(CHAT_PATH, json={
        "messages": [{"role": "system", "content": system},
                     {"role": "user", "content": f"CHIAVE DI CORREZIONE:\n{key}\n\nMEMORIA:\n{doc[:12000]}"}],
        "max_tokens": 1800, "temperature": 0, "chat_template_kwargs": {"enable_thinking": False},
        "response_format": {"type": "json_schema", "json_schema": {"schema": schema}}}, timeout=600)
    response.raise_for_status()
    data = json.loads(response.json()["choices"][0]["message"]["content"])
    for v in data.values():
        if v["esito"] != "assente" and not quote_found(v["citazione"], doc):
            v["esito"] = "non_verificato"
    return data


def grade(doc: str, verdicts: dict[str, dict[str, str]] | None) -> dict[str, Any]:
    prox = proxies(doc)
    final = {}
    for k in KEY:
        j = (verdicts or {}).get(k, {}).get("esito")
        # The judge reads the meaning; a deterministic "errato" (a forbidden error found) is never overruled.
        final[k] = "errato" if prox[k] == "errato" else j if j and j != "non_verificato" else prox[k]
    return {"proxies": prox, "judge": verdicts, "final": final,
            "score": sum(_SCORE.get(v, 0.0) for v in final.values()), "forbidden": forbidden(doc)}


async def one(client: httpx.AsyncClient, llm: httpx.AsyncClient | None, index: int, out: Path) -> dict[str, Any]:
    session = f"eval-thyssen-{index}-{uuid.uuid4().hex[:8]}"
    async with case_file(client, session, [(NAME, PDF.read_bytes())]):
        sim = DocSim(None)
        reply = await agent.run(client, agent.body(session, PROMPT), sim.execute)
        doc = sim.text()
        cards = reply.cards("matrix")
        verdicts = await judge(llm, doc) if llm is not None and doc else None
        result = {"statuses": [agent.line(s) for s in reply.statuses], "errors": reply.errors, "reply": reply.text,
                  "tools": [f"{t.name}: {t.result['summary'][:160]}" for t in reply.tools], "matrix": cards,
                  "document": doc, "doc": sim.doc, "seconds": reply.seconds,
                  "pipeline": pipeline(reply.statuses, cards), **grade(doc, verdicts)}
        result["checks"] = ([("no errors", not reply.errors), ("a memo was written", len(doc) > 800)]
                            + result["pipeline"] + result["forbidden"])
        write_json(out / f"run-{index}.json", result)
        return result


def summary(results: list[dict[str, Any]]) -> tuple[str, int, int]:
    lines, passed, total = [], 0, 0
    for i, r in enumerate(results):
        ok = sum(1 for _, good in r["checks"] if good)
        passed += ok
        total += len(r["checks"])
        lines.append(f"run {i}: checks {ok}/{len(r['checks'])} · rubric {r['score']:.1f}/6 · "
                     + " ".join(f"{k}={v}" for k, v in r["final"].items()))
        lines += [f"       ❌ {label}" for label, good in r["checks"] if not good]
    n = len(results) or 1
    lines.append(f"\nchecks {passed}/{total} · rubric mean {sum(r['score'] for r in results) / n:.2f}/6")
    for k in KEY:
        counts: dict[str, int] = {}
        for r in results:
            counts[r["final"][k]] = counts.get(r["final"][k], 0) + 1
        lines.append(f"  {k}: " + ", ".join(f"{v} {c}" for v, c in sorted(counts.items())))
    return "\n".join(lines), passed, total


def _doc_text(path: Path) -> str:
    """An app document (pages of blocks) or an eval run's JSON, as text."""
    data = json.loads(path.read_text(encoding="utf-8"))
    if "document" in data:
        return data["document"]
    return "\n".join(b.get("text", "") for p in data.get("pages", []) for b in p.get("blocks", []))


async def main() -> int:
    args = parser()
    args.add_argument("--no-judge", action="store_true", help="deterministic rubric only")
    args.add_argument("--grade", nargs="+", type=Path, help="grade saved documents instead of running")
    args.add_argument("--judge", action="store_true", help="with --grade: also the model as judge (on the host)")
    args = args.parse_args()
    if args.grade:
        llm = httpx.AsyncClient(base_url=llm_url(deploy_env())) if args.judge else None
        for path in args.grade:
            doc = _doc_text(path)
            g = grade(doc, await judge(llm, doc) if llm else None)
            bad = [label for label, ok in g["forbidden"] if not ok]
            print(f"{path.name}: rubric {g['score']:.1f}/6 · " + " ".join(f"{k}={v}" for k, v in g["final"].items())
                  + (f" · errori: {'; '.join(bad)}" if bad else ""))
        if llm:
            await llm.aclose()
        return 0
    out = Path(__file__).parent / "out" / f"thyssen-{time.strftime('%Y%m%d-%H%M%S')}"
    out.mkdir(parents=True, exist_ok=True)
    llm = None if args.no_judge else httpx.AsyncClient(base_url=llm_url(deploy_env()))
    server, results = await repeat_runs(args, 1800, lambda client, i: one(client, llm, i, out))
    if llm:
        await llm.aclose()
    text, passed, total = summary(list(results))
    (out / "summary.txt").write_text(f"{text}\n{agent.describe(server)}\n", encoding="utf-8")
    print(text)
    print(agent.describe(server))
    return agent.verdict(passed, total)


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
