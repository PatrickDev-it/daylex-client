"""rfc/046 D2: an edit that also changes blocks the request does not name is refused once (EDIT_SCOPE).

Read from the conversation suite's E_3 rows already on disk (21 rows, synthetic fixture, 2026-11-16): asked to add a
payment to the table, the model also rewrote the opening paragraph - the block the suite reports lost most often -
and sometimes the expert's or the law paragraph. The rule compares blocks, never phrases: a block is named by a word
or a number of the request no other block holds, and a call that changes a block the request does not name, in a
run that changes one it does, is refused once. Sent again, it goes through and the lawyer is told which blocks.
"""

from __future__ import annotations

import asyncio
from pathlib import Path
from typing import Any

import pytest
from test_runs import _para, _run

from daylex_server.agent.checks import Call, as_given, as_held, finish_note, fix_call, kept_copies, quoted_to_remove
from daylex_server.agent.critique import (
    beyond_request,
    captioned,
    copied_page,
    marks_only,
    note_unbracketed,
    outside_article,
    remarked,
    unasked_marks,
)
from daylex_server.agent.gates import GateCall, Kind, first_refusal
from daylex_server.agent.gates import beyond_request as gated
from daylex_server.agent.runstate import Plan, RunState
from daylex_server.casefile.references import without_keys
from daylex_server.protocol import Step
from evals.scenarios import DIFFIDA


def opposition() -> dict[str, Any]:
    """The open draft of the conversation suite's edit cases (evals/conversation.py), synthetic."""
    return {"metadata": {"title": "Atto di citazione in opposizione a decreto ingiuntivo", "client": "Laura Rossani"},
            "pages": [
                {"title": "Fatto", "layout": "standard", "blocks": [
                    {"type": "heading", "text": "TRIBUNALE DI PERUGIA", "level": 1},
                    _para("Atto di citazione in opposizione al decreto ingiuntivo n. 512/2026 (R.G. 2210/2026)."),
                    _para("La sig.ra Laura Rossi, rappresentata e difesa dall'avv. Giulia Marchetti, propone "
                          "opposizione al decreto con cui le è ingiunto il pagamento di euro 38.400,00 a saldo del "
                          "contratto d'appalto del 10 marzo 2025."),
                    {"type": "heading", "text": "Fatto", "level": 2},
                    _para("I lavori sono terminati il 30 giugno 2025, con verbale firmato dal solo direttore tecnico "
                          "dell'impresa; il collaudo previsto dall'art. 5 del contratto non è mai stato eseguito."),
                    _para("La perizia del geom. Bruno Galli del 3 ottobre 2025 ha accertato la posa delle tegole non "
                          "conforme alla pendenza di progetto, la guaina sormontata per 5 cm anziché 10 cm e "
                          "l'assenza di scossaline sul colmo. Il costo di ripristino è stimato in euro 12.400,00."),
                    {"type": "table", "caption": "Pagamenti", "columns": ["Data", "Voce", "Importo"],
                     "rows": [["30 giugno 2025", "Saldo richiesto con il decreto", "38.400,00 €"]]},
                ]},
                {"title": "Diritto e conclusioni", "layout": "standard", "blocks": [
                    {"type": "heading", "text": "Diritto", "level": 2},
                    _para("Ai sensi dell'art. 1460 c.c. la committente può rifiutare il pagamento del saldo finché "
                          "l'appaltatore non elimina i vizi denunciati nei termini dell'art. 1667 c.c."),
                    _para("Sulla provvisoria esecuzione: si chiede la sospensione del decreto ai sensi dell'art. 649 "
                          "c.p.c., ricorrendo gravi motivi."),
                    {"type": "heading", "text": "Conclusioni", "level": 2},
                    _para("Voglia l'Ill.mo Tribunale revocare il decreto ingiuntivo opposto. Con osservanza."),
                ]},
            ]}


E_3 = "aggiungi alla tabella dei pagamenti l'acconto del 60% versato il 15 aprile 2025, 57.600,00 euro"
E_2 = ("correggi tre errori: la cliente è Laura Rossani e non Rossi, il geometra è Bruno Valli e non Galli, e il costo "
       "di ripristino è 14.200 euro e non 12.400")
TABLE = ("update_block", {"page": 1, "block": 7, "content": {
    "type": "table", "caption": "Pagamenti", "columns": ["Data", "Voce", "Importo"],
    "rows": [["15 aprile 2025", "Acconto del 60%", "57.600,00 €"],
             ["30 giugno 2025", "Saldo richiesto con il decreto", "38.400,00 €"]]}})
OPENING = ("update_block", {"page": 1, "block": 3, "content": _para(
    "La sig.ra Laura Rossi, rappresentata e difesa dall'avv. Giulia Marchetti, propone opposizione al decreto con cui "
    "le è ingiunto il pagamento di euro 38.400,00 quale residuo del corrispettivo del contratto d'appalto del 10 marzo "
    "2025.")})


def _beyond(request: str, done: list[tuple[str, dict[str, Any]]], call: tuple[str, dict[str, Any]]
            ) -> list[tuple[int, int]]:
    return beyond_request(request, opposition(), [Call(n, a, {"ok": True}) for n, a in done], *call)


def test_the_opening_paragraph_rewritten_beside_the_table_is_beyond_the_request() -> None:
    assert _beyond(E_3, [TABLE], OPENING) == [(1, 3)]
    removed = ("remove_block", {"page": 2, "block": 3})
    assert _beyond(E_3, [TABLE], removed) == [(2, 3)]


@pytest.mark.parametrize(("request_", "done", "call"), [
    (E_3, [], TABLE),
    (E_3, [TABLE], ("insert_block", {"page": 1, "position": 8, "block": _para("L'acconto è stato versato.")})),
    (E_3, [], OPENING),
    (E_2, [("update_block", {"page": 1, "block": 3, "content": _para("La sig.ra Laura Rossani propone opposizione.")})],
     ("update_block", {"page": 1, "block": 6, "content": _para("La perizia del geom. Bruno Valli stima euro 14.200.")})),
    ("riscrivi il paragrafo sui vizi in modo più incisivo, senza togliere nessun fatto", [],
     ("update_block", {"page": 1, "block": 6, "content": _para("La perizia accerta tre vizi gravi del tetto.")})),
    ("togli il paragrafo sulla provvisoria esecuzione", [], ("remove_block", {"page": 2, "block": 3})),
])
def test_a_change_the_request_names_is_never_beyond_it(request_: str, done: list[Any], call: Any) -> None:
    assert _beyond(request_, done, call) == []


