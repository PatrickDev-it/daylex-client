"""Regression on the real A/B case (Cass. SU 38343/2014, 136 pages; runs of 5-7 Oct 2026): every error the
diagnosis proved, as a test of the behaviour that is right - so on the code of 7 Oct these fail, and each P0 fix
turns its own group green. Errors whose fix is not authorised yet (P1/P2) are strict xfail: they document the open
problem and fail loudly the day they are fixed without the test being updated.

The judgment is the eval's fixture (evals/fixtures); run C's matrix, tool calls and memo are in fixtures/thyssen.
Who speaks is tested on civil, tax and labour sentences too: the fix must not be one judgment's.
"""

from __future__ import annotations

import json
import re
from pathlib import Path
from types import SimpleNamespace

import pytest

from paperagent_server.agent import critique, playbooks, support
from paperagent_server.agent.checks import Call, text_of
from paperagent_server.casefile import fascicolo, matrix, outline
from paperagent_server.kit.textmatch import sentences

HERE = Path(__file__).parent
PDF = HERE.parent / "evals" / "fixtures" / "cass_pen_18_09_14.pdf"
FIX = HERE / "fixtures" / "thyssen"
LABEL = "Cass. SU n. 38343/2014"
PROMPT = (FIX / "prompt.txt").read_text(encoding="utf-8")
C_MATRIX = json.loads((FIX / "c_matrix.json").read_text(encoding="utf-8"))
C_CALLS = json.loads((FIX / "c_calls.json").read_text(encoding="utf-8"))
C_DOC = json.loads((FIX / "c_doc.json").read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def case(tmp_path_factory: pytest.TempPathFactory) -> SimpleNamespace:
    store = fascicolo.Store(str(tmp_path_factory.mktemp("fascicolo")))
    store.add("c", PDF.name, "application/pdf", PDF.read_bytes())
    rows = store.pages("c")
    own = [(page, text) for _, _, page, text in rows]
    return SimpleNamespace(store=store, rows=rows, own=own, pages=dict(own), secs=outline.sections(own))


def _first_draft() -> dict:
    return critique.apply(None, [Call(c["name"], c["args"], {"ok": True}) for c in C_CALLS
                                 if c["name"] == "create_document"])


def _validated(case: SimpleNamespace, data: dict, pages: tuple[int, ...]) -> dict:
    return matrix.validate(data, [(p, case.pages[p]) for p in pages], case.secs)


# ---------------------------------------------------------------- RC2 · who speaks (P0, first)

MERITS = [
    "La Corte torinese ipotizza il tempo di un anno occorrente in via puramente astratta.",
    "Forse consapevole della labilità dell'argomentazione, la Corte territoriale aggiunge che i fondi potevano "
    "essere spesi altrimenti.",
    "La Corte d'appello di Milano ha ritenuto che il termine decorresse dalla consegna dell'opera.",
    "Secondo il giudice di merito, la clausola era vessatoria.",
    "Il Tribunale aveva accolto la domanda di risoluzione del contratto.",
    "La sentenza impugnata ha escluso la responsabilità del committente.",
    "La C.T.R. ha ritenuto legittimo l'avviso di accertamento.",
    "I giudici di merito hanno affermato che il licenziamento era ritorsivo.",
]
PARTIES = [
    "Il ricorrente lamenta la violazione dell'art. 2697 c.c.",
    "Secondo la difesa, l'omissione non era riferibile all'imputato.",
    "Con il secondo motivo il Procuratore generale deduce l'erronea esclusione dell'aggravante.",
    "Si lamenta la mancata rinnovazione dell'istruttoria dibattimentale.",
]
COURT = [
    "Il nesso causale, dunque, non esiste.",
    "La Corte ritiene che il motivo sia fondato.",
    "Questa Corte ha più volte affermato che la delega richiede autonomia di spesa.",
    "Le Sezioni Unite osservano che manca la connessione causale.",
    "La Corte censura la sentenza impugnata, che ha ritenuto provato il nesso.",
    "La pronunzia è, in effetti, vulnerabile per ciò che attiene alla dimostrazione del nesso.",
]


def test_the_court_judging_a_merit_act_keeps_the_act_to_the_merit_judge() -> None:
    """The act (valutare le dichiarazioni) is the judge's; "correttamente" is the Court's verdict on it."""
    who = outline.speaker("Il giudice di merito ha correttamente valutato le dichiarazioni dei testi.")
    assert who is not None and who.kind == outline.MERITS_VOICE and who.judged
    assert not outline.speaker("La Corte torinese ipotizza il tempo di un anno in via astratta.").judged


@pytest.mark.parametrize("sentence", MERITS)
def test_speaker_reported_merits(sentence: str) -> None:
    who = outline.speaker(sentence)
    assert who is not None and who.kind == outline.MERITS_VOICE, (sentence, who)


@pytest.mark.parametrize("sentence", PARTIES)
def test_speaker_reported_party(sentence: str) -> None:
    who = outline.speaker(sentence)
    assert who is not None and who.kind == outline.PARTY_VOICE, (sentence, who)


@pytest.mark.parametrize("sentence", COURT)
def test_speaker_court_itself(sentence: str) -> None:
    assert outline.speaker(sentence) is None, sentence


def test_merit_reasoning_leaves_the_ratio_with_its_subject(case: SimpleNamespace) -> None:
    """Run C: the ratio of p. 64 was the Corte torinese's year, paraphrased as «La Corte ipotizza»."""
    item = next(r for r in C_MATRIX["ratio"] if r["pagina"] == 64)
    out = _validated(case, {"ratio": [item]}, (63, 64, 65))
    assert out["ratio"] == []
    moved = out["giudici_di_merito"]
    assert len(moved) == 1 and "torinese" in moved[0]["giudice"].lower()
    assert moved[0]["valutazione"].lower().startswith("la corte torinese")


def test_court_reasons_stay_in_the_ratio(case: SimpleNamespace) -> None:
    item = {"perche": "A Terni l'impianto fu ultimato a metà 2009: a Torino non sarebbe stato pronto nel dicembre 2007.",
            "passo": "ove pure a Torino si fosse proceduto con la documentata celerità riscontrata nello stabilimento "
                     "di Terni, l'impianto non sarebbe stato certamente ultimato nel dicembre 2007", "pagina": 64}
    assert _validated(case, {"ratio": [item]}, (63, 64, 65))["ratio"]


def test_party_criticism_is_not_a_fact_but_a_true_fact_stays_with_its_source(case: SimpleNamespace) -> None:
    """Not by section: p. 29 and p. 30 are both the ricorso of C.C.; one is a fact, the other a thesis."""
    out = _validated(case, {"fatti_accertati": C_MATRIX["fatti_accertati"]}, (29, 30, 57, 64))
    facts = {f["fatto"][:40]: f for f in out["fatti_accertati"]}
    theses = " ".join(t["tesi"] for t in out["tesi_delle_parti"])
    assert not any(f.startswith("La Corte di merito ha mancato") for f in facts)
    assert "ha mancato di trarre" in theses
    kept = next(f for k, f in facts.items() if k.startswith("L'omessa installazione"))
    assert kept["fonte"]  # who reports it, or where it is found as accertato
    assert all(f["fonte"] for f in out["fatti_accertati"])


def test_in_a_partys_ground_the_party_speaks_also_of_the_judge_below(case: SimpleNamespace) -> None:
    """Live I1 run (2026-10-08): p. 30 is the ricorso of C.C.; «La Corte di merito manca di trarne le inferenze»
    and «La pronunzia non considera il carteggio» are its grounds, not the merit court's reasoning or facts."""
    criticism = "La Corte di merito manca di trarne le necessarie inferenze quanto alla sterilità di richieste e " \
                "segnalazioni provenienti da Torino."
    carteggio = "La pronunzia non considera neppure il carteggio dirigenziale nel periodo settembre, ottobre, " \
                "novembre 2007, sempre afferente all'individuazione degli standard di protezione antincendio di ogni " \
                "singolo impianto."
    out = _validated(case, {
        "giudici_di_merito": [{"giudice": "Corte di merito", "valutazione": criticism, "passo": criticism, "pagina": 30}],
        "tesi_delle_parti": [{"parte": "Corte di merito", "tesi": criticism, "pagina": 30}],
        "fatti_accertati": [{"fatto": carteggio, "pagina": 30},
                            {"fatto": "La Corte si contraddice nel riferire il numero di episodi di flash fire.",
                             "pagina": 64}],
    }, (29, 30, 57, 64))
    assert out["giudici_di_merito"] == [] and out["fatti_accertati"] == []
    assert [t["parte"] for t in out["tesi_delle_parti"]] == ["parte (11. Il ricorso di C.C.)"] * 3


CIVIL = [(1, "FATTI DI CAUSA\n1. La sentenza impugnata\nLa Corte d'appello di Milano ha ritenuto che il termine "
             "decorresse dalla consegna dell'opera.\n2. Il ricorso della società\nLa Corte d'appello trascura la "
             "perizia depositata in primo grado sulla data della consegna. La società ha consegnato l'opera al "
             "committente il 3 marzo 2015, come da verbale sottoscritto dalle parti.\n"),
         (2, "RAGIONI DELLA DECISIONE\n1. Il motivo è fondato. La società ha consegnato l'opera al committente il 3 "
             "marzo 2015, come risulta dal verbale. Il termine decorre dalla consegna.\nP.Q.M.\n"
             "La Corte accoglie il ricorso.")]


def test_a_civil_ground_against_the_appeal_court_is_the_partys() -> None:
    """Not Thyssen: the same structure in a civil judgment (synthetic)."""
    merits = "La Corte d'appello di Milano ha ritenuto che il termine decorresse dalla consegna dell'opera."
    out = matrix.validate({
        "giudici_di_merito": [
            {"giudice": "Corte d'appello", "valutazione": "La Corte d'appello trascura la perizia sulla consegna.",
             "passo": "La Corte d'appello trascura la perizia depositata in primo grado sulla data della consegna.",
             "pagina": 1},
            {"giudice": "Corte d'appello di Milano", "valutazione": "Il termine decorre dalla consegna dell'opera.",
             "passo": merits, "pagina": 1}],
        "fatti_accertati": [{"fatto": "La società ha consegnato l'opera al committente il 3 marzo 2015.",
                             "pagina": 1}],
    }, CIVIL, outline.sections(CIVIL))
    assert [t["parte"] for t in out["tesi_delle_parti"]] == ["parte (2. Il ricorso della società)"]
    assert [g["passo"] for g in out["giudici_di_merito"]] == [merits]
    assert out["fatti_accertati"][0]["fonte"].endswith("riscontrato dove parla la Corte (p. 2)")


GARANZIA = [CIVIL[0], (2, "RAGIONI DELLA DECISIONE\n1. Il motivo è fondato. Il termine biennale di garanzia decorre "
                          "dalla consegna dell'opera al committente, non dal successivo collaudo eseguito dal "
                          "direttore dei lavori.\nP.Q.M.\nLa Corte accoglie il ricorso.")]


def test_a_reason_copied_with_a_slip_is_kept_in_the_judgments_words() -> None:
    """Live P0 (Thyssen p. 64, «è agevile agire il controfattuale»): one letter wrong in the copied passage dropped
    the Court's concrete reason in 4 of 16 extractions. Here a civil judgment (synthetic): the slipped copy is the
    Court's reason, kept in the judgment's words; the copy that adds a negation is not the passage, and goes."""
    out = matrix.validate({"ratio": [
        {"perche": "Il termine decorre dalla consegna, non dal collaudo.", "pagina": 2,
         "passo": "Il termine biennale di garanzia decorre dalla consegna dell'opera al commitente, non dal successivo "
                  "collaudo eseguito dal direttore dei lavori"},
        {"perche": "Il termine decorre dal collaudo.", "pagina": 2,
         "passo": "Il termine biennale di garanzia non decorre dalla consegna dell'opera al committente, ma dal "
                  "successivo collaudo eseguito dal direttore dei lavori"}],
    }, GARANZIA, outline.sections(GARANZIA))
    assert [r["passo"] for r in out["ratio"]] == [
        "Il termine biennale di garanzia decorre dalla consegna dell'opera al committente, non dal successivo collaudo "
        "eseguito dal direttore dei lavori"]


@pytest.mark.parametrize(("text", "judged"), [
    ("Il Tribunale trascura la consulenza tecnica d'ufficio.", True),
    ("La C.T.R. non considera la documentazione prodotta dal contribuente.", True),
    ("La sentenza manca di motivare sul punto.", True),
    ("Il datore di lavoro omette di installare le protezioni.", False),  # no judge judged
    ("Se la sentenza abbia violato il principio del contraddittorio.", False),
    ("La Corte rileva che manca la prova del nesso.", False),
])
def test_a_criticism_of_a_judge_in_the_present_tense(text: str, judged: bool) -> None:
    assert matrix._judges_a_judge(text) is judged


def test_a_judge_is_not_a_party(case: SimpleNamespace) -> None:
    item = next(t for t in C_MATRIX["tesi_delle_parti"] if t["parte"] == "Corte di merito")
    out = _validated(case, {"tesi_delle_parti": [item]}, (63, 64, 65))
    assert out["tesi_delle_parti"] == [] and out["giudici_di_merito"]


def test_an_evaluation_is_not_a_question(case: SimpleNamespace) -> None:
    out = _validated(case, {"questione": C_MATRIX["questione"]}, (29, 57, 64))
    assert not any(re.search(r"(?i)erroneament", q["questione"]) for q in out["questione"])
    assert out["questione"]


def test_passages_say_who_is_reported(case: SimpleNamespace) -> None:
    """The writer reads p. 64 as «parla la Corte»: it must also read that the Court retells the Corte torinese."""
    label = outline.passage_label(case.secs, 64, case.pages[64])
    assert "parla la Corte" in label and "torinese" in label.lower()


# ---------------------------------------------------------------- RC2.d / RC4 · the server's feedback (P0)

def _gaps() -> tuple[list, str]:
    draft = text_of(_first_draft())
    return support.ratio_gaps(C_MATRIX, draft), draft


def test_feedback_never_presents_the_paraphrase_as_the_courts_ratio() -> None:
    gaps, draft = _gaps()
    note = support.gaps_note(gaps, LABEL, support.standard_gap(C_MATRIX, draft)) or ""
    assert "La Corte ipotizza un tempo di un anno" not in note
    assert "Dati che mancano" not in note


def test_feedback_links_only_the_data_of_its_own_reason() -> None:
    gaps, _ = _gaps()
    for g in gaps:
        if g["page"] == 57:
            assert not {"Febbraio 2007", "Settembre 2007"} & set(g["missing"]), g


# Run C's matrix tied p. 64's dates to its (misattributed) ratio only because they were on the same page - the link
# the test above forbids. The Court's own reason of p. 64, as a correct matrix carries it, has those data itself.
TERNI = {"perche": "A Terni l'impianto fu ultimato a metà 2009: a Torino non sarebbe stato pronto nel dicembre 2007.",
         "passo": "ove pure a Torino si fosse proceduto con la documentata celerità riscontrata nello stabilimento di "
                  "Terni, l'impianto non sarebbe stato certamente ultimato nel dicembre 2007", "pagina": 64}
WITH_TERNI = {**C_MATRIX, "ratio": [*C_MATRIX["ratio"], TERNI]}


def test_a_copied_list_of_data_does_not_satisfy_the_check() -> None:
    text = text_of(C_DOC)
    assert "I dati che mancano sono il 2007, il 2009 e la città di Terni" in text
    assert [g for g in support.ratio_gaps(WITH_TERNI, text) if g["page"] == 64], \
        "the meta sentence satisfied the check that asked for the data"


def test_data_written_in_the_reasoning_satisfy_the_check() -> None:
    assert [g for g in support.ratio_gaps(WITH_TERNI, "La Corte esclude il nesso (p. 64).") if g["page"] == 64]
    text = ("Le Sezioni Unite escludono il nesso perché a Terni l'impianto fu ultimato e collaudato a metà del 2009, "
            "e dunque a Torino non sarebbe stato pronto nel dicembre 2007, anche iniziando nel 2007 (p. 64).")
    assert not [g for g in support.ratio_gaps(WITH_TERNI, text) if g["page"] == 64]


def test_a_civil_reason_takes_only_its_own_dates() -> None:
    """Not one judgment's fix: an appalto, where the page also dates the writ."""
    civil = {"ratio": [{"perche": "Il termine di garanzia decorre dalla consegna dell'opera, non dal collaudo.",
                        "passo": "il termine biennale decorre dalla consegna dell'opera al committente", "pagina": 7}],
             "cronologia": [{"data": "12 marzo 2015", "evento": "Consegna dell'opera al committente a Monza.",
                             "pagina": 7},
                            {"data": "3 maggio 2018", "evento": "Notifica dell'atto di citazione.", "pagina": 7},
                            {"data": "2016", "evento": "Collaudo dell'opera eseguito dal direttore dei lavori.",
                             "pagina": 7}]}
    gaps = support.ratio_gaps(civil, "La Corte fa decorrere il termine dalla consegna (p. 7).")
    assert gaps and "3 maggio 2018" not in gaps[0]["missing"] and "12 marzo 2015" in gaps[0]["missing"]
    done = ("Il termine biennale decorre dalla consegna dell'opera al committente, avvenuta a Monza il 12 marzo 2015, "
            "e non dal collaudo del 2016 (p. 7).")
    assert not support.ratio_gaps(civil, done)


def test_the_feedback_says_who_speaks_in_each_passage() -> None:
    merits = {"page": 64, "why": "La Corte ipotizza un anno.", "missing": ["2009", "Terni"], "events": [],
              "passage": "La Corte torinese ipotizza il tempo di un anno occorrente in via puramente astratta"}
    note = support.gaps_note([merits], LABEL) or ""
    assert "la Corte torinese" in note and "non quello della Corte" in note and "La Corte ipotizza" not in note


VICENZA = {"ratio": [{"perche": "A Vicenza lo stesso impianto fu installato in ventidue mesi: a Padova non sarebbe "
                                "stato operativo il 14 gennaio 2019.",
                      "passo": "Nello stabilimento di Vicenza lo stesso impianto fu progettato, installato e collaudato "
                               "in ventidue mesi, con collaudo nell'ottobre 2020.", "pagina": 31}],
           "cronologia": [{"data": "ottobre 2020", "evento": "Collaudo dell'impianto nello stabilimento di Vicenza",
                           "pagina": 31}]}


def test_the_feedback_asks_for_the_passage_quoted_and_a_quote_answers_it() -> None:
    """Not Thyssen (long_precedent, live I2 step): retold, «lo stesso impianto [di Vicenza]» became «l'impianto»
    and the times went to the other plant. The note asks for the passage word for word, with who speaks; a memo
    that quotes it and reasons on it has no gap left."""
    abstract = "La Corte esclude il nesso causale tra l'omissione dell'impianto e gli eventi aggravanti (p. 31)."
    gaps = support.ratio_gaps(VICENZA, abstract)
    note = support.gaps_note(gaps, "Cass. SU n. 7713/2021") or ""
    assert gaps and "parola per parola" in note and "con parole tue" not in note
    assert VICENZA["ratio"][0]["passo"] in note
    quoted = (abstract + " A p. 31 la Corte scrive: «Nello stabilimento di Vicenza lo stesso impianto fu progettato, "
              "installato e collaudato in ventidue mesi, con collaudo nell'ottobre 2020». Ne ricava che a Padova lo "
              "stesso impianto, installato in ventidue mesi, non sarebbe stato operativo il 14 gennaio 2019.")
    assert support.ratio_gaps(VICENZA, quoted) == []


# ---------------------------------------------------------------- RC3 · verification of meaning (P0)

def test_claim_giving_the_court_the_merit_courts_reasoning_is_caught(case: SimpleNamespace) -> None:
    doc = {"pages": [{"blocks": [{"type": "paragraph", "text":
           "La Corte ipotizza un tempo di un anno per l'installazione dell'impianto, senza considerare le "
           "particolarità del caso concreto (p. 64)."}]}]}
    found = support.claims(doc, [LABEL], None)
    assert found and "torinese" in support.misattributed(found[0], case.secs, case.pages).lower()


def test_claim_naming_the_merit_court_is_not_caught(case: SimpleNamespace) -> None:
    doc = {"pages": [{"blocks": [{"type": "paragraph", "text":
           "Le Sezioni Unite criticano la Corte torinese, che aveva ipotizzato in astratto un anno per "
           "l'installazione dell'impianto (p. 64)."}]}]}
    found = support.claims(doc, [LABEL], None)
    assert found and support.misattributed(found[0], case.secs, case.pages) == ""


def _judged(case: SimpleNamespace, claim: str, passage_rx: str, page: int) -> str:
    doc = {"pages": [{"blocks": [{"type": "paragraph", "text": claim}]}]}
    found = support.claims(doc, [LABEL], None)
    passo = re.search(passage_rx, case.pages[page]).group(0)
    found, _ = support.judge(found, {"affermazioni": [{"n": 1, "passo": passo, "pagina": page,
                                                         "supporto": "espresso"}], "contraddizioni": []},
                             {page: case.pages[page]}, doc, case.secs)
    return found[0]["verdict"]


def test_an_inverted_claim_is_not_confirmed(case: SimpleNamespace) -> None:
    verdict = _judged(case, "La Corte afferma che l'omessa installazione dell'impianto ha certamente causato gli "
                            "eventi aggravanti (p. 65).", r"Manca la connessione causale tra\s+condotta ed eventi "
                                                          r"aggravanti", 65)
    assert verdict != "espresso"


def test_a_faithful_claim_stays_confirmed(case: SimpleNamespace) -> None:
    verdict = _judged(case, "La Corte esclude la connessione causale tra la condotta e gli eventi aggravanti (p. 65).",
                      r"Manca la connessione causale tra\s+condotta ed eventi aggravanti", 65)
    assert verdict == "espresso"


def test_cod_pen_does_not_end_a_sentence() -> None:
    assert len(sentences("La Corte richiama l'art. 437 cod. pen. (p. 57) e ne trae le conseguenze sul nesso.")) == 1
    assert len(sentences("Si applica l'art. 2043 cod. civ. e l'art. 112 cod. proc. civ. al caso.")) == 1


def test_the_checker_reads_the_cited_pages_first(case: SimpleNamespace) -> None:
    found = [{"sentence": "La Corte esclude il nesso causale (p. 65).", "cites": [65]}]
    chosen = [p for p, _ in support.sources(found, case.pages, reasons=[57, 83])]
    assert chosen[0] == 65


def test_the_report_does_not_call_a_found_passage_a_verified_meaning() -> None:
    found = [{"page": 1, "block": 1, "sentence": "La Corte esclude il nesso (p. 65).", "cites": [65],
              "verdict": "espresso"}]
    text = support.report(found, [], [], LABEL)
    assert "nel testo della sentenza" not in text


def test_the_matrix_status_counts_only_what_was_checked() -> None:
    line = matrix.status_line(C_MATRIX)
    assert "46 voci verificate" not in line and "verificat" in line


# ---------------------------------------------------------------- RC1 · what the writer and the matrix read (P0)

def test_the_matrix_reads_the_page_after_the_decisive_one(case: SimpleNamespace) -> None:
    read = {p for part in matrix.batches(case.rows, 1, PROMPT, secs=case.secs) for p, _ in part}
    assert {64, 65} <= read


def test_the_matrix_note_keeps_the_concrete_reason() -> None:
    note = matrix.note(LABEL, C_MATRIX)
    assert len(note) <= matrix.NOTE_CHARS
    assert "Terni" in note and "2009" in note


def test_a_norm_number_is_not_a_figure_but_amounts_and_roll_numbers_are() -> None:
    assert fascicolo._figures("perché l'art. 437, comma 2, c.p. e gli artt. 40 e 41 c.p.") == []
    assert fascicolo._figures("la penale di 12.500 euro dal 3 marzo 2021, RG 1234/2020, art. 2697 c.c.") == [
        "12.500", "2021", "1234/2020"]


@pytest.mark.parametrize("budget", [8500, 4250])
def test_the_writer_reads_the_decisive_reasoning(case: SimpleNamespace, budget: int) -> None:
    _, passages = case.store.context("c", PROMPT, {PDF.name}, budget, {1: LABEL})
    seen = {int(n) for n in re.findall(r"\[cass_pen_18_09_14\.pdf, p\. (\d+)", passages)}
    assert seen & {64, 65}, seen


# ---------------------------------------------------------------- guards that already hold

def test_a_reply_claiming_edits_without_any_is_caught() -> None:
    reply = "Il documento è stato corretto: sono state rimosse le ripetizioni e gli errori giuridici presenti."
    assert critique.claims_note(reply, [], True)


# ---------------------------------------------------------------- guards for previously observed P1/P2 failures

def test_p1_service_language_is_refused_before_apply() -> None:
    from paperagent_server.agent import gates
    assert gates.service_language("I dati che mancano sono il 2007, il 2009 e la città di Terni.")


def test_p1_identical_update_is_reported_as_no_change() -> None:
    created = next(c for c in C_CALLS if c["name"] == "create_document")
    same = next(c for c in C_CALLS if c["name"] == "update_block" and c["args"]["page"] == 3)
    blocks = {(i, j): b.get("text") for i, p in enumerate(created["args"]["pages"], 1)
              for j, b in enumerate(p["blocks"], 1)}
    assert blocks[(3, 1)] == same["args"]["content"]["text"]
    from paperagent_server.agent.checks import unchanged_block

    assert unchanged_block(None, [Call("create_document", created["args"], {"ok": True})], same["args"])


def test_p2_precedent_memo_gets_no_dispositivo_guide() -> None:
    guides = playbooks.select(PROMPT, "")
    assert not any("dispositivo" in g.guide.lower() for g in guides if g.key == "strategia")
