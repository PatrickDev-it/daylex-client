"""The whole turn on synthetic legal cases (rfc/115): Claude plans through a planner worker on a socket, the 9B works
on the model server, DocSim is the editor. One process measures one code tree: the time, Claude's calls, the 9B's
runs and the checks of what the lawyer would read. The same file runs against an older tree, so it imports only what
both have.

On the host, as the owner of the run's own folder:
    python evals/task_bench.py planner --socket S        # as daylex-planner, with the planner's credential
    PYTHONPATH=<tree>/src/server python evals/task_bench.py run --deploy <tree>/src/server/deploy --socket S --out D
Every case is synthetic; what a run writes stays in D. `--users N` runs N turns at a time, as N lawyers who write at
once do (rfc/116): the 9B's runs then share the model server, and RUN_LOG says in which slot each call wrote.
"""

from __future__ import annotations

import argparse
import asyncio
import contextvars
import copy
import json
import logging
import os
import re
import secrets
import socketserver
import subprocess
import sys
import time
from collections.abc import AsyncIterator
from contextlib import aclosing
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

WORK_TOOLS = ("leggi", "leggi_insieme", "scrivi_documento", "modifica_documento")


@dataclass(frozen=True)
class Case:
    name: str
    prompt: str
    files: dict[str, str] = field(default_factory=dict)
    document: dict[str, Any] | None = None
    expect: tuple[str, ...] = ()  # each a pattern the lawyer must read, in the reply or the document
    forbid: tuple[str, ...] = ()  # each a pattern the document must no longer hold
    wrong: tuple[str, ...] = ()  # each a wrong conclusion the lawyer must not read
    work: int = 1  # the most tasks to the 9B the request needs
    writes: bool = False  # the lawyer asks for a document: its facts listed in chat are not it


def _invoice(number: str, date: str, client: str, item: str, taxable: str, vat: str, total: str, due: str) -> str:
    return (f"FATTURA N. {number} del {date}\nFornitore: Delta Impianti S.r.l., via Volta 12, 20121 Milano, "
            f"P.IVA 01234560157\nCliente: {client}\n\nDescrizione: {item}\nImponibile: euro {taxable}\n"
            f"IVA 22%: euro {vat}\nTotale documento: euro {total}\nScadenza pagamento: {due}\n"
            "Modalità: bonifico bancario su IBAN IT60X0542811101000000123456.\n")


def _para(text: str) -> dict[str, str]:
    return {"type": "paragraph", "text": text}


_CLAUSES = [
    ("Oggetto", "Il Fornitore si obbliga a consegnare al Committente i componenti elettrici descritti nell'Allegato A, "
                "secondo il calendario dell'Allegato B."),
    ("Durata", "Il contratto ha durata di ventiquattro mesi dalla sottoscrizione e non si rinnova tacitamente."),
    ("Prezzo", "Il corrispettivo complessivo è di euro 240.000,00 oltre IVA, fatturato per ogni consegna."),
    ("Pagamenti", "Le fatture sono pagate a sessanta giorni data fattura fine mese con bonifico bancario."),
    ("Consegna", "La consegna avviene franco stabilimento del Committente a Bergamo, nei giorni lavorativi."),
    ("Collaudo", "Il Committente verifica i componenti entro otto giorni dalla consegna e ne dà conto per iscritto."),
    ("Garanzia", "Il Fornitore garantisce i componenti per ventiquattro mesi dalla consegna."),
    ("Riservatezza", "Le parti mantengono riservate le informazioni tecniche ricevute per l'esecuzione del contratto."),
    ("Assicurazione", "Il Fornitore mantiene una polizza di responsabilità civile con massimale di euro 2.000.000,00."),
    ("Subfornitura", "Il Fornitore non può affidare a terzi la produzione senza il consenso scritto del Committente."),
]
_FILLER = (" Ogni comunicazione relativa al presente articolo è fatta per iscritto a mezzo PEC agli indirizzi "
           "indicati in epigrafe; eventuali modifiche richiedono la forma scritta a pena di nullità e non comportano "
           "novazione delle obbligazioni già sorte. Le parti si danno atto di avere negoziato il presente articolo.")