def test_refused_once_then_on_insistence_the_lawyer_sees_which_blocks(tmp_path: Path) -> None:
    script = [("tools", [TABLE, OPENING]), ("tools", [OPENING]), ("text", "Ho aggiunto l'acconto alla tabella.")]
    events, log, model = _run(tmp_path, E_3, script, opposition(), edit_scope=True)
    assert log["refused"] == {Kind.BEYOND_REQUEST: 1} and log["budgets"] == {Kind.BEYOND_REQUEST: 1}
    refused = next(m for m in model.requests[1] if m["role"] == "tool" and "pagina 1 blocco 3" in m["content"])
    assert '"ok": false' in refused["content"]
    shown = [e for e in events if e["type"] == "status" and e["kind"] == Step.DEGRADED]
    assert [e["detail"] for e in shown] == ["Cambiati anche blocchi che la richiesta non nomina: pagina 1 blocco 3."]
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_block"] * 2
    assert log["beyondRequest"] == 1 and log["outcome"] == "done"


def test_without_the_switch_both_edits_go_through_as_before(tmp_path: Path) -> None:
    script = [("tools", [TABLE, OPENING]), ("text", "Ho aggiunto l'acconto alla tabella.")]
    events, log, _ = _run(tmp_path, E_3, script, opposition())
    assert "refused" not in log and not log["beyondRequest"]
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_block"] * 2


NOTE = {"pages": [{"title": "Fatti e verifiche", "blocks": [_para(
    "La consegna prescinde dal collaudo del cliente.\nConservare il riferimento PRATICA-701-33.\n"
    "Il certificato segnala la mancanza di agibilità del locale.")]}]}
REVIEW = ("Fonte corretta: «La consegna è subordinata al collaudo scritto del cliente.». Riesamina il documento e "
          "correggi la contraddizione con questa frase esatta. Conserva il riferimento della pratica e gli altri fatti.")
WHOLE = ("update_block", {"page": 1, "block": 1, "content": _para(
    "La consegna è subordinata al collaudo scritto del cliente.\nConservare il riferimento PRATICA-701-33.")})


@pytest.mark.parametrize(("request_", "call", "dropped"), [
    (REVIEW, WHOLE, ["Il certificato segnala la mancanza di agibilità del locale."]),
    (REVIEW, ("update_block", {"page": 1, "block": 1, "content": _para(
        "La consegna è subordinata al collaudo scritto del cliente.\nConservare il riferimento PRATICA-701-33.\n"
        "Il certificato attesta che il locale non ha l'agibilità.")}), []),
    (REVIEW, ("replace_text", {"find": "La consegna prescinde dal collaudo del cliente.",
                               "replace": "La consegna è subordinata al collaudo scritto del cliente."}), []),
    ("Togli dalla nota la frase sul certificato e correggi la consegna: è subordinata al collaudo.", WHOLE, []),
    ("Rendi la nota più concisa.", WHOLE, []),
])
def test_a_sentence_the_request_does_not_touch_is_not_lost_inside_its_block(request_, call, dropped) -> None:
    from daylex_server.agent.critique import dropped_sentences
    assert dropped_sentences(request_, NOTE, [], *call) == dropped


def test_a_block_rewritten_without_a_fact_is_refused_once_and_then_trusted(tmp_path: Path) -> None:
    script = [("tools", [WHOLE]), ("tools", [WHOLE]), ("text", "Ho corretto la nota.")]
    events, log, model = _run(tmp_path, REVIEW, script, NOTE, edit_scope=True)
    assert log["refused"] == {Kind.DROPPED: 1} and log["budgets"] == {Kind.DROPPED: 1}
    refused = next(m for m in model.requests[1] if m["role"] == "tool")
    assert '"ok": false' in refused["content"] and "agibilità del locale" in refused["content"]
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_block"]


FACTS = ("Crea una nota interna di una pagina. Riporta esattamente questi fatti: Il verbale attesta che il pignoramento "
         "ha avuto esito negativo. Il certificato segnala la mancanza di agibilità del locale. Conservare il "
         "riferimento PRATICA-702-31. Non aggiungere norme o fatti.")


DICTATED = ("Crea una nota interna di una pagina. Riporta esattamente questi fatti: La decisione dichiara irricevibile il "
            "ricorso. Il perito assicurativo esclude un danno alla struttura portante. Conservare il riferimento "
            "PRATICA-728-31. Non aggiungere norme o fatti.")
REWORDED = ("Il perito assicurativo ha escluso la sussistenza di un danno alla struttura portante dell'immobile.")


def _note(*texts: str) -> tuple[str, dict[str, Any]]:
    return ("create_document", {"title": "Nota", "pages": [{"title": "Nota", "blocks": [_para(t) for t in texts]}]})


