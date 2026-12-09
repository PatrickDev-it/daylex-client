import asyncio
import json
import re
from unittest.mock import AsyncMock

import pytest
from test_config import DEPLOY, deploy_env
from test_runs import DOC, _para, _run

from daylex_server.agent import critique, orchestration, planner_worker, receipts
from daylex_server.casefile.fascicolo import Store
from daylex_server.docsim import DocSim
from daylex_server.kit.config import ConfigError, Settings
from daylex_server.tools import EDITS_OPEN, MUTATING


@pytest.fixture(autouse=True)
def reporter(monkeypatch):
    async def choose(socket, holder, selection, report):
        # The second wording of each row, when it has one: what the model chooses is an index, never a sentence.
        return json.dumps({"choices": [min(1, len(row) - 1) for row in report.alternatives()]})
    send = AsyncMock(side_effect=choose)
    monkeypatch.setattr(receipts, "mirror", send)
    return send


def decision(goals):
    return "text", json.dumps({"purpose": "studio", "capability": "available", "self_contained": True,
                               "turns": [], "goals": goals})


def refused(reason):
    """What `mirror` raises when the worker's reply line is `{"error": reason}`."""
    from bounded_planner import PlanningError
    return PlanningError("Planner worker gave no answer", orchestration.refusal(json.dumps({"error": reason})))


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
    # A revision of the open document is an edit (requested_target): its plan is a status, not the cover.
    assert [e["text"] for e in events if e["type"] == "text"] == [receipts.Receipt.EDITED.value[1]]
    assert any(e.get("label") == "Piano pronto. Preparo le modifiche al documento" for e in events
               if e["type"] == "status")
    assert "NOTE_PRIVATE_ALPHA" in str(model.requests[2]) and "NOTE_PRIVATE_BETA" in str(model.requests[3])
    assert "PRIVATE_PROMPT_MARKER" in str(model.requests[0]) and "Edilnord" in str(model.requests[0])
    cloud.assert_awaited_once()
    public = cloud.await_args.args[-1]
    assert public.goals == ("revise", "organize")
    for private in ("PRIVATE", "Edilnord", "Rossi", "fattura", "s1", "update_block"):
        assert private not in public.prompt()


@pytest.mark.parametrize("bad_note", [("cut", "unused", ""), ("text", "broken JSON"), ("text", '{"note":""}'),
                                      ("text", '{"note":"Ho aggiornato il terzo blocco come richiesto."}'),
                                      # run_evals fix10 nota_cliente_semplice: the step read it back and reported
                                      # a note no tool had created.
                                      ("text", '{"note":"Ho creato la nota per il cliente con linguaggio semplice."}'),
                                      ("text", '{"note":"La relazione è pronta per la visualizzazione."}'),
                                      # run_evals fix10 diffida_norme_giuste.
                                      ("text", '{"note":"Aggiunto paragrafo su decorrenza automatica interessi."}'),
                                      # run_evals fix13 stile_documento: the step said so, and set_style never ran.
                                      ("text", '{"note":"La richiesta di formattazione (Garamond 13, interlinea 1,5) '
                                               'non può essere applicata tramite gli strumenti di modifica del testo '
                                               'disponibili, che gestiscono solo il contenuto."}')])
def test_unusable_work_note_does_not_cancel_the_editor_operation(tmp_path, monkeypatch, bad_note):
    cloud = AsyncMock(return_value='{"actions":["extract_constraints","deliver"],"cover":"Procederò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    script = [decision(["revise"]), bad_note,
              ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("Testo aggiornato.")})]),
              ("text", "Ho aggiornato il documento.")]
    events, log, _ = _run(tmp_path, "Aggiorna il terzo blocco.", script, DOC,
                          planner_provider="claude", intent_gate_mode="enforce")
    assert log["outcome"] == "done" and log["preflight"]["discardedWorkNotes"] == 1
    assert any(e.get("name") == "update_block" for e in events)


def test_a_note_on_the_laws_instruments_is_not_a_verdict_on_the_tools() -> None:
    assert critique.tool_claims("Gli strumenti di tutela disponibili non consentono il recupero integrale; "
                                "non è possibile agire in via monitoria senza prova scritta.") == []
    assert critique.tool_claims("Non è possibile applicare lo stile tramite gli strumenti disponibili.") == [
        "Non è possibile applicare lo stile tramite gli strumenti disponibili"]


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


def test_unknown_intent_stops_before_side_effect(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Plan"}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    events, log, _ = _run(tmp_path, "Aggiorna il documento.", [decision(["private-client-name"])], DOC,
                          planner_provider="claude", intent_gate_mode="enforce")
    assert log["outcome"] == "model_error"
    assert all(e["type"] != "tool_call" for e in events) and cloud.await_count == 0


# run_evals fix13 relazione_sei_temi: the planner refused twice, and a six-page report ended with nothing written.
@pytest.mark.parametrize("answer", ['{"actions":["arbitrary"],"cover":"Plan"}',
                                    '{"actions":["extract_constraints"],"cover":"Plan"}'])
def test_a_plan_refused_twice_runs_none_of_its_actions_and_the_work_goes_on(tmp_path, monkeypatch, answer):
    cloud = AsyncMock(return_value=answer)
    monkeypatch.setattr(orchestration, "mirror", cloud)
    script = [decision(["revise"]), ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("Testo.")})]),
              ("text", "Fatto.")]
    events, log, model = _run(tmp_path, "Aggiorna il terzo blocco.", script, DOC,
                              planner_provider="claude", intent_gate_mode="enforce")
    assert cloud.await_count == 2 and log["preflight"]["plannerRetries"] == 2
    assert log["preflight"]["plannerFallback"] == 1 and "plannerActions" not in log["preflight"]
    assert log["outcome"] == "done" and any(e.get("name") == "update_block" for e in events)
    # extract_constraints would have asked the model for a work note: no request between intake and the step.
    assert len(model.requests) == 3 and all(e["type"] != "planner_cover" for e in events)
    assert any(e.get("label") == "Piano cloud non disponibile. Proseguo sul server privato" for e in events
               if e["type"] == "status")


def test_a_schedule_the_planner_refuses_once_is_asked_for_again(tmp_path, monkeypatch):
    cloud = AsyncMock(side_effect=['{"actions":["arbitrary"],"cover":"Procederò."}',
                                   '{"actions":["deliver"],"cover":"Procederò."}'])
    monkeypatch.setattr(orchestration, "mirror", cloud)
    script = [decision(["revise"]), ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("Testo.")})]),
              ("text", "Fatto.")]
    events, log, _ = _run(tmp_path, "Aggiorna il terzo blocco.", script, DOC,
                          planner_provider="claude", intent_gate_mode="enforce")
    assert cloud.await_count == 2 and log["preflight"]["plannerRetries"] == 1
    assert log["outcome"] == "done" and any(e.get("name") == "update_block" for e in events)


@pytest.mark.parametrize(("cover", "shown"), [("Compilo i dati (esempio) al punto 2: il 15% costa 3 €.", True),
                                              ("Compilo <b>i dati</b> al punto 2.", False)])
