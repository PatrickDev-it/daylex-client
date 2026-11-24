import asyncio
import json
from unittest.mock import AsyncMock

import pytest
from test_config import deploy_env
from test_runs import DOC, _para, _run

from daylex_server.agent import orchestration, planner_worker
from daylex_server.casefile.fascicolo import Store
from daylex_server.kit.config import ConfigError, Settings


def decision(goals):
    return "text", json.dumps({"purpose": "studio", "capability": "available", "self_contained": True,
                               "turns": [], "goals": goals})


def test_private_context_is_local_through_a_complete_document_edit(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value=json.dumps({"cover": "Verificherò i vincoli.",
                                              "actions": ["extract_constraints", "outline_deliverables", "deliver"]}))
    monkeypatch.setattr(orchestration, "mirror", cloud)
    script = [decision(["revise", "organize"]), ("text", '{"note":"NOTE_PRIVATE_ALPHA"}'),
              ("text", '{"note":"NOTE_PRIVATE_BETA"}'),
              ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("In difetto agiremo.")})]),
              ("text", "Ho aggiornato il documento.")]
    events, log, model = _run(tmp_path, "Correggi il blocco tre. PRIVATE_PROMPT_MARKER.", script, DOC,
                              planner_provider="claude", intent_gate_mode="enforce")
    assert log["outcome"].startswith("done")
    assert log["preflight"]["plannerActions"] == 3
    assert any(e["type"] == "tool_call" and e["name"] == "update_block" for e in events)
    assert any(e.get("text", "").startswith("Verificherò") for e in events)
    assert "NOTE_PRIVATE_ALPHA" in str(model.requests[2]) and "NOTE_PRIVATE_BETA" in str(model.requests[3])
    assert "PRIVATE_PROMPT_MARKER" in str(model.requests[0]) and "Edilnord" in str(model.requests[0])
    cloud.assert_awaited_once()
    public = cloud.await_args.args[-1]
    assert public.goals == ("revise", "organize")
    for private in ("PRIVATE", "Edilnord", "Rossi", "fattura", "s1", "update_block"):
        assert private not in public.prompt()