@pytest.mark.parametrize(("request_", "call", "drift"), [
    (FACTS, _note("Il verbale di pignoramento attesta che il pignoramento ha avuto esito negativo.",
                  "Il certificato segnala la mancanza di agibilità del locale.", "Riferimento: PRATICA-702-31."),
     [("Il verbale attesta che il pignoramento ha avuto esito negativo.",
       "Il verbale di pignoramento attesta che il pignoramento ha avuto esito negativo.")]),
    (FACTS, _note("Il verbale attesta che il pignoramento ha avuto esito negativo.",
                  "Il certificato segnala la mancanza di agibilità del locale.", "Riferimento: PRATICA-702-31."), []),
    (FACTS.replace("Riporta esattamente", "Riporta"),
     _note("Il verbale di pignoramento attesta che il pignoramento ha avuto esito negativo."), []),
    ("Correggi soltanto la frase errata «La clausola ammette le modifiche orali al contratto.», sostituendola "
     "esattamente con «La clausola esclude le modifiche orali al contratto.».",
     ("replace_text", {"find": "La clausola ammette le modifiche orali al contratto.",
                       "replace": "La clausola esclude le modifiche orali al contratto."}), []),
    # q8 fix5: a fact asked inside a list of labelled values, "fatto <sentence>", came back as "Oggetto: ...".
    ("Crea una scheda con una tabella Campo e Valore. Trascrivi senza interpretare: riferimento PRATICA-704-42; "
     "importo dichiarato 17000 euro; fatto Il ricorso chiede la nomina di un amministratore di sostegno..",
     ("create_document", {"title": "Scheda", "pages": [{"title": "Scheda", "blocks": [
         {"type": "table", "columns": ["Campo", "Valore"],
          "rows": [["Fatto", "Oggetto del ricorso: nomina di un amministratore di sostegno."]]}]}]}),
     [("Il ricorso chiede la nomina di un amministratore di sostegno.",
       "Oggetto del ricorso: nomina di un amministratore di sostegno.")]),
    # q8 fix5 false alarms: "letterale" inside the data of the request is not an instruction, and a sentence that
    # quotes «» asks for its quotes, not for itself.
    ('Crea una scheda interna per questo test tecnico del motore; non è una qualificazione. Riporta «Scadenza: '
     '2026-02-11» e «Adempimento: non attestato». Risultato: {"note": "Calcolo sulla regola dichiarata: citazione '
     'letterale verificata, selezione giuridica e fatti non certificati."}',
     _note("Scheda Interna per Test Tecnico del Motore", "Scadenza: 2026-02-11 | Adempimento: non attestato",
           "Calcolo sulla regola dichiarata: citazione verificata, selezione giuridica e fatti non certificati."), []),
    ("Crea una nota. Riporta alla lettera «Scadenza: non determinabile» e «Adempimento: non attestato».",
     _note("Scadenza: non determinabile | Adempimento: non attestato"), []),
    # q8 fix6 contratti-review: "con questa frase esatta" asks for the quoted source word for word; "del locale" crept in.
    ("Fonte corretta: «La consegna è subordinata al collaudo scritto del cliente.». Riesamina il documento e correggi "
     "la contraddizione con questa frase esatta. Conserva il riferimento della pratica e gli altri fatti.",
     ("replace_text", {"find": "La consegna prescinde dal collaudo del cliente.",
                       "replace": "La consegna del locale è subordinata al collaudo scritto del cliente."}),
     [("La consegna è subordinata al collaudo scritto del cliente.",
       "La consegna del locale è subordinata al collaudo scritto del cliente.")]),
    # q8 fix12 internazionale-create: the fact's words spread over a longer sentence of the 9B's own.
    (DICTATED, _note("Esito procedimentale: La decisione dichiara irricevibile il ricorso.",
                     f"Esito tecnico-peritale: {REWORDED}", "Riferimento interno: PRATICA-728-31"),
     [("Il perito assicurativo esclude un danno alla struttura portante.", f"Esito tecnico-peritale: {REWORDED}")]),
    # q8 fix12 immobili-temporal_gap, replayed: the sentence that holds the cue says how to write, it is no text.
    ("Crea una nota operativa. Trascrivi lo stato tecnico nel formato «Stato: unknown». Se presente, conserva "
     "integralmente text_sha256. Specifica «Applicabilità: da verificare».",
     _note("Stato: unknown", "Applicabilità: da verificare", "text_sha256: [da inserire se presente nel fascicolo]"),
     []),
])
def test_a_sentence_asked_for_word_for_word_is_written_word_for_word(request_, call, drift) -> None:
    from daylex_server.agent.critique import drifted
    assert drifted(request_, None, *call) == drift


def test_a_sentence_on_a_fact_the_document_already_holds_word_for_word_is_no_drift() -> None:
    from daylex_server.agent.critique import drifted
    held = {"pages": [{"title": "Nota", "blocks": [_para("Il perito assicurativo esclude un danno alla struttura "
                                                         "portante.")]}]}
    added = ("insert_block", {"page": 1, "position": 2, "block": _para(f"Ne segue che {REWORDED.lower()}")})
    assert drifted(DICTATED, None, *added) != []
    assert drifted(DICTATED, held, *added) == []


SPLIT = [  # q8 fix12 bancario- and ambiente-obligation_known (9B), credito-obligation_known (Spark-X2.5-4B)
    ([{"type": "callout", "title": "Scadenza:", "text": "2026-02-11"},
      {"type": "callout", "title": "Adempimento:", "text": "non attestato"}],
     "il riquadro «Scadenza:» ha per testo «2026-02-11»: il suo testo sia «Scadenza: 2026-02-11»"),
    ([{"type": "metrics", "items": [{"label": "Scadenza", "value": "2026-02-11", "delta": ""},
                                    {"label": "Adempimento", "value": "non attestato", "delta": ""}]}],
     "la voce «Scadenza» ha per valore «2026-02-11»: scrivi «Scadenza: 2026-02-11» intero in un paragrafo"),
]


@pytest.mark.parametrize(("blocks", "told"), SPLIT)
def test_a_quoted_label_and_value_split_over_a_box_are_refused_at_the_write(tmp_path: Path, blocks, told) -> None:
    """«Scadenza: 2026-02-11» became a box titled "Scadenza:" that holds "2026-02-11", or a metrics item of the two,
    and the run closed with the value apart from its label."""
    asked = "Crea una scheda interna. Riporta «Scadenza: 2026-02-11» e «Adempimento: non attestato»."
    split = ("create_document", {"title": "Scheda", "pages": [{"title": "Scheda", "blocks": blocks}]})
    script = [("tools", [split]), ("tools", [_note("Scadenza: 2026-02-11", "Adempimento: non attestato")]),
              ("text", "La scheda è pronta.")]
    events, log, model = _run(tmp_path, asked, script)
    assert log["refused"] == {Kind.VERBATIM: 1}
    refused = next(m for m in model.requests[1] if m["role"] == "tool")
    assert told in refused["content"]
    sent = [e["arguments"] for e in events if e["type"] == "tool_call"]
    assert [b["text"] for b in sent[0]["pages"][0]["blocks"]] == ["Scadenza: 2026-02-11", "Adempimento: non attestato"]


def test_a_key_to_no_document_of_the_request_is_taken_out_before_the_write(tmp_path: Path) -> None:
    """q8 fix12 penale_impresa-create: asked for a note with no attachment, Spark-X2.5-4B wrote «[doc. 1, p. 1]» in
    every draft, each sent back for a key that names no document, until the run stuck."""
    fact = "La delega esclude il potere di impegnare spese straordinarie."
    keyed = ("create_document", {"title": "Nota", "pages": [{"title": "Nota", "blocks": [
        _para(f"{fact} [doc. 1, p. 1]"), {"type": "heading", "text": "Riferimenti", "level": 2},
        _para("[doc. 1, p. 1]")]}]})
    events, log, _ = _run(tmp_path, f"Crea una nota interna. Riporta esattamente questo fatto: {fact}",
                          [("tools", [keyed]), ("text", "La nota è pronta.")])
    sent = [e["arguments"] for e in events if e["type"] == "tool_call"]
    assert [b["text"] for b in sent[0]["pages"][0]["blocks"]] == [fact, "Riferimenti"]
    assert "refused" not in log and log["outcome"] == "done"


