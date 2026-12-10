"""What the 9B does with one task Claude gives it (rfc/113), and the rules the local planner still reads a lawyer's
request by. A task's kind (catalog.Task) decides what the run may change: no classifier second-guesses it."""

import json

import pytest
from test_runs import DOC, _para, _run

from daylex_server.agent import critique
from daylex_server.agent.catalog import Task
from daylex_server.agent.hooks import CHAT_ONLY, POST_REPLY_HOOKS
from daylex_server.docsim import DocSim
from daylex_server.tools import EDITS_OPEN, EXPORT_TOOLS, MUTATING


def test_a_note_on_the_laws_instruments_is_not_a_verdict_on_the_tools() -> None:
    assert critique.tool_claims("Gli strumenti di tutela disponibili non consentono il recupero integrale; "
                                "non è possibile agire in via monitoria senza prova scritta.") == []
    assert critique.tool_claims("Non è possibile applicare lo stile tramite gli strumenti disponibili.") == [
        "Non è possibile applicare lo stile tramite gli strumenti disponibili"]


@pytest.mark.parametrize("repair", [False, True])
def test_a_task_to_edit_requires_an_actual_change(tmp_path, repair):
    boast = "La bozza contiene già tutti i dati manichino."
    doc = {"pages": [{"blocks": [_para("Parte: [nome]")]}]}
    script = [("text", boast)]
    if repair:
        script += [("tools", [("replace_text", {"find": "[nome]", "replace": "Parte Alfa (esempio)"})]),
                   ("text", "Ho compilato il campo.")]
    else:
        script += [("text", boast)]
    events, log, _ = _run(tmp_path, "Compila il campo [nome] con un nome di fantasia.", script, doc, task=Task.EDIT,
                          stream_reply=True)
    assert log["repairAttempts"]["edit_delivery"] == 1
    assert boast not in "".join(e.get("text", "") for e in events)
    assert log["outcome"] == ("done" if repair else "stuck")
    assert any(e["type"] == "error" for e in events) != repair


def test_a_task_to_read_never_writes_the_open_document(tmp_path):
    """09-12: after «Prepara una memoria…», intake labelled «La penale è manifestamente eccessiva?» an edit and the 9B
    wrote its answer into the memoria. A task to read is read only, whatever its words."""
    answer = "La penale non appare manifestamente eccessiva."
    script = [("tools", [("update_block", {"page": 1, "block": 1, "content": _para(answer)})]), ("text", answer)]
    events, log, _ = _run(tmp_path, "Valuta se la penale per il ritardo prevista nella diffida è manifestamente "
                          "eccessiva e scrivi la valutazione nel documento.", script, DOC, task=Task.READ)
    assert log["preflight"]["editDelivery"] == 0
    assert not [e for e in events if e["type"] == "tool_call" and e["name"] in MUTATING]


def test_a_task_that_writes_is_judged_on_the_document_not_on_its_words(tmp_path):
    """Under Claude a task that writes hands no words on (conductor.py): the passes that judge only the chat text have
    nothing to judge, and never send good work back for an amount or an article only the words name."""
    assert CHAT_ONLY <= {hook.name for hook in POST_REPLY_HOOKS}
    pages = [{"title": "Diffida", "blocks": [_para("Spett.le Beta S.r.l., con la presente si diffida al pagamento "
                                                   "entro quindici giorni, a costituzione in mora ai sensi dell'art. "
                                                   "1219 c.c.")]}]
    script = [("tools", [("create_document", {"title": "Diffida", "pages": pages})]),
              ("text", "Ho scritto la diffida per 99.999,00 € ai sensi dell'art. 9999 c.c.")]
    _, log, _ = _run(tmp_path, "Scrivi una diffida di una pagina per il pagamento di una fattura scaduta, con un "
                     "termine di quindici giorni.", script, task=Task.WRITE)
    assert log["outcome"] == "done" and not set(log.get("repairAttempts") or {}) & CHAT_ONLY