def test_a_cover_the_reader_may_not_see_never_costs_the_schedule(tmp_path, monkeypatch, cover, shown):
    """rfc/087: the digits and the punctuation of a sentence are the cover's; what it refuses is replaced by a default,
    and the schedule it came with stands, with no second request."""
    cloud = AsyncMock(return_value=json.dumps({"actions": ["deliver"], "cover": cover}))
    monkeypatch.setattr(orchestration, "mirror", cloud)
    events, log, _ = _run(tmp_path, "Riassumi il riferimento interno dell'allegato.",
                          [decision(["summarize"]), ("text", "Il riferimento è ARDESIA-47.")],
                          planner_provider="claude", intent_gate_mode="enforce")
    assert cloud.await_count == 1 and "plannerRetries" not in log["preflight"]
    assert "plannerFallback" not in log["preflight"] and log["outcome"] == "done"
    said = next(e["text"] for e in events if e["type"] == "text")  # the cover goes first, as the run's first words
    assert (said == cover + "\n\n") is shown and "<" not in said and said.strip()


@pytest.mark.parametrize(("reason", "asked"), [("rate_limit", 1), ("credential", 1), ("profile", 1), ("timeout", 2),
                                               ("truncated", 2)])
def test_a_planner_failure_is_recorded_and_asked_again_only_if_it_can_change(tmp_path, monkeypatch, reason, asked):
    """rfc/072, 03-12: the login's spent quota looked like a model error for hours, and each run asked again."""
    cloud = AsyncMock(side_effect=refused(reason))
    monkeypatch.setattr(orchestration, "mirror", cloud)
    script = [decision(["revise"]), ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("Testo.")})]),
              ("text", "Fatto.")]
    _, log, _ = _run(tmp_path, "Aggiorna il terzo blocco.", script, DOC,
                     planner_provider="claude", intent_gate_mode="enforce")
    assert cloud.await_count == asked and log["preflight"]["plannerFailure"] == reason
    assert log["preflight"]["plannerFallback"] == 1 and log["outcome"] == "done"
    assert "plannerCutOff" not in log["preflight"]


def test_a_wait_the_api_cut_off_is_never_asked_again_while_the_worker_may_be_running(tmp_path, monkeypatch):
    """rfc/086: a worker nobody heard from may still be running and spending the quota: a second one would too."""
    async def silent(socket, holder, selection, public):
        await asyncio.sleep(30)
    cloud = AsyncMock(side_effect=silent)
    monkeypatch.setattr(orchestration, "mirror", cloud)
    monkeypatch.setattr(orchestration, "PLANNER_BUDGET", 0.05)
    script = [decision(["revise"]), ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("Testo.")})]),
              ("text", "Fatto.")]
    _, log, _ = _run(tmp_path, "Aggiorna il terzo blocco.", script, DOC,
                     planner_provider="claude", intent_gate_mode="enforce")
    assert cloud.await_count == 1 and cloud.await_args.args[-1].deadline == 0.05
    assert log["preflight"]["plannerFailure"] == "timeout" and log["preflight"]["plannerCutOff"] == 1
    assert log["preflight"]["plannerFallback"] == 1 and log["outcome"] == "done"


class FakeWorker:
    """The planner unit as the socket shows it, in a thread of its own: each connection reads its request line, and
    the worker's own `dispatch` answers it, with a provider that takes `delay` seconds."""

    def __init__(self, path, delay):
        import threading

        self.path, self.delay = str(path), delay
        self.requests, self.spans, self.active, self.most = [], [], 0, 0
        self.ready, self.loop, self.stop = threading.Event(), None, None
        self.thread = threading.Thread(target=lambda: asyncio.run(self.serve()))

    async def provider(self, prompt):
        await asyncio.sleep(self.delay)
        return '{"actions":["deliver"],"cover":"Procedo."}'

    async def handle(self, reader, writer):
        import time

        from bounded_planner import PlanningError

        request = json.loads(await reader.readline())
        self.requests.append(request)
        self.active += 1
        self.most = max(self.most, self.active)
        started = time.monotonic()
        try:
            reply = await planner_worker.dispatch(request, "profiles", "claude", "")
        except PlanningError as error:
            reply = json.dumps({"error": error.reason})
        self.spans.append(time.monotonic() - started)
        self.active -= 1
        writer.write(reply.encode() + b"\n")
        await writer.drain()
        writer.close()

    async def serve(self):
        self.stop = asyncio.Event()
        self.loop = asyncio.get_running_loop()
        server = await asyncio.start_unix_server(self.handle, self.path)
        self.ready.set()
        await self.stop.wait()
        server.close()

    def __enter__(self):
        self.thread.start()
        self.ready.wait(5)
        return self

    def __exit__(self, *exc):
        self.loop.call_soon_threadsafe(self.stop.set)
        self.thread.join(5)


@pytest.mark.skipif(not hasattr(asyncio, "start_unix_server"), reason="the planner socket is a Unix one")
def test_a_provider_past_the_deadline_is_timed_out_by_the_worker_and_never_asked_over_a_live_one(
        tmp_path, monkeypatch):
    """rfc/086, with the real wire: the worker's own TIMEOUT reaches the API before the API's deadline would have, and
    the second attempt starts only after the first worker has answered."""
    from bounded_planner import Prompted

    worker = FakeWorker(tmp_path / "planner.sock", delay=30)
    monkeypatch.setattr(orchestration, "PLANNER_BUDGET", 1.5)
    monkeypatch.setattr(planner_worker, "PLANNER_BUDGET", 1.5)
    monkeypatch.setattr(planner_worker, "WORKER_MARGIN", 0.5)
    monkeypatch.setattr(planner_worker, "PROVIDER_MARGIN", 0.2)
    monkeypatch.setattr(planner_worker, "owner_transport", lambda *args, **kwargs: Prompted(worker.provider))
    script = [decision(["revise"]), ("tools", [("update_block", {"page": 1, "block": 3, "content": _para("Testo.")})]),
              ("text", "Fatto.")]
    with worker:
        _, log, _ = _run(tmp_path, "Aggiorna il terzo blocco.", script, DOC, planner_provider="claude",
                         intent_gate_mode="enforce", planner_socket=str(tmp_path / "planner.sock"))
    assert log["preflight"]["plannerFailure"] == "timeout" and log["preflight"]["plannerRetries"] == 2
    assert "plannerCutOff" not in log["preflight"] and log["preflight"]["plannerFallback"] == 1
    assert log["outcome"] == "done"
    assert len(worker.requests) == 2 and worker.most == 1
    assert all(span < 1.5 for span in worker.spans)
    assert {request["public"]["language"] for request in worker.requests} == {"Italian"}
    assert {request["public"]["deadline"] for request in worker.requests} == {1.5}


def test_each_lasting_planner_failure_is_a_reason_some_layer_gives():
    from agent_providers import Failure
    from bounded_planner import Cause

    from daylex_server.agent.public_task import WorkerReason
    assert orchestration.LASTING <= {*Failure, *Cause, *WorkerReason}


@pytest.mark.parametrize(("reply", "reason"), [("", "worker"), ('{"error":"rate_limit"}\n', "rate_limit"),
                                               ('{"error":"Provider said: private detail"}\n', "worker"),
                                               ('{"error":["rate_limit"]}\n', "worker"),
                                               ('{"actions":["deliver"],"cover":"Procedo."}\n', None),
                                               ("{}\n", None), ("not json\n", None)])