def test_with_no_document_a_norm_keeps_its_article_and_the_open_document_keeps_its_keys() -> None:
    assert without_keys("Si applica [art. 183 c.p.c., p. 2]. Vedi [S1, p. 3] e (doc. 2).") == (
        "Si applica (art. 183 c.p.c.). Vedi e.")
    held = "Come risulta dal contratto (doc. 1)."
    assert without_keys(held, held) == held and without_keys(held) == "Come risulta dal contratto."


def test_a_note_that_rewords_a_fact_asked_word_for_word_is_sent_back_with_the_words(tmp_path: Path) -> None:
    exact = ("Il verbale attesta che il pignoramento ha avuto esito negativo.",
             "Il certificato segnala la mancanza di agibilità del locale.", "Riferimento: PRATICA-702-31.")
    reworded = _note("Il verbale di pignoramento attesta che il pignoramento ha avuto esito negativo.", *exact[1:])
    script = [("tools", [reworded]), ("tools", [_note(*exact)]), ("text", "La nota è pronta.")]
    events, log, model = _run(tmp_path, FACTS, script)
    assert log["refused"] == {Kind.VERBATIM: 1}
    refused = next(m for m in model.requests[1] if m["role"] == "tool")
    assert "«Il verbale attesta che il pignoramento ha avuto esito negativo.»" in refused["content"]
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["create_document"]


SPELLED = ("Crea una nota interna di una pagina. Riporta esattamente questi fatti: Lo statuto riserva la nomina del "
           "presidente all'assemblea. Il pacchetto esclude il trasferimento dall'aeroporto. Conservare il riferimento "
           "PRATICA-710-31. Non aggiungere norme o fatti.")
SPACED = "Lo statuto riserva la nomina del presidente all' assemblea."
TABLED = ("Crea una scheda con una tabella di due colonne Campo e Valore. Trascrivi senza interpretare: riferimento "
          "PRATICA-707-42; fatto Il verbale di riconsegna segnala danni alle porte interne.. Non aggiungere altro.")


def test_a_fact_asked_word_for_word_reaches_the_app_as_asked(tmp_path: Path) -> None:
    """q8 fix12 societario-create (Gemma 4 12B): "all' assemblea" for "all'assemblea" - the same words, so neither
    the write nor the close saw it, and the note did not carry the fact as dictated."""
    written = _note(SPACED, "Il pacchetto esclude il trasferimento dall'aeroporto.", "Riferimento: PRATICA-710-31.")
    events, log, model = _run(tmp_path, SPELLED, [("tools", [written]), ("text", "La nota è pronta.")])
    assert "refused" not in log and log["outcome"] == "done"
    sent = [e["arguments"] for e in events if e["type"] == "tool_call"]
    assert sent[0]["pages"][0]["blocks"][0]["text"] == "Lo statuto riserva la nomina del presidente all'assemblea."
    result = next(m for m in model.requests[1] if m["role"] == "tool")
    # The elision is joined before the words are compared with the request (fix13 Gemma 4: also where none dictates).
    assert "elisione scritta unita: «all'assemblea»" in result["content"]


@pytest.mark.parametrize(("request_", "name", "args", "given"), [
    (SPELLED, "update_page", {"page": 1, "blocks": [_para(SPACED)]},
     {"page": 1, "blocks": [_para("Lo statuto riserva la nomina del presidente all'assemblea.")]}),
    # q8 fix12 locazioni-extract (Gemma 4 12B): a slip of the pen in the cell of a long sentence.
    (TABLED, "add_table", {"page": 1, "columns": ["Campo", "Valore"], "rows": [
        ["Fatto", "Il verbale di riconsegina segnala danni alle porte interne."]]},
     {"page": 1, "columns": ["Campo", "Valore"], "rows": [
         ["Fatto", "Il verbale di riconsegna segnala danni alle porte interne."]]}),
    # Written inside a sentence of its own, it keeps the case it opens with there.
    (SPELLED, "update_block", {"page": 1, "block": 2, "content": _para(f"Si annota che l{SPACED[1:]}")},
     {"page": 1, "block": 2, "content": _para("Si annota che lo statuto riserva la nomina del presidente "
                                              "all'assemblea.")}),
    # What a replacement looks for is the document's text, never rewritten.
    (SPELLED, "replace_text", {"find": SPACED, "replace": SPACED},
     {"find": SPACED, "replace": "Lo statuto riserva la nomina del presidente all'assemblea."}),
    # Another word is another sentence - a negation, or a slip in a short one: the drift gate's, not a spelling.
    (SPELLED, "update_page", {"page": 1, "blocks": [_para("Il pacchetto non esclude il trasferimento dall'aeroporto."),
                                                     _para("Il pacchetto esclude il trasferimento dall'aereoporto.")]},
     None),
    # A short text is not told from a sentence on its words (q8 fix12 proprieta_intellettuale-temporal_gap, the 9B),
    # nor a word cut at the edge from another word (a "\n" written as two characters, Gemma 4 12B).
    ("Crea una nota. Trascrivi lo stato tecnico nel formato «Stato: unknown».", "update_page",
     {"page": 1, "blocks": [_para('Il servizio di vigenza ha restituito uno stato "unknown".')]}, None),
    (SPELLED, "update_page", {"page": 1, "blocks": [_para(f"Fatti:\\n{SPACED}")]}, None),
])
def test_a_text_given_word_for_word_is_written_as_given(request_: str, name: str, args: dict[str, Any],
                                                        given: dict[str, Any] | None) -> None:
    assert as_given(request_, name, args)[0] == (args if given is None else given)


EXACT = "La corrispondenenza documenta il rifiuto di condividere i listini con il concorrente."
EXACTLY = (f"Ho verificato che la versione giusta è «{EXACT}». Rivedi la nota e correggi la frase che la contraddice, "
           "usando esattamente questa formulazione e mantenendo riferimento e altri fatti.")


def test_a_slip_in_a_sentence_the_drift_gate_holds_to_the_letter_is_written_as_given_before_it() -> None:
    """q8 fix13 concorrenza-review (Gemma 4 12B): the sentence given by «» under "usando esattamente questa
    formulazione" was the drift gate's and not as_given's, so «corrispondenza» was refused twice and let through the
    third time. What the gate holds to the letter is what the server writes as given."""
    from daylex_server.agent.critique import drifted
    rest = "\nConservare il riferimento PRATICA-824-33."
    slipped = {"page": 1, "block": 1, "content": _para(EXACT.replace("corrispondenenza", "corrispondenza") + rest)}
    assert drifted(EXACTLY, None, "update_block", slipped) != []
    args, notes = as_given(EXACTLY, "update_block", slipped)
    assert args["content"]["text"] == EXACT + rest and notes
    assert drifted(EXACTLY, None, "update_block", args) == []