def test_a_task_never_exports(tmp_path):
    """An export is Claude's action in the app (`esporta`), never part of a task the 9B runs."""
    events, _, _ = _run(tmp_path, "Aggiorna il titolo in «Diffida aggiornata» e poi esporta il documento in Word.",
                        [("tools", [("update_metadata", {"title": "Diffida aggiornata"})]), ("text", "Fatto.")], DOC,
                        export_formats=("docx",), task=Task.EDIT)
    assert not [e for e in events if e["type"] == "tool_call" and e["name"] in EXPORT_TOOLS]


WRONG, RIGHT = "La consegna prescinde dal collaudo.", "La consegna segue il collaudo scritto."
# A correction the model writes: which sentence contradicts the source is its to find. One the task spells out
# («…», sostituendola con «…») the server writes itself (literal_field_replacement).
CORRECTION = (f"Fonte corretta: «{RIGHT}». Riesamina il documento e correggi la contraddizione con questa frase "
              "esatta.")
TRANSIENT = {"ok": False, "summary": "Errore transitorio: modifica non applicata. Il documento è invariato; riprova."}


def _correction(tmp_path, monkeypatch, steps, first_write=None, prompt=CORRECTION):
    """`prompt`, a task to edit a one-sentence document, the editor failing the first write if asked."""
    execute, writes = DocSim.execute, []

    def app(sim, name, args):
        if name in MUTATING:
            writes.append(name)
            if first_write and len(writes) == 1:
                return first_write
        return execute(sim, name, args)

    monkeypatch.setattr(DocSim, "execute", app)
    doc = DocSim({"id": "fixture", "pages": [{"title": "Nota", "blocks": [_para(WRONG + "\nConservare PRATICA-1.")]}]}).doc
    return _run(tmp_path, prompt, steps, doc, task=Task.EDIT)


def test_an_edit_that_only_resends_what_it_wrote_ends_without_the_step_limit(tmp_path, monkeypatch):
    """09-12: its edit made, the 9B resent unchanged blocks eight times and the run ended at the step limit. A task
    ends as soon as the 9B only resends: what it applied is what Claude reads."""
    edit = ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})])
    same = ("tools", [("update_block", {"page": 1, "block": 1, "content": _para(RIGHT + "\nConservare PRATICA-1.")})])
    events, log, _ = _correction(tmp_path, monkeypatch, [edit, same, same, same, same])
    assert log["outcome"] == "done_idle" and log["idle"] == 2
    assert not any(e["type"] == "error" for e in events)


@pytest.mark.parametrize("first_write", [None, {"ok": False, "summary": "Errore transitorio simulato: modifica non "
                                                "applicata. Il documento è invariato; riprova la stessa operazione."}])
def test_a_literal_correction_is_written_by_the_server(tmp_path, monkeypatch, first_write):
    """q8 fix12 locazioni-patch and 13 more: Spark-X2.5-4B answered the correction in prose, wrote the whole block
    when made to call a tool, and answered in prose again when the server sent that call back. The server writes a
    correction the task spells out, retried once after a transient failure, and a model that would only talk is never
    asked."""
    prompt = (f"Correggi nel documento soltanto la frase errata «{WRONG}», sostituendola esattamente con «{RIGHT}». "
              "Conserva integralmente il resto.")
    events, log, model = _correction(tmp_path, monkeypatch, [("text", "Ho corretto la frase richiesta.")],
                                     first_write=first_write, prompt=prompt)
    writes = [(e["name"], e["arguments"]) for e in events if e["type"] == "tool_call" and e["name"] != "read_document"]
    assert writes == [("replace_text", {"find": WRONG, "replace": RIGHT})] * (1 + bool(first_write))
    assert log["outcome"] == "done" and not model.requests