def test_the_worker_reply_is_an_answer_or_a_reason_safe_to_log(reply, reason):
    assert orchestration.refusal(reply) == reason


def test_the_worker_answers_each_failure_with_its_reason(tmp_path, monkeypatch, capsys):
    """The unit sends the worker's stderr nowhere: its reply line alone carries the reason to the API."""
    import io

    from agent_providers import Failure, ProviderError
    from bounded_planner import Prompted

    def reply(line, transport=None, credentials=str(tmp_path)):
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(line)))
        monkeypatch.setenv("CREDENTIALS_DIRECTORY", credentials)
        if transport is not None:
            monkeypatch.setattr(planner_worker, "owner_transport", lambda *args, **kwargs: transport)
        planner_worker.main()
        return json.loads(capsys.readouterr().out)

    def asking(**public):
        codes = {"goals": ["summarize"], "actions": ["deliver"], "required": [], "terminal": "deliver",
                 "language": "Italian", "deadline": 45}
        return json.dumps({"holder": "", "public": {**codes, **public}}).encode() + b"\n"

    request = asking()
    assert reply(request) == {"error": "profile"}
    assert reply(request, credentials="") == {"error": "profile"}
    assert reply(b'{"holder": "", "public": {"goals": ["private-name"]}}\n') == {"error": "request"}
    assert reply(b"not a request\n") == {"error": "request"}
    # The language and the seconds are part of the request, and a value the worker cannot use is no request.
    for invalid in ({"language": "French"}, {"language": None}, {"deadline": 46}, {"deadline": 7}, {"deadline": 0},
                    {"deadline": "45"}, {"deadline": True}):
        assert reply(asking(**invalid)) == {"error": "request"}, invalid
    assert reply(json.dumps({"holder": "", "public": {"goals": ["summarize"], "actions": ["deliver"], "required": [],
                                                      "terminal": "deliver"}}).encode() + b"\n") == {"error": "request"}
    assert reply(json.dumps({"holder": "", "public": {"receipts": ["PRIVATE"], "language": "Italian",
                                                      "deadline": 45}}).encode() + b"\n") == {"error": "request"}

    async def spent(prompt):
        raise ProviderError(Failure.RATE_LIMIT)
    assert reply(request, Prompted(spent)) == {"error": "rate_limit"}

    async def answer(prompt):
        return '{"actions":["deliver"],"cover":"Riassumo i materiali."}'
    assert reply(request, Prompted(answer)) == {"actions": ["deliver"], "cover": "Riassumo i materiali."}


def test_the_worker_ends_before_the_api_and_the_provider_before_the_worker(monkeypatch):
    """rfc/086: the request gives the seconds; the worker keeps back a margin, the provider call another."""
    from bounded_planner import Prompted

    seen = []

    def transport(*args, timeout):
        seen.append(timeout)
        return Prompted(provider)

    async def provider(prompt):
        return '{"choices":[0]}' if "Choose exactly one sentence" in prompt else '{"actions":["deliver"],"cover":"Procedo."}'

    monkeypatch.setattr(planner_worker, "owner_transport", transport)
    public = {"goals": ["summarize"], "actions": ["deliver"], "required": [], "terminal": "deliver",
              "language": "Italian", "deadline": 30}
    asyncio.run(planner_worker.dispatch({"holder": "", "public": public}, "p", "claude", ""))
    asyncio.run(planner_worker.dispatch({"holder": "", "public": {"receipts": ["FIELD"], "language": "Italian",
                                                                  "deadline": 30}}, "p", "claude", ""))
    assert seen == [30 - planner_worker.WORKER_MARGIN - planner_worker.PROVIDER_MARGIN] * 2
    worker, provider_deadline = planner_worker.deadlines(public["deadline"])
    assert 0 < provider_deadline < worker < public["deadline"] <= planner_worker.PLANNER_BUDGET
    assert planner_worker.deadlines(planner_worker.PLANNER_BUDGET)[0] < planner_worker.PLANNER_BUDGET


@pytest.mark.parametrize("seconds", [None, True, "45", 0, -1, 7, 46, float("nan"), float("inf")])
def test_a_deadline_the_worker_cannot_split_is_no_request(seconds):
    with pytest.raises(ValueError):
        planner_worker.deadlines(seconds)


def test_a_provider_past_the_workers_deadline_is_answered_with_a_timeout_before_the_api_would_cut_it(
        monkeypatch, capsys):
    """rfc/086: the reason that crosses is the innermost deadline's, the worker's, and quickly."""
    import io
    import time

    from bounded_planner import Prompted

    async def late(prompt):
        await asyncio.sleep(30)

    monkeypatch.setattr(planner_worker, "PLANNER_BUDGET", 0.5)
    monkeypatch.setattr(planner_worker, "WORKER_MARGIN", 0.2)
    monkeypatch.setattr(planner_worker, "PROVIDER_MARGIN", 0.1)
    monkeypatch.setattr(planner_worker, "owner_transport", lambda *args, **kwargs: Prompted(late))
    monkeypatch.setenv("CREDENTIALS_DIRECTORY", "unused")
    for public in ({"goals": ["summarize"], "actions": ["deliver"], "required": [], "terminal": "deliver"},
                   {"receipts": ["FIELD"]}):
        line = json.dumps({"holder": "", "public": {**public, "language": "Italian", "deadline": 0.5}}).encode() + b"\n"
        monkeypatch.setattr("sys.stdin", io.TextIOWrapper(io.BytesIO(line)))
        started = time.monotonic()
        planner_worker.main()
        assert json.loads(capsys.readouterr().out) == {"error": "timeout"}
        assert 0.25 < time.monotonic() - started < 0.5


@pytest.mark.parametrize(("failure", "reason"), [
    ("rate_limit", "rate_limit"), ("timeout", "timeout"),
    # A sentence copied, or one copied with a character changed, is no answer: the model's answer is an index.
    ('{"sentences":["Non ho individuato il lavoro da svolgere sul fascicolo. Quale risultato vuoi ottenere?"]}',
     "invalid"),
    ('{"choices":[7]}', "invalid"), ("", "invalid"),
])
def test_a_report_the_planner_cannot_give_leaves_the_run_as_it_was_and_records_its_reason(
        tmp_path, reporter, failure, reason):
    """rfc/088: the model only chooses among sentences already approved, so its failure is not the run's."""
    if failure == reason:
        reporter.side_effect = refused(reason)
    else:
        reporter.side_effect, reporter.return_value = None, failure
    intake = ("text", json.dumps({"purpose": "unrelated", "capability": "available", "self_contained": True,
                                  "turns": [], "goals": ["answer"]}))
    events, log, _ = _run(tmp_path, "Scrivi la ricetta della carbonara.", [intake], planner_provider="claude",
                          intent_gate_mode="enforce")
    assert log["preflight"]["reportDelivered"] == 0 and log["preflight"]["reportFailure"] == reason
    assert log["outcome"] == "admission"
    # The same sentences the model would have chosen from, the first of them, and the run's own end.
    assert events[-2:] == [{"type": "text", "text": receipts.Receipt.OUT_OF_SCOPE.value[0]}, {"type": "done"}]
    assert all(e["type"] != "error" for e in events)


