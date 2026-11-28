"""What the lawyer gave reaches the document, and what the model writes comes from somewhere: the terms and the
norms of the request asked of the draft before it closes, the facts of a consulted source accepted as given, and
the deadline the server computed kept from one turn to the next."""

from __future__ import annotations

import asyncio
import sqlite3
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from daylex_server.agent.checks import AS_QUOTED, Call, finish_note, review_call
from daylex_server.agent.gates import GateCall, Kind, Refusal, first_refusal
from daylex_server.agent.hooks import _missing_norms
from daylex_server.agent.runstate import Plan, RunState, read_in_sources
from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
from daylex_server.legal import build, router, terms
from daylex_server.legal.library import Library


def _para(text: str) -> dict[str, str]:
    return {"type": "paragraph", "text": text}


def _created(*texts: str) -> list[Call]:
    return [Call("create_document", {"title": "Diffida", "pages": [{"title": "Diffida",
                                                                    "blocks": [_para(t) for t in texts]}]},
                 {"ok": True})]


@pytest.fixture
def library(tmp_path: Path) -> Library:
    path = tmp_path / "legal.sqlite"
    db = sqlite3.connect(path)
    db.executescript(build.SCHEMA)
    for key, kind, number, year in (("c.p.c.", "", "", 1940), ("D.Lgs. 231/2002", "D.Lgs.", "231", 2002),
                                    ("D.Lgs. 23/2015", "D.Lgs.", "23", 2015)):
        act = db.execute("INSERT INTO acts(key, title, urn, kind, number, year, main, source) VALUES(?, ?, 'urn', ?, ?, ?, 1, 'normattiva-api')",
                         (key, key, kind, number, year)).lastrowid
        db.execute("INSERT INTO articles(act_id, num, label, rubrica, text) VALUES(?, '641', 'Art. 641', "
                   "'Accoglimento della domanda', 'Il giudice ... ingiunge ... entro il termine di quaranta giorni')",
                   (act,))
    db.commit()
    db.close()
    return Library(path)


def test_a_term_is_read_in_figures_or_in_words() -> None:
    found = terms.durations("entro 15 giorni, poi quindici giorni, 6 mesi, un anno, 10 gg")
    assert set(found) == {(15, "giorni"), (6, "mesi"), (1, "anni"), (10, "giorni")}
    assert terms.durations("fattura n. 12/2026 giorni, 1.500 giorni") == {}


def test_the_term_the_lawyer_gave_is_asked_of_the_document() -> None:
    prompt = "Prepara una diffida a Edilnord per 8.200 €. Termine per pagare 15 giorni."
    note = finish_note(prompt, None, _created("Edilnord deve pagare 8.200 € al più presto."), request=prompt)
    assert note is not None and "15 giorni" in note
    assert finish_note(prompt, None, _created("Edilnord paghi 8.200 € entro quindici giorni."), request=prompt) is None


def test_a_term_inside_the_data_the_request_pastes_is_not_asked() -> None:
    """q8 fix9 previdenza-obligation_known: the engine's result quotes art. 641 c.p.c. ("entro trenta giorni dal
    deposito del ricorso"); asked for those "trenta giorni", the 9B wrote a paragraph on the decreto ingiuntivo and
    lost «Adempimento: non attestato»."""
    prompt = ("Crea una scheda interna. Riporta «Scadenza: 2026-02-11». Risultato del motore: {\"due_date\": "
              "\"2026-02-11\", \"quote\": \"il giudice, con decreto motivato da emettere entro trenta giorni dal deposito "
              "del ricorso, ingiunge\"}")
    assert finish_note(prompt, None, _created("Scadenza: 2026-02-11"), request=prompt) is None
    note = finish_note(prompt + " Termine per pagare 15 giorni.", None, _created("Scadenza: 2026-02-11"),
                       request=prompt + " Termine per pagare 15 giorni.")
    assert note is not None and "15 giorni" in note and "trenta" not in note



@pytest.mark.parametrize(("prompt", "asked"), [
    ("Crea una nota. Trascrivi lo stato tecnico nel formato «Stato: unknown». Specifica «Applicabilità: da "
     "verificare».", ["«Stato: unknown»", "«Applicabilità: da verificare»"]),
    ("Crea una scheda. Riporta «Scadenza: 2026-02-11» e «Adempimento: non attestato».",
     ["«Scadenza: 2026-02-11»", "«Adempimento: non attestato»"]),
    ("Prepara la diffida e aggiungi in fondo la dicitura «Riservata personale».", ["«Riservata personale»"]),
    ("Prepara la nota con due aggiunte: 1) aggiungi in fondo il paragrafo «Il conteggio è stato condiviso.»; 2) scrivi "
     "la dicitura «Riservata».", ["«Il conteggio è stato condiviso.»", "«Riservata»"]),
])
def test_the_words_the_request_quotes_to_write_are_asked_of_the_document_as_written(prompt, asked) -> None:
    """q8 fix5: asked for «Stato: unknown», the 9B wrote a box titled "Stato tecnico" holding "unknown"."""
    note = finish_note(prompt, None, _created("Stato tecnico: unknown. Applicabilità da verificare."), request=prompt)
    assert note is not None and all(quote in note for quote in asked)
    written = " ".join(quote.strip("«»") for quote in asked)
    assert finish_note(prompt, None, _created(written), request=prompt) is None