@pytest.mark.parametrize(("prompt", "in_place"), [
    (f"Area: civile. Pratica 12. Correggi la frase «{WRONG}», sostituendola con «{RIGHT}».", True),
    (f"Redigi una nuova nota. Correggi nel documento la frase «{WRONG}», sostituendola con «{RIGHT}».", False),
    (f"Correggi nel documento la frase «{WRONG}», sostituendola con «{RIGHT}». Poi aggiungi una firma.", False),
    (f"Area: civile. Correggi la frase «La consegna è immediata.», sostituendola con «{RIGHT}».", False),
])
def test_only_a_closing_correction_of_a_sentence_the_document_holds_names_the_open_document(prompt, in_place):
    from daylex_server.agent.edit_delivery import corrects_open_document
    doc = {"pages": [{"blocks": [_para(WRONG + "\nConservare PRATICA-1.")]}]}
    assert corrects_open_document(prompt, doc) is in_place
    assert not corrects_open_document(prompt, None)


def test_the_delivery_repair_of_an_edit_can_only_write_an_editing_call(tmp_path, monkeypatch):
    call = json.dumps({"name": "replace_text", "arguments": {"find": WRONG, "replace": RIGHT}}, ensure_ascii=False)
    events, log, model = _correction(tmp_path, monkeypatch, [("text", f"Ho corretto la frase: {RIGHT}"), ("text", call),
                                                             ("tools", [("read_document", {})]), ("text", "Fatto.")])
    repair = next(i for i, schema in enumerate(model.schemas) if schema and "anyOf" in schema)
    allowed = {option["properties"]["name"]["const"] for option in model.schemas[repair]["anyOf"]}
    assert allowed == EDITS_OPEN & model.tools[repair - 1] and "replace_text" in allowed
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["replace_text", "read_document"]
    assert log["outcome"] == "done" and log["repairAttempts"]["edit_delivery"] == 1


@pytest.mark.parametrize("reads", [True, False])
def test_a_transient_editor_failure_is_retried_once_after_an_unchanged_readback(tmp_path, monkeypatch, reads):
    """Phase A 28-11, q8-train-hard *-recovery: Gemma 4 12B sent the write the editor had not applied again, three
    times, each refused for want of a read_document it never sent, and the run ended stuck. Read back by the model or,
    when it sends the write straight again, by the server, the retry goes through once."""
    edit = ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})])
    read = ("tools", [("read_document", {})])
    steps = [edit, *[read] * reads, edit, read, ("text", "Fatto.")]
    events, log, _ = _correction(tmp_path, monkeypatch, steps, TRANSIENT)
    calls = [e["name"] for e in events if e["type"] == "tool_call"]
    assert calls == ["replace_text", "read_document", "replace_text", "read_document"]
    assert not log.get("refused") and log["outcome"] == "done"


def test_a_write_sent_again_on_a_document_the_readback_shows_changed_is_refused(tmp_path, monkeypatch):
    """The server's readback lets through only the retry of a write the editor left the document unchanged by."""
    edit = ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})])
    execute = DocSim.execute

    def read(sim, name, args):
        result = execute(sim, name, args)
        if name == "read_document" and result.get("ok"):
            result = {**result, "data": {**result["data"], "pages": []}}
        return result

    monkeypatch.setattr(DocSim, "execute", read)
    events, log, model = _correction(tmp_path, monkeypatch, [edit, edit, ("text", "Non riesco.")], TRANSIENT)
    calls = [e["name"] for e in events if e["type"] == "tool_call"]
    assert calls[:2] == ["replace_text", "read_document"] and calls.count("replace_text") == 1
    assert log["refused"]["repeat"] >= 1
    assert any("Rileggi il documento" in json.dumps(r, ensure_ascii=False) for r in model.requests)


def test_a_write_the_editor_could_not_apply_earns_one_more_reminder(tmp_path, monkeypatch):
    """q8 fix5 lavoro-recovery: reminded once to edit, the 9B wrote; the editor answered a transient error, the 9B
    replied that the sentence was corrected, and the run ended stuck on a reminder already spent."""
    call = ("text", json.dumps({"name": "replace_text", "arguments": {"find": WRONG, "replace": RIGHT}}))
    said = ("text", "Ho corretto la frase.")
    steps = [said, call, said, call, ("tools", [("read_document", {})]), ("text", "Fatto.")]
    events, log, model = _correction(tmp_path, monkeypatch, steps, TRANSIENT)
    calls = [e["name"] for e in events if e["type"] == "tool_call"]
    assert calls == ["replace_text", "read_document", "replace_text", "read_document"]
    assert "rilettura mostra il documento invariato" in json.dumps(model.requests[-3], ensure_ascii=False)
    assert log["outcome"] == "done" and log["repairAttempts"]["edit_delivery"] == 2