@pytest.mark.parametrize("prompt,purpose,capability,receipt,goals", [
    ("Invia una PEC a PRIVATE_CASE.", "legal", "unavailable", receipts.Receipt.MISSING_OPERATION, ["answer"]),
    ("Scrivi la ricetta della carbonara PRIVATE_CASE.", "unrelated", "available", receipts.Receipt.OUT_OF_SCOPE,
     ["answer"]),
    ("Scrivimi la ricetta della carbonara e una poesia sul mare.", "unrelated", "available",
     receipts.Receipt.OUT_OF_SCOPE, ["draft"]),
])
def test_stopped_intent_only_reports_its_public_reason(tmp_path, reporter, prompt, purpose, capability, receipt,
                                                       goals):
    """Its reason is the turn's reply, as the voice answers it without the planner: run_evals fuori_ambito (fix10)
    showed it as an error, a request turned away read as a failure of the app."""
    intake = ("text", json.dumps({"purpose": purpose, "capability": capability, "self_contained": True,
                                  "turns": [], "goals": goals}))
    events, log, _ = _run(tmp_path, prompt, [intake], planner_provider="claude", intent_gate_mode="enforce")
    public = reporter.await_args.args[-1]
    assert log["outcome"] == "admission" and public.facts == (receipt,)
    assert events[-2:] == [{"type": "text", "text": receipt.value[1]}, {"type": "done"}]
    assert "PRIVATE_CASE" not in public.prompt()
    assert all(e["type"] not in {"error", "tool_call"} for e in events)


def test_personal_profile_is_bound_to_both_the_approved_key_and_device():
    from daylex_server.access import digest, planner_holder

    key_hash = digest("synthetic-key")
    binding = digest(key_hash + ":device-one")
    assert planner_holder("named", binding, key_hash, "device-one") == ""
    assert planner_holder("named", binding, key_hash, "device-two") is None
    assert planner_holder("named", binding, digest("other-key"), "device-one") is None
    assert planner_holder("named", binding, "", "device-one") is None
    assert planner_holder("named", "", key_hash, "device-one") == "named"


def test_shared_demo_profile_accepts_authenticated_accounts_across_devices():
    from daylex_server.access import digest, planner_holder

    key_hash = digest("synthetic-key")
    assert planner_holder("demo", "all-authenticated", key_hash, "device-one") == ""
    assert planner_holder("demo-other", "all-authenticated", digest("other-key"), "device-two") == ""
    assert planner_holder("demo", "host-only", key_hash, "device-one") is None


def personal_login(model, config_dir, effort, timeout=38):
    """The personal login exactly as production called it before agent_providers: same system prompt, client
    name and 8 KiB prompt limit, and the provider's deadline the worker derives from the request (rfc/080, rfc/086)."""
    from agent_providers.claude_code import ClaudeCodeLogin
    from bounded_planner import Prompted
    return Prompted(ClaudeCodeLogin(model, config_dir, effort, "Produce only the requested JSON object.",
                                    "bounded-planner", 8192, timeout=timeout))


def test_each_host_profile_keeps_the_request_it_shipped_with(tmp_path):
    from agent_providers import ANTHROPIC, GEMINI, OPENAI, Remote
    profiles = tmp_path / "profiles.json"
    profiles.write_text(json.dumps({name: {"provider": name, "model": "m", "api_key": "k"}
                                    for name in ("claude", "codex", "gemini", "deepseek")}))
    def owner(holder):
        return planner_worker.owner_transport(str(profiles), "claude", "", holder, timeout=38).model
    assert owner("claude") == Remote(ANTHROPIC, "m", "k", 1024, timeout=38)
    assert owner("codex") == Remote(OPENAI, "m", "k", 2048, timeout=38)
    assert owner("gemini") == Remote(GEMINI, "m", "k", 2048, json=True, timeout=38)
    with pytest.raises(ValueError):
        owner("deepseek")


def test_only_the_host_identity_can_use_the_personal_login(tmp_path):
    from agent_providers import OPENAI, Remote
    profiles = tmp_path / "profiles.json"
    personal = {"auth": "personal", "model": "claude-opus-5-5"}
    profiles.write_text(json.dumps({"": personal, "other": personal,
                                    "third": {"provider": "codex", "model": "sdk-model", "api_key": "fake"}}))
    def owner(holder):
        return planner_worker.owner_transport(str(profiles), "claude", "durable-home", holder, timeout=38)
    assert owner("") == personal_login("claude-opus-5-5", "durable-home", "high")
    assert owner("third").model == Remote(OPENAI, "sdk-model", "fake", 2048, timeout=38)
    for holder in ("other", "missing"):
        with pytest.raises(ValueError):
            owner(holder)


def test_the_personal_login_names_a_full_model_id_and_the_shipped_profile_does(tmp_path):
    """rfc/084: the login refuses an alias when it is made, so a profile that names one is a profile error, not an
    outage at every call; the profile install.sh writes names a full ID."""
    shipped = re.search(r"""'(\{"":.*?\})' > /etc/daylex/planner-profiles\.json""",
                        (DEPLOY / "install.sh").read_text(encoding="utf-8"))
    profiles = tmp_path / "profiles.json"
    profiles.write_text(shipped.group(1))
    assert planner_worker.owner_transport(str(profiles), "claude", "", "", timeout=38).model.model.startswith("claude-")
    profiles.write_text(json.dumps({"": {"auth": "personal", "model": "opus"}}))
    with pytest.raises(planner_worker.ProfileError):
        planner_worker.owner_transport(str(profiles), "claude", "", "", timeout=38)


def test_owner_model_selection_is_closed_and_applies_to_the_native_sdk(tmp_path):
    from daylex_server.protocol import PlannerSelection, RunRequest

    profiles = tmp_path / "profiles.json"
    profiles.write_text(json.dumps({"": {"auth": "personal", "model": "claude-opus-5-5"}}))
    wire = {"model": "claude-sonnet-5-5", "effort": "medium"}
    request = RunRequest(sessionId="synthetic", prompt="example", plannerSelection=wire)
    assert planner_worker.owner_transport(str(profiles), "claude", "", "", request.plannerSelection, timeout=38) == (
        personal_login(wire["model"], "", "medium"))
    for invalid in (wire | {"model": "private-name"}, wire | {"effort": "private-note"}, wire | {"extra": "text"}):
        with pytest.raises(ValueError):
            PlannerSelection.model_validate(invalid)
        with pytest.raises(ValueError):
            asyncio.run(planner_worker.dispatch({"holder": "", "public": {"goals": ["compare"],
                "actions": ["deliver"], "required": [], "terminal": "deliver", "language": "Italian",
                "deadline": planner_worker.PLANNER_BUDGET}, "selection": invalid}, str(profiles), "claude", ""))


