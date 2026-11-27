"""A created draft must contain the requested source values in an independent editor readback."""

from types import SimpleNamespace

from test_runs import _para, _run

from daylex_server.agent import receipts
from daylex_server.agent.checks import Call
from daylex_server.agent.source_transfer import READ_PENDING, requested_fields, transfer_gap

REQUEST = "Non modificare l’originale. Crea una nota separata con il giorno del sopralluogo."


def document(*lines, title="Verbale", key="original"):
    return {"id": key, "metadata": {"title": title}, "pages": [{"title": title, "blocks": [_para(t) for t in lines]}]}


def read(snapshot):
    return Call("read_document", {}, {"ok": True, "data": snapshot})


CREATED = Call("create_document", {}, {"ok": True, "data": {"documentId": "new"}})


def test_values_require_matching_subject_in_the_latest_destination_readback():
    source = document("Il sopralluogo è il 14 maggio. La fattura è di 1.200,50 €.")
    fields = requested_fields("Includi il giorno del sopralluogo e l’importo della fattura.", source)
    assert [f.kind for f in fields] == ["data", "importo"]
    correct = document("Sopralluogo il 14/05. Fattura di EUR 1200,50.", key="new")
    calls = [CREATED, read(correct)]
    assert not transfer_gap(fields, calls)
    assert transfer_gap(fields, [CREATED, read(source)]) == READ_PENDING
    assert transfer_gap(fields, calls + [Call("update_block", {}, {"ok": True})]) == READ_PENDING
    for wrong in ["Il 14 maggio è previsto il pagamento.", "Il sopralluogo non è il 14 maggio.",
                  "Dopo il sopralluogo la consegna avviene il 14 maggio.", "[data del sopralluogo]"]:
        assert transfer_gap(fields, [CREATED, read(document(wrong, "Fattura di EUR 1200,50.",
                                                          title="Sopralluogo il 14 maggio", key="new"))])
    assert transfer_gap(fields, [CREATED, Call("read_document", {}, {"ok": False, "data": correct})]) == READ_PENDING


def test_private_ambiguous_missing_and_intentionally_blank_values():
    private = document("Verbale del sopralluogo.", "NOTE RISERVATE:", "Sopralluogo il 14 maggio.")
    ambiguous = document("Sopralluogo il 14 maggio.", "Sopralluogo il 22 giugno.")
    for source in [private, ambiguous, document("La consegna è il 14 maggio."),
                   document("Sopralluogo il 14 maggio.", title="NOTE RISERVATE")]:
        fields = requested_fields(REQUEST, source)
        assert len(fields) == 1 and fields[0].value is None
        assert transfer_gap(fields, [CREATED, read(document("Sopralluogo il 14 maggio.", key="new"))])
    assert not requested_fields("Non indicare il giorno del sopralluogo.", private)
    assert not requested_fields("Con il giorno del sopralluogo da compilare.", private)


def test_cloud_receipt_projection_requires_source_match_and_contains_only_codes():
    plan = SimpleNamespace(new_document=True, public_goals=("draft",), source_fields=requested_fields(
        REQUEST, document("Sopralluogo il 14 maggio.")))
    state = SimpleNamespace(outcome="done", calls=[CREATED, read(document("Sopralluogo il 14 maggio.", key="new"))])
    assert not receipts.delivered(plan, (receipts.Receipt.CREATED,))
    assert [f.name for f in receipts.verified_facts(SimpleNamespace(plan=plan, state=state), False, False)] == [
        "CREATED", "SOURCE_MATCHED"]
    state.calls.pop()
    assert [f.name for f in receipts.verified_facts(SimpleNamespace(plan=plan, state=state), False, False)] == [
        "CREATED", "SOURCE_PENDING"]


def test_editor_readback_controls_finish_and_repair(tmp_path):
    source = document("Il sopralluogo è fissato al 14 maggio.")
    create = ("tools", [("create_document", {"title": "Nota", "pages": document("Sopralluogo: [data].")["pages"]})])
    done = ("text", "Ho completato la nota.")
    update = ("tools", [("update_block", {"page": 1, "block": 1, "content": _para("Sopralluogo il 14 maggio.")})])
    for label, script, expected in [("incomplete", [create, done, done], "partial"), ("fixed", [create, done, update, done], "done")]:
        prompt = REQUEST.removesuffix(".") + " in stile discorsivo."
        events, audit, _ = _run(tmp_path / label, prompt, script, source)
        assert audit["outcome"] == expected
        names = [event["name"] for event in events if event["type"] == "tool_call"]
        assert names == (["create_document", "read_document"] if label == "incomplete" else
                         ["create_document", "read_document", "update_block", "read_document"])


def test_fields_only_note_can_be_rendered_without_guessing_or_dropping_instructions(tmp_path):
    for label, source, expected in [
        ("known", document("Il sopralluogo è fissato al 14 maggio."), "done"),
        ("ambiguous", document("Sopralluogo il 14 maggio. Sopralluogo il 18 maggio."), "stuck"),
    ]:
        events, audit, _ = _run(tmp_path / label, REQUEST, [], source)
        assert audit["outcome"] == expected
        tools = [e for e in events if e["type"] == "tool_call"]
        if label == "known":
            assert [e["name"] for e in tools] == ["create_document", "read_document"]
            assert "14 maggio" in str(tools[0]["arguments"])
        else:
            assert tools == []
            assert any(e["type"] == "ui" and "chiarire" in str(e) for e in events)