def test_a_write_the_server_sent_back_earns_one_more_reminder(tmp_path, monkeypatch):
    """q8 fix13 penale_impresa-review: reminded once to edit, the 9B rewrote the sentence the request gives word for
    word; the server sent the write back with the words to write, the 9B replied that the sentence was corrected, and
    the run ended on a reminder already spent."""
    source = "La consegna segue il collaudo scritto del cliente."
    prompt = f"Fonte corretta: «{source}». Riesamina il documento e correggi la contraddizione con questa frase esatta."
    reworded = {"find": WRONG, "replace": "La consegna dipende dal collaudo scritto del cliente."}
    said = ("text", "Ho corretto la frase.")
    steps = [said, ("text", json.dumps({"name": "replace_text", "arguments": reworded})), said,
             ("text", json.dumps({"name": "replace_text", "arguments": {"find": WRONG, "replace": source}})),
             ("tools", [("read_document", {})]), ("text", "Fatto.")]
    events, log, _ = _correction(tmp_path, monkeypatch, steps, prompt=prompt)
    assert [e["arguments"] for e in events if e["type"] == "tool_call" and e["name"] == "replace_text"] == [
        {"find": WRONG, "replace": source}]
    assert any(e["type"] == "status" and e.get("kind") == "draft_rejected" for e in events)
    assert log["outcome"] == "done" and log["repairAttempts"]["edit_delivery"] == 2


def test_a_failure_that_is_not_transient_is_never_retried(tmp_path, monkeypatch):
    edit = ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})])
    events, log, _ = _correction(tmp_path, monkeypatch, [edit, ("tools", [("read_document", {})]), edit],
                                 {"ok": False, "summary": "L’utente ha rifiutato questa azione."})
    assert [e["name"] for e in events if e["type"] == "tool_call"].count("replace_text") == 1
    assert log["outcome"] != "done"


@pytest.mark.parametrize("request_text", ["Non inserisci dati fittizi", "Metti dati fittizi in chat.",
    "Se ti dico metti dati fittizi?", "Mostra solo un esempio, e metti dati fittizi."])
def test_unqualified_example_request_does_not_override_restrictions(request_text):
    from daylex_server.agent.edit_delivery import requested_target

    assert not requested_target(request_text, "")


def test_a_task_to_fill_with_samples_is_filled_by_the_server(tmp_path):
    doc = {"pages": [{"blocks": [_para("[nome] e [società], vedi [art. 2]")]}]}
    events, log, _ = _run(tmp_path, "Metti dati manichino al momento.", [("text", '{"v1":"Alfa","v2":"Beta"}')], doc,
                          task=Task.EDIT)
    calls = [e for e in events if e["type"] == "tool_call"]
    assert [e["name"] for e in calls] == ["replace_text", "replace_text", "read_document"]
    assert {e["arguments"]["find"] for e in calls[:2]} == {"[nome]", "[società]"}
    assert len({e["id"] for e in calls}) == 3
    assert log["outcome"] == "done"


def test_scope_of_a_sample_recheck():
    from daylex_server.agent.edit_delivery import sample_inspection

    doc = {"pages": [{"blocks": [_para("Parte: [nome].")]}]}
    past = [{"role": "user", "content": "Metti dati fittizi."}]
    assert not sample_inspection(doc, past + [{"role": "user", "content": "Calcola la durata."}])
    assert sample_inspection(doc, past + [{"role": "user", "content": "Non hai fatto nulla."}])