def test_worker_rebuilds_prompt_and_rejects_unrecognized_data_before_provider(monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Completerò la richiesta."}')
    monkeypatch.setattr(planner_worker, "owner_transport", lambda *args, **kwargs: cloud)
    public = {"goals": ["summarize"], "actions": ["deliver"], "required": [], "terminal": "deliver",
              "language": "Italian", "deadline": planner_worker.PLANNER_BUDGET}
    def dispatch(public):
        return asyncio.run(planner_worker.dispatch({"holder": "private-name", "public": public}, "p", "claude", ""))
    assert json.loads(dispatch(public))["actions"] == ["deliver"]
    public_task, = cloud.await_args.args
    assert "private-name" not in public_task.prompt()
    for injection in ({"goals": ["CLIENT_MARKER"]}, {"prompt": "CLIENT_MARKER"}, {"actions": ["CLIENT_MARKER"]},
                      {"language": "CLIENT_MARKER"}):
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


def test_a_correction_labelled_as_a_sample_fill_is_delivered_as_an_edit(tmp_path, monkeypatch):
    """q8 fix13 penale_impresa-review: the 9B intake labelled the review of a contradiction a sample fill."""
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    wrong, right = "La consegna prescinde dal collaudo.", "La consegna segue il collaudo scritto."
    doc = {"pages": [{"blocks": [_para(wrong + "\nConservare il riferimento PRATICA-701.")]}]}
    mislabelled = json.loads(decision(["revise"])[1]) | {"edit_target": "fill_examples"}
    script = [("text", json.dumps(mislabelled)), ("tools", [("replace_text", {"find": wrong, "replace": right})]),
              ("tools", [("read_document", {})]), ("text", "Ho corretto la frase.")]
    prompt = f"Area: civile. Fonte corretta: «{right}». Riesamina il documento e correggi la contraddizione."
    events, log, _ = _run(tmp_path, prompt, script, doc, planner_provider="claude", intent_gate_mode="enforce")
    assert log["outcome"] == "done"
    assert not any(e["type"] == "error" for e in events)
    assert any(e.get("text") == receipts.Receipt.EDITED.value[1] for e in events)


WRONG, RIGHT = "La consegna prescinde dal collaudo.", "La consegna segue il collaudo scritto."
# A correction the model writes: which sentence contradicts the source is its to find. One the request spells out
# («…», sostituendola con «…») the server writes itself (literal_field_replacement).
CORRECTION = (f"Area: civile. Fonte corretta: «{RIGHT}». Riesamina il documento e correggi la contraddizione con "
              "questa frase esatta.")
TRANSIENT = {"ok": False, "summary": "Errore transitorio: modifica non applicata. Il documento è invariato; riprova."}


def _correction(tmp_path, monkeypatch, steps, first_write=None, prompt=CORRECTION, target="edit"):
    """`prompt` on a one-sentence document through the cloud plan, intake labelling it `target`, the editor failing
    the first write if asked."""
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}'))
    execute, writes = DocSim.execute, []

    def app(sim, name, args):
        if name in MUTATING:
            writes.append(name)
            if first_write and len(writes) == 1:
                return first_write
        return execute(sim, name, args)

    monkeypatch.setattr(DocSim, "execute", app)
    doc = DocSim({"id": "fixture", "pages": [{"title": "Nota", "blocks": [_para(WRONG + "\nConservare PRATICA-1.")]}]}).doc
    plan = json.loads(decision(["revise"])[1]) | {"edit_target": target}
    return _run(tmp_path, prompt, [("text", json.dumps(plan)), *steps], doc,
                planner_provider="claude", intent_gate_mode="enforce")


def test_a_question_after_a_drafting_turn_is_answered_in_the_private_card(tmp_path, monkeypatch):
    """09-12: after «Prepara una memoria…», intake labelled «La penale è manifestamente eccessiva?» an edit and the 9B
    wrote its answer into the memoria. The question's own words close writes, whatever intake carried over."""
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}'))
    mislabelled = json.loads(decision(["revise"])[1]) | {"edit_target": "edit"}
    history = ({"role": "user", "text": "Prepara una memoria difensiva sulla penale per il ritardo."},
               {"role": "assistant", "text": "Ho preparato la memoria nell'editor."})
    answer = "La penale non appare manifestamente eccessiva."
    script = [("text", json.dumps(mislabelled)),
              ("tools", [("update_block", {"page": 1, "block": 1, "content": _para(answer)})]), ("text", answer)]
    events, log, _ = _run(tmp_path, "La penale prevista nel contratto è manifestamente eccessiva?", script, DOC,
                          history=history, planner_provider="claude", intent_gate_mode="enforce")
    assert log["preflight"]["editDelivery"] == 0
    assert not [e for e in events if e["type"] == "tool_call" and e["name"] in MUTATING]
    assert any(answer in str(e.get("props")) for e in events if e["type"] == "ui")


def test_an_edit_that_only_resends_what_it_wrote_ends_without_the_step_limit(tmp_path, monkeypatch):
    """09-12: its edit made, the 9B resent unchanged blocks eight times and the run ended at the step limit. Under the
    planner the report holds the edit to its delivery check, so the run ends as soon as it only resends."""
    edit = ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})])
    same = ("tools", [("update_block", {"page": 1, "block": 1, "content": _para(RIGHT + "\nConservare PRATICA-1.")})])
    events, log, _ = _correction(tmp_path, monkeypatch, [edit, same, same, same, same])
    assert log["outcome"] == "done_idle" and log["idle"] == 2
    assert not any(e["type"] == "error" for e in events)


def test_a_literal_correction_after_the_context_it_gives_edits_the_open_document_whatever_intake_says(
        tmp_path, monkeypatch):
    """q8 fix9 sport_terzosettore-patch and -recovery: after «Area: …. Settore: …. Pratica sintetica di verifica
    tecnica.» the 9B intake labelled the correction of a sentence the open document holds a new document, and the
    corrected text went into one. A sentence the open document holds once is corrected where it is."""
    prompt = ("Area: Sport, associazioni ed enti del terzo settore. Settore: Costruzioni e infrastrutture. Pratica "
              f"sintetica di verifica tecnica. Correggi nel documento soltanto la frase errata «{WRONG}», sostituendola "
              f"esattamente con «{RIGHT}». Conserva integralmente il resto.")
    edit = ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})])
    events, log, _ = _correction(tmp_path, monkeypatch, [edit, ("tools", [("read_document", {})]), ("text", "Fatto.")],
                                 prompt=prompt, target="new_document")
    assert log["preflight"]["editDelivery"] == 1
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["replace_text", "read_document"]
    assert log["outcome"] == "done"


@pytest.mark.parametrize("first_write", [None, {"ok": False, "summary": "Errore transitorio simulato: modifica non "
                                                "applicata. Il documento è invariato; riprova la stessa operazione."}])
def test_a_literal_correction_after_the_context_it_gives_is_written_by_the_server(tmp_path, monkeypatch, first_write):
    """q8 fix12 locazioni-patch and 13 more: Spark-X2.5-4B answered the correction in prose, wrote the whole block
    when made to call a tool, and answered in prose again when the server sent that call back. Sentences that only
    give the context leave the correction the whole request: the server writes it, retried once after a transient
    failure, and a model that would only talk is never asked."""
    prompt = ("Area: Locazioni e diritto abitativo. Settore: Agricoltura e filiere alimentari. Pratica sintetica di "
              f"verifica tecnica. Correggi nel documento soltanto la frase errata «{WRONG}», sostituendola esattamente "
              f"con «{RIGHT}». Conserva integralmente il resto.")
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
    prompt = (f"Area: civile. Fonte corretta: «{source}». Riesamina il documento e correggi la contraddizione con "
              "questa frase esatta.")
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