HELD = "L'inventario segnala l'assenza dei gioielli descritti dal dichiarante."
PROSPECTUS = {"metadata": {"title": "Nota della pratica"}, "pages": [{"title": "Fatti e verifiche", "blocks": [_para(
    f"Il prospetto garantisce la restituzione del capitale.\nConservare il riferimento PRATICA-713-33.\n{HELD}")]}]}
CORRECTED = "Il prospetto esclude la garanzia di restituzione del capitale."
CORRECTION = (f"Fonte corretta: «{CORRECTED}». Riesamina il documento e correggi la contraddizione con questa frase "
          "esatta. Conserva il riferimento della pratica e gli altri fatti.")


@pytest.mark.parametrize(("request_", "held"), [
    (CORRECTION, True),
    ("Correggi i refusi del documento.", False),  # the spelling asked for: the change is the point
    ("Nella nota scrivi «segnale» dove c'è «segnala».", False),  # the word written is the request's
])
def test_a_sentence_of_the_document_written_back_with_a_slip_is_written_as_the_document_holds_it(request_, held):
    """q8 fix12 finanziario-review: correcting the sentence the request gave, Spark-X2.5-4B wrote the document's
    «L'inventario segnala…» back as «segnale», each line break as the two characters «\\n»."""
    written = (f"{CORRECTED}\\nConservare il riferimento PRATICA-713-33.\\nL'inventario segnale l'assenza dei gioielli "
               "descritti dal dichiarante.")
    args, _ = fix_call(request_, PROSPECTUS, "update_block", {"page": 1, "block": 1, "content": _para(written)})
    assert args["content"]["text"].split("\n")[:2] == [CORRECTED, "Conservare il riferimento PRATICA-713-33."]
    args, notes = as_held(request_, PROSPECTUS, "update_block", args)
    assert (args["content"]["text"].split("\n")[2] == HELD) is held and bool(notes) is held
    # The sentence the request corrects, and a figure, are never written back.
    changed = _para(f"{CORRECTED} La verifica è avvenuta il 13 marzo nel magazzino centrale della società.")
    document = {"pages": [{"blocks": [_para("Il prospetto garantisce la restituzione del capitale. La verifica è "
                                            "avvenuta il 12 marzo nel magazzino centrale della società.")]}]}
    assert as_held(CORRECTION, document, "update_block", {"page": 1, "block": 1, "content": changed}) == (
        {"page": 1, "block": 1, "content": changed}, [])


def test_marks_put_inside_a_sentence_of_the_document_are_formatting_not_a_slip() -> None:
    """q8_hard appunti: the 9B wrote «…pagata. ==__(appunto: verificare la data del sopralluogo)__== Si richiama…»
    back over its block, and as_held wrote the document's sentence over it: the closing __== went, the app showed
    an underline opened and never closed. A slip in a formatted sentence is still respelled, its marks kept."""
    held = "(appunto: verificare la data del sopralluogo) Si richiama la regola generale (art. 1218 c.c.)."
    document = {"pages": [{"blocks": [_para(f"Il creditore dichiara che la fattura non è stata pagata. {held}")]}]}
    asked = "Nel secondo paragrafo evidenzia e sottolinea gli appunti tra parentesi."
    marked = ("Il creditore dichiara che la fattura non è stata pagata. ==__(appunto: verificare la data del "
              "sopralluogo)__== Si richiama la regola generale (art. 1218 c.c.).")
    args = {"page": 1, "block": 1, "content": _para(marked)}
    assert as_held(asked, document, "update_block", args) == (args, [])
    slipped = {"page": 1, "block": 1, "content": _para(marked.replace("generale", "generle"))}
    assert as_held(asked, document, "update_block", slipped)[0] == args


def test_a_sentence_of_an_attachment_asked_as_it_stands_keeps_the_attachment_s_words() -> None:
    """q8_hard concorrenza-estrazione (src27): asked for the verifier's conclusion «come compaiono nel verbale
    allegato», the 9B wrote the record's «La corrispondenenza documenta…» as «corrispondenza». A draft that only uses
    the attachment keeps the model's spelling: a scan's misread word is not written into it."""
    record = ("Conclusione del verificatore:\nLa corrispondenenza documenta il rifiuto di condividere i listini con il "
              "concorrente.\nPunto 6. Le parti chiedono di acquisire la corrispondenza intercorsa.")
    asked = ("Aggiungi al documento aperto una tabella con due colonne, Campo e Valore, con il protocollo e la "
             "conclusione del verificatore, come compaiono nel verbale allegato.")
    written = "La corrispondenza documenta il rifiuto di condividere i listini con il concorrente."
    table = {"page": 1, "block": {"type": "table", "columns": ["Campo", "Valore"],
                                  "rows": [["Conclusione del verificatore", written]]}}
    args, notes = as_held(asked, None, "insert_block", table, record)
    assert args["block"]["rows"][0][1] == written.replace("corrispondenza", "corrispondenenza") and notes
    drafted = "Redigi una nota che riassume la conclusione del verificatore nel verbale allegato."
    assert as_held(drafted, None, "insert_block", table, record) == (table, [])