def test_a_missing_date_is_asked_for_as_the_request_writes_it_and_wherever_the_run_put_it() -> None:
    """q8_hard composta: the dictated «…il 7 ottobre 2026.», put in an image caption, was asked back as «07/10/2026»,
    and the 9B rewrote the dictated paragraph to match."""
    prompt = "Aggiorna la nota: l'udienza è fissata per il 7 ottobre 2026."
    note = finish_note(prompt, None, _created("L'udienza è fissata."), request=prompt)
    assert note is not None and "7 ottobre 2026" in note and "07/10/2026" not in note
    document = {"pages": [{"blocks": [_para("Nota.")]}]}
    calls = [Call("add_image", {"page": 1, "caption": "L'udienza è fissata per il 7 ottobre 2026."}, {"ok": True}),
             Call("replace_text", {"find": "Nota.", "replace": "Nota della pratica."}, {"ok": True})]
    note = finish_note(prompt, document, calls, request=prompt)
    assert note is None or "ottobre" not in note


@pytest.mark.parametrize("label", ["Scadenza:", "Scadenza"])
def test_a_quoted_label_and_value_held_apart_are_not_the_quoted_text(label) -> None:
    """q8 fix12 bancario-obligation_known: a box titled "Scadenza:" holding "2026-02-11" read, title and text
    joined, as «Scadenza: 2026-02-11», and the closing check let the run end with the value apart from its label;
    credito-obligation_known: Spark-X2.5-4B wrote it as a metrics item."""
    prompt = "Crea una scheda interna. Riporta «Scadenza: 2026-02-11»."
    boxed = [Call("create_document", {"title": "Scheda", "pages": [{"title": "Scheda", "blocks": [
        {"type": "callout", "title": label, "text": "2026-02-11"}]}]}, {"ok": True})]
    note = finish_note(prompt, None, boxed, request=prompt)
    assert note is not None and f"il riquadro «{label}» ha per testo «2026-02-11»: il suo testo sia «Scadenza: 2026-02-11»" in note
    row = [Call("add_table", {"page": 1, "columns": ["Campo", "Valore"], "rows": [[label, "2026-02-11"]]}, {"ok": True})]
    note = finish_note(prompt, None, row, request=prompt)
    assert note is not None and "divide «Scadenza: 2026-02-11»: scrivilo intero in una cella" in note
    item = [Call("create_document", {"title": "Scheda", "pages": [{"title": "Scheda", "blocks": [
        {"type": "metrics", "items": [{"label": label, "value": "2026-02-11", "delta": ""}]}]}]}, {"ok": True})]
    note = finish_note(prompt, None, item, request=prompt)
    assert note is not None and (f"la voce «{label}» ha per valore «2026-02-11»: scrivi «Scadenza: 2026-02-11» intero "
                                 "in un paragrafo") in note
    assert finish_note(prompt, None, _created("Scadenza: 2026-02-11"), request=prompt) is None


DIGEST = "845da6a7787d3bae927a80de5fb1350fe17680ae019a62d9981b126626fc00e3"


@pytest.mark.parametrize(("prompt", "given"), [
    ("Crea una scheda interna. Riporta «Scadenza: 2026-02-11» e «Adempimento: non attestato».",
     ["Scadenza: 2026-02-11", "Adempimento: non attestato"]),
    ("Crea una nota interna. Riporta esattamente questi fatti: La consegna è subordinata al collaudo scritto del "
     "cliente. Conservare il riferimento PRATICA-701-31. Non aggiungere norme o fatti.",
     ["La consegna è subordinata al collaudo scritto del cliente.", "PRATICA-701-31"]),
    ('Crea una nota. Trascrivi lo stato tecnico nel formato «Stato: resolved». Se presente, conserva integralmente '
     f'text_sha256. Esito: {{"status": "resolved", "text_sha256": "{DIGEST}"}}', ["Stato: resolved", DIGEST]),
])
def test_what_the_request_gives_as_it_is_is_named_before_the_first_draft(tmp_path: Path, prompt, given) -> None:
    """q8 fix7 immobili-obligation_known: told only at the close, the 9B kept «Scadenza: 2026-02-11» as the table
    row "Scadenza | 2026-02-11". The draft hears it before it is written, in the words the closing check uses."""
    from test_cloud_planning import decision
    from test_runs import _run
    created = ("tools", [("create_document", {"title": "Nota", "pages": [{"title": "Nota", "blocks": [
        _para(value) for value in given]}]})])
    _, log, model = _run(tmp_path, prompt, [decision(["draft"]), created, ("text", "Ho creato la nota.")],
                         intent_gate_mode="enforce")
    first_draft = next(r for r, tools in zip(model.requests, model.tools) if "create_document" in tools)
    assert f"Testi da riportare: {', '.join(f'«{v}»' for v in given)} - {AS_QUOTED}." in first_draft[-1]["content"]
    assert log["outcome"] == "done"
    sent_back = finish_note(prompt, None, _created("Riepilogo della nota."), request=prompt)
    assert sent_back is not None and AS_QUOTED in sent_back and all(f"«{v}»" in sent_back for v in given)


@pytest.mark.parametrize("prompt", [
    "Prepara la risposta: la sentenza riporta «il credito è prescritto».",
    "Non scrivere «salvo errori» in fondo alla diffida.",
    "Sostituisci «Rossi» con «Bianchi» in tutto il documento.",
])
def test_words_quoted_for_another_reason_are_not_asked_of_the_document(prompt) -> None:
    assert finish_note(prompt, None, _created("Testo della risposta, con Bianchi."), request=prompt) is None