@pytest.mark.parametrize("prompt", ["Ricontrolla tutto e correggi gli errori.", "Verifica e inserisci i dati.",
                                    "Ricontrolla tutto e poi esporta in PDF."])
def test_verification_with_an_action_preserves_the_action(prompt):
    from daylex_server.agent.workflow import read_only

    assert not read_only(prompt)


def test_delivery_excludes_noop_reversal_deletion_and_partial_fill():
    from daylex_server.agent.checks import Call
    from daylex_server.agent.edit_delivery import delivery_gap

    doc = {"pages": [{"blocks": [_para("[nome] e [luogo]")]}]}
    name = Call("replace_text", {"find": "[nome]", "replace": "Alfa"}, {"ok": True})
    restore = Call("replace_text", {"find": "Alfa", "replace": "[nome]"}, {"ok": True})
    assert delivery_gap("edit", doc, [name, restore])
    assert delivery_gap("fill_examples", doc, [name])
    assert delivery_gap("fill_examples", doc, [Call("remove_block", {"page": 1, "block": 1}, {"ok": True})])
    assert delivery_gap("fill_examples", doc, [Call(name.name, name.args, {"ok": False})])
    both = [name, Call("replace_text", {"find": "[luogo]", "replace": "Beta"}, {"ok": True})]

    def snapshot(text):
        return Call("read_document", {}, {"ok": True, "data": {"pages": [{"blocks": [_para(text)]}]}})

    assert delivery_gap("fill_examples", doc, both)
    assert delivery_gap("fill_examples", doc, [*both, snapshot("[nome] e [luogo]")])
    assert not delivery_gap("fill_examples", doc, [*both, snapshot("Alfa e Beta")])
    erase = Call("replace_text", {"find": "Beta", "replace": "Gamma"}, {"ok": True})
    assert delivery_gap("fill_examples", doc, [*both, erase, snapshot("Alfa e Gamma")])


@pytest.mark.parametrize(("request_text", "expected"), [
    # run_evals fix10 nota_cliente_semplice: the 9B intake named no target and the note was never created.
    ("Sulla base di questa relazione scrivi una breve nota per il cliente, in linguaggio semplice e senza termini "
     "tecnici, che spieghi a che punto è la causa e cosa succede adesso.", True),
    ("Scrivi una nota per il cliente sulla base di questa relazione.", True),
    ("Partendo dalla relazione prepara una lettera al cliente.", True),
    ("Sulla base di questa relazione aggiorna la tabella delle udienze.", False),
    ("Sulla base di questa relazione scrivi nel documento una breve nota.", False),
    ("Sulla base di quanto detto scrivi una nota per il cliente.", False),
    ("Sulla base di questa relazione scrivi una nota in chat.", False),
])
def test_a_deliverable_ordered_from_the_open_document_is_a_new_document(request_text, expected):
    from daylex_server.agent.intents import requested_new_document
    assert requested_new_document(request_text, ("draft",), "none", True) is expected


