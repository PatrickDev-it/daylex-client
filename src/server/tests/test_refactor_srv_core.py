"""Guards for the srv-core refactor: each rule lives in one place, and the places others import it from."""

from __future__ import annotations

import inspect
import json
from pathlib import Path

from daylex_server import app, client, protocol
from daylex_server.agent import admission, context, pipeline, runs, scheduler
from daylex_server.agent.runstate import Outcome, RunState

SOURCE = Path(protocol.__file__).parent


def _text(module: object) -> str:
    return Path(inspect.getsourcefile(module)).read_text(encoding="utf-8")  # type: ignore[arg-type]


def test_request_marker_is_defined_once() -> None:
    assert context.REQUEST_MARKER == "RICHIESTA:\n"
    for path in ("agent/context.py", "agent/runstate.py", "agent/admission.py", "agent/runs.py"):
        assert 'RICHIESTA:\\n"' not in (SOURCE / path).read_text(encoding="utf-8").replace(
            'REQUEST_MARKER = "RICHIESTA:\\n"', "")


def test_flood_helpers_keep_the_message() -> None:
    error = scheduler.flood_error(7)
    assert str(error) == "tool call flood: 7 calls in one step"
    assert scheduler.is_flood(error)
    assert scheduler.TOOL_CALL_ERROR in str(error)


def test_endpoints_come_from_protocol() -> None:
    assert protocol.RUNS_PATH == "/v1/agent/runs"
    assert protocol.TOOL_RESULTS_PATH.format(session_id="s") == "/v1/agent/runs/s/tool-results"
    assert protocol.ATTACHMENTS_PATH.format(session_id="s") == "/v1/sessions/s/attachments"
    for module in (app, client):
        text = _text(module)
        assert '"/v1/agent/runs' not in text


def test_decode_file_is_lenient_like_before() -> None:
    assert protocol.decode_file("aGVsbG8=") == b"hello"
    assert protocol.decode_file("") == b""


def test_tool_header_parses_first_line_only() -> None:
    assert context.tool_header('{"ok": false, "summary": "x"}\nrest') == {"ok": False, "summary": "x"}
    assert context.tool_header("not json\n{}") is None
    assert context.tool_header("[1, 2]") is None
    assert context.tool_header(None) is None  # type: ignore[arg-type]


def test_outcome_values_are_the_run_log_names() -> None:
    assert RunState(messages=[]).outcome == "disconnected"
    assert {o.value for o in Outcome} == {
        "disconnected", "superseded", "model_error", "context_full", "analysis", "partial", "done", "stuck",
        "done_idle", "step_limit", "admission", "web_unverified"}
    assert json.dumps({"outcome": Outcome.DONE}) == '{"outcome": "done"}'


def test_phase_failures_are_named_once() -> None:
    text = _text(pipeline)
    assert "except (LlmError" not in text
    assert pipeline._CALL_FAILURES == (pipeline.LlmError, OSError)
    assert set(pipeline._PHASE_FAILURES) == {pipeline.LlmError, OSError, ValueError, KeyError, TypeError}


def test_session_id_limit_is_one_constant() -> None:
    assert protocol.MAX_SESSION_ID_CHARS == 128
    assert "128" not in _text(app).replace("MAX_SESSION_ID_CHARS", "")


def test_run_manager_execute_keeps_its_name() -> None:
    assert callable(runs.RunManager.execute)
    assert admission.Admission.fits_structured