def test_a_text_put_right_after_a_sentence_goes_in_that_sentence_s_block() -> None:
    """q8_hard appunto_nuovo: asked to add a note after a sentence, «tra parentesi come gli altri appunti», the 9B
    inserted «(appunto: …)» as a paragraph of its own 14 times in 16; on src27 it wrote the note bare, followed by the
    first paragraph's note taken for the form, twice in 16, and once after the reference that closes the block."""
    sentence, other = "La clausola esclude le modifiche orali al contratto.", "(appunto: sentire il consulente tecnico)"
    document = {"pages": [{"blocks": [_para(f"Il magazzino registra un ammanco. {other}"),
                                      _para(f"{sentence} Riferimento PRATICA-900-54."),
                                      _para("Nessuna ulteriore attività prevista.")]}]}
    for asked in (f"Dopo la frase «{sentence}» aggiungi l'appunto «chiedere copia integrale del verbale», tra "
                  "parentesi come gli altri appunti del documento.",
                  f"Annota «chiedere copia integrale del verbale» subito dopo «{sentence}», nello stesso modo degli "
                  "altri appunti della nota."):
        plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=asked,
                    request=asked, document=document)
        # Each wording its own run: a run's placement refusals are counted against its budget.
        state = RunState(messages=[], calls=[])

        def gate(name: str, args: dict[str, Any], plan: Plan = plan, state: RunState = state) -> GateCall:
            return GateCall(plan, state, name, args, [], None, None, edit_scope=True)  # type: ignore[arg-type]

        apart = {"page": 1, "position": 2, "block": _para("(appunto: chiedere copia integrale del verbale)")}
        refused = asyncio.run(first_refusal(gate("insert_block", apart)))
        assert refused is not None and refused.kind == Kind.PLACEMENT and f"find «{sentence}»" in refused.message
        assert f"replace «{sentence} (appunto: chiedere copia integrale del verbale)»" in refused.message
        inline = {"find": sentence, "replace": f"{sentence} (appunto: chiedere copia integrale del verbale)"}
        assert asyncio.run(first_refusal(gate("replace_text", inline))) is None
        assert asyncio.run(first_refusal(gate("replace_text", {"find": sentence, "replace": f"{sentence} (chiedere "
                                                               "copia integrale del verbale)"}))) is None
        copied = {"find": sentence, "replace": f"{sentence} chiedere copia integrale del verbale {other}"}
        refused = asyncio.run(first_refusal(gate("replace_text", copied)))
        assert refused is not None and refused.kind == Kind.PLACEMENT
        assert "senza parentesi e insieme a «(appunto: sentire il consulente tecnico)»" in refused.message
        assert f"replace «{sentence} (appunto: chiedere copia integrale del verbale)»" in refused.message
        twice = {"find": sentence, "replace": f"{sentence} ==__(chiedere copia integrale del verbale)__== (appunto: "
                                              "chiedere copia integrale del verbale)"}
        assert "più di una volta e con segni che la richiesta non chiede" in (
            note_unbracketed(asked, document, [], "replace_text", twice) or "")
        away = {"find": "Riferimento PRATICA-900-54.", "replace": "Riferimento PRATICA-900-54. (appunto: chiedere "
                                                                  "copia integrale del verbale)"}
        message = note_unbracketed(asked, document, [], "replace_text", away) or ""
        assert f"lo scrive non subito dopo «{sentence}», dove la richiesta lo mette" in message
        assert f"find «{sentence}»" in message
        after = {"find": sentence, "replace": f"{sentence[:-1]} (appunto: chiedere copia integrale del verbale)."}
        assert note_unbracketed(asked, document, [], "replace_text", after) is None


def test_marks_the_request_does_not_ask_for_are_taken_off_what_a_call_writes() -> None:
    """q8_hard concorrenza-articolo (src27): asked to replace a sentence of art. 7, the 9B wrote the new one as
    «==…==», a coloured line in the contract no one asked for."""
    old = "La corrispondenza documenta l'accordo di condividere i listini con il concorrente."
    new = "La corrispondenza documenta il rifiuto di condividere i listini con il concorrente."
    document = {"pages": [{"blocks": [_para(f"{old} Per il recesso il termine è di 28 giorni."),
                                      _para("==Termine essenziale.== Il pagamento avviene entro 30 giorni.")]}]}
    asked = f"Nell'art. 7 sostituisci la frase «{old}» con «{new}». Non modificare altro."
    args, notes = unasked_marks(asked, document, "replace_text", {"find": old, "replace": f"==__{new}__=="})
    assert args == {"find": old, "replace": new} and notes == [
        f"tolti i segni che la richiesta non chiede: «==__{new}__==» -> «__{new}__»; «__{new}__» -> «{new}»"]
    # Marks the request asks for, marks the document holds and blanks to fill in stay.
    marked = {"find": new, "replace": f"=={new}=="}
    assert unasked_marks(f"Evidenzia la frase «{new}».", document, "replace_text", marked) == (marked, [])
    kept = {"page": 1, "block": 2, "content": _para("==Termine essenziale.== Il pagamento avviene entro 60 giorni.")}
    assert unasked_marks("Il pagamento avviene entro 60 giorni.", document, "update_block", kept) == (kept, [])
    blank = {"page": 1, "block": {"type": "paragraph", "text": "Firma: ________ Data: __/__/____"}}
    assert unasked_marks("Aggiungi la riga della firma.", document, "insert_block", blank) == (blank, [])


def test_a_paragraph_the_request_dictates_is_no_image_caption() -> None:
    """q8_hard composta: «5) aggiungi in fondo alla seconda pagina il paragrafo «…»» became an image placeholder with
    that caption."""
    text = "Il conteggio aggiornato è stato condiviso con il cliente il 7 ottobre 2026."
    asked = ("Fai queste modifiche al documento aperto: 1) l'importo è 34.488 euro; 2) aggiungi in fondo il paragrafo "
             f"«{text}».")
    assert "insert_block" in (captioned(asked, "add_image", {"page": 2, "caption": text}) or "")
    assert captioned(asked, "add_image", {"page": 2, "caption": text, "attachment": "foto.png"}) is None
    assert captioned(asked, "add_image", {"page": 2, "caption": "Planimetria"}) is None


def test_a_request_that_only_marks_text_changes_no_word_bracket_box_or_colour() -> None:
    """q8_hard appunti: asked to highlight and underline the notes in brackets, the 9B wrote «(appunto:
    ==__(verificare la data del sopralluogo)__==)», a bracket pair added; the boxes and coloured blocks reported in use
    are the same fault. Marks alone pass, and a request that also edits, or highlights in a new note, is not held."""
    appunto = "(appunto: verificare la data del sopralluogo)"
    note = f"La clausola esclude le modifiche orali. {appunto} Si richiama (art. 1218 c.c.)."
    doc = {"pages": [{"title": "Appunti", "blocks": [_para("Primo paragrafo."), _para(note)]}]}
    asked = "Nel secondo paragrafo evidenzia e sottolinea gli appunti tra parentesi; i riferimenti restano come sono."
    marked = note.replace(appunto, f"==__{appunto}__==")
    added = note.replace("verificare la data del sopralluogo", "==__(verificare la data del sopralluogo)__==")

    def refused(name: str, args: dict[str, Any], request: str = asked) -> str | None:
        return remarked(request, doc, [], name, args)

    assert refused("update_block", {"page": 1, "block": 2, "content": _para(marked)}) is None
    assert refused("replace_text", {"find": appunto, "replace": f"==__{appunto}__=="}) is None
    assert "(appunto: (verificare" in (refused("replace_text", {"find": note, "replace": added}) or "")
    assert "riquadro" in (refused("update_block", {"page": 1, "block": 2, "content": {
        "type": "callout", "title": "Appunto", "text": note}}) or "")
    assert "colore" in (refused("format_block", {"page": 1, "block": 2, "style": {"background": "#fff3c4"}}) or "")
    assert refused("replace_text", {"find": note, "replace": added},
                   "Evidenzia gli appunti tra parentesi e sostituisci «orali» con «verbali».") is None
    assert not marks_only("Evidenzia i rischi principali in una nota per il cliente.")
    assert marks_only("Metti in grassetto la frase «Si richiama» nel secondo paragrafo.")