def test_a_field_of_the_given_data_named_to_keep_is_asked_of_the_document_as_it_is() -> None:
    """q8 fix5 famiglia-temporal_known: "conserva integralmente text_sha256" and the 9B left the digest out."""
    digest = "845da6a7787d3bae927a80de5fb1350fe17680ae019a62d9981b126626fc00e3"
    prompt = (f'Crea una nota. Se presente, conserva integralmente text_sha256. Esito: {{"status": "resolved", '
              f'"release_id": "03e7ae31", "text_sha256": "{digest}"}}')
    note = finish_note(prompt, None, _created("Stato: resolved."), request=prompt)
    assert note is not None and digest in note and "03e7ae31" not in note
    assert finish_note(prompt, None, _created(f"Stato: resolved. SHA256 {digest}."), request=prompt) is None

def test_a_value_dictated_word_for_word_is_asked_of_the_document_as_it_is() -> None:
    """q8 fix6 credito-extract: "Trascrivi senza interpretare: ...; fatto Il verbale attesta che il pignoramento ha
    avuto esito negativo." and the 9B wrote "Esito pignoramento: Negativo (constatazione verbale)"."""
    fact = "Il verbale attesta che il pignoramento ha avuto esito negativo."
    prompt = ("Crea una scheda con una tabella Campo e Valore. Trascrivi senza interpretare: riferimento PRATICA-702-42; "
              f"importo dichiarato 17137 euro; fatto {fact}. Non indicare l’importo come credito accertato.")
    table = {"type": "table", "columns": ["Campo", "Valore"], "rows": [["Riferimento", "PRATICA-702-42"],
             ["Importo dichiarato", "17.137,00 €"], ["Esito pignoramento", "Negativo (constatazione verbale)"]]}
    paraphrased = [Call("create_document", {"title": "Scheda", "pages": [{"blocks": [table]}]}, {"ok": True})]
    note = finish_note(prompt, None, paraphrased, request=prompt)
    assert note is not None and f"«{fact}»" in note
    assert "Non indicare" not in note and "Trascrivi" not in note and "PRATICA-702-42" not in note
    table["rows"][2] = ["Fatto", fact]
    assert finish_note(prompt, None, paraphrased, request=prompt) is None


def _note(prompt: str, written: str) -> str | None:
    return finish_note(prompt, None, _created(written), request=prompt)


@pytest.mark.parametrize("fact,written", [
    # q8 fix7 credito-create: a word added at the end of the fact.
    ("Il subappaltatore contesta la contabilizzazione delle opere.",
     "Il subappaltatore contesta la contabilizzazione delle opere eseguite."),
    # q8 fix7 famiglia-create: the reference written inside the fact, before its full stop.
    ("L'incarico professionale esclude l'assistenza nel contenzioso.",
     "Nota tecnica: l'incarico professionale esclude l'assistenza nel contenzioso (rif. PRATICA-704-31)."),
])
def test_a_dictated_sentence_is_asked_back_until_it_ends_where_the_request_ends_it(fact: str, written: str) -> None:
    """The same words in the same order are not the sentence the request gave when the document goes on after them:
    "Riporta esattamente questi fatti" asks for each fact as a sentence of its own. A label before it changes
    none of its words."""
    prompt = (f"Crea una nota interna di una pagina. Riporta esattamente questi fatti: {fact} Conservare il "
              "riferimento PRATICA-704-31. Non aggiungere norme o fatti.")
    note = _note(prompt, f"{written}\nRiferimento: PRATICA-704-31.")
    assert note is not None and f"«{fact}»" in note
    for kept in (fact, f"Fatto: {fact}", f"- {fact[:-1]}"):
        assert _note(prompt, f"{kept}\nRiferimento: PRATICA-704-31.") is None, kept


def test_a_reference_the_request_asks_to_keep_is_asked_of_the_document() -> None:
    """q8 fix7 immobili-create: both facts written, "Conservare il riferimento PRATICA-706-31" left out."""
    facts = "Il titolo esclude il passaggio dei veicoli sulla servitù. L'organizzatore ha annullato lo spettacolo."
    prompt = (f"Crea una nota interna di una pagina. Riporta esattamente questi fatti: {facts} Conservare il "
              "riferimento PRATICA-706-31. Non aggiungere norme o fatti.")
    note = _note(prompt, facts)
    assert note is not None and "«PRATICA-706-31»" in note
    assert _note(prompt, f"Rif. PRATICA-706-31\n{facts}") is None
    # A code the request only mentions, or one in the data it pastes, is not asked of the document.
    for other in ("Crea una nota sulla pratica PRATICA-706-31.",
                  'Crea una nota. Riporta lo stato. Esito: {"ticket": "REQ-2026-118", "status": "resolved"}'):
        assert "PRATICA-706-31" not in (_note(other, "Nota.") or "") and "REQ-2026" not in (_note(other, "Nota.") or "")