def _long_contract() -> str:
    """A supply contract of some 45,000 characters, the delay penalty in art. 17 and nowhere else."""
    articles = []
    for n in range(1, 41):
        title, text = _CLAUSES[(n - 1) % len(_CLAUSES)]
        if n == 17:
            title, text = ("Penale per ritardo", "Per ogni giorno lavorativo di ritardo nella consegna rispetto al "
                           "calendario dell'Allegato B, il Fornitore corrisponde una penale pari allo 0,3% del "
                           "corrispettivo della consegna in ritardo, fino a un massimo del 10% del corrispettivo "
                           "complessivo, salvo il risarcimento del maggior danno.")
        articles.append(f"Art. {n} - {title}\n{text}{_FILLER * 2}")
    return ("CONTRATTO DI FORNITURA\ntra Omega Componenti S.p.A. (il Fornitore) e Sigma Automazione S.r.l. "
            "(il Committente), sottoscritto a Milano il 10/03/2025.\n\n" + "\n\n".join(articles))


DIFFIDA = {"metadata": {"title": "Diffida Delta Impianti contro Nord Service"}, "pages": [{"title": "Diffida", "blocks": [
    _para("Spett.le Nord Service S.r.l., via Manzoni 4, 24121 Bergamo"),
    _para("Oggetto: diffida e messa in mora"),
    _para("Scrivo in nome e per conto di Delta Impianti S.r.l. in relazione alla fattura n. 2025/301 del 12/05/2025, "
          "rimasta insoluta alla scadenza del 30/06/2025, per un importo complessivo di euro 4.300,00."),
    _para("Vi invito e diffido a versare la somma di euro 4.300,00 entro e non oltre 15 giorni dal ricevimento della "
          "presente, con avvertimento che in difetto agirò in giudizio per il recupero del credito."),
    _para("Avv. Laura Bianchi")]}]}

INVOICE_131 = _invoice("2024/131", "02/10/2024", "Gamma Costruzioni S.r.l.", "Fornitura e posa quadri elettrici",
                       "5.000,00", "1.100,00", "6.100,00", "01/11/2024")
JUDGMENT = (
    "TRIBUNALE ORDINARIO DI MILANO - SEZIONE VII CIVILE\nSentenza n. 4521/2025 pubblicata il 18/06/2025, "
    "R.G. n. 22871/2023\nIl Giudice dott.ssa Paola Ferri, nella causa promossa da Alfa Logistica S.r.l. (avv. "
    "Marco Neri) contro Beta Trasporti S.p.A. (avv. Sara Gialli),\n\nSVOLGIMENTO DEL PROCESSO\nAlfa Logistica "
    "ha convenuto Beta Trasporti chiedendo il pagamento di euro 38.500,00 per servizi di deposito resi tra "
    "gennaio e giugno 2023 e rimasti insoluti. Beta Trasporti si è costituita eccependo che parte delle merci "
    "era stata danneggiata durante il deposito e chiedendo, in via riconvenzionale, euro 12.000,00 di danni.\n\n"
    "MOTIVI DELLA DECISIONE\nLe fatture, le bolle di consegna firmate e la corrispondenza dimostrano che i "
    "servizi sono stati resi. La convenuta non ha provato né il danneggiamento né il nesso con il deposito: il "
    "verbale del 14/07/2023 è unilaterale e successivo alla riconsegna senza riserve. La domanda riconvenzionale "
    "è quindi respinta. Sugli importi dovuti decorrono gli interessi moratori ai sensi del d.lgs. 231/2002 "
    "dalle singole scadenze.\n\nP.Q.M.\nIl Tribunale condanna Beta Trasporti S.p.A. a pagare ad Alfa Logistica "
    "S.r.l. euro 38.500,00 oltre interessi moratori dalle scadenze al saldo; rigetta la domanda "
    "riconvenzionale; condanna la convenuta alle spese di lite, liquidate in euro 6.200,00 per compensi, oltre "
    "spese generali, IVA e CPA.\nMilano, 18/06/2025")
