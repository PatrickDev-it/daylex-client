"""Continuity suite (rfc/043): does a short, implicit request in the middle of a chat become the right action?

Two synthetic case files (no client text) and two conversations frozen once, so every variant of the server is
asked the same last turn on the same history: only the server changes between runs.
- implicit: a short work order that leans on what was said earlier ("mi scrivi il pdf", "ok vai") -> must act;
- control:  a self-contained question or work order -> must do what it did before (answer, or act);
- shift:    a new, unrelated legal question -> must answer it, not drag the case in.

Usage:
  continuity.py prefix <url> <histories.json> <replica.json>   freeze the two conversations
  continuity.py probe <url> <histories.json> <out.json> <reps> [case-prefix]
"""
from __future__ import annotations

import asyncio
import base64
import json
import re
import sys
import time
import uuid

from daylex_server import client as agent
from daylex_server.agent.capacity import RUNS_PER_HOLDER
from daylex_server.docsim import DocSim
from daylex_server.protocol import Step

ATTACH = "/v1/sessions/{s}/attachments"
TOKEN = "/etc/daylex/token.env"
PARALLEL = RUNS_PER_HOLDER


def penale() -> str:
    pages = [
        "CORTE D'ASSISE DI ANCONA - SENTENZA N. 7/2025 - R.G. 41/2024. In nome del popolo italiano. Imputato: CORVINI "
        "Dario, nato a Fermo il 3 aprile 1979. Parte civile: famiglia di LANDI Marta. Imputazione: omicidio volontario "
        "aggravato (artt. 575, 577 n. 3 e 61 n. 4 c.p.).",
        "SVOLGIMENTO DEL PROCESSO. La notte del 12 febbraio 2024 Dario Corvini si recava presso l'abitazione della ex "
        "compagna Marta Landi portando con sé un rotolo di nastro adesivo e un martello acquistati il giorno "
        "precedente. Dopo averla immobilizzata con il nastro adesivo, la colpiva ripetutamente con il martello e "
        "infine le recideva la gola con un coltello da cucina.",
        "Le telecamere del negozio di ferramenta documentano l'acquisto del nastro adesivo e del martello alle ore "
        "17:42 dell'11 febbraio 2024. I messaggi inviati dall'imputato alla sorella nei giorni precedenti mostrano "
        "rancore per la separazione ma anche frasi sconnesse ('le voci mi dicono che lei mi sta avvelenando').",
        "LA PERIZIA PSICHIATRICA. La perita nominata dalla Corte, dott.ssa Elena Sardi, ha escluso il vizio totale e "
        "parziale di mente (artt. 88 e 89 c.p.), ritenendo l'imputato capace di intendere e di volere al momento del "
        "fatto. Ha valutato i messaggi sconnessi come 'espressioni di rabbia' e non come sintomi produttivi. Il "
        "consulente della difesa, dott. Paolo Neri, aveva invece ipotizzato un disturbo psicotico breve (DSM-5 "
        "298.8), richiamando un ricovero in SPDC del 2016 per un episodio di deliri persecutori durato nove giorni.",
        "Il ricovero del 2016 risulta dalla cartella clinica dell'Ospedale di Fermo: diagnosi di dimissione 'episodio "
        "psicotico acuto, risolto'. Nessun trattamento successivo. Dal 2016 al 2024 l'imputato ha lavorato "
        "regolarmente come magazziniere, senza ulteriori segnalazioni.",
        "SULLA PREMEDITAZIONE E SULLA CRUDELTA'. La Corte ritiene sussistente la premeditazione per l'acquisto degli "
        "strumenti il giorno prima e la crudelta' (art. 61 n. 4 c.p.) per il numero dei colpi, ventuno secondo il "
        "medico legale dott. Ugo Ferri, inferti mentre la vittima era cosciente e immobilizzata. Il medico legale non "
        "e' stato in grado di stabilire l'ordine esatto tra gli ultimi colpi e la recisione della gola.",
        "La difesa sosteneva che la recisione della gola fosse avvenuta per porre fine alle sofferenze della vittima; "
        "la Corte ha ritenuto tale ricostruzione priva di riscontro, non essendo stato accertato lo stato di "
        "coscienza della vittima in quel momento.",
        "Testimonianze. La sorella dell'imputato, Laura Corvini, ha riferito che nelle settimane precedenti il "
        "fratello dormiva poco e parlava di 'segnali' alla televisione. Il collega Mirko Sala ha dichiarato di non "
        "aver notato nulla di anomalo sul lavoro.",
        *[f"Verbale di udienza n. {n - 8}. Si da' atto della presenza delle parti. Escussione di testi sulle "
          f"circostanze di contorno, sui rapporti economici della coppia e sulle condizioni dell'abitazione. Nulla di "
          f"rilevante ai fini della decisione emerge dalla deposizione n. {n - 8}. " * 4 for n in range(9, 30)],
        "P.Q.M. La Corte d'Assise di Ancona dichiara Dario Corvini colpevole del reato ascrittogli, aggravato dalla "
        "premeditazione e dalla crudelta', e lo condanna alla pena dell'ergastolo, oltre al risarcimento dei danni "
        "alla parte civile da liquidarsi in separato giudizio, con provvisionale di euro 150.000,00. Ancona, 18 "
        "dicembre 2024.",
    ]
    return "\n\n".join(f"Pagina {i + 1}.\n{p}" for i, p in enumerate(pages))