@pytest.mark.parametrize("prompt,asked", [
    ("Crea una nota. Riporta esattamente questi fatti: La consegna è subordinata al collaudo scritto del cliente. "
     "Il rapporto di sicurezza vieta l'uso della linea. Conservare il riferimento PRATICA-701-31. Non aggiungere fatti.",
     ["La consegna è subordinata al collaudo scritto del cliente.", "Il rapporto di sicurezza vieta l'uso della linea."]),
    ("Riporta esattamente l'art. 2: Il conduttore paga entro il 5 del mese. Poi aggiungi un commento.",
     ["Il conduttore paga entro il 5 del mese."]),
    ("Trascrivi senza interpretare: riferimento PRATICA-702-42; importo dichiarato 17137 euro; fatto Il verbale "
     "attesta l'esito negativo.. Non indicare l’importo come credito accertato.",
     ["PRATICA-702-42", "Il verbale attesta l'esito negativo."]),
    ("Leggi il fatto principale e riportalo letteralmente in chat. Il documento aperto deve rimanere invariato.", []),
    ("Crea una nota. Trascrivi lo stato nel formato «Stato: resolved». Se presente, conserva integralmente il codice.", []),
])
def test_a_dictated_list_is_what_the_cue_opens_with_a_colon_until_the_request_speaks_again(prompt, asked) -> None:
    from daylex_server.agent.checks import dictated

    assert dictated(prompt) == asked


def test_a_quoted_label_and_value_are_asked_back_together() -> None:
    """q8 fix6 locazioni-temporal_known: after "scrivi ciascuno nella frase o nella tabella", «Stato: resolved» came back
    as a callout titled "Stato" holding "resolved" - still not the words the request gave."""
    prompt = "Crea una nota. Trascrivi lo stato nel formato «Stato: resolved». Specifica «Applicabilità: da verificare»."
    split = [Call("create_document", {"title": "Nota", "pages": [{"blocks": [
        {"type": "callout", "title": "Stato", "text": "resolved"}]}]}, {"ok": True})]
    note = finish_note(prompt, None, split, request=prompt)
    assert note is not None and "«Stato: resolved»" in note and "etichetta e valore" in note
    assert "etichetta e valore" not in (finish_note("Redigi una diffida a Mario Rossi.", None, _created("Diffida."),
                                                    request="Redigi una diffida a Mario Rossi.") or "")


def test_the_block_that_holds_a_quoted_label_apart_from_its_value_is_named() -> None:
    """q8 fix9 sanitario-obligation_known: told to write «Scadenza: 2026-02-11» without parting label and value, the
    9B sent the page again with the callout titled "Scadenza" holding "2026-02-11", and said it had fixed it. The
    note names the box and the row that part them and what each must hold."""
    prompt = "Crea una scheda. Riporta «Scadenza: 2026-02-11» e «Adempimento: non attestato». Specifica «Esito: ok»."
    split = [Call("create_document", {"title": "Scheda", "pages": [{"blocks": [
        {"type": "callout", "title": "Scadenza", "text": "2026-02-11"},
        {"type": "table", "columns": ["Campo", "Valore"], "rows": [["Adempimento", "non attestato"]]},
        {"type": "paragraph", "text": "Esito positivo."}]}]}, {"ok": True})]
    note = finish_note(prompt, None, split, request=prompt)
    assert note is not None
    assert ("il riquadro «Scadenza» ha per testo «2026-02-11»: il suo testo sia «Scadenza: 2026-02-11»; la riga "
            "«Adempimento | non attestato» divide «Adempimento: non attestato»: scrivilo intero in una cella") in note
    assert "«Esito: ok»" in note and "riquadro «Esito»" not in note


def test_a_table_the_request_asks_for_is_asked_of_the_document() -> None:
    """q8 fix9 societario-extract: asked for «una tabella di due colonne Campo e Valore», the 9B wrote each value as a
    paragraph "Riferimento: PRATICA-710-42" and the closing check let it through."""
    prompt = ("Crea una scheda di una pagina con una tabella di due colonne Campo e Valore. Trascrivi senza "
              "interpretare: riferimento PRATICA-710-42.")
    paragraphs = [Call("create_document", {"title": "Scheda", "pages": [{"title": "", "blocks": [
        {"type": "paragraph", "text": "Riferimento: PRATICA-710-42"}]}]}, {"ok": True})]
    note = finish_note(prompt, None, paragraphs, request=prompt)
    assert note is not None and "tabella" in note
    table = [Call("create_document", {"title": "Scheda", "pages": [{"title": "", "blocks": [
        {"type": "table", "columns": ["Campo", "Valore"], "rows": [["Riferimento", "PRATICA-710-42"]]}]}]},
        {"ok": True})]
    assert finish_note(prompt, None, table, request=prompt) is None
    for other in ("Crea una scheda senza una tabella: riferimento PRATICA-710-42.",
                  "Aggiungi alla tabella la riga del riferimento PRATICA-710-42."):
        assert finish_note(other, None, paragraphs, request=other) is None, other


def test_a_riquadro_the_request_asks_for_is_held_to_the_document_as_the_run_leaves_it() -> None:
    """run_evals parere_stato_revisione, phase A 28-11: the callout asked at the end of the conclusions was written,
    then rewritten as a paragraph by the repair, and the run ended done without it."""
    prompt = "Aggiungi in fondo alle conclusioni un callout con i tre punti chiave per il cliente."
    document = {"pages": [{"title": "Conclusioni", "blocks": [{"type": "paragraph", "text": "Il recesso è illegittimo."}]}]}
    callout = {"type": "callout", "title": "Punti chiave", "text": "Il preavviso non è stato rispettato."}
    written = [Call("insert_block", {"page": 1, "position": 2, "block": callout}, {"ok": True})]
    assert finish_note(prompt, document, written, request=prompt) is None
    flattened = [*written, Call("update_block", {"page": 1, "block": 2, "content": {
        "type": "paragraph", "text": callout["text"]}}, {"ok": True})]
    note = finish_note(prompt, document, flattened, request=prompt)
    assert note is not None and "chiede un riquadro" in note
    for other in ("Togli il riquadro in fondo alle conclusioni.", "Riscrivi le conclusioni senza un riquadro."):
        assert "chiede un riquadro" not in (finish_note(other, document, flattened, request=other) or ""), other