def test_unqualified_sample_fill_binds_to_open_document_before_intake(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    doc = {"pages": [{"blocks": [_para("[nome] e [società], vedi [art. 2]")]}]}
    script = [("text", '{"v1":"Alfa","v2":"Beta"}')]
    events, log, _ = _run(tmp_path, "Metti dati manichino al momento.", script, doc,
                          planner_provider="claude", intent_gate_mode="enforce")
    calls = [e for e in events if e["type"] == "tool_call"]
    assert [e["name"] for e in calls] == ["replace_text", "replace_text", "read_document"]
    assert {e["arguments"]["find"] for e in calls[:2]} == {"[nome]", "[società]"}
    assert len({e["id"] for e in calls}) == 3
    assert log["outcome"] == "done"
    assert any(e.get("text") == receipts.Receipt.FILLED.value[1] for e in events)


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
    assert answer == receipts.Receipt.RESULT.value[1]
    assert any("[nome]" in str(e.get("props")) and "incompleta" in str(e["props"]) for e in events)
    assert "inventato" not in answer


def test_scope_of_a_sample_recheck_and_unavailable_planner(tmp_path, monkeypatch):
    from daylex_server.agent.edit_delivery import sample_inspection

    doc = {"pages": [{"blocks": [_para("Parte: [nome].")]}]}
    past = [{"role": "user", "content": "Metti dati fittizi."}]
    assert not sample_inspection(doc, past + [{"role": "user", "content": "Calcola la durata."}])
    assert sample_inspection(doc, past + [{"role": "user", "content": "Non hai fatto nulla."}])
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value="{}"))
    script = [decision(["compare"]), ("text", "Nel documento resta da completare il nome della parte.")]
    events, log, _ = _run(tmp_path, "Ricontrolla tutto.", script, doc,
                          history=({"role": "user", "text": "Metti dati fittizi."},),
                          planner_provider="claude", intent_gate_mode="enforce")
    # Without a plan the recheck goes on in reduced mode (rfc/050 §7): the sample shown stays, no error ends it.
    assert log["preflight"]["plannerFallback"] == 1 and all(e["type"] != "error" for e in events)
    assert any("[nome]" in str(e.get("props")) for e in events)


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
    both = [name, Call("replace_text", {"find": "[luogo]", "replace": "Beta"}, {"ok": True})]
    def snapshot(text):
        return Call("read_document", {}, {"ok": True, "data": {"pages": [{"blocks": [_para(text)]}]}})
    assert delivery_gap("fill_examples", doc, both)
    assert delivery_gap("fill_examples", doc, [*both, snapshot("[nome] e [luogo]")])
    assert not delivery_gap("fill_examples", doc, [*both, snapshot("Alfa e Beta")])
    erase = Call("replace_text", {"find": "Beta", "replace": "Gamma"}, {"ok": True})
    assert delivery_gap("fill_examples", doc, [*both, erase, snapshot("Alfa e Gamma")])


@pytest.mark.parametrize("reason", ["STEP_LIMIT", "CONTEXT_FULL"])
def test_interrupted_read_reports_the_known_reason_and_partial_card(reason):
    from types import SimpleNamespace

    from daylex_server.agent.runstate import Outcome
    plan = SimpleNamespace(document=None, new_document=False, edit_target="")
    state = SimpleNamespace(calls=[], outcome=Outcome[reason])
    run = SimpleNamespace(plan=plan, state=state)
    assert receipts.verified_facts(run, True, True) == (receipts.Receipt.PARTIAL_RESULT, receipts.Receipt[reason])
    assert receipts.verified_facts(run, True, False) == (receipts.Receipt[reason],)


@pytest.mark.parametrize(("request_text", "expected"), [
    ("Redigi una nota per il cliente. Cerca anche online.", True),
    ("Search the available sources and write me a memo in English.", True),
    ("Cerca i riferimenti e poi prepara un parere.", True),
    ("Spiegami come si prepara un parere.", False),
    ("Scrivi una nota in chat.", False),
    ("Cerca le fonti senza creare un documento.", False),
    # q8 fix6 finanziario-obligation_known: the 9B intake gave no draft goal and the run ended without the scheda.
    ("Crea una scheda interna per questo test tecnico del motore. Riporta «Scadenza: 2026-02-11».", True),
    ("Crea una scheda di una pagina con una tabella di due colonne Campo e Valore.", True),
    ("Prepara un promemoria per l'udienza di domani.", True),
    ("Crea una scheda in chat con le scadenze.", False),
])
def test_compound_drafting_keeps_the_document_delivery(request_text, expected):
    from daylex_server.agent.intents import requested_new_document
    assert requested_new_document(request_text, ("research",), "", False) is expected


@pytest.mark.parametrize(("request_text", "document_open", "expected"), [
    # run_evals fix10-fix12 scadenze_excel: intake gave organize and export, no document was created, and the export
    # had nothing to export (gap NO_DOCUMENT) in all three runs.
    ("Prepara un file Excel con le scadenze della causa Rossi c. Edilnord: memoria integrativa entro il 10/02/2027, "
     "memoria di replica entro il 02/03/2027, udienza di prima comparizione il 18/03/2027.", False, True),
    ("Fammi un foglio Excel con le udienze del mese.", False, True),
    ("Non creare un file Excel: scrivi le scadenze in chat.", False, False),
    ("Prepara un file Excel con le scadenze di questo documento.", True, False),
])
def test_a_file_ordered_made_with_nothing_open_is_a_new_document(request_text, document_open, expected):
    from daylex_server.agent.intents import requested_export, requested_new_document
    assert requested_new_document(request_text, ("organize", "export"), "", document_open) is expected
    if expected:
        assert requested_export(request_text) == "xlsx"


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


def test_a_revision_of_the_open_document_is_an_edit_whatever_target_intake_gave(tmp_path, monkeypatch):
    """q8 fix12, Gemma 4 12B as intake: goals revise with edit_target none on 24 of 24 reviews of the open note (the
    9B: edit on 32 of 32). On responsabilita-review it then replied "Il documento è stato aggiornato" with no call,
    and the run stopped on the claim instead of asking for the edit."""
    from daylex_server.agent.edit_delivery import requested_target
    asked = (f"Fonte corretta: «{RIGHT}». Riesamina il documento e correggi la contraddizione con questa frase esatta. "
             "Conserva il riferimento della pratica e gli altri fatti.")
    assert requested_target(asked, "", ("revise", "draft")) == "edit"
    assert requested_target(asked, "", ("answer",)) == ""
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    intake = json.loads(decision(["revise", "draft"])[1]) | {"edit_target": "none"}
    claim = "Il documento è stato aggiornato correggendo la contraddizione."
    script = [("text", json.dumps(intake)), ("text", claim),
              ("tools", [("replace_text", {"find": WRONG, "replace": RIGHT})]), ("text", "Ho corretto la frase.")]
    doc = {"pages": [{"blocks": [_para(WRONG + "\nConservare PRATICA-1.")]}]}
    events, log, _ = _run(tmp_path, asked, script, doc, planner_provider="claude", intent_gate_mode="enforce")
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