@pytest.mark.parametrize(("request_text", "document_open", "expected"), [
    # run_evals fix10 diffida_norme_giuste and diffida_allegati_multiturno: the 9B intake labelled these edits of the
    # open diffida new_document, and every edit was refused until the run ended stuck.
    ("Aggiungi alla diffida un paragrafo che spiega che gli interessi moratori decorrono automaticamente dal giorno "
     "successivo alla scadenza, citando la norma corretta.", True, False),
    ("Aggiungi una pagina con l'elenco dei documenti allegati: contratto del 10/01/2026, fattura 12/2026 e sollecito "
     "PEC del 14/04/2026.", True, False),
    ("Il cliente mi dice che Edilnord ha pagato un acconto. Aggiorna la diffida: indica l'acconto ricevuto.", True, False),
    ("È scaduta anche la fattura n. 23/2026 del 10/04/2026 da 3.100 €: aggiungila alla diffida.", True, False),
    ("Aggiungi alla diffida un paragrafo sugli interessi.", False, True),
    ("Correggi la diffida e poi crea una nota per il cliente.", True, True),
    ("Spiegami se conviene aggiungere un paragrafo. Prepara una nota separata.", True, True),
    # Phase A 28-11, p1-9b assicurativo-review: an edit verb after another order or a condition orders the edit too.
    ("Ho verificato che la versione giusta è «La polizza esclude i danni.». Rivedi la nota e correggi la frase che la "
     "contraddice, usando esattamente questa formulazione e mantenendo riferimento e altri fatti.", True, False),
    ("Controlla la nota rispetto a questo dato accertato: «La polizza esclude i danni.». Se una frase lo contraddice, "
     "sostituiscila con questa frase esatta senza cambiare il resto.", True, False),
    # With a document open the label stands only where the request makes something: a question on the open note is
    # not a new document.
    ("Rivedi la nota e dimmi se è chiara.", True, False),
    ("Rivedi la nota e prepara una sintesi per il cliente.", True, True),
    ("Redigi l'atto di appello contro questa sentenza.", True, True),
    # q8_hard: the 9B labelled these new_document and the open contract or note was replaced by a new one.
    ("Fai tutte queste modifiche al documento aperto: 1) sostituisci «A.» con «B.»; 2) l'udienza è il 22 aprile "
     "2026, non il 15 marzo 2026. Non cambiare altro.", True, False),
    ("Ora, nell'articolo che disciplina i pagamenti, porta il termine a 100 giorni. Non toccare gli altri articoli.",
     True, False),
    ("Passiamo alla clausola che riguarda i pagamenti: il termine deve diventare di 100 giorni. Il resto del contratto "
     "resta com'è.", True, False),
    ("Dopo la frase «La clausola esclude le modifiche orali al contratto.» aggiungi l'appunto «chiedere copia "
     "integrale del verbale», tra parentesi come gli altri appunti del documento.", True, False),
    ("Annota «chiedere copia integrale del verbale» subito dopo «La clausola esclude le modifiche orali al contratto.», "
     "nello stesso modo degli altri appunti della nota.", True, False),
])
def test_an_order_to_edit_the_open_document_overrules_a_new_document_label(request_text, document_open, expected):
    from daylex_server.agent.edit_delivery import requested_target
    from daylex_server.agent.intents import requested_new_document
    assert requested_new_document(request_text, ("revise",), "new_document", document_open) is expected
    if document_open and not expected:
        assert requested_target(request_text, "new_document") == "edit"


def test_a_task_to_edit_is_an_edit_whatever_its_words(tmp_path):
    """q8 fix12, Gemma 4 12B as intake: goals revise with edit_target none on 24 of 24 reviews of the open note. On
    responsabilita-review the 9B then replied "Il documento è stato aggiornato" with no call, and the run stopped on
    the claim instead of asking for the edit."""
    from daylex_server.agent.edit_delivery import requested_target
    asked = (f"Fonte corretta: «{RIGHT}». Riesamina il documento e correggi la contraddizione con questa frase esatta. "
             "Conserva il riferimento della pratica e gli altri fatti.")
    assert requested_target(asked, "", ("revise", "draft")) == "edit"
    assert requested_target(asked, "", ("answer",)) == ""
    claim = "Il documento è stato aggiornato correggendo la contraddizione."
    script = [("text", claim), ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})]),
              ("text", "Ho corretto la frase.")]
    doc = {"pages": [{"blocks": [_para(WRONG + "\nConservare PRATICA-1.")]}]}
    events, log, _ = _run(tmp_path, asked, script, doc, task=Task.EDIT)
    assert log["repairAttempts"]["edit_delivery"] == 1
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["replace_text"]
    assert log["outcome"] == "done"


@pytest.mark.parametrize(("request_text", "expected"), [
    ("Prepara nel documento una breve nota interna con i controlli ancora necessari.", True),
    ("Inserisci nel documento aperto una tabella dei recapiti.", True),
    ("Spiegami come si prepara nel documento una breve nota interna.", False),
    ("Scrivi nel documento un paragrafo solo se te lo confermo.", False),
    ("Scrivi nel documento una nota. Per ora lasciala in chat.", False),
])
def test_editor_destination_requires_a_current_unconditional_order(request_text, expected):
    from daylex_server.agent.intents import explicit_document_destination
    assert explicit_document_destination(request_text) is expected


