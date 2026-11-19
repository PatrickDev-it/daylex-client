"""Read-only probe: runs the server's own verification helpers on the case data (no project file is touched)."""
import json, re, sys
sys.dont_write_bytecode = True
sys.path.insert(0, r"C:\Users\Patrick\Downloads\Daylex\paper_agent_server")
from paperagent_server import critique, support
from paperagent_server.checks import Call
from paperagent_server.fascicolo import as_productions
from paperagent_server.textmatch import fold

AB = r"C:\Users\Patrick\AppData\Local\Temp\claude\c--Users-Patrick-Downloads-Daylex\9b53e0c8-fa3d-45fd-abb1-850e60249cd9\scratchpad\ab"

def args_of(path, marker):
    for line in open(path, encoding="utf-8"):
        if line.startswith("PROPS:") and f'"id": "{marker}"' in line:
            return json.loads(line[6:])["resultData"]["args"]
    raise KeyError(marker)

A = AB + r"\A_1005_chat.txt"
C = AB + r"\C_1007_chat.txt"

print("== Q4 repetition: A turn1, update p1 b1 after create_document ==")
created = args_of(A, "t1791209110339")
upd = args_of(A, "t1791209110342")
calls = [Call("create_document", created, {"ok": True})]
print("duplicate_block ->", critique.duplicate_block(None, calls, "update_block", upd))
words = fold(upd["content"]["text"]).split()
mine = critique._shingles(words)
for p, b, t in critique.located(critique.apply(None, calls)):
    theirs = critique._shingles(fold(t).split())
    if theirs:
        print(f"  vs p{p}b{b}: jaccard={len(mine & theirs)/len(mine | theirs):.2f} words={len(fold(t).split())}")
print("  new block words", len(words), "unique shingles", len(mine), "total shingles", len(words) - 2)

print("== Q4 repetition: C create_document (gate only covers update/insert) ==")
cd = args_of(C, "t1791405697171")
print("duplicate_block(create_document) ->", critique.duplicate_block(None, [], "create_document", cd))
calls_c = [Call("create_document", cd, {"ok": True})]
fin = critique.apply(None, calls_c)
for name, marker in (("upd p2", "t1791405697177"), ("upd p3", "t1791405697179")):
    a = args_of(C, marker)
    w = fold(a["content"]["text"]).split(); m = critique._shingles(w)
    for p, b, t in critique.located(fin):
        if (p, b) == (a["page"], a["block"]):
            continue
        th = critique._shingles(fold(t).split())
        print(f"  {name} vs p{p}b{b}: jaccard={len(m & th)/len(m | th):.2f}")

print("== Q3 leakage: ratio_gaps / gaps_note on run C matrix ==")
matrix = {"ratio": [
    {"pagina": 57, "perche": "La questione ha interesse ai fini della configurazione delle circostanze aggravanti di cui al capoverso dell'art. 437.",
     "passo": "La questione ha interesse ai fini della configurazione delle circostanze aggravanti di cui al capoverso dell'art. 437."},
    {"pagina": 57, "perche": "La pronunzia è vulnerabile per ciò che attiene alla dimostrazione della sicura, esclusiva relazione causale condizionalistica tra l'omessa installazione dell'impianto di rilevazione e gli eventi lesivi.",
     "passo": "La pronunzia e, in effetti, vulnerabile per ciò che attiene alla dimostrazione della sicura, esclusiva relazione causale condizionalistica tra l'omessa installazione dell'impianto di rilevazione e gli eventi lesivi."},
    {"pagina": 64, "perche": "La Corte ipotizza un tempo di un anno per l'installazione dell'impianto, senza considerare le particolarità del caso concreto e le informazioni concrete relative ai tempi reali.",
     "passo": "La Corte torinese ipotizza il tempo di un anno occorrente in via puramente astratta; senza considerare il contesto, le particolarità del caso concreto, le importanti, genuine informazioni sui reali tempi occorrenti rese disponibili da quanto accaduto per la r"}],
    "cronologia": [
    {"pagina": 57, "data": "Febbraio 2007", "evento": "Inizio della strategia dell'imputato di slittamento dell'utilizzo dei fondi straordinari."},
    {"pagina": 57, "data": "Settembre 2007", "evento": "Ispezione della ASL."},
    {"pagina": 64, "data": "2007", "evento": "Inizio del 2007: costituzione di un gruppo incaricato delle attività progettuali per l'impianto antincendio."},
    {"pagina": 64, "data": "2009", "evento": "L'impianto antincendio fu ultimato e collaudato a metà del 2009, in Terni."}],
    "standard": [{"pagina": 83, "standard": "Giudizio controfattuale."}]}
from paperagent_server.checks import text_of
gaps = support.ratio_gaps(matrix, text_of(fin))
print(support.gaps_note(gaps, "sentenza Cass. SU n. 38343/2014", support.standard_gap(matrix, text_of(fin))))
final_c = critique.apply(None, calls_c + [Call("update_block", args_of(C, m), {"ok": True}) for m in
                                          ("t1791405697174", "t1791405697176", "t1791405697177", "t1791405697179")])
print("ratio_gaps on final C doc ->", support.ratio_gaps(matrix, text_of(final_c)))

print("== Q1 claims extracted from final C doc ==")
found = support.claims(final_c, ["sentenza Cass. SU n. 38343/2014"], None)
for c in found:
    print(" ", c["page"], c["block"], c["cites"], c["sentence"][:110])

print("== Q1 judge(): inverted claim + unrelated true passage, verdict espresso ==")
decision = {64: "La Corte torinese ipotizza il tempo di un anno occorrente in via puramente astratta; senza considerare il contesto.",
            65: "Si tratta della dolosa omissione di una cautela isolata, l'impianto automatico; manca la connessione causale."}
doc = {"pages": [{"blocks": [{"type": "paragraph", "text":
       "La Corte ha erroneamente ritenuto che l'omissione non fosse un atto isolato, come si legge nella sentenza (p. 65)."}]}]}
f = support.claims(doc, ["sentenza"], None)
data = {"affermazioni": [{"n": 1, "passo": "Si tratta della dolosa omissione di una cautela isolata, l'impianto automatico",
                          "pagina": 65, "supporto": "espresso", "riscrittura": ""}], "contraddizioni": []}
f, _ = support.judge(f, data, decision, doc, None)
print("  verdict:", f[0]["verdict"], "| report:", support.report(f, [], [], "sentenza").strip())

print("== Q5 citations: as_productions without / with precedent ==")
s = "come evidenziato nei passaggi [cass_pen_18_09_14.pdf, p. 64] e [cass_pen_18_09_14.pdf, p. 65]."
print("  no precedent :", as_productions(s, {1: "cass_pen_18_09_14.pdf"}))
print("  precedent    :", as_productions(s, {1: "cass_pen_18_09_14.pdf"}, precedents={1: "Cass. SU n. 38343/2014"}))
s2 = "come evidenziato nei passaggi (doc. 1, p. 64) e (doc. 1, pag. 65)."
print("  doc.N,p no prec:", as_productions(s2, {1: "cass_pen_18_09_14.pdf"}))