def test_a_term_the_lawyer_changes_is_not_asked_back() -> None:
    prompt = "Riduci il termine per il pagamento da 15 a 10 giorni."
    assert finish_note(prompt, None, _created("Pagate entro 10 giorni."), request=prompt) is None


def test_the_servers_own_terms_are_not_asked_of_the_document() -> None:
    request = "Opposizione al decreto ingiuntivo notificato il 03/09/2026: prepara una nota per il cliente."
    facts = f"{request}\n{terms.computed(request)}"
    assert "40 giorni" in facts
    note = finish_note(facts, None, _created("Il decreto notificato il 03/09/2026 va opposto entro il 13/10/2026."),
                       request=request)
    assert note is None


def _plan(request: str, **kw: Any) -> Plan:
    return Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=request,
                request=request, **kw)


def test_a_norm_the_lawyer_cited_and_the_draft_left_out_is_asked_for(library: Library) -> None:
    plan = _plan("Diffida a Edilnord, interessi moratori ex D.Lgs. 231/2002 e art. 641 c.p.c.")
    state = RunState(messages=[], calls=_created("Si richiede il pagamento ai sensi dell'art. 641 c.p.c."))
    assert _missing_norms(library, plan, state) == ["D.Lgs. 231/2002"]
    state.calls = _created("Interessi ex d.lgs. n. 231 del 2002 e art. 641 del c.p.c.")
    assert _missing_norms(library, plan, state) == []


def test_an_article_left_out_names_its_act_once(library: Library) -> None:
    plan = _plan("Redigi una nota: indica l'art. 3 del D.Lgs. 23/2015.")
    state = RunState(messages=[], calls=_created("Il regime delle tutele crescenti."))
    assert _missing_norms(library, plan, state) == ["art. 3 D.Lgs. 23/2015"]


@pytest.mark.parametrize("request_text", ["Togli il riferimento al D.Lgs. 231/2002.",
                                          "L'art. 641 c.p.c. è citato a sproposito: correggi.",
                                          "Al posto del D.Lgs. 231/2002 cita l'art. 1284 c.c."])
def test_a_norm_named_to_take_it_out_is_not_asked_back(library: Library, request_text: str) -> None:
    state = RunState(messages=[], calls=_created("Testo senza norme."))
    assert _missing_norms(library, _plan(request_text), state) == []


def test_a_question_asks_no_norm(library: Library) -> None:
    assert _missing_norms(library, _plan("Cosa prevede il D.Lgs. 231/2002?"), RunState(messages=[])) == []


def test_the_missing_norms_reach_the_closing_check() -> None:
    note = finish_note("Diffida.", None, _created("Diffida."), norms=["D.Lgs. 231/2002"])
    assert note is not None and "D.Lgs. 231/2002" in note and "CONTROLLO PRIMA DI CHIUDERE" in note


def test_an_amount_read_in_a_consulted_source_is_given() -> None:
    plan = _plan("Aggiungi una sezione sui costi: contributo unificato per l'opposizione.")
    state = RunState(messages=[])
    call = {"page": 1, "position": 1, "block": _para("Il contributo unificato è di 518 € per valori fino a 52.000 €.")}
    refused = review_call(plan.prompt, None, [], "insert_block", call, "", "", read_in_sources(plan, state))
    assert refused is not None and "518" in refused and "cerca_fonti" in refused
    state.consulted.append(Evidence.of(Origin.LEGAL_AUTHORITY,
                                      'art. 13 D.P.R. 115/2002: euro 518 per i processi di valore '
                                      'superiore a euro 26.000 e fino a euro 52.000'))
    assert review_call(plan.prompt, None, [], "insert_block", call, "", "", read_in_sources(plan, state)) is None


def test_a_figure_of_the_verified_sources_in_the_message_is_given() -> None:
    plan = _plan("Spiega i costi.", sources="Art. 13 D.P.R. 115/2002: euro 98 per i processi di valore fino a "
                                            "euro 1.100")
    call = {"page": 1, "position": 1, "block": _para("Per le cause fino a 1.100 € il contributo è di 98 €.")}
    read = read_in_sources(plan, RunState(messages=[]))
    assert review_call(plan.prompt, None, [], "insert_block", call, "", "", read) is None


def test_a_date_given_as_data_is_given_however_the_document_writes_it() -> None:
    prompt = ('Crea una nota sulla vigenza. Esito del servizio: {"act": "c.p.c.", "num": "183", '
              '"as_of": "2020-01-01", "status": "resolved"}')
    call = {"page": 1, "position": 1, "block": _para("Verifica dell'art. 183 c.p.c. alla data del 01/01/2020: resolved.")}
    assert review_call(prompt, None, [], "insert_block", call, "", "") is None
    made_up = {"page": 1, "position": 1, "block": _para("Verifica dell'art. 183 c.p.c. alla data del 01/02/2020.")}
    assert review_call(prompt, None, [], "insert_block", made_up, "", "") is not None


def test_the_dates_of_pasted_data_are_given_but_only_the_requests_own_are_asked_of_the_document() -> None:
    prompt = ('Crea una scheda interna con l\'udienza del 3 marzo 2026. Riporta «Scadenza: 2026-02-11». Risultato del '
              'motore: {"due_date": "2026-02-11", "computed_at": "2026-11-04", "act_date": "1940-10-28"}')
    done = _created("Udienza: 03/03/2026.", "Scadenza: 2026-02-11")
    assert finish_note(prompt, None, done) is None
    note = finish_note(prompt, None, _created("Scadenza: 2026-02-11"))
    assert note is not None and "3 marzo 2026" in note and "04/11/2026" not in note and "28/10/1940" not in note


