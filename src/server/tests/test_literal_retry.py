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