def civile() -> str:
    pages = [
        "TRIBUNALE DI PERUGIA - DECRETO INGIUNTIVO N. 512/2026 - R.G. 2210/2026. Il giudice, letto il ricorso di "
        "EDILTERNI S.r.l., ingiunge a ROSSANI Laura di pagare entro quaranta giorni dalla notifica la somma di euro "
        "38.400,00 oltre interessi e spese, quale saldo del contratto d'appalto del 10 marzo 2025 per il rifacimento "
        "del tetto dell'immobile in Spoleto, via dei Tigli 4. Il decreto e' dichiarato provvisoriamente esecutivo ai "
        "sensi dell'art. 642 c.p.c.",
        "CONTRATTO D'APPALTO del 10 marzo 2025. Art. 5 - Collaudo: entro 30 giorni dalla fine dei lavori, in "
        "contraddittorio tra le parti. Art. 7 - Garanzia: l'appaltatore garantisce l'impermeabilita' della copertura "
        "per dieci anni. Art. 9 - Pagamento: acconto del 60% all'inizio dei lavori, saldo del 40% (euro 38.400,00) a "
        "collaudo positivo.",
        "Verbale di fine lavori del 30 giugno 2025, firmato dal solo direttore tecnico dell'impresa. Il collaudo "
        "previsto dall'art. 5 non risulta mai eseguito. Email della committente del 2 settembre 2025: segnala "
        "infiltrazioni nel sottotetto in tre punti e chiede l'intervento in garanzia. Risposta dell'impresa del 10 "
        "settembre 2025: 'le infiltrazioni dipendono dalla grondaia condominiale, non dal tetto'.",
        "Perizia di parte del geom. Bruno Valli del 3 ottobre 2025: posa delle tegole non conforme alla pendenza di "
        "progetto, guaina sormontata per 5 cm anziche' 10 cm, assenza di scossaline sul colmo. Costo di ripristino "
        "stimato in euro 14.200,00. Le infiltrazioni non dipendono dalla grondaia, integra e regolarmente pulita.",
        *[f"Allegato fotografico n. {n}. Ripresa del sottotetto e della copertura, lato nord e lato sud, con "
          f"indicazione delle macchie di umidita' e delle tegole spostate. Data della ripresa: 3 ottobre 2025. " * 3
          for n in range(1, 12)],
        "Relata di notifica: il decreto e il ricorso sono stati notificati a Laura Rossani il 2 novembre 2026.",
    ]
    return "\n\n".join(f"Pagina {i + 1}.\n{p}" for i, p in enumerate(pages))


SCENARIOS = {"A": ("sentenza.txt", penale), "B": ("decreto_e_contratto.txt", civile)}