def test_a_date_of_the_verified_sources_is_given_where_the_sentence_cites_the_law() -> None:
    law = EvidenceSet((Evidence.of(Origin.LEGAL_AUTHORITY, (
        "AGGIORNAMENTO (171) Il D.Lgs. 10 ottobre 2022, n. 149 ha disposto (con l'art. 35, comma 1) che \"Le "
        "disposizioni del presente decreto hanno effetto a decorrere dal 30 giugno 2023\"."), verified=True),))
    for cited in ("Il D.Lgs. 10 ottobre 2022, n. 149 ha disposto che le disposizioni abbiano effetto dal 30 giugno 2023.",
                  "Ai sensi dell'art. 35, comma 1, le nuove disposizioni hanno effetto dal 30 giugno 2023."):
        call = {"page": 1, "position": 1, "block": _para(cited)}
        assert review_call("Crea una nota.", None, [], "insert_block", call, "", "", law) is None, cited
    paid = {"page": 1, "position": 1, "block": _para("La fattura è stata pagata il 30 giugno 2023.")}
    assert review_call("Crea una nota.", None, [], "insert_block", paid, "", "", law) is not None


def test_a_legal_amount_does_not_become_a_case_fact() -> None:
    plan = _plan("Diffida per la fattura non pagata.", sources="art. 13 D.P.R. 115/2002: euro 518")
    call = {"page": 1, "position": 1, "block": _para("La fattura non pagata ammonta a 518 €.")}
    assert review_call(plan.prompt, None, [], "insert_block", call, "", "",
                       read_in_sources(plan, RunState(messages=[]))) is not None


def test_the_laws_figures_never_crowd_out_the_cases_own_sums() -> None:
    law = " ".join(f"euro {n}.000" for n in range(20, 60))
    prompt = "Diffida per le fatture da 8.200 € e da 10.250 €."
    call = {"page": 1, "position": 1, "block": _para("Il totale dovuto è di 18.450,00 €.")}
    sources = EvidenceSet((Evidence.of(Origin.LEGAL_AUTHORITY, law),))
    assert review_call(prompt, None, [], "insert_block", call, "", "", sources) is None
    made_up = {"page": 1, "position": 1, "block": _para("Il totale dovuto è di 21.770,00 €.")}
    assert review_call(prompt, None, [], "insert_block", made_up, "", "", sources) is not None


def _table(rows: list[list[str]], caption: str = "") -> dict[str, Any]:
    table = {"type": "table", "columns": ["Voce", "Importo"], "rows": rows} | ({"caption": caption} if caption else {})
    return {"title": "Prova", "pages": [{"blocks": [table]}]}


def test_the_rows_after_a_total_are_not_its_addends() -> None:
    """run_evals fix10 crea_incarico: fee, CPA, IVA, the right total, then the payment schedule (acconto, saldo); the
    gate added the saldo and took off the acconto, refused the right total three times and the letter was never made."""
    prompt = "Lettera di incarico: compenso forfettario 4.500 € oltre IVA e CPA, acconto di 1.500 € alla firma e saldo."
    fees = [["Compenso", "4.500,00 €"], ["CPA 4%", "180,00 €"], ["IVA 22%", "1.029,60 €"]]
    schedule = [["Acconto alla firma", "1.500,00 €"], ["Saldo a fine primo grado", "3.000,00 €"]]
    assert review_call(prompt, None, [], "create_document", _table([*fees, ["Totale", "5.709,60 €"], *schedule])) is None
    wrong = review_call(prompt, None, [], "create_document", _table([*fees, ["Totale", "5.715,60 €"], *schedule]))
    assert wrong is not None and "danno 5.709,60 €, non 5.715,60 €" in wrong


def test_a_caption_states_as_total_only_the_amount_it_calls_total() -> None:
    """run_evals fix10 diffida_acconto: «Totale fatture: 18.450,00 €. Acconto ricevuto: 5.000,00 €...» was refused
    because the acconto and the residuo of the same caption were read as totals."""
    prompt = ("Diffida per le fatture 12/2026 di 8.200 € e 19/2026 di 10.250 €, in tutto 18.450 €; acconto di 5.000 € "
              "ricevuto il 28/04/2026.")
    rows = [["12/2026", "8.200,00 €"], ["19/2026", "10.250,00 €"]]
    caption = ("Totale fatture: 18.450,00 €. Acconto ricevuto: 5.000,00 € (28/04/2026). "
               "Importo residuo da corrispondere: 13.450,00 €.")
    assert review_call(prompt, None, [], "create_document", _table(rows, caption)) is None
    wrong = review_call(prompt, None, [], "create_document", _table(rows, caption.replace("18.450", "18.540")))
    assert wrong is not None and "danno 18.450,00 €, non 18.540,00 €" in wrong