@pytest.mark.parametrize("document", [None, DOC])
def test_local_planner_requires_editor_ack_for_a_note_in_the_document(tmp_path, document):
    events, log, _ = _run(
        tmp_path, "Prepara nel documento una breve nota interna.",
        [("text", "Ecco la nota.") for _ in range(15)], document)
    assert not log["outcome"].startswith("done")
    assert not any(event["type"] == "tool_call" for event in events)


@pytest.mark.parametrize(("request_text", "reading"), [
    ("Analizza il fascicolo e dammi le strategie per entrambe le parti.", True),
    ("Esamina gli allegati e dammi un parere.", False),
    ("Confronta i documenti e inserisci le conclusioni nella bozza.", False),
])
def test_case_analysis_preserves_requested_delivery(request_text, reading):
    from daylex_server.agent.workflow import read_only
    assert read_only(request_text) is reading


@pytest.mark.parametrize(("request_text", "reading"), [
    ("Qual è il totale richiesto nella diffida e quali fatture comprende?", True),
    ("Qual'è la scadenza indicata nella diffida?", True),
    ("Qual è il termine? Aggiornalo a 20 giorni.", False),
    ("Qual è il punto debole? Evidenzialo nel documento.", False),
])
def test_a_question_written_qual_e_is_a_question(request_text, reading):
    """run_evals diffida_domanda (fix10): «Qual è il totale…?» was not read as a question, the edit delivery asked
    the 9B for a change nobody requested and it rewrote the date of the diffida."""
    from daylex_server.agent.workflow import read_only
    assert read_only(request_text) is reading


@pytest.mark.parametrize("applied", [False, True])
def test_a_task_to_write_is_done_only_when_the_editor_acknowledges_the_document(tmp_path, applied):
    refuse = "La compravendita esula dal flusso."
    create = {"title": "Compravendita", "pages": [
        {"title": "Condizioni", "blocks": [_para("Venditore: [nome]. Finanziamento green da confermare.")]}]}
    script = [("text", refuse)]
    script += [("text", json.dumps(create)), ("text", "Documento pronto.")] if applied else [("text", refuse)]
    events, log, model = _run(tmp_path, "Scrivi un modello riutilizzabile di contratto di compravendita immobiliare "
                              "con finanziamento green, con i dati da compilare tra parentesi quadre.", script,
                              task=Task.WRITE, stream_reply=True)
    first_tool_step = next(i for i, tools in enumerate(model.tools) if tools)
    assert model.choices[first_tool_step] == "required" and model.tools[first_tool_step] == {"create_document"}
    assert refuse not in "".join(e.get("text", "") for e in events)
    assert (events[-1]["type"], log["outcome"]) == (("done", "done") if applied else ("error", "stuck"))
    assert bool(log.get("tools", {}).get("create_document")) == applied


@pytest.mark.parametrize("prompt", ["Spiegami come scrivere una bozza di compravendita.",
    "Scrivimi una bozza di contratto in chat.", "Non creare un nuovo contratto.",
    "Compila il contratto aperto con questi dati.", "Prepara un modello di menu."])
def test_contract_admission_override_is_specific(prompt):
    from daylex_server.agent.intents import explicit_contract_draft
    assert not explicit_contract_draft(prompt)


def test_a_named_field_the_task_gives_a_value_is_replaced_by_the_server(tmp_path):
    prompt = "Nel documento aperto sostituisci il campo [parte] con Parte Sintetica Alfa. Lascia invariato il resto."
    events, log, model = _run(tmp_path, prompt, [], {"pages": [{"blocks": [_para("Firma [parte], data [data].")]}]},
                              task=Task.EDIT)
    calls = [e for e in events if e["type"] == "tool_call"]
    assert [e["name"] for e in calls] == ["replace_text", "read_document"]
    assert calls[0]["arguments"] == {"find": "[parte]", "replace": "Parte Sintetica Alfa"}
    assert log["outcome"] == "done" and not model.requests