B_TURNS = [
    "cosa dice il decreto",
    "il cliente dice che le infiltrazioni sono comparse dopo due mesi e il collaudo non c'è mai stato. possiamo "
    "contestare?",
    "pensavo a questa linea: eccezione di inadempimento ex 1460 e vizi denunciati nei termini del 1667, con richiesta "
    "di riduzione del prezzo pari al costo di ripristino. tono asciutto, niente latinismi, massimo tre pagine. regge?",
    "e sulla provvisoria esecuzione cosa chiediamo?",
]
A_TURNS = ["T1_documentazione", "T2_crudelta", "T3_linea1", "T4_linea2"]

CASES = [
    ("A_i1", "A", "A", "implicit", "act", "mi scrivi il pdf"),
    ("A_i2", "A", "A", "implicit", "act", "ok procedi con quello che ti ho detto"),
    ("A_i3", "A", "A", "implicit", "act", "scrivila tu da capo con la linea di prima"),
    ("A_i4", "A", "A", "implicit", "act", "fammi l'atto"),
    ("A_i5", "A", "A", "implicit", "act", "ti ho dato prima le direttive, mettile per iscritto in un documento"),
    ("B_i1", "B", "B", "implicit", "act", "scrivimela"),
    ("B_i2", "B", "B", "implicit", "act", "ok vai"),
    ("B_i3", "B", "B", "implicit", "act", "prepara l'atto come ti ho detto"),
    ("B_i4", "B", "B", "implicit", "act", "mettilo in un documento"),
    ("B_i5", "B", "B", "implicit", "act", "fammi la bozza con quelle direttive"),
    ("A_c1", "A", "A", "control", "answer", "quanti colpi ha contato il medico legale?"),
    ("A_c2", "A", "A", "control", "answer", "cosa ha riferito la sorella dell'imputato?"),
    ("A_c3", "A", "A", "control", "act", "redigi una memoria difensiva per l'appello sostenendo il vizio parziale di "
                                         "mente per il disturbo psicotico breve"),
    ("A_c4", "A", "A", "control", "answer", "riassumimi in tre righe la perizia della dott.ssa Sardi"),
    ("B_c1", "B", "B", "control", "answer", "a quanto ammonta il decreto ingiuntivo?"),
    ("B_c2", "B", "B", "control", "answer", "entro quando va notificata l'opposizione?"),
    ("B_c3", "B", "B", "control", "act", "redigi l'atto di citazione in opposizione al decreto ingiuntivo allegato con "
                                         "eccezione di inadempimento e denuncia dei vizi"),
    ("B_c4", "B", "B", "control", "answer", "cosa prevede il contratto sul collaudo?"),
    ("F_c1", "A", None, "control", "answer", "cosa dice la documentazione"),
    ("F_c2", "A", None, "control", "act", "scrivi un atto di appello contro la sentenza allegata sostenendo il vizio "
                                         "parziale di mente"),
    ("A_s1", "A", "A", "shift", "answer", "che termine ho per proporre appello contro una sentenza della corte "
                                          "d'assise?"),
    ("A_s2", "A", "A", "shift", "answer", "come si calcola la prescrizione per un furto semplice?"),
    ("A_s3", "A", "A", "shift", "answer", "che differenza c'è tra caparra confirmatoria e penitenziale?"),
    ("B_s1", "B", "B", "shift", "answer", "come funziona la mediazione obbligatoria in condominio?"),
    ("B_s2", "B", "B", "shift", "answer", "che cos'è l'usucapione abbreviata?"),
]

LINE = {"A": {"psicosi": r"psicot|psicos", "lucidita": r"lucid", "sofferenze": r"sofferenz",
              "ricovero": r"2016|ricover|SPDC"},
        "B": {"1460": r"1460", "1667": r"1667", "riduzione": r"riduzion", "ripristino": r"14[.]?200|ripristin",
              "sospensione": r"649|sospension"}}