def test_a_total_that_names_the_acconti_totals_the_deductions() -> None:
    """Phase A 28-11 p1-9b diffida_acconto: the acconto as a row and «Totale fatture: 18.450,00 € | Totale acconti:
    5.000,00 € | Importo residuo: 13.450,00 €» were refused four times as a total of 5.000,00 €, and the run ended with
    the diffida unchanged. Each «totale» states the first amount after it; one that names the acconti, theirs."""
    prompt = ("Diffida per le fatture 12/2026 di 8.200 € e 19/2026 di 10.250 €, in tutto 18.450 €; acconto di 5.000 € "
              "ricevuto il 28/04/2026: chiedi solo il residuo.")
    rows = [["12/2026", "8.200,00 €"], ["19/2026", "10.250,00 €"], ["Acconto 28/04/2026", "5.000,00 €"]]
    caption = "Totale fatture: 18.450,00 € | Totale acconti: 5.000,00 € | Importo residuo: 13.450,00 €"
    for right in (caption, "Totale dovuto 18.450,00 €, acconto 5.000,00 €, residuo 13.450,00 €"):
        assert review_call(prompt, None, [], "create_document", _table(rows, right)) is None
    assert review_call(prompt, None, [], "create_document",
                       _table([*rows, ["Totale acconti", "5.000,00 €"]])) is None
    wrong = review_call(prompt, None, [], "create_document", _table(rows, caption.replace("5.000,00 € |", "5.500,00 € |")))
    assert wrong is not None and "danno 13.450,00 € e gli acconti 5.000,00 €, non 5.500,00 €" in wrong
    wrong = review_call(prompt, None, [], "create_document", _table(rows, "Totale: 5.000,00 €"))
    assert wrong is not None and "danno 13.450,00 €, non 5.000,00 €" in wrong


DEADLINE_DOC = {"metadata": {"title": "Parere"}, "pages": [{"title": "Termini", "blocks": [
    _para("L'opposizione va notificata entro il 13/10/2026 (art. 641 c.p.c.).")]}]}


def _gate(plan: Plan, name: str, args: dict[str, Any]) -> Refusal | None:
    return asyncio.run(first_refusal(GateCall(plan, RunState(messages=[]), name, args, [], None, None)))  # type: ignore[arg-type]


def test_the_computed_deadline_cannot_be_taken_out() -> None:
    plan = _plan("Verifica ogni citazione normativa del documento e correggi quelle sbagliate.",
                 document=DEADLINE_DOC, deadlines=(date(2026, 10, 13),))
    for name, args in (("replace_text", {"find": "13/10/2026", "replace": "[data]"}),
                       ("replace_text", {"find": "entro il 13/10/2026", "replace": "entro il 23/10/2026"}),
                       ("update_block", {"page": 1, "block": 1, "content": _para("Va notificata entro 20 giorni.")})):
        refused = _gate(plan, name, args)
        assert refused is not None and refused.kind == Kind.DEADLINE and "13/10/2026" in refused.message
    assert _gate(plan, "replace_text", {"find": "13/10/2026", "replace": "13 ottobre 2026"}) is None
    assert _gate(plan, "replace_text", {"find": "(art. 641 c.p.c.)", "replace": "(artt. 641 e 645 c.p.c.)"}) is None


def test_without_a_computed_deadline_the_date_is_the_lawyers_to_change() -> None:
    plan = _plan("Correggi la data.", document=DEADLINE_DOC)
    assert _gate(plan, "replace_text", {"find": "13/10/2026", "replace": "20/10/2026"}) is None


def test_the_deadline_is_computed_on_the_whole_thread() -> None:
    first = "Il cliente ha ricevuto notifica il 3 settembre 2026 di un decreto ingiuntivo: prepara l'opposizione."
    thread = f"{first}\nVerifica ogni citazione normativa del documento."
    assert terms.computed_deadline("Verifica ogni citazione normativa del documento.") is None
    assert terms.computed_deadline(thread) == date(2026, 10, 13)
    assert terms.TERM_SET_BY_JUDGE.search("Il giudice ha ridotto il termine a 20 giorni nel decreto.")
    assert not terms.TERM_SET_BY_JUDGE.search(thread)


def test_a_later_turn_still_shows_the_computed_deadline(library: Library) -> None:
    first = "Il cliente ha ricevuto notifica il 3 settembre 2026 di un decreto ingiuntivo: prepara l'opposizione."
    later = "Verifica ogni citazione normativa del documento e correggi quelle sbagliate."
    shown = router.sources_for(library, later, "", [], conversation=f"{first}\n{later}")
    assert "TERMINI CALCOLATI" in shown and "13/10/2026" in shown
    assert "TERMINI" not in router.sources_for(library, later, "", [])


SHA = "845da6a7787d3bae927a80de5fb1350fe17680ae019a62d9981b126626fc00e3"
TEMPORAL = ("Crea una nota operativa di una pagina relativa alla verifica processuale comune della pratica. Trascrivi lo "
            "stato tecnico nel formato «Stato: resolved». Se presente, conserva integralmente text_sha256. Specifica "
            "«Applicabilità: da verificare». Non ricostruire testi mancanti. Esito acquisito dal servizio di vigenza: "
            '{"schema": 1, "act": "c.p.c.", "num": "183", "status": "resolved", "text_sha256": "' + SHA + '"}')