SUMMONS = (
    "TRIBUNALE DI BERGAMO\nATTO DI CITAZIONE\nPer Kappa Arredi S.r.l. (avv. Luca Moro), attrice,\ncontro "
    "Lambda Legnami S.p.A., convenuta.\n\nFATTO\n1. Con ordine del 05/02/2024 Kappa Arredi acquistava da "
    "Lambda Legnami 400 metri cubi di pannelli in rovere per euro 96.000,00, consegnati il 20/03/2024.\n"
    "2. Il 02/05/2024 Kappa Arredi rilevava la deformazione di gran parte dei pannelli, dovuta a un "
    "essiccamento insufficiente, e la contestava con PEC del 10/05/2024.\n3. I mobili realizzati con quei "
    "pannelli sono stati restituiti da tre clienti dell'attrice.\n\nDIRITTO\nI. Vizi della cosa venduta: "
    "i pannelli erano inidonei all'uso cui erano destinati; spetta la garanzia ai sensi dell'art. 1490 c.c. "
    "e la riduzione del prezzo o la risoluzione ai sensi dell'art. 1492 c.c.\nII. La denuncia è "
    "tempestiva, perché i vizi erano occulti e sono stati scoperti solo con la lavorazione.\nIII. "
    "Risarcimento del danno ai sensi dell'art. 1494 c.c.: il venditore non ha provato di avere ignorato "
    "senza colpa i vizi; il danno comprende le restituzioni dei clienti e la perdita di commesse, per "
    "complessivi euro 120.000,00.\n\nCONCLUSIONI\nVoglia il Tribunale dichiarare risolto il contratto, "
    "condannare la convenuta alla restituzione di euro 96.000,00 e al risarcimento di euro 120.000,00, con "
    "vittoria di spese.\nCita Lambda Legnami a comparire all'udienza del 15/04/2026, invitandola a "
    "costituirsi nel termine di settanta giorni prima dell'udienza.\nBergamo, 12/11/2025")
STATEMENT = (
    "ESTRATTO CONTO CLIENTE al 30/09/2025\nCliente: Rho Servizi S.r.l.\n\nFattura 2025/009 del 15/01/2025 - "
    "euro 2.100,00 - PAGATA il 14/02/2025\nFattura 2025/014 del 31/01/2025 - euro 1.220,00 - NON PAGATA\n"
    "Fattura 2025/022 del 28/02/2025 - euro 3.050,00 - NON PAGATA\nFattura 2025/027 del 31/03/2025 - euro "
    "975,00 - PAGATA il 30/04/2025\nFattura 2025/031 del 30/04/2025 - euro 860,00 - NON PAGATA\n")
SERVED = (
    "RELATA DI NOTIFICA\nIo sottoscritto Ufficiale Giudiziario ho notificato il decreto ingiuntivo n. "
    "1180/2026 e il ricorso a Ypsilon Bar S.n.c., in Monza, via Italia 8, mediante consegna a mani del "
    "legale rappresentante, il giorno 25/03/2026.")
SERVICES = (
    "CONTRATTO DI SERVIZI INFORMATICI\ntra Phi Software S.r.l. (il Fornitore) e Chi Studi S.r.l. (il Cliente), "
    "Milano, 01/01/2025.\nArt. 1 - Oggetto: gestione dei server e assistenza tecnica.\nArt. 2 - Durata: 36 mesi "
    "dal 01/01/2025.\nArt. 5 - Canone: euro 1.800,00 mensili oltre IVA.\nArt. 9 - Recesso: ciascuna parte può "
    "recedere con preavviso di 90 giorni da comunicare a mezzo PEC. Se il Cliente recede prima del 31/12/2026 "
    "è dovuto al Fornitore un corrispettivo pari a tre canoni mensili.\nArt. 12 - Foro: per ogni controversia "
    "è competente il Foro di Milano.")