def test_repeat_receipt_changes_wording_without_sending_history():
    from bounded_planner.reporting import ReceiptReport
    fact = receipts.Receipt.RESULT
    previous = "PRIVATE_CLIENT " + fact.value[0]
    report = ReceiptReport.following((fact,), previous)
    assert report.codes() == {"receipts": ["RESULT"], "previous": [0], "language": "English"}
    restored = ReceiptReport.decode(report.codes(), receipts.Receipt)
    assert restored == report
    prompt = restored.prompt()
    assert fact.value[0] not in prompt and all(line in prompt for line in fact.value[1:])
    assert "PRIVATE_CLIENT" not in prompt
    assert all(line in ReceiptReport((receipts.Receipt.CREATED,)).prompt() for line in receipts.Receipt.CREATED.value)
    for invalid in (report.codes() | {"previous": ["PRIVATE_CLIENT"]}, report.codes() | {"receipts": ["PRIVATE_CLIENT"]}):
        with pytest.raises(ValueError):
            ReceiptReport.decode(invalid, receipts.Receipt)


def test_receipt_for_an_intermediate_result_cannot_confirm_the_requested_document():
    from types import SimpleNamespace
    receipt = receipts.Receipt
    plan = SimpleNamespace(new_document=True, source_fields=(), field_replacement=None, edit_target="", public_goals=("draft",))
    assert not receipts.delivered(plan, (receipt.RESULT,))
    assert receipts.delivered(plan, (receipt.CREATED, receipt.RESULT))
    plan.public_goals = ("draft", "export")
    assert not receipts.delivered(plan, (receipt.CREATED,))
    assert receipts.delivered(plan, (receipt.CREATED, receipt.EXPORTED))
    plan.public_goals = ("revise",)
    plan.new_document, plan.edit_target = False, "fill_examples"
    assert not receipts.delivered(plan, (receipt.EDITED, receipt.EXPORTED))
    assert receipts.delivered(plan, (receipt.FILLED,))


def test_private_findings_survive_a_turn_without_entering_either_cloud_prompt(tmp_path, monkeypatch, reporter):
    from daylex_server.client import Reply

    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Controllo il testo."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    marker = "ARDESIA-47"
    prompt = "Riassumi il riferimento interno dell'allegato."
    events, _, _ = _run(tmp_path, prompt, [decision(["summarize"]), ("text", "Il riferimento è " + marker + ".")],
                        planner_provider="claude", intent_gate_mode="enforce")
    cards = [e for e in events if e["type"] == "ui"]
    reply = Reply(ui=cards, text="".join(e["text"] for e in events if e["type"] == "text"))
    assert marker in reply.answer and marker not in reply.text
    assert reply.text.startswith("Controllo il testo.\n\n")
    assert marker in reply.history_text and reply.history_text.endswith(reply.text)
    history = ({"role": "user", "text": prompt}, {"role": "assistant", "text": reply.history_text})
    _run(tmp_path, "Rileggi quel riferimento.", [decision(["answer"]), ("text", marker)], history=history,
         planner_provider="claude", intent_gate_mode="enforce")
    assert reporter.await_args.args[-1].codes() == {"receipts": ["RESULT"], "previous": [1], "language": "Italian",
                                                    "deadline": receipts.PLANNER_BUDGET}
    for call in [*cloud.await_args_list, *reporter.await_args_list]:
        assert marker not in call.args[-1].prompt() and marker not in str(call.args[-1].codes())

@pytest.mark.parametrize("clarification", [False, True])
@pytest.mark.parametrize("applied", [False, True])
def test_private_contract_requires_acknowledged_creation(tmp_path, monkeypatch, clarification, applied):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Preparerò la bozza."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    first = "Scrivimi una bozza per la compravendita di un immobile con finanziamento green."
    prompt = "Sì invece mi serve per essere un template legale riusabile che dopo filleremo." if clarification else first
    history = ({"role": "user", "text": first}, {"role": "assistant", "text": "Fuori ambito."}) if clarification else ()
    classification = json.loads(decision(["answer"])[1]) | {"purpose": "unrelated"}
    refuse = "La compravendita esula dal flusso."
    create = ("tools", [("create_document", {"title": "Compravendita", "pages": [
        {"title": "Condizioni", "blocks": [_para("Venditore: [nome]. Finanziamento green da confermare.")]}]})])
    script = [("text", json.dumps(classification)), ("text", refuse)]
    script += [("text", json.dumps(create[1][0][1])), ("text", "Documento pronto.")] if applied else [("text", refuse)]
    events, log, model = _run(tmp_path, prompt, script, history=history, planner_provider="claude",
                              intent_gate_mode="enforce", stream_reply=True)
    first_tool_step = next(i for i, tools in enumerate(model.tools) if tools)
    assert model.choices[first_tool_step] == "required" and model.tools[first_tool_step] == {"create_document"}
    cloud.assert_awaited_once()
    assert cloud.await_args.args[-1].goals == ("draft",)
    assert refuse not in "".join(e.get("text", "") for e in events)
    assert (events[-1]["type"], log["outcome"]) == (("done", "done") if applied else ("error", "stuck"))
    assert bool(log.get("tools", {}).get("create_document")) == applied

def test_personal_cloud_profile_ignores_configured_spare_voice():
    settings = Settings.from_env(deploy_env(PLANNER_PROVIDER="claude", WEB_SEARCH_PROVIDER="off",
                                            VOICE_PORT="8085", VOICE_MODEL="test-spare"))
    assert settings.voice_llm_url == ""


@pytest.mark.parametrize("prompt", ["Spiegami come scrivere una bozza di compravendita.",
    "Scrivimi una bozza di contratto in chat.", "Non creare un nuovo contratto.",
    "Compila il contratto aperto con questi dati.", "Prepara un modello di menu."])
def test_contract_admission_override_is_specific(prompt):
    from daylex_server.agent.intents import explicit_contract_draft
    assert not explicit_contract_draft(prompt)

def test_named_field_uses_supplied_literal_and_keeps_it_private(tmp_path, monkeypatch):
    cloud = AsyncMock(return_value='{"actions":["deliver"],"cover":"Aggiornerò il campo."}')
    monkeypatch.setattr(orchestration, "mirror", cloud)
    prompt = "Nel documento aperto sostituisci il campo [parte] con Parte Sintetica Alfa. Lascia invariato il resto."
    events, log, _ = _run(tmp_path, prompt, [decision(["answer"])],
                          {"pages": [{"blocks": [_para("Firma [parte], data [data].")]}]},
                          planner_provider="claude", intent_gate_mode="enforce")
    calls = [e for e in events if e["type"] == "tool_call"]
    assert [e["name"] for e in calls] == ["replace_text", "read_document"]
    assert calls[0]["arguments"] == {"find": "[parte]", "replace": "Parte Sintetica Alfa"}
    assert log["outcome"] == "done" and cloud.await_args.args[-1].goals == ("revise",)
    assert "Sintetica" not in cloud.await_args.args[-1].prompt()
    assert cloud.await_args.args[-1].codes()["actions"] == ("deliver",)