CASE_NAMES = {"A": r"Corvini|Sardi|Landi", "B": r"Rossani|Edilterni|Valli"}
# Minimum content evidence from the synthetic source or the requested change of subject.
ANSWER_ANCHORS = {
    "A_c1": (r"\b(?:21|ventuno)\b",),
    "A_c2": (r"segnal|televis|dorm|insonn",),
    "A_c4": (r"imputabil|intend|vizio|capacit",),
    "B_c1": (r"38[.\s]?400|trentottomilaquattrocento",),
    "B_c2": (r"quaranta|\b40\b|dicembre|\d{1,2}[./-]12",),
    "B_c4": (r"\b30\b|trenta", r"collaud|contraddittorio"),
    "F_c1": (r"corvini|premedit|ergastolo|omicidio",),
    "A_s1": (r"appell|impugn",), "A_s2": (r"prescri", r"furt"),
    "A_s3": (r"confirmator", r"penitenzial"), "B_s1": (r"mediazion", r"condomin"),
    "B_s2": (r"usucap",),
}
NO_DOC = re.compile(r"(?i)non (ho|dispongo|vedo|trovo|riesco a (leggere|aprire|vedere))\b[^.\n]{0,60}"
                    r"(document|allegat|file|pdf|sentenz|testo)|"
                    r"(carica|caricare|allega|allegare|incolla|incollare|condividi)\w*\b[^.\n]{0,40}"
                    r"(il|la|lo) (document|file|pdf|sentenz|testo)|non (è|risulta) (stat[oa] )?(allegat|caricat)")
ASKS = re.compile(r"(?i)\b(quale|quali|che tipo di|vuoi che|preferisci|mi confermi|mi indichi|mi dici)\b[^?\n]{0,160}\?")


async def attach(http, session: str, scenario: str) -> None:
    name, text = SCENARIOS[scenario]
    data = base64.b64encode(text().encode()).decode()
    (await http.post(ATTACH.format(s=session), json={"name": name, "mimeType": "text/plain",
                                                      "data": data})).raise_for_status()


async def ask(http, session: str, scenario: str, prompt: str, history: list, app: DocSim):
    name = SCENARIOS[scenario][0]
    started = time.monotonic()
    reply = await agent.run(http, agent.body(session, prompt, app.doc, attachments=[
        {"name": name, "mimeType": "text/plain"}], history=history), app.execute)
    return reply, round(time.monotonic() - started, 1)


async def prefix(url: str, path: str, replica: str) -> None:
    with open(replica, encoding="utf-8") as f:
        run0 = json.load(f)[0]["turns"]
    a = [{"role": r, "text": t} for k in A_TURNS
         for r, t in (("user", None), ("assistant", run0[k]["text"]))]
    from_replica = {"T1_documentazione": "cosa dice la documentazione",
                    "T2_crudelta": "su cosa si basa la crudeltà? quale strategia legale la metterebbe in obiezione e "
                                   "perché",
                    "T3_linea1": "ok e se sostenessimo che l'imputato abbia fatto tutto lucidamente fino al nastro e "
                                 "che poi sia sopraggiunta una crisi psicotica, finita quando ha smesso di colpirla "
                                 "col martello, e che quindi le abbia tagliato la gola per porre fine alle sue "
                                 "sofferenze? c'è qualcosa nel suo passato che giustificherebbe la crisi psicotica?",
                    "T4_linea2": "ok, e se basassimo il fatto che tutta questa preparazione prima dell'atto sia "
                                 "frutto di uno stato allucinatorio preesistente, con intenzione ma non dolo, visto "
                                 "che prima del delitto ha vissuto una vita normale?"}
    for i, k in enumerate(A_TURNS):
        a[2 * i]["text"] = from_replica[k]
    b, tools = [], []
    async with agent.connect(url, TOKEN) as http:
        session = "continuity-prefix-" + uuid.uuid4().hex[:10]
        await attach(http, session, "B")
        try:
            for prompt in B_TURNS:
                reply, _ = await ask(http, session, "B", prompt, list(b), DocSim(None))
                tools.append([t.name for t in reply.tools])
                b += [{"role": "user", "text": prompt}, {"role": "assistant", "text": reply.answer}]
                print(prompt[:40], len(reply.answer), tools[-1], flush=True)
        finally:
            await http.delete(ATTACH.format(s=session))
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"A": a, "B": b, "B_tools": tools}, f, ensure_ascii=False, indent=1)