def test_same_intent_yields_identical_provider_input_across_private_cases(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Riassumerò i materiali."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    for case in ("ALPHA", "BETA"):
        filename = f"contratto_{case}.pdf"
        pages = [(1, filename, 1, f"Pagina privata {case}")]
        monkeypatch.setattr(Store, "page_samples", lambda self, session_id, sample=pages: (sample, 1))
        doc = {"pages": [{"blocks": [_para(f"Fascicolo {case}")]}]}
        _, log, model = _run(tmp_path, f"Riassumi la pratica {case}.", [decision(["summarize"])], doc,
                             history=({"role": "user", "text": f"Antefatto {case}"},),
                             planner_provider="claude", intent_gate_mode="enforce")
        assert log["outcome"].startswith("done")
        for private in (filename, pages[0][-1], f"Antefatto {case}", f"Fascicolo {case}", f"pratica {case}"):
            assert private in str(model.requests[0])
    first, second = [call.args[-1].prompt() for call in cloud.await_args_list]
    assert first == second
    assert all(case not in first for case in ("ALPHA", "BETA"))


def test_unknown_intent_or_broken_plan_stops_before_side_effect(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["arbitrary"],"cover":"Plan"}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    for goal in ("private-client-name", "draft"):
        events, log, _ = _run(tmp_path, "Aggiorna il documento.", [decision([goal])], DOC,
                              planner_provider="claude", intent_gate_mode="enforce")
        assert log["outcome"] == "model_error"
        assert all(e["type"] != "tool_call" for e in events)
    cloud.assert_awaited_once()


def test_personal_profile_is_bound_to_both_the_approved_key_and_device():
    from daylex_server.access import digest, planner_holder

    key_hash = digest("synthetic-key")
    binding = digest(key_hash + ":device-one")
    assert planner_holder("named", binding, key_hash, "device-one") == ""
    assert planner_holder("named", binding, key_hash, "device-two") is None
    assert planner_holder("named", binding, digest("other-key"), "device-one") is None
    assert planner_holder("named", binding, "", "device-one") is None
    assert planner_holder("named", "", key_hash, "device-one") == "named"


def test_only_the_host_identity_can_use_the_personal_login(tmp_path):
    from bounded_planner.personal import PersonalClaude
    from bounded_planner.providers import Provider
    profiles = tmp_path / "profiles.json"
    personal = {"auth": "personal", "model": "opus"}
    profiles.write_text(json.dumps({"": personal, "other": personal,
                                    "third": {"provider": "codex", "model": "sdk-model", "api_key": "fake"}}))
    def owner(holder):
        return planner_worker.owner_transport(str(profiles), "claude", "durable-home", holder)
    assert owner("") == PersonalClaude("opus", "durable-home")
    assert owner("third").provider is Provider.CODEX
    for holder in ("other", "missing"):
        with pytest.raises(ValueError):
            owner(holder)


def test_owner_model_selection_is_closed_and_applies_to_the_native_sdk(tmp_path):
    from bounded_planner.personal import PersonalClaude
    from daylex_server.protocol import PlannerSelection, RunRequest

    profiles = tmp_path / "profiles.json"
    profiles.write_text(json.dumps({"": {"auth": "personal", "model": "claude-opus-5-5"}}))
    wire = {"model": "claude-sonnet-5-5", "effort": "medium"}
    request = RunRequest(sessionId="synthetic", prompt="example", plannerSelection=wire)
    assert planner_worker.owner_transport(str(profiles), "claude", "", "", request.plannerSelection) == (
        PersonalClaude(wire["model"], "", "medium"))
    for invalid in (wire | {"model": "private-name"}, wire | {"effort": "private-note"}, wire | {"extra": "text"}):
        with pytest.raises(ValueError):
            PlannerSelection.model_validate(invalid)
        with pytest.raises(ValueError):
            asyncio.run(planner_worker.dispatch({"holder": "", "public": {"goals": ["compare"],
                "actions": ["deliver"], "required": [], "terminal": "deliver"}, "selection": invalid},
                str(profiles), "claude", ""))


def test_worker_rebuilds_prompt_and_rejects_unrecognized_data_before_provider(monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Completerò la richiesta."}')
    monkeypatch.setattr(planner_worker, "owner_transport", lambda *args: cloud)
    public = {"goals": ["summarize"], "actions": ["deliver"], "required": [], "terminal": "deliver"}
    def dispatch(public):
        return asyncio.run(planner_worker.dispatch({"holder": "private-name", "public": public}, "p", "claude", ""))
    assert json.loads(dispatch(public))["actions"] == ["deliver"]
    public_task, = cloud.await_args.args
    assert "private-name" not in public_task.prompt()
    for injection in ({"goals": ["CLIENT_MARKER"]}, {"prompt": "CLIENT_MARKER"}, {"actions": ["CLIENT_MARKER"]}):
        with pytest.raises(ValueError):
            dispatch(public | injection)
    cloud.assert_awaited_once()


@pytest.mark.parametrize("override", [{"INTENT_GATE_MODE": "shadow"}, {"GRAMMAR_URL": "https://third-party.example"},
                                      {"CAPABILITY_LLM_URL": "http://other.example"}, {"WEB_SEARCH_PROVIDER": "auto"}])
def test_private_planning_profile_requires_local_readers(override):
    with pytest.raises(ConfigError):
        Settings.from_env(deploy_env(PLANNER_PROVIDER="claude", **override))

@pytest.mark.parametrize("repair", [False, True])
def test_requested_edit_requires_an_actual_change(tmp_path, monkeypatch, repair):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    decision_data = json.loads(decision(["revise"])[1]) | {"edit_target": "fill_examples"}
    boast = "La bozza contiene già tutti i dati manichino."
    doc = {"pages": [{"blocks": [_para("Parte: [nome]")]}]}
    script = [("text", json.dumps(decision_data)), ("text", boast)]
    if repair:
        script += [("tools", [("replace_text", {"find": "[nome]", "replace": "Parte Alfa (esempio)"})]),
                   ("text", "Ho compilato il campo.")]
    else:
        script += [("text", boast)]
    events, log, _ = _run(tmp_path, "Riempi i campi con valori di fantasia.", script, doc,
                          planner_provider="claude", intent_gate_mode="enforce", stream_reply=True)
    assert log["repairAttempts"]["edit_delivery"] == 1
    assert boast not in "".join(e.get("text", "") for e in events)
    assert log["outcome"] == ("done" if repair else "stuck")
    assert any(e["type"] == "error" for e in events) != repair
    assert "edit_target" not in cloud.await_args.args[-1].prompt()


@pytest.mark.parametrize("request_text", ["Non inserisci dati fittizi", "Metti dati fittizi in chat.",
    "Se ti dico metti dati fittizi?", "Mostra solo un esempio, e metti dati fittizi."])
def test_unqualified_example_request_does_not_override_restrictions(request_text):
    from daylex_server.agent.edit_delivery import requested_target

    assert not requested_target(request_text, "")


def test_explicit_sample_fill_uses_confirmed_tools_even_with_a_missed_intake_label(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    doc = {"pages": [{"blocks": [_para("[nome] e [società], vedi [art. 2]")]}]}
    script = [decision(["revise"]), ("text", '{"v1":"Alfa","v2":"Beta"}')]
    events, log, _ = _run(tmp_path, "Metti dati manichino al momento.", script, doc,
                          planner_provider="claude", intent_gate_mode="enforce")
    calls = [e for e in events if e["type"] == "tool_call"]
    assert {e["arguments"]["find"] for e in calls} == {"[nome]", "[società]"}
    assert len({e["id"] for e in calls}) == 2
    assert log["outcome"] == "done"
    assert any("documento: 2" in e.get("text", "") for e in events)


@pytest.mark.parametrize("prompt", ["Sei sicuro? Ricontrolla tutto prima", "Verifica di nuovo la bozza.",
                                    "Puoi ricontrollare tutto prima di procedere?"])
def test_current_verification_overrides_a_historical_edit(tmp_path, monkeypatch, prompt):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Verificherò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    stale = json.loads(decision(["revise"])[1]) | {"edit_target": "fill_examples"}
    doc = {"pages": [{"blocks": [_para("Parte: [nome]. Sede: [luogo].")]}]}
    history = ({"role": "user", "text": "Metti dati manichino."},
               {"role": "assistant", "text": "Ho compilato tutti i campi."})
    events, log, _ = _run(tmp_path, prompt, [("text", json.dumps(stale)),
                          ("text", "Tutti i campi sono stati compilati con il nuovo nome inventato.")], doc, history=history,
                          planner_provider="claude", intent_gate_mode="enforce")
    assert log["preflight"]["editDelivery"] == 0
    assert all(e["type"] not in ("tool_call", "error") for e in events)
    assert events[-1]["type"] == "done"
    assert cloud.await_args.args[-1].goals == ("compare",)
    answer = "".join(e.get("text", "") for e in events)
    assert "2" in answer and "[nome]" in answer and "incompleta" in answer
    assert "inventato" not in answer


def test_scope_of_a_sample_recheck_and_unavailable_planner(tmp_path, monkeypatch):
    from daylex_server.agent.edit_delivery import sample_inspection

    doc = {"pages": [{"blocks": [_para("Parte: [nome].")]}]}
    past = [{"role": "user", "content": "Metti dati fittizi."}]
    assert not sample_inspection(doc, past + [{"role": "user", "content": "Calcola la durata."}])
    assert sample_inspection(doc, past + [{"role": "user", "content": "Non hai fatto nulla."}])
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value="{}"))
    events, log, _ = _run(tmp_path, "Ricontrolla tutto.", [decision(["compare"])], doc,
                          history=({"role": "user", "text": "Metti dati fittizi."},),
                          planner_provider="claude", intent_gate_mode="enforce")
    assert log["outcome"] == "partial" and events[-1]["type"] == "done"
    assert any("[nome]" in e.get("text", "") and "cloud" in e["text"] for e in events)


@pytest.mark.parametrize("prompt", ["Ricontrolla tutto e correggi gli errori.", "Verifica e inserisci i dati.",
                                    "Ricontrolla tutto e poi esporta in PDF."])
def test_verification_with_an_action_preserves_the_action(prompt):
    from daylex_server.agent.workflow import read_only

    assert not read_only(prompt)


def test_receipts_exclude_noop_reversal_deletion_and_partial_fill():
    from daylex_server.agent.checks import Call
    from daylex_server.agent.edit_delivery import delivery_gap

    doc = {"pages": [{"blocks": [_para("[nome] e [luogo]")]}]}
    name = Call("replace_text", {"find": "[nome]", "replace": "Alfa"}, {"ok": True})
    restore = Call("replace_text", {"find": "Alfa", "replace": "[nome]"}, {"ok": True})
    assert delivery_gap("edit", doc, [name, restore])
    assert delivery_gap("fill_examples", doc, [name])
    assert delivery_gap("fill_examples", doc, [Call("remove_block", {"page": 1, "block": 1}, {"ok": True})])
    assert delivery_gap("fill_examples", doc, [Call(name.name, name.args, {"ok": False})])
    assert not delivery_gap("fill_examples", doc, [name, Call("replace_text", {"find": "[luogo]", "replace": "Beta"}, {"ok": True})])
