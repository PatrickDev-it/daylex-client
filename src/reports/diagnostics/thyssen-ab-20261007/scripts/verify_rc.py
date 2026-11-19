"""Reproducible, read-only verification of the A/B diagnosis on the CURRENT server code.

Runs the server's own functions (imported from the local copy, md5-identical to the deploy) on the real case data:
the 136-page judgment, run C's prompt, matrix and document. Writes nothing in the project; the temporary case file
lives in this scratchpad and is deleted at the end. Usage: python -B verify_rc.py <judgment.pdf>
Each check prints: hypothesis, what it predicts, what the code does, CONFERMATA / SMENTITA.
"""
import json
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
sys.path.insert(0, r"C:\Users\Patrick\Downloads\Daylex\paper_agent_server")

from paperagent_server import critique, fascicolo, matrix, outline, playbooks, support  # noqa: E402
from paperagent_server.checks import Call, text_of  # noqa: E402
from paperagent_server.textmatch import fold, quote_found, sentences  # noqa: E402

AB = Path(__file__).parent
SCRATCH = AB.parent
LABEL = "Cass. SU n. 38343/2014"
PROMPT = json.loads((SCRATCH / "prompt.json").read_text(encoding="utf-8"))
results: list[tuple[str, bool]] = []


def check(code: str, hypothesis: str, predicts: str, observed: str, confirmed: bool) -> None:
    results.append((code, confirmed))
    print(f"\n[{code}] {hypothesis}\n   previsione: {predicts}\n   osservato : {observed}\n"
          f"   esito     : {'CONFERMATA' if confirmed else 'SMENTITA'}")


def tool_calls(path: Path) -> list[dict]:
    out = [json.loads(line[7:]) for line in path.read_text(encoding="utf-8").splitlines()
           if line.startswith("PROPS: ") and '"resultKind": "tool_call"' in line]
    return out[::-1]  # oldest first


def matrix_of(path: Path) -> dict:
    text = path.read_text(encoding="utf-8")
    return json.JSONDecoder().raw_decode(text[text.index("{"):])[0]