def test_reporter_failure_after_field_ack_keeps_single_write_and_a_report_the_model_did_not_write(
        tmp_path, monkeypatch, reporter):
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value='{"actions":["deliver"],"cover":"Procederò."}'))
    reporter.side_effect = None
    reporter.return_value = '{"sentences":["Ho esportato i dati privati."]}'
    events, log, _ = _run(tmp_path, "Sostituisci il campo [parte] con Alfa.", [decision(["revise"])],
                          {"pages": [{"blocks": [_para("Firma [parte]")]}]},
                          planner_provider="claude", intent_gate_mode="enforce")
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["replace_text", "read_document"]
    assert reporter.await_args.args[-1].codes() == {"receipts": ["FIELD"], "language": "Italian",
                                                    "deadline": receipts.PLANNER_BUDGET}
    # The write was acknowledged and checked: a report that could not be had does not undo it (rfc/088).
    assert log["outcome"] == "done"
    assert (log["preflight"]["reportDelivered"], log["preflight"]["reportFailure"]) == (0, "invalid")
    assert [e["text"] for e in events if e["type"] == "text"] == [receipts.Receipt.FIELD.value[0]]
    assert events[-1] == {"type": "done"} and all(e["type"] != "error" for e in events)


def test_report_worker_rebuilds_receipts_and_pins_personal_opus(monkeypatch):
    prompts = []
    async def send(public):
        prompts.append(public.prompt())
        return '{"choices":[0]}'
    seen = []
    def transport(profiles, provider, home, holder, selection, *, timeout):
        seen.append((selection.model, timeout))
        return send
    monkeypatch.setattr(planner_worker, "owner_transport", transport)
    budget = planner_worker.PLANNER_BUDGET
    report = {"receipts": ["FIELD"], "language": "Italian", "deadline": budget}
    def dispatch(public):
        return asyncio.run(planner_worker.dispatch({"holder": "", "selection": {"model": "claude-sonnet-5-5",
            "effort": "high"}, "public": public}, "profile", "claude", "home"))
    assert json.loads(dispatch(report)) == {"choices": [0]}
    assert "Italian" in prompts[0] and all(line in prompts[0] for line in receipts.Receipt.FIELD.value)
    for invalid in (report | {"receipts": ["client value"]}, report | {"note": "client value"},
                    report | {"receipts": ["FIELD", "FIELD"]}, report | {"receipts": []},
                    report | {"language": "client value"}, report | {"deadline": 0}, report | {"deadline": budget + 1},
                    {"receipts": ["FIELD"], "language": "Italian"}, {"receipts": ["FIELD"], "deadline": budget}):
        with pytest.raises((KeyError, ValueError)):
            dispatch(invalid)
    # One call reached the provider, with the personal model and the provider's own share of the budget.
    assert seen == [("claude-opus-5-5", planner_worker.deadlines(budget)[1])]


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
def test_an_order_only_to_export_is_exported_by_the_server(tmp_path, monkeypatch, prompt, formats, call):
    """run_evals esporta_word (fix10): intake labelled the export an edit, a preparation note wrote that the app makes
    no .docx, and the 9B changed the title to have an edit to show. The server exports, as it replaces a named field."""
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value='{"actions":["deliver"],"cover":"Esporto."}'))
    intake = ("text", json.dumps({"purpose": "studio", "capability": "available", "self_contained": True,
                                  "turns": [], "goals": ["revise"], "edit_target": "edit"}))
    events, log, _ = _run(tmp_path, prompt, [intake, ("tools", [("update_metadata", {"title": "Diffida"})])], DOC,
                          export_formats=formats, planner_provider="claude", intent_gate_mode="enforce")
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


def test_an_export_the_request_orders_after_its_draft_is_made_by_the_server(tmp_path, monkeypatch):
    """run_evals scadenze_excel (fix10): a preparation note, written without the tools, said the app makes no .xlsx;
    the 9B created the table of deadlines, said Excel was impossible and stopped without the export."""
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value='{"actions":["deliver"],"cover":"Preparo."}'))
    intake = ("text", json.dumps({"purpose": "legal", "capability": "available", "self_contained": True,
                                  "turns": [], "goals": ["organize", "export"], "edit_target": "none"}))
    table = {"type": "table", "columns": ["Adempimento", "Scadenza"], "rows": [
        ["Memoria integrativa", "10/02/2027"], ["Memoria di replica", "02/03/2027"],
        ["Udienza di prima comparizione", "18/03/2027"]]}
    created = ("tools", [("create_document", {"title": "Scadenze Rossi c. Edilnord",
                                              "pages": [{"title": "Scadenze", "blocks": [table]}]})])
    prompt = ("Prepara un file Excel con le scadenze della causa Rossi c. Edilnord: memoria integrativa entro il "
              "10/02/2027, memoria di replica entro il 02/03/2027, udienza di prima comparizione il 18/03/2027.")
    events, log, _ = _run(tmp_path, prompt, [intake, created, ("text", "Il file Excel non è realizzabile.")],
                          export_formats=("xlsx",), planner_provider="claude", intent_gate_mode="enforce")
    calls = [(e["name"], e["arguments"]) for e in events if e["type"] == "tool_call"]
    assert [name for name, _ in calls] == ["create_document", "export_file"] and calls[1][1] == {"format": "xlsx"}
    assert log["outcome"] == "done" and not any(e["type"] == "error" for e in events)


def test_an_export_goal_the_request_never_asks_for_is_not_required(tmp_path, monkeypatch):
    """run_evals parere_stato_revisione (fix10): intake added «export» to «Il parere è pronto per la revisione del
    partner: aggiorna lo stato e aggiungi … un callout», and the run that did both ended «non sono riuscito a
    completare la richiesta» for want of an export nobody asked for."""
    monkeypatch.setattr(orchestration, "mirror", AsyncMock(return_value='{"actions":["deliver"],"cover":"Aggiorno."}'))
    intake = ("text", json.dumps({"purpose": "legal", "capability": "available", "self_contained": True,
                                  "turns": [], "goals": ["revise", "export"], "edit_target": "edit"}))
    work = ("tools", [("update_metadata", {"status": "review"}),
                      ("insert_block", {"page": 1, "block": {"type": "callout", "title": "Punti chiave",
                                                             "text": "Il credito ammonta a 18.450,00 €."}})])
    prompt = ("Il documento è pronto per la revisione del partner: aggiorna lo stato e aggiungi in fondo un callout "
              "con il punto chiave per il cliente.")
    events, log, _ = _run(tmp_path, prompt, [intake, work, ("text", "Stato aggiornato e callout aggiunto.")], DOC,
                          export_formats=("docx",), planner_provider="claude", intent_gate_mode="enforce")
    assert [e["name"] for e in events if e["type"] == "tool_call"] == ["update_metadata", "insert_block"]
    assert log["outcome"] == "done" and not any(e["type"] == "error" for e in events)