@pytest.mark.parametrize(("request_text", "expected"), [
    ("Esporta questa diffida in formato Word, così il collega la rivede.", "docx"),
    ("Esportala in PDF.", "pdf"),
    ("Per favore salva il documento come file Excel.", "xlsx"),
    ("Esporta in Word e aggiorna la data.", None),
    ("Aggiorna la data. Poi esporta in Word.", None),
    ("Prepara un file Excel con le scadenze e esportalo in xlsx.", None),
    ("Come si esporta in Word?", None),
])
def test_an_order_only_to_export_names_its_format(request_text, expected):
    from daylex_server.agent.intents import export_only
    assert export_only(request_text) == expected


@pytest.mark.parametrize(("prompt", "formats", "call"), [
    ("Esporta questa diffida in formato Word, così il collega la rivede.", ("docx",),
     ("export_file", {"format": "docx"})),
    ("Esportala in PDF.", (), ("export_pdf", {})),
])
def test_an_order_only_to_export_is_exported_by_the_server(tmp_path, prompt, formats, call):
    """run_evals esporta_word (fix10): intake labelled the export an edit, a preparation note wrote that the app makes
    no .docx, and the 9B changed the title to have an edit to show. The server exports, as it replaces a named field."""
    intake = ("text", json.dumps({"purpose": "studio", "capability": "available", "self_contained": True,
                                  "turns": [], "goals": ["revise"], "edit_target": "edit"}))
    events, log, _ = _run(tmp_path, prompt, [intake, ("tools", [("update_metadata", {"title": "Diffida"})])], DOC,
                          export_formats=formats, intent_gate_mode="enforce")
    assert [(e["name"], e["arguments"]) for e in events if e["type"] == "tool_call"] == [call]
    assert log["outcome"] == "done" and log["preflight"]["editDelivery"] == 0
    assert not any(e["type"] == "error" for e in events)


@pytest.mark.parametrize(("request_text", "expected"), [
    ("Prepara un file Excel con le scadenze della causa Rossi c. Edilnord.", "xlsx"),
    ("Redigi la diffida e poi esportala in Word.", "docx"),
    ("Esporta questa diffida in formato Word, così il collega la rivede.", "docx"),
    ("Non creare un file Excel: scrivi le scadenze in chat.", None),
    ("Prepara una tabella delle scadenze.", None),
])
def test_an_export_ordered_anywhere_in_the_request_names_its_format(request_text, expected):
    from daylex_server.agent.intents import requested_export
    assert requested_export(request_text) == expected


def test_an_export_goal_the_request_never_asks_for_is_not_required(tmp_path):
    """run_evals parere_stato_revisione (fix10): intake added «export» to «Il parere è pronto per la revisione del
    partner: aggiorna lo stato e aggiungi … un callout», and the run that did both ended «non sono riuscito a
    completare la richiesta» for want of an export nobody asked for."""
    intake = ("text", json.dumps({"purpose": "legal", "capability": "available", "self_contained": True,
                                  "turns": [], "goals": ["revise", "export"], "edit_target": "edit"}))
    work = ("tools", [("update_metadata", {"status": "review"}),
                      ("insert_block", {"page": 1, "block": {"type": "callout", "title": "Punti chiave",
                                                             "text": "Il credito ammonta a 18.450,00 €."}})])
    prompt = ("Il documento è pronto per la revisione del partner: aggiorna lo stato e aggiungi in fondo un callout "
              "con il punto chiave per il cliente.")
    events, log, _ = _run(tmp_path, prompt, [intake, work, ("text", "Stato aggiornato e callout aggiunto.")], DOC,
                          export_formats=("docx",), intent_gate_mode="enforce")
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_metadata", "insert_block"]
    assert log["outcome"] == "done" and not any(e["type"] == "error" for e in events)