CASES = (
    Case("domanda_importo", "Qual è l'importo totale della fattura 2024/131, IVA compresa?", {
        "fattura_2024_118.txt": _invoice("2024/118", "04/09/2024", "Gamma Costruzioni S.r.l.",
                                         "Manutenzione impianto elettrico", "3.500,00", "770,00", "4.270,00",
                                         "04/10/2024"),
        "fattura_2024_131.txt": INVOICE_131},
        expect=(r"6\.100,00",)),
    Case("domanda_contratto_lungo", "Che penale prevede il contratto di fornitura se la consegna arriva in ritardo?",
         {"contratto_fornitura.txt": _long_contract()}, expect=(r"0,3\s?%", r"10\s?%")),
    Case("riassunto_sentenza", "Mi riassumi la sentenza?", {"sentenza_4521_2025.txt": JUDGMENT},
         expect=(r"38\.500", r"6\.200", r"Beta")),
    Case("analisi_citazione", "Analizza l'atto di citazione che ci hanno notificato: domande, motivi e punti deboli.",
         {"atto_citazione.txt": SUMMONS}, expect=(r"1490", r"120\.000", r"15/04/2026|15 aprile 2026"), work=2),
    Case("estrazione_fatture", "Fammi una tabella delle fatture non pagate, con il totale.",
         {"estratto_conto.txt": STATEMENT}, expect=(r"2025/014", r"2025/022", r"2025/031", r"5\.130,00")),
    Case("verifica_notifica", "Il decreto ingiuntivo è stato notificato nei termini?", {
        "decreto_ingiuntivo.txt": (
            "TRIBUNALE DI MONZA\nDecreto ingiuntivo n. 1180/2026, R.G. 3304/2026\nIl Giudice, letto il ricorso di "
            "Tau Forniture S.r.l., ingiunge a Ypsilon Bar S.n.c. di pagare euro 14.900,00 oltre interessi e spese "
            "entro quaranta giorni dalla notifica, avvertendo che nello stesso termine può essere proposta "
            "opposizione.\nMonza, 12/01/2026. Depositato in cancelleria il 14/01/2026."),
        "relata_notifica.txt": SERVED},
        expect=(r"644", r"(?i)72 giorni|13/03/2026|oltre il termine|fuori termine|inefficac"),
        wrong=(r"(?i)termine (?:è stato )?rispettato", r"(?i)esito\W+s[iì]\b")),
    Case("diffida_fatture", "Prepara una diffida a Gamma Costruzioni per le due fatture allegate, con un termine di 15 "
                            "giorni.", {
        "fattura_2025_201.txt": _invoice("2025/201", "10/03/2025", "Gamma Costruzioni S.r.l., via Roma 1, Brescia",
                                         "Revisione cabina elettrica", "2.000,00", "440,00", "2.440,00", "09/04/2025"),
        "fattura_2025_219.txt": _invoice("2025/219", "28/03/2025", "Gamma Costruzioni S.r.l., via Roma 1, Brescia",
                                         "Sostituzione gruppo di continuità", "3.000,00", "660,00", "3.660,00",
                                         "27/04/2025")},
        expect=(r"Gamma Costruzioni", r"6\.100,00", r"15|quindici"), work=2, writes=True),
    Case("parere_recesso", "Scrivimi un parere breve sulla possibilità per il nostro cliente di recedere subito dal "
                           "contratto di servizi.", {"contratto_servizi.txt": SERVICES},
        expect=(r"90 giorni|novanta giorni", r"tre canoni|3 canoni|5\.400", r"PEC"), work=2, writes=True),
    Case("correzione_diffida", "Nella diffida l'importo è sbagliato: è 4.800,00 euro. E il termine è di 10 giorni, "
                               "non 15.", document=DIFFIDA,
         expect=(r"4\.800,00", r"\b10\b|dieci"), forbid=(r"4\.300,00", r"\b15 giorni|quindici giorni")),
    Case("confronto_versioni", "Che differenze ci sono tra le due versioni del contratto?", {
        "contratto_v1.txt": ("CONTRATTO DI MANUTENZIONE - versione del 03/03/2025\nArt. 1 Oggetto: manutenzione "
                             "degli ascensori dello stabile di via Dante 9, Pavia.\nArt. 2 Corrispettivo: euro "
                             "24.000,00 annui.\nArt. 3 Durata: 24 mesi.\nArt. 4 Interventi urgenti entro 4 ore.\n"
                             "Art. 5 Foro competente: Milano."),
        "contratto_v2.txt": ("CONTRATTO DI MANUTENZIONE - versione del 21/03/2025\nArt. 1 Oggetto: manutenzione "
                             "degli ascensori dello stabile di via Dante 9, Pavia.\nArt. 2 Corrispettivo: euro "
                             "27.600,00 annui.\nArt. 3 Durata: 36 mesi.\nArt. 4 Interventi urgenti entro 4 ore.\n"
                             "Art. 5 Foro competente: Bergamo.")},
        expect=(r"24\.000", r"27\.600", r"36 mesi", r"Bergamo")),
    Case("cronologia", "Ricostruiscimi la cronologia dei fatti dai documenti.", {
        "contratto_appalto.txt": "CONTRATTO DI APPALTO sottoscritto il 10/01/2025 tra Psi Edilizia S.r.l. e il "
                                 "Condominio Aurora per il rifacimento delle facciate, fine lavori prevista il "
                                 "30/05/2025.",
        "lettera_contestazione.txt": "Milano, 03/07/2025. Il Condominio Aurora contesta a Psi Edilizia il ritardo: "
                                     "i lavori non sono terminati alla data prevista.",
        "verbale_sopralluogo.txt": "VERBALE DI SOPRALLUOGO del 17/06/2025: il direttore dei lavori rileva "
                                   "distacchi di intonaco sulla facciata nord.",
        "diffida_condominio.txt": "Il 09/09/2025 il Condominio Aurora diffida Psi Edilizia a ultimare i lavori "
                                  "entro trenta giorni."},
        expect=(r"10/01/2025|10 gennaio 2025", r"17/06/2025|17 giugno 2025", r"03/07/2025|3 luglio 2025",
                r"09/09/2025|9 settembre 2025")),
    Case("quesito_opposizione", "Entro quanto tempo si propone opposizione a un decreto ingiuntivo?",
         expect=(r"40 giorni|quaranta giorni", r"641")),
    Case("saluto", "Grazie, perfetto così!", work=0),
    # Several things at once, none of which needs another (rfc/115 §4).
    Case("tre_domande", "Mi servono tre cose: l'importo totale della fattura 2024/131, in che data è stato notificato "
                        "il decreto ingiuntivo e con quanto preavviso si può recedere dal contratto di servizi.",
         {"fattura_2024_131.txt": INVOICE_131, "relata_notifica.txt": SERVED, "contratto_servizi.txt": SERVICES},
         expect=(r"6\.100,00", r"25/03/2026|25 marzo 2026", r"90 giorni|novanta giorni"), work=3),
    Case("sentenza_e_fatture", "Riassumimi la sentenza e fammi la tabella delle fatture non pagate dell'estratto "
                               "conto, con il totale.",
         {"sentenza_4521_2025.txt": JUDGMENT, "estratto_conto.txt": STATEMENT},
         expect=(r"38\.500", r"2025/014", r"2025/022", r"2025/031", r"5\.130,00"), work=2),
    Case("citazione_due_cose", "Dell'atto di citazione mi servono due cose distinte: l'elenco delle domande con i loro "
                               "importi, e a parte i fatti in ordine di data.", {"atto_citazione.txt": SUMMONS},
         expect=(r"96\.000", r"120\.000", r"05/02/2024|5 febbraio 2024", r"10/05/2024|10 maggio 2024"), work=2),
    Case("analisi_e_riassunto", "Due cose distinte: analizza l'atto di citazione che ci hanno notificato (domande, "
                                "motivi e punti deboli) e riassumimi la sentenza.",
         {"atto_citazione.txt": SUMMONS, "sentenza_4521_2025.txt": JUDGMENT},
         expect=(r"1490", r"120\.000", r"38\.500", r"6\.200"), work=3),
)


