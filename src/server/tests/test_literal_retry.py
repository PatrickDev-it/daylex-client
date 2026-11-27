import pytest
from test_runs import _para, _run

from daylex_server.agent.edit_delivery import literal_field_replacement
from daylex_server.docsim import DocSim

PROMPT = "Sostituisci nel documento «consegna lunedì» con «consegna martedì». Lascia invariato il resto."
DOC = DocSim({"id": "fixture", "pages": [{"title": "Nota", "blocks": [_para("La consegna lunedì è confermata.")]}]}).doc
RETRYABLE = {"ok": False, "data": {"effect": "not_applied", "retryable": True}}


@pytest.mark.parametrize(("failure", "changed", "retries"), [
    (RETRYABLE, False, 1), (RETRYABLE, True, 0),
    ({"ok": False, "summary": "L’utente ha rifiutato questa azione."}, False, 0),
    ({"ok": False, "summary": "Connessione interrotta."}, False, 0),
])
def test_explicit_replace_retries_once_only_after_a_matching_readback(tmp_path, monkeypatch, failure, changed, retries):
    execute = DocSim.execute
    attempts = []

    def app(sim, name, args):
        if name == "replace_text":
            attempts.append(args)
            if len(attempts) == 1:
                if changed:
                    sim.doc["metadata"]["title"] = "Revisione concorrente"
                return failure
        return execute(sim, name, args)

    monkeypatch.setattr(DocSim, "execute", app)
    events, audit, _ = _run(tmp_path, PROMPT, [], DOC)
    names = [event["name"] for event in events if event["type"] == "tool_call"]
    assert names.count("replace_text") == 1 + retries
    assert names.count("read_document") == int(failure is RETRYABLE) + retries
    assert audit["outcome"] == ("done" if retries else "stuck")


def test_acknowledged_but_unapplied_write_cannot_finish(tmp_path, monkeypatch):
    execute = DocSim.execute

    def stale_snapshot(sim, name, args):
        if name == "read_document":
            return {"ok": True, "data": DOC}
        return execute(sim, name, args)

    monkeypatch.setattr(DocSim, "execute", stale_snapshot)
    events, audit, _ = _run(tmp_path, PROMPT, [], DOC)
    assert audit["outcome"] == "stuck" and all(e["type"] != "done" for e in events)


def test_scoped_or_ambiguous_replacements_stay_with_the_private_executor():
    assert literal_field_replacement(PROMPT, DOC) == {"find": "consegna lunedì", "replace": "consegna martedì"}
    assert not literal_field_replacement(PROMPT + " Solo nella citazione.", DOC)
    assert not literal_field_replacement("Non " + PROMPT, DOC)
    assert literal_field_replacement("Area: civile. Pratica 12. " + PROMPT, DOC) == {"find": "consegna lunedì",
                                                                                     "replace": "consegna martedì"}
    assert not literal_field_replacement("Redigi una nota. " + PROMPT, DOC)
    duplicated = DocSim(DOC)
    duplicated.doc["pages"][0]["blocks"].append(_para("consegna lunedì"))
    assert not literal_field_replacement(PROMPT, duplicated.doc)


OLD, NEW = "«consegna lunedì»", "«consegna martedì»"


@pytest.mark.parametrize("prompt", [
    f"Va corretta una frase della nota: dove c'è {OLD} deve esserci {NEW}. Il resto resta invariato.",
    f"Nel documento aperto la frase {OLD} è sbagliata: scrivi al suo posto {NEW} e lascia tutto il resto com'è.",
    f"Sostituisci {OLD} con {NEW} nella nota. Non toccare altro.",
    f"Area: civile. Pratica 12. Correggi nel documento soltanto la frase errata {OLD}, sostituendola esattamente con "
    f"{NEW}. Conserva integralmente il resto.",
    f"Al posto di {OLD} scrivi {NEW}.",
    f"Scrivi {NEW} al posto di {OLD}.",
    f"Cambia {OLD} in {NEW}.",
    f"{OLD} diventa {NEW}.",
])
def test_a_literal_correction_is_read_in_the_words_a_request_says_it_with(prompt):
    """Phase A 28-11, p1-9b on train-hard: only the q8 set's own two phrasings were read as a literal correction, and
    for «dove c'è «A» deve esserci «B»» or «la frase «A» è sbagliata: scrivi al suo posto «B»» the 9B wrote «oralis»
    for «orali», or a new document."""
    assert literal_field_replacement(prompt, DOC) == {"find": "consegna lunedì", "replace": "consegna martedì"}


@pytest.mark.parametrize("prompt", [
    f"Scrivi {NEW} dopo {OLD}.",
    f"Non sostituire {OLD} con {NEW}.",
    f"Se il cliente conferma, sostituisci {OLD} con {NEW}.",
    f"Dove c'è {OLD} deve esserci {NEW}, e poi riassumi la nota.",
    f"Redigi una nota. Al posto di {OLD} scrivi {NEW}.",
    f"Sostituisci {OLD} con {NEW} e «consegna immediata» con «consegna differita».",
    f"Sostituisci {NEW} con {OLD}.",
])
def test_an_addition_a_condition_more_work_or_a_text_the_document_lacks_is_no_literal_correction(prompt):
    assert literal_field_replacement(prompt, DOC) is None