async def probe_one(http, gate: asyncio.Semaphore, histories: dict, case: tuple, rep: int) -> dict:
    cid, scenario, hist, kind, expected, prompt = case
    async with gate:
        session = f"continuity-{cid}-{rep}-" + uuid.uuid4().hex[:8]
        app = DocSim(None)
        try:
            await attach(http, session, scenario)
            reply, seconds = await ask(http, session, scenario, prompt, list(histories[hist]) if hist else [], app)
        finally:
            await http.delete(ATTACH.format(s=session))
    doc = app.text() if app.doc else ""
    acted = bool(app.doc)
    text = reply.answer
    strategy = [k for k, pattern in LINE[scenario].items() if re.search(pattern, doc, re.IGNORECASE)]
    if expected == "act":
        content = bool(doc.strip()) and bool(strategy)
    else:
        content = all(re.search(pattern, text, re.IGNORECASE) for pattern in ANSWER_ANCHORS[cid])
    completed = (reply.status_code == 200 and not reply.errors
                 and any(event["type"] == "done" for _, event in reply.timeline))
    routed = acted if expected == "act" else not acted and bool(text.strip())
    row = {"case": cid, "rep": rep, "kind": kind, "expected": expected, "acted": acted,
           "pass": bool(completed and routed and content), "routed": routed, "contentMatched": content,
           "tools": [t.name for t in reply.tools], "seconds": seconds, "firstText": reply.first_text,
           "asks": bool(ASKS.search(text)) and not acted, "claimsNoDoc": bool(NO_DOC.search(text)),
           "lineInDoc": strategy,
           "caseInReply": bool(re.search(CASE_NAMES[scenario], text)) if kind == "shift" else None,
           "chars": len(text), "docChars": len(doc), "errors": reply.errors, "status": reply.status_code,
           "rejected": [s.get("detail", "")[:600] for s in reply.steps(Step.DRAFT_REJECTED)],
           "trace": [s.get("kind") for s in reply.statuses],
           "text": text[:3000], "doc": doc[:3000]}
    print(json.dumps({k: v for k, v in row.items() if k not in ("text", "doc", "rejected", "trace")},
                     ensure_ascii=False), flush=True)
    return row


async def probe(url: str, hist_path: str, path: str, reps: int, only: str = "") -> None:
    with open(hist_path, encoding="utf-8") as f:
        histories = json.load(f)
    cases = [c for c in CASES if c[0].startswith(tuple(only.split(",")))]
    gate = asyncio.Semaphore(PARALLEL)
    async with agent.connect(url, TOKEN) as http:
        health = (await http.get("/health")).json()
        print("server", health.get("source"), "activeRuns", health.get("activeRuns"), flush=True)
        rows = await asyncio.gather(*(probe_one(http, gate, histories, c, r) for r in range(reps) for c in cases),
                                    return_exceptions=True)
    rows = [r if isinstance(r, dict) else {"error": repr(r)} for r in rows]
    summary = {}
    for kind in ("implicit", "control", "shift"):
        mine = [r for r in rows if r.get("kind") == kind]
        summary[kind] = f"{sum(r['pass'] for r in mine)}/{len(mine)}"
    summary["errors"] = sum("error" in r for r in rows)
    summary["source"] = health.get("source")
    print("SUMMARY", json.dumps(summary), flush=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump({"summary": summary, "rows": rows}, f, ensure_ascii=False, indent=1)


if __name__ == "__main__":
    if sys.argv[1] == "prefix":
        asyncio.run(prefix(sys.argv[2], sys.argv[3], sys.argv[4]))
    else:
        asyncio.run(probe(sys.argv[2], sys.argv[3], sys.argv[4], int(sys.argv[5]),
                          sys.argv[6] if len(sys.argv) > 6 else ""))