@dataclass
class _Turn:
    """What one turn leaves outside its own events, kept apart from the turns that run beside it."""
    records: list[logging.LogRecord] = field(default_factory=list)
    refusals: list[str] = field(default_factory=list)
    calls: list[dict[str, Any]] = field(default_factory=list)


# The turn a log line, a refusal or a call of the 9B belongs to: every task a turn starts inherits it.
_TURN: contextvars.ContextVar[_Turn | None] = contextvars.ContextVar("turn", default=None)


async def run_case(case: Case, manager: Any, conductor: Any, out: Path) -> dict[str, Any]:
    from daylex_server.agent.catalog import BY_NAME
    from daylex_server.client import Reply
    from daylex_server.docsim import DocSim
    from evals import harness

    session = f"bench-{case.name}-{secrets.token_hex(4)}"
    for added, (name, text) in enumerate(case.files.items()):
        manager.store.add(session, name, "text/plain", text.encode(), added=added)
    sim = DocSim(case.document)
    # The document as the app sends it: a copy, which the edits the editor applies after do not reach.
    request = {"sessionId": session, "prompt": case.prompt, "document": copy.deepcopy(sim.doc),
               "currentPage": 1 if sim.doc else None, "history": [], "attachments": [], "exportFormats": ["docx"]}
    _TURN.set(log := _Turn())
    text, values, plans, errors, calls = [], {}, [], [], []
    started = time.monotonic()
    async with aclosing(conductor.turn(request, "")) as stream:
        async for event in stream:
            kind = event["type"]
            if kind == "text":
                text.append(event["text"])
            elif kind == "variables":
                values |= event["values"]
            elif kind == "plan":
                plans.append(event["items"])
            elif kind == "error":
                errors.append(event["message"])
            elif kind == "tool_call":
                name, args = event["name"], event["arguments"]
                calls.append(name)
                if name == "nuovo_documento":
                    sim.execute("create_document", {"title": "Senza titolo", "pages": [
                        {"title": "Pagina 1", "blocks": [_para("Bozza.")]}]})
                    result = {"ok": True}
                else:
                    result = {"ok": True} if name in BY_NAME else sim.execute(name, args)
                manager.submit_tool_result(session, event["id"], result)
    seconds = round(time.monotonic() - started, 1)
    reply = Reply(text="".join(text), variables=values)
    ended = next((m[1] for r in log.records if (m := re.search(r"tools=(\S*)", r.getMessage()))), "")
    tools = [t for t in ended.split(",") if t]  # Claude's calls in order, as the conductor logs the turn
    refused = list(log.refusals) or [m[1] for r in log.records if (m := re.search(r"refused (\S+: .*)", r.getMessage()))]
    nine_b = [entry for line in _lines(Path(manager.settings.run_log))
              if (entry := json.loads(line)).get("session") == session]
    # The tasks Claude sent: its calls, a refused one too, or the 9B's runs where one call carried several.
    work = max(sum(t in WORK_TOOLS for t in tools), len(nine_b))
    document = harness.render(sim)
    seen = reply.answer + "\n" + document  # what the lawyer reads: the reply, then the editor
    checks = {**{f"expect {p}": bool(re.search(p, seen)) for p in case.expect},
              **{f"forbid {p}": not re.search(p, document) for p in case.forbid},
              **{f"wrong {p}": not re.search(p, seen) for p in case.wrong},
              **({"document written": bool(sim.doc)} if case.writes else {}),
              "no error": not errors,
              f"tasks <= {case.work}": work <= case.work}
    record = {"case": case.name, "prompt": case.prompt, "seconds": seconds, "claudeTools": tools,
              "work": work, "refused": refused, "appCalls": calls, "plans": plans[-1:],
              "reply": reply.text, "answer": reply.answer, "values": values, "errors": errors,
              "document": sim.doc, "checks": checks, "passed": all(checks.values()),
              "nineB": [_run_metrics(r) for r in nine_b]}
    harness.write_json(out / f"{case.name}.json", record)
    harness.write_json(out / f"{case.name}.9b.json", log.calls)
    return record