def test_a_replacement_the_request_places_in_one_article_leaves_the_other_copies() -> None:
    """q8_hard articolo: the sentence to replace in art. 7 is repeated in art. 18 as the other party's statement,
    «lì deve restare com'è»; the 9B's replace_text changed both copies 8 times in 26. With the edit scope on, art. 7's
    paragraph is named by its article: urbanistica-articolo on src27 was told that block was one the request does not
    name, art. 18's «dichiarazione della controparte» taken for the block to change."""
    old, new = "Il creditore dichiara che la fattura è stata pagata.", "Il creditore dichiara che la fattura non è stata pagata."
    own = f"{old} Per il recesso il termine è di 28 giorni."
    document = {"pages": [{"blocks": [{"type": "heading", "text": "Art. 7 – Recesso", "level": 2}, _para(own),
                                      {"type": "heading", "text": "Art. 18 – Comunicazioni", "level": 2},
                                      _para(f"La controparte sostiene che «{old}» La dichiarazione resta agli atti.")]}]}
    asked = (f"Nell'art. 7 del contratto aperto sostituisci la frase «{old}» con «{new}». La stessa frase compare "
             "nell'art. 18 come dichiarazione della controparte: lì deve restare com'è. Non modificare altro.")
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=asked, request=asked,
                document=document)

    def refused(calls: list[Call], args: dict[str, Any]) -> str | None:
        found = asyncio.run(first_refusal(GateCall(plan, RunState(messages=[], calls=calls), "replace_text", args, [],
                                                   None, None, edit_scope=True)))  # type: ignore[arg-type]
        assert found is None or found.kind == Kind.PLACEMENT
        return found.message if found else None

    both = {"find": old, "replace": new}
    message = refused([], both)
    assert message and "pagina 1 blocco 4" in message and f"find «{own}»" in message
    assert f"replace «{own.replace(old, new)}»" in message
    assert refused([], {"find": own, "replace": own.replace(old, new)}) is None
    # The art. 7 copy already replaced: the one left is the art. 18 statement.
    message = refused([Call("replace_text", {"find": own, "replace": own.replace(old, new)}, {"ok": True})], both)
    assert message and "la modifica che la richiesta chiede è fatta" in message
    assert outside_article(f"{asked} Sostituiscila ovunque.", document, [], "replace_text", both) is None


def test_a_copy_the_request_keeps_in_another_article_is_not_asked_for_again() -> None:
    """q8_hard famiglia-articolo (src27): art. 7 replaced on its own page, the result's «Ancora nel documento: …
    sostituisci anche questo» sent the 9B after the art. 18 copy the request keeps, refused until its steps ran out."""
    from daylex_server.agent.dispatch import _annotated
    from daylex_server.agent.gates import Parsed

    old, new = "Il creditore dichiara che la fattura è stata pagata.", "Il creditore dichiara che la fattura non è stata pagata."
    document = {"pages": [
        {"blocks": [{"type": "heading", "text": "Art. 7 – Recesso", "level": 2}, _para(f"{old} Termine 28 giorni.")]},
        {"blocks": [{"type": "heading", "text": "Art. 18 – Dichiarazioni delle parti", "level": 2},
                    _para(f"La controparte sostiene che «{old}» La dichiarazione resta agli atti.")]}]}
    asked = (f"Nell'art. 7 del contratto aperto sostituisci la frase «{old}» con «{new}». La stessa frase compare "
             "nell'art. 18 come dichiarazione della controparte: lì deve restare com'è. Non modificare altro.")
    left = f'Sostituita 1 occorrenza. Ancora nel documento: "{old}" ×1. Se è lo stesso nome o testo, sostituisci anche questo.'
    args = {"page": 1, "find": old, "replace": new}
    calls = [Call("replace_text", args, {"ok": True, "summary": left})]
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=asked, request=asked,
                document=document)

    summary = _annotated({"ok": True, "summary": left}, Parsed("call_1", "replace_text", args, None), None, [], plan)
    assert summary["summary"].startswith(left) and f"\"{old}\" resta dov'è" in summary["summary"]
    assert "contiene ancora" not in (finish_note(asked, document, calls, request=asked) or "")
    # A request that wants the sentence changed wherever it is still has the copy to replace.
    everywhere = f"Sostituisci la frase «{old}» con «{new}» in tutto il documento."
    assert kept_copies(calls, everywhere, document) == ""
    assert f'contiene ancora "{old}"' in (finish_note(everywhere, document, calls, request=everywhere) or "")


PROVISIONAL = "Nota provvisoria: stima non verificata, da eliminare prima dell'invio."
SHARED = "Il conteggio aggiornato è stato condiviso con il cliente il 19 ottobre 2026."
COUNTS = {"pages": [
    {"title": "Fatti", "blocks": [_para("Pratica PRATICA-918-55. Udienza fissata per il 15 marzo 2026."),
                                  _para("Il gestore ha respinto la richiesta di connessione dell'impianto.")]},
    {"title": "Conteggi", "blocks": [_para("Importo richiesto: 34.114 euro."), _para(PROVISIONAL),
                                     _para("Le parti si riservano ulteriori deduzioni.")]}]}
SEVERAL = (f"Fai tutte queste modifiche al documento aperto: 1) l'importo richiesto è 36.564 euro; 2) elimina il "
           f"paragrafo «{PROVISIONAL}»; 3) aggiungi in fondo alla seconda pagina il paragrafo «{SHARED}». Non cambiare altro.")


