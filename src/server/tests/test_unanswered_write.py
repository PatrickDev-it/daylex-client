"""A write the app did not answer in time is settled by the server's readback before anything else moves (rfc/073)."""

import json

import pytest
from test_runs import DOC, _para, _run

from daylex_server.agent.gates import Kind
from daylex_server.agent.retry import NOT_SENT
from daylex_server.docsim import DocSim

PROMPT = "Correggi l'ultima riga della diffida."
FIXTURE = DocSim(DOC).doc
LAST = "In difetto agiremo."
EDIT = ("update_block", {"page": 1, "block": 3, "content": _para(LAST)})
OTHER = ("update_block", {"page": 1, "block": 1, "content": _para("Spett.le Edilnord S.r.l., vi diffidiamo.")})


def _late(effect):
    """An app that does `effect` with the first update_block and never answers it; every other call it answers."""
    writes = []

    def app(sim, name, args):
        if name == "update_block":
            writes.append(args)
            if len(writes) == 1:
                effect(sim, name, args)
                return None
        return sim.execute(name, args)

    return app, writes


def _calls(events):
    return [e["name"] for e in events if e["type"] == "tool_call"]


def _texts(blocks):
    return [b.get("text") for b in blocks]


def test_a_write_found_applied_is_ok_and_the_rest_of_its_message_never_goes_out(tmp_path):
    app, writes = _late(lambda sim, name, args: sim.execute(name, args))
    events, log, model = _run(tmp_path, PROMPT, [("tools", [EDIT, OTHER]), ("text", "Fatto.")], FIXTURE, app=app,
                              tool_timeout_s=0.05)
    assert _calls(events)[:2] == ["update_block", "read_document"] and len(writes) == 1
    answers = {m["tool_call_id"]: m["content"] for m in model.requests[1] if m["role"] == "tool"}
    assert json.loads(answers["c1_0"])["ok"] is True
    assert json.loads(answers["c1_1"]) == {"ok": False, "summary": NOT_SENT}
    assert log["outcome"] == "done"


def test_a_write_found_not_applied_is_sent_again_once(tmp_path):
    app, writes = _late(lambda sim, name, args: None)
    sims = []

    def watched(sim, name, args):
        sims.append(sim)
        return app(sim, name, args)

    events, log, _ = _run(tmp_path, PROMPT, [("tools", [EDIT]), ("tools", [EDIT]), ("text", "Fatto.")], FIXTURE,
                          app=watched, tool_timeout_s=0.05)
    assert _calls(events)[:3] == ["update_block", "read_document", "update_block"] and len(writes) == 2
    assert _texts(sims[-1].doc["pages"][0]["blocks"]).count(LAST) == 1
    assert log["outcome"] == "done" and not log.get("refused")


def test_a_document_changed_by_something_else_takes_no_further_write(tmp_path):
    def elsewhere(sim, name, args):
        sim.doc["metadata"]["title"] = "Revisione concorrente"

    app, writes = _late(elsewhere)
    events, log, _ = _run(tmp_path, PROMPT, [("tools", [EDIT]), ("tools", [OTHER]), ("tools", [EDIT]),
                                             ("text", "Fatto.")], FIXTURE, app=app, tool_timeout_s=0.05)
    assert _calls(events).count("update_block") == 1 and len(writes) == 1
    assert log["refused"][Kind.UNSETTLED] >= 1 and log["outcome"] == "partial"


@pytest.mark.parametrize(("applied", "sent"), [(True, 1), (False, 2)])
def test_the_server_written_literal_correction_is_settled_the_same_way(tmp_path, applied, sent):
    prompt = "Sostituisci nel documento «consegna lunedì» con «consegna martedì». Lascia invariato il resto."
    doc = DocSim({"id": "fixture", "pages": [{"title": "Nota", "blocks": [_para("La consegna lunedì è confermata.")]}]})
    writes = []

    def app(sim, name, args):
        if name == "replace_text":
            writes.append(args)
            if len(writes) == 1:
                if applied:
                    sim.execute(name, args)
                return None
        return sim.execute(name, args)

    events, log, _ = _run(tmp_path, prompt, [], doc.doc, app=app, tool_timeout_s=0.05)
    assert _calls(events).count("replace_text") == sent and log["outcome"] == "done"