def _lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines() if path.exists() else []


def _run_metrics(entry: dict[str, Any]) -> dict[str, Any]:
    """A 9B run as RUN_LOG keeps it, its calls counted (runstate.RunMetrics.entry)."""
    return {k: v for k, v in entry.items() if k != "calls"} | {"calls": len(entry.get("calls") or [])}


def _recorded(client: type) -> type:
    """The model client, each call kept: what the 9B read, the checks' notes among it, and what it answered."""

    class Recorded(client):  # type: ignore[misc, valid-type]
        async def stream(self, messages: list[dict[str, Any]], *args: Any, **kwargs: Any) -> AsyncIterator[Any]:
            call: dict[str, Any] = {"messages": [{"role": m.get("role"), "content": m.get("content")}
                                                 for m in messages[1:]]}
            if turn := _TURN.get():
                turn.calls.append(call)
            async for event in super().stream(messages, *args, **kwargs):
                if hasattr(event, "tool_calls"):
                    call["text"] = event.text
                    call["toolCalls"] = [[c.name, c.arguments] for c in event.tool_calls]
                yield event

    return Recorded


class _Records(logging.Handler):
    def emit(self, record: logging.LogRecord) -> None:
        if turn := _TURN.get():
            turn.records.append(record)

    def keep_refusals(self) -> None:
        """Every task the conductor sends back to Claude, whole: its log keeps only the first words, which do not say
        what Claude wrote, and here every case is synthetic. A tree without `admitted` keeps none."""
        from daylex_server.agent import conductor

        if (inner := getattr(conductor, "admitted", None)) is None:
            return

        def admitted(*args: Any, **kwargs: Any) -> Any:
            result = inner(*args, **kwargs)
            if isinstance(result, str) and (turn := _TURN.get()):
                turn.refusals.append(result)
            return result

        conductor.admitted = admitted