root = Path(tempfile.mkdtemp(prefix="vrc_", dir=SCRATCH))
try:
    store = fascicolo.Store(str(root))
    store.add("c", "cass_pen_18_09_14.pdf", "application/pdf", Path(sys.argv[1]).read_bytes())
    rows = store.pages("c")
    own = [(page, text) for _, _, page, text in rows]
    pages = dict(own)
    total = sum(len(t) for t in pages.values())
    secs = outline.sections(own)
    court = outline.court_pages(secs, own)

    # ---------------------------------------------------------------- gold: where the decisive reasoning is
    gold = {
        "un anno in astratto (Corte torinese)": r"ipotizza\s+il\s+tempo\s+di\s+un\s+anno",
        "tempi reali di Terni / 2009": r"(?s)Terni.{0,400}2009|2009.{0,400}Terni",
        "cautela isolata": r"cautela isolata|isolata cautela",
        "manca la connessione causale": r"[Mm]anca la connessione causale|connessione causale",
    }
    where = {k: [p for p, t in own if re.search(rx, t)] for k, rx in gold.items()}
    print("MAPPA DEI PASSI DECISIVI (dal testo):", where)

    # ================================================================ RC1 · evidence the drafter receives
    for budget in (8500, 4250):  # deploy budget and its first halving (run C: trimmed=['attachments'])
        block, passages = store.context("c", PROMPT, {"cass_pen_18_09_14.pdf"}, budget, {1: LABEL})
        seen = [int(n) for n in re.findall(r"\[cass_pen_18_09_14\.pdf, p\. (\d+)", passages)]
        chars = len(passages)
        check(f"RC1.a/{budget}", f"Con budget {budget} il redattore riceve pochi passi, non quelli decisivi",
              "nessuna delle pp. 64-65; < 2% del testo",
              f"pagine {seen}, {chars} car. di passi = {100 * chars / total:.2f}% di {total}",
              not ({64, 65} & set(seen)) and chars / total < 0.02)

    parts = matrix.batches(rows, 1, PROMPT, secs=secs)
    read = [p for part in parts for p, _ in part]
    ranked = matrix._ranked(own, PROMPT)
    check("RC1.b", "La matrice legge la p. 64 ma non la 65, che contiene la conclusione",
          "64 letta, 65 no; 65 molto in basso nella classifica",
          f"pagine lette {read}; posizione in classifica: p.64={ranked.index(64) + 1}, p.65={ranked.index(65) + 1}",
          64 in read and 65 not in read)

    m = matrix_of(SCRATCH / "c_matrix.txt")
    full, cut = matrix.note(LABEL, m, limit=10 ** 6), matrix.note(LABEL, m)
    items = sum(len(v) for v in m.values() if isinstance(v, list))
    check("RC1.c", "La nota della matrice viene troncata e perde la ratio concreta",
          f"nota > {matrix.NOTE_CHARS} car.; 'Terni' o '2009' presenti solo nella versione intera",
          f"intera {len(full)} car., inviata {len(cut)}; voci {items}; "
          f"Terni/2009 intera={bool(re.search('Terni|2009', full))}, inviata={bool(re.search('Terni|2009', cut))}; "
          f"sezioni inviate={[t for k, t in matrix._TITLES if t in cut]}",
          len(full) > len(cut) and bool(re.search("Terni|2009", full)) and not re.search("Terni|2009", cut))

    # ================================================================ RC2 · who speaks
    v64 = outline.page_label(secs, 64, offset=pages[64].find("ipotizza il tempo"))
    law = [p for p in pages if p in court]
    reported = re.compile(r"Corte torinese|Corte d.assise d.appello|giudic\w+ di merito|sentenza impugnata|"
                          r"pronunzia impugnata|[Ii]l ricorrente|[Ll]amenta|si deduce|si assume")
    mixed = [p for p in law if reported.search(pages[p])]
    check("RC2.a", "Nel Diritto ogni frase è attribuita alla Corte, anche quella della Corte torinese (p. 64)",
          "voce di 'La Corte torinese ipotizza…' = 'parla la Corte'",
          f"voce p. 64 = {v64!r}; pagine-Corte {len(law)}, con discorso riportato {len(mixed)}",
          "parla la Corte" in v64)

    fa = [(i["pagina"], outline.page_label(secs, i["pagina"]), i["fatto"][:70]) for i in m.get("fatti_accertati", [])]
    party = [f for f in fa if "parte" in f[1]]
    merits = [f for f in fa if "giudice di merito" in f[1] or "parla la Corte" in f[1]]
    check("RC2.b", "La matrice accetta tesi di parte come 'Fatti accertati' (validate non controlla quella voce)",
          "voci di 'fatti_accertati' su pagine con voce 'parte (…)'",
          f"{len(fa)} fatti; su pagine di parte {len(party)}: {party[:2]}; su pagine di merito/Corte {len(merits)}",
          bool(party))
    print("   voci dei 'fatti accertati' per pagina:", sorted({(p, v) for p, v, _ in fa}))

    # ================================================================ the chain on one proposition (p. 64)
    ratio64 = next(r for r in m.get("ratio", []) if r["pagina"] == 64)
    kept = matrix.validate({"ratio": [ratio64]}, [(64, pages[64]), (65, pages[65])], secs)["ratio"]
    in_note = ratio64["perche"][:40] in cut
    doc_c = json.loads((AB / "C_1007_doc.json").read_text(encoding="utf-8"))
    sent = next(s for p in doc_c["pages"] for b in p["blocks"] for s in sentences(b.get("text", ""))
                if "un anno" in s)
    found = support.claims({"pages": [{"blocks": [{"type": "paragraph", "text": sent}]}]}, [LABEL], None)
    wrong = support.misattributed(found[0], secs, pages) if found else "(non estratta)"
    calls0 = [Call(c["resultData"]["tool"], c["resultData"]["args"], {"ok": True})
              for c in tool_calls(AB / "C_1007_chat.txt") if c["resultData"]["tool"] == "create_document"]
    draft = text_of(critique.apply(None, calls0))
    fb = support.gaps_note(support.ratio_gaps(m, draft), LABEL, support.standard_gap(m, draft)) or ""
    check("RC2.d", "La frase mal attribuita entra nel documento attraverso la nota di feedback del server, non dalla "
                   "prima stesura", "assente nella prima stesura; presente nella nota 'LA RATIO DI ...' come ragionamento "
                   "della Corte", f"prima stesura={'un anno' in draft} | nella nota={ratio64['perche'][:40] in fb}",
          "un anno" not in draft and ratio64["perche"][:40] in fb)
    check("RC2.c", "Catena fonte→matrice→nota→documento→verifica: il soggetto 'Corte torinese' si perde e nessuno "
                   "lo recupera",
          "'perche' senza 'torinese'; voce tenuta; nella nota; nel documento come 'La Corte'; misattributed vuoto",
          f"perche={ratio64['perche'][:60]!r}… | validate tiene={bool(kept)} | in nota={in_note} | documento={sent[:60]!r}… "
          f"| misattributed={wrong!r}",
          "torinese" not in ratio64["perche"] and bool(kept) and "torinese" not in sent and wrong == "")

    # ================================================================ RC3 · verification is lexical
    claim = {"pages": [{"blocks": [{"type": "paragraph", "text":
             "La Corte afferma che l'omessa installazione dell'impianto ha certamente causato gli eventi (p. 65)."}]}]}
    f = support.claims(claim, [LABEL], None)
    passo = re.search(r"[^.]{0,80}connessione causale[^.]{0,80}", pages[65]).group(0).strip()
    f, _ = support.judge(f, {"affermazioni": [{"n": 1, "passo": passo, "pagina": 65, "supporto": "espresso"}],
                             "contraddizioni": []}, {65: pages[65]}, claim, secs)
    check("RC3.a", "Il codice non controlla il verso: un verdetto 'espresso' su un'affermazione opposta al passo "
                   "viene accettato se il passo esiste",
          "verdict = espresso", f"verdict = {f[0]['verdict']!r} (passo: {passo[:70]!r})", f[0]["verdict"] == "espresso")

    split = sentences("La Corte richiama l'art. 437 cod. pen. (p. 57) e ne trae le conseguenze sul nesso causale.")
    cites = support.claims({"pages": [{"blocks": [{"type": "paragraph", "text": " ".join(split)}]}]}, [LABEL], None)
    check("RC3.b", "'cod. pen.' spezza la frase e la pagina citata si perde",
          "più di una frase; la frase-Corte senza cites", f"frasi={len(split)}: {split}; claims={cites}",
          len(split) > 1)

    reasons = sorted({r["pagina"] for r in m.get("ratio", [])})
    src = [p for p, _ in support.sources(found, pages, court=court, reasons=reasons)]
    check("RC3.c", "Il verificatore legge per prime le pagine scelte dalla matrice (controllo circolare)",
          f"le pagine della ratio della matrice {reasons[:2]} in testa", f"pagine lette dal verificatore: {src}",
          src[:2] == reasons[:2])

    # ================================================================ RC4 · notes leak into the document
    calls = [Call(c["resultData"]["tool"], c["resultData"]["args"], {"ok": True}) for c in tool_calls(AB / "C_1007_chat.txt")]
    created = critique.apply(None, [c for c in calls if c.name == "create_document"])
    note = support.gaps_note(support.ratio_gaps(m, text_of(created)), LABEL,
                             support.standard_gap(m, text_of(created))) or ""
    leaked = [s for s in re.findall(r"Dati che mancano: ([^.\n]+)", note)]
    final_text = text_of(doc_c)
    check("RC4.a", "La nota del server ('Dati che mancano: …') finisce nel testo della memoria",
          "le stesse cifre della nota compaiono nel documento come 'I dati che mancano sono …'",
          f"nota: {leaked}; nel documento: {re.findall(r'I dati che mancano sono [^.]+', final_text)}",
          bool(leaked) and "I dati che mancano" in final_text)
    check("RC4.b", "La frase copiata soddisfa il controllo che l'aveva chiesta",
          "ratio_gaps sul documento finale = []", f"{support.ratio_gaps(m, final_text)}",
          support.ratio_gaps(m, final_text) == [])

    # ================================================================ RC5 · guides
    keys = [g.key for g in playbooks.select(PROMPT, "")]
    check("RC5.a", "Oggi il prompt seleziona la guida del precedente insieme a quella di strategia (che chiede "
                   "dispositivo e cifre)", "['strategia', 'precedente'] o simile", f"{keys}",
          "precedente" in keys and "strategia" in keys)

    # ================================================================ RC6 · reply vs operations
    a3 = ("Il documento è stato completato e corretto in base alle richieste ricevute. Sono state rimosse le "
          "ripetizioni, i segnaposti non riempiti e gli errori logici o giuridici presenti.")
    check("RC6.a", "Una risposta che dichiara correzioni senza alcuna chiamata viene intercettata dal codice attuale",
          "claims_note restituisce una nota (se la ipotesi 'non controllato' fosse vera: None)",
          f"{(critique.claims_note(a3, [], True) or 'None')[:160]!r}", bool(critique.claims_note(a3, [], True)))
    state, same = {}, []
    for c in calls:
        if c.name == "create_document":
            state = {(i, j): b.get("text") for i, p in enumerate(c.args["pages"], 1) for j, b in enumerate(p["blocks"], 1)}
        elif c.name == "update_block":
            key = (c.args["page"], c.args["block"])
            if state.get(key) == c.args["content"].get("text"):
                same.append(key)
            state[key] = c.args["content"].get("text")
    check("RC6.b", "In C una modifica a testo identico è stata applicata e riportata come aggiornamento",
          "almeno un update_block identico al blocco esistente", f"update identici: {same}", bool(same))
finally:
    shutil.rmtree(root, ignore_errors=True)

print("\nRIEPILOGO:", ", ".join(f"{c}={'OK' if ok else 'NO'}" for c, ok in results))