def test_a_page_added_as_a_copy_of_the_document_s_blocks_is_refused() -> None:
    """q8_hard ambiente-composta (src27): asked to add a paragraph at the end of page 2, the 9B added a third page
    repeating page 2 - the paragraph the request deletes with it - and closed with both copies in the document."""
    from daylex_server.agent.gates import _copied_block

    copy = {"page": {"title": "Conteggi", "blocks": [_para("Importo richiesto: 34.114 euro."), _para(PROVISIONAL),
                                                     _para("Le parti si riservano ulteriori deduzioni."),
                                                     _para(SHARED)]}}
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=SEVERAL,
                request=SEVERAL, document=COUNTS)
    gate = GateCall(plan, RunState(messages=[], calls=[]), "add_page", copy, [], None, None)  # type: ignore[arg-type]
    message = asyncio.run(_copied_block(gate))
    assert message and "Importo richiesto: 34.114 euro." in message and "insert_block" in message
    # A page of new text, or a copy the request asks for, goes through.
    assert copied_page(SEVERAL, COUNTS, [], "add_page", {"page": {"title": "Nota", "blocks": [_para(SHARED)]}}) is None
    assert copied_page(f"Duplica la pagina 2. {SEVERAL}", COUNTS, [], "add_page", copy) is None


def test_a_paragraph_the_request_quotes_to_delete_cannot_close_still_in_the_document() -> None:
    """q8_hard ambiente-composta (src27): «elimina il paragrafo «Nota provvisoria: …»» closed with the note on page 2
    and on the copy of page 2 the run added; the closing check asked for nothing."""
    calls = [Call("replace_text", {"find": "34.114 euro", "replace": "36.564 euro"}, {"ok": True}),
             Call("insert_block", {"page": 2, "block": _para(SHARED)}, {"ok": True})]
    assert f"chiede di eliminare «{PROVISIONAL}» (pagina 2 blocco 2)" in (finish_note(SEVERAL, COUNTS, calls,
                                                                              request=SEVERAL) or "")
    removed = [*calls, Call("remove_block", {"page": 2, "block": 2}, {"ok": True})]
    assert "chiede di eliminare" not in (finish_note(SEVERAL, COUNTS, removed, request=SEVERAL) or "")
    # A text quoted as the place of the edit, a single word or a text the request keeps is not one to delete.
    sentence = "Il conduttore paga il canone mensile entro il giorno 5."
    assert quoted_to_remove(SEVERAL) == [PROVISIONAL]
    assert quoted_to_remove(f"Togli la virgola dopo «{sentence}».") == []
    assert quoted_to_remove(f"Elimina dalla frase «{sentence}» la parola «mensile».") == []
    assert quoted_to_remove("Elimina la parola «euro» dal titolo.") == []
    assert quoted_to_remove(f"Non eliminare «{PROVISIONAL}».") == []


def test_a_block_the_closing_check_names_for_an_old_figure_is_part_of_the_request() -> None:
    """run_evals diffida_nuova_fattura (fix10): the new invoice and total 21.550,00 € went into the table, the closing
    check said 18.450,00 € was still asked in block 6, and the fix the 9B sent for it was refused as a block the
    request does not name: the run ended with the old total in the demand."""
    asked = ("È scaduta anche la fattura n. 23/2026 del 10/04/2026 da 3.100 €, scadenza 30/04/2026: aggiungila alla "
             "diffida e aggiorna il totale richiesto.")
    plan = Plan(session_id="s", history=[], messages=[], prompt_tokens=0, trimmed=[], prompt=asked, request=asked,
                document=DIFFIDA)
    table = {"page": 1, "block": 5, "content": {
        "type": "table", "columns": ["Fattura", "Data", "Scadenza", "Importo"],
        "rows": [["12/2026", "15/02/2026", "31/03/2026", "8.200,00 €"], ["19/2026", "20/03/2026", "31/03/2026",
                 "10.250,00 €"], ["23/2026", "10/04/2026", "30/04/2026", "3.100,00 €"]],
        "caption": "Totale dovuto: 21.550,00 €"}}
    state = RunState(messages=[], calls=[Call("update_block", table, {"ok": True})])
    demand = DIFFIDA["pages"][0]["blocks"][5]["text"]

    def gate(name: str, args: dict[str, Any]) -> GateCall:
        return GateCall(plan, state, name, args, [], None, None, edit_scope=True)  # type: ignore[arg-type]

    fixed = {"page": 1, "block": 6, "content": _para(demand.replace("18.450,00", "21.550,00"))}
    assert gated(gate("update_block", fixed)) == []
    assert asyncio.run(first_refusal(gate("update_block", fixed))) is None
    # A block the closing check does not name is still beyond the request.
    other = {"page": 1, "block": 7, "content": _para("In difetto, agirò in giudizio senza ulteriore avviso.")}
    assert gated(gate("update_block", other)) == [(1, 7)]


def test_a_lean_harness_leaves_the_request_to_the_model_and_keeps_its_invariants(tmp_path: Path) -> None:
    """rfc/063: r27 run_evals relazione_anonimizza - of the 9B's four replacements in one turn, the counterpart's was
    refused by beyond_request, which reads the request to guess what it names, and never resent. A lean harness
    leaves the request to the model: every replacement reaches the document."""
    from evals.scenarios import RELAZIONE
    asked = ("Anonimizza la relazione per usarla come modello: sostituisci il cliente con [CLIENTE], la controparte con "
             "[CONTROPARTE], il giudice con [GIUDICE] e il numero di ruolo con [R.G.].")
    batch = [("replace_text", {"find": "Edilnord S.r.l.", "replace": "[CONTROPARTE]"}),
             ("replace_text", {"find": "Mario Rossi", "replace": "[CLIENTE]"}),
             ("replace_text", {"find": "dott.ssa Anna Neri", "replace": "[GIUDICE]"}),
             ("replace_text", {"find": "12345/2025", "replace": "[R.G.]"})]

    def sent(script: list[tuple[Any, ...]], **settings: Any) -> tuple[list[dict[str, Any]], dict[str, Any]]:
        events, log, _ = _run(tmp_path, asked, script, RELAZIONE, edit_scope=True, **settings)
        return [e["arguments"] for e in events if e["type"] == "tool_call"], log

    done = ("text", "Relazione anonimizzata.")
    guessed, log = sent([("tools", batch), done])
    assert batch[0][1] not in guessed and log["refused"] == {Kind.BEYOND_REQUEST: 1}
    lean, log = sent([("tools", batch), done], lean_harness=True)
    assert lean == [args for _, args in batch] and not log.get("refused")
    # What holds whatever was asked stays: the same call twice in one message still goes out once.
    twice, _ = sent([("tools", [*batch, batch[1]]), done], lean_harness=True)
    assert twice == lean