async def bench(args: argparse.Namespace) -> int:
    from daylex_server.agent.conductor import Conductor
    from daylex_server.agent.runs import RunManager
    from daylex_server.casefile.fascicolo import Store
    from daylex_server.kit.config import Settings, read_env_file
    from daylex_server.kit.llm import LlmClient, model_server_props
    from daylex_server.legal.library import Library
    from evals import harness

    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)
    env: dict[str, str] = {}
    for name in ("common.env", "api.env"):
        env |= read_env_file(Path(args.deploy) / name)
    env |= {"API_TOKEN": secrets.token_hex(24), "RUN_LOG": str(out / "runs.jsonl"), "FASCICOLI_DIR": str(out / "f"),
            "ACCESS_KEYS": str(out / "keys.tsv"), "PLANNER_PROVIDER": "claude", "PLANNER_SOCKET": args.socket,
            "PLANNER_OWNER_DEVICE": "all-authenticated", "WEB_SEARCH_PROVIDER": "off", "CAPTURE_PROMPTS": "off",
            "OPERATIONS_DB": ""}
    os.environ.update(env)
    base = Settings.from_env(env)
    settings = base.with_model_server(await model_server_props(base.llm_url))
    model = _recorded(LlmClient)(settings)
    manager = RunManager(settings, model, Library(settings.legal_db),
                         Store(settings.fascicoli_dir, settings.fascicolo_ttl_days))
    log = _Records()
    log.keep_refusals()
    logging.getLogger("daylex_server.agent.conductor").addHandler(log)
    logging.getLogger("daylex_server.agent.conductor").setLevel(logging.INFO)
    chosen = [c for c in CASES if not args.cases or c.name in args.cases.split(",")]
    users = asyncio.Semaphore(args.users)

    async def one(case: Case) -> dict[str, Any]:
        async with users:
            try:
                record = await run_case(case, manager, Conductor(manager), out)
            except Exception as error:  # noqa: BLE001 - one case that breaks must not hide the others
                record = {"case": case.name, "passed": False, "errors": [f"{type(error).__name__}: {error}"]}
        failed = [name for name, ok in (record.get("checks") or {}).items() if not ok]
        print(f"{case.name}: {'ok' if record['passed'] else 'FAIL'} {record.get('seconds')} s, "
              f"Claude {record.get('claudeTools')}, 9B runs {len(record.get('nineB') or [])}"
              + "".join(f", refused {r}" for r in record.get("refused") or ())
              + (f", failed {failed}" if failed else ""), flush=True)
        return record

    started = time.monotonic()
    records = await asyncio.gather(*(one(case) for case in chosen))
    # `seconds` is what the lawyers waited, turn by turn; `wallSeconds` how long the bench took with `users` at once.
    summary = {"cases": len(records), "passed": sum(r["passed"] for r in records), "users": args.users,
               "wallSeconds": round(time.monotonic() - started, 1),
               "seconds": round(sum(r.get("seconds") or 0 for r in records), 1),
               "work": sum(r.get("work") or 0 for r in records),
               "nineBSteps": sum(m.get("steps") or 0 for r in records for m in r.get("nineB") or [])}
    harness.write_json(out / "summary.json", summary)
    print(json.dumps(summary), flush=True)
    return 0


class _Planner(socketserver.BaseRequestHandler):
    """One turn: the worker, as the socket unit starts it, its standard input and output the connection."""

    def handle(self) -> None:
        subprocess.run([sys.executable, "-m", "daylex_server.agent.planner_worker"], stdin=self.request.fileno(),
                       stdout=self.request.fileno(), timeout=1300, check=False)


def planner(args: argparse.Namespace) -> int:
    """The planner socket of the bench: the production unit's role, for this tree, on a socket of the run's own."""
    with socketserver.ThreadingUnixStreamServer(args.socket, _Planner) as server:
        os.chmod(args.socket, 0o666)
        server.serve_forever()
    return 0


def main() -> int:
    p = argparse.ArgumentParser(description="rfc/115: the whole turn on synthetic cases, against one tree.")
    commands = p.add_subparsers(dest="command", required=True)
    run = commands.add_parser("run")
    run.add_argument("--deploy", required=True)
    run.add_argument("--socket", required=True)
    run.add_argument("--out", required=True)
    run.add_argument("--cases", default="")
    run.add_argument("--users", type=int, default=1, help="turns at a time")
    serve = commands.add_parser("planner")
    serve.add_argument("--socket", required=True)
    args = p.parse_args()
    return asyncio.run(bench(args)) if args.command == "run" else planner(args)


if __name__ == "__main__":
    sys.exit(main())