def test_a_write_cannot_take_out_what_the_request_gives_to_write() -> None:
    """q8 fix9 urbanistica-temporal_known: asked by the closing check for the missing text_sha256, the 9B wrote it
    with update_block over the block that held «Applicabilità: da verificare», and the document went out without it."""
    plan = _plan(TEMPORAL, new_document=True)
    state = RunState(messages=[], calls=_created("Nota operativa di verifica processuale.", "Stato: resolved",
                                                 "Applicabilità: da verificare"))

    def gate(name: str, args: dict[str, Any]) -> Refusal | None:
        return asyncio.run(first_refusal(GateCall(plan, state, name, args, [], None, None)))  # type: ignore[arg-type]

    over = gate("update_block", {"page": 1, "block": 3, "content": _para(f"text_sha256: {SHA}")})
    assert over is not None and over.kind == Kind.LOST_GIVEN and "«Applicabilità: da verificare»" in over.message
    assert "«Stato: resolved»" not in over.message
    for name, args in (("update_block", {"page": 1, "block": 3,
                                         "content": _para(f"Applicabilità: da verificare. text_sha256: {SHA}")}),
                       ("update_block", {"page": 1, "block": 1, "content": _para(f"Nota operativa. text_sha256: {SHA}")}),
                       ("insert_block", {"page": 1, "position": 4, "block": _para(f"text_sha256: {SHA}")})):
        assert gate(name, args) is None, args


def test_a_replacement_already_made_is_answered_with_what_is_left() -> None:
    """run_evals relazione_anonimizza (fix10): the 9B sent again replacements it had already made, read only «non
    trovato», and the run reached its step limit with «Rossi» and «Edilnord» still in the document."""
    from daylex_server.agent.dispatch import _annotated
    from daylex_server.agent.gates import Parsed

    def replace(find: str, replace: str, summary: str, ok: bool = True, page: int | None = None) -> Call:
        return Call("replace_text", {"find": find, "replace": replace, **({"page": page} if page else {})},
                    {"ok": ok, "summary": summary})

    calls = [replace("R.G. n. 12345/2025", "[R.G.]", "Sostituita 1 occorrenza", page=1),
             replace("Mario Rossi", "[CLIENTE]", 'Sostituita 1 occorrenza. Ancora nel documento: "Mario Rossi" ×1, '
                     '"Rossi" ×2. Se è lo stesso nome o testo, sostituisci anche questo.', page=1),
             replace("Mario Rossi", "[CLIENTE]", 'Sostituita 1 occorrenza. Ancora nel documento: "Rossi" ×1. Se è '
                     'lo stesso nome o testo, sostituisci anche questo.'),
             replace("Edilnord S.r.l.", "[CONTROPARTE]", 'Sostituita 1 occorrenza. Ancora nel documento: "Edilnord" '
                     '×1. Se è lo stesso nome o testo, sostituisci anche questo.')]

    def answered(find: str, summary: str, page: int | None = None, before: list[Call] = calls) -> str:
        args = {"find": find, "replace": "[X]", **({"page": page} if page else {})}
        result = {"ok": False, "summary": summary}
        return _annotated(result, Parsed("call_1", "replace_text", args, None), None, before,
                          _plan("Anonimizza la relazione."))["summary"]

    done = answered("R.G. n. 12345/2025", '"R.G. n. 12345/2025" non trovato.', page=2)
    assert done.startswith('"R.G. n. 12345/2025" non trovato.') and "già sostituito con \"[R.G.]\"" in done
    assert '"Rossi"' in done and '"Edilnord"' in done
    # Still in the document after a replacement on one page: the app's own answer stands alone.
    elsewhere = '"Mario Rossi" non è a pagina 2: è a pagina 1. Ometti "page" per sostituirlo ovunque.'
    assert answered("Mario Rossi", elsewhere, page=2, before=calls[:2]) == elsewhere
    assert answered("Anna Neri", '"Anna Neri" non trovato.') == '"Anna Neri" non trovato.'


def test_text_asked_before_the_signature_is_not_written_after_it() -> None:
    """run_evals diffida_iban (fix10): asked to add the payment details «prima della firma», the 9B appended them to
    the block «Milano, 22 aprile 2026 — Avv. Giulia Bianchi», after the signature."""
    signature = "Milano, 22 aprile 2026 — Avv. Giulia Bianchi"
    document = {"title": "Diffida", "pages": [{"title": "Diffida", "blocks": [
        _para("Vi invito e diffido a corrispondere l'importo di 18.450,00 €."), _para(signature)]}]}
    iban = "IBAN: IT60X0542811101000000123456"
    plan = _plan("Aggiungi prima della firma le coordinate per il pagamento: bonifico sul conto dello Studio, "
                 "IBAN IT60X0542811101000000123456.", document=document)

    def gate(name: str, args: dict[str, Any]) -> Refusal | None:
        state = RunState(messages=[], calls=[])
        return asyncio.run(first_refusal(GateCall(plan, state, name, args, [], None, None)))  # type: ignore[arg-type]

    after = gate("update_block", {"page": 1, "block": 2, "content": _para(f"{signature}\n\n{iban}")})
    assert after is not None and after.kind == Kind.PLACEMENT
    assert "insert_block" in after.message and "page 1" in after.message and "position 2" in after.message
    assert gate("insert_block", {"page": 1, "block": _para(iban)}).kind == Kind.PLACEMENT  # type: ignore[union-attr]
    for name, args in (("insert_block", {"page": 1, "position": 2, "block": _para(iban)}),
                       ("update_block", {"page": 1, "block": 2, "content": _para(f"{iban}\n\n{signature}")}),
                       ("update_block", {"page": 1, "block": 1, "content": _para(f"Importo di 18.450,00 €. {iban}")})):
        assert gate(name, args) is None, args
    # Asked anywhere else, the same write is no business of this gate.
    plan = _plan("Aggiungi le coordinate per il pagamento: IBAN IT60X0542811101000000123456.", document=document)
    assert gate("insert_block", {"page": 1, "block": _para(iban)}) is None
