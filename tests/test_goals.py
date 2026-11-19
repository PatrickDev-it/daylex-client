"""The goals (rfc/046 E1): the lawyers' runs of the last 24 hours and 7 days read off the run log, and the admin endpoint that
serves them with the watchdog's last round. Numbers and names from fixed sets only: no client text reaches the answer."""

from __future__ import annotations

import dataclasses
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from paperagent_server import app as api
from paperagent_server import goals, watchdog
from paperagent_server.agent.runstate import phase_totals
from paperagent_server.kit.config import Settings, read_env_file
from paperagent_server.operations.operations import OperationsStore

NOW = datetime(2026, 11, 16, 12, 0, tzinfo=UTC)
ADMIN = "admin-test-" * 5
HOST = "operator-" * 5
DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
SECRET = "Rossi contro Bianchi, atto di citazione"  # what a run line must never carry out of the log


def call(phase: str, prompt_n: int, gen_n: int, prompt_ms: int, gen_ms: int) -> dict:
    return {"phase": phase, "promptN": prompt_n, "cachedN": 0, "genN": gen_n, "promptMs": prompt_ms, "genMs": gen_ms,
            "wallMs": prompt_ms + gen_ms}


def run(hours_ago: float, outcome: str = "done", *, first: float | None = None, duration: float | None = None,
        session: str = "u_1", calls: list[dict] | None = None, now: datetime = NOW, **extra) -> dict:
    row = {"ts": (now - timedelta(hours=hours_ago)).isoformat(timespec="seconds"), "session": session,
           "outcome": outcome, **extra}
    if first is not None:
        row["firstTextS"] = first
    if duration is not None:
        row["durationS"] = duration
    if calls:
        row["calls"] = calls
        row["phaseTotals"] = phase_totals(calls)
    return row


NORMS = call("norms", 900, 300, 1000, 9000)
REPLY = call("reply", 5000, 100, 3000, 3000)
LOG = [
    run(1, first=5, duration=40, calls=[NORMS, REPLY]),
    run(2, first=10, duration=60, calls=[REPLY]),
    run(5, "partial", first=20, duration=100),
    run(23, "model_error", duration=120, prompt=SECRET),
    run(48, first=8, duration=80, calls=[NORMS]),
    run(6 * 24, "stuck", duration=200),
    run(8 * 24, first=1, duration=1),  # older than a week: in no window
    run(1, session="s_bench", first=1, duration=1),  # a bench, not a lawyer
]


@pytest.fixture
def log(tmp_path: Path) -> Path:
    path = tmp_path / "runs.jsonl"
    path.write_text("\n".join(json.dumps(r) for r in LOG) + '\n{"ts": half written\n[1, 2]\n', encoding="utf-8")
    return path


def test_the_nearest_rank_percentile() -> None:
    assert goals.percentile([], 50) is None
    assert goals.percentile([7], 90) == 7
    assert [goals.percentile([4, 1, 3, 2], p) for p in (50, 90, 100)] == [2, 4, 4]
    assert goals.percentile(list(range(1, 11)), 90) == 9


def test_the_goals_of_the_last_day_and_the_last_week(log: Path) -> None:
    windows = goals.report(log, NOW)["windows"]
    day, week = windows["24h"], windows["7d"]
    assert (day["runs"], day["done"], day["donePercent"]) == (4, 2, 50.0)
    assert day["firstTextS"] == {"n": 3, "p50": 10, "p90": 20}  # the run without a first text is not in it
    assert day["durationS"] == {"n": 4, "p50": 60, "p90": 120}
    assert day["outcomes"] == {"done": 2, "partial": 1, "model_error": 1}
    assert (week["runs"], week["done"], week["donePercent"]) == (6, 3, 50.0)
    assert week["firstTextS"] == {"n": 4, "p50": 8, "p90": 20}
    assert week["durationS"] == {"n": 6, "p50": 80, "p90": 200}
    assert week["outcomes"] == {"done": 3, "partial": 1, "model_error": 1, "stuck": 1}
    assert day["since"] == "2026-11-15T12:00:00+00:00" and week["since"] == "2026-11-09T12:00:00+00:00"


def test_the_tokens_per_phase_are_the_run_states_own_totals(log: Path) -> None:
    week = goals.report(log, NOW)["windows"]["7d"]
    expected = phase_totals([NORMS, REPLY, REPLY, NORMS])  # the runs of the week that logged their calls
    by_phase = {row["phase"]: row for row in week["phases"]}
    assert set(by_phase) == {"norms", "reply"}
    for phase, totals in expected.items():
        assert {k: by_phase[phase][k] for k in ("calls", "promptN", "genN", "promptMs", "genMs", "wallMs")} == {
            k: totals[k] for k in ("calls", "promptN", "genN", "promptMs", "genMs", "wallMs")}
    assert [row["phase"] for row in week["phases"]] == ["norms", "reply"]  # the longest in the slot first
    assert by_phase["norms"]["genPercent"] == 75.0 and by_phase["reply"]["genPercent"] == 25.0  # 600 of 800 written


def test_no_text_of_a_run_reaches_the_report(log: Path) -> None:
    dump = json.dumps(goals.report(log, NOW))
    assert "Rossi" not in dump and "prompt" not in dump.replace("promptN", "").replace("promptMs", "")


def test_a_missing_or_unreadable_log_is_said_not_raised(tmp_path: Path) -> None:
    missing = goals.report(tmp_path / "none.jsonl", NOW)
    assert missing["runLog"] == "missing" and missing["windows"]["24h"]["runs"] == 0
    assert missing["windows"]["24h"]["donePercent"] is None and missing["windows"]["24h"]["firstTextS"]["p50"] is None
    assert goals.report(tmp_path, NOW)["runLog"] == "unreadable"  # a folder where the log should be


def test_the_phase_report_script_prints_the_same_numbers() -> None:
    from scripts import phase_report
    assert phase_report.rows is goals.rows  # one definition of "a lawyer's runs"
    table = phase_report.report([run(1, calls=[NORMS, REPLY])])
    norms = next(line for line in table.splitlines() if line.startswith("norms"))
    assert norms.split()[-3:] == ["75.0", "25.0", "75.0"]


def test_the_deploy_files_give_the_api_the_watchdogs_state_and_it_stays_optional() -> None:
    env = {**read_env_file(DEPLOY / "common.env"), **read_env_file(DEPLOY / "api.env"), "API_TOKEN": "t" * 40}
    assert Settings.from_env(env).watchdog_state == "/run/paperagent-watchdog/state.json"
    del env["WATCHDOG_STATE"]  # a host that has not run install.sh since: the API starts, the console says unconfigured
    assert Settings.from_env(env).watchdog_state == ""


@pytest.fixture
def client(tmp_path: Path) -> TestClient:
    now = datetime.now(UTC)  # the endpoint reads the log as of the real clock
    recent = tmp_path / "recent.jsonl"
    lines = [run(1, now=now, first=4, duration=30, calls=[NORMS]), run(2, "partial", now=now, duration=50)]
    recent.write_text("".join(json.dumps(r) + "\n" for r in lines), encoding="utf-8")
    env = {**read_env_file(DEPLOY / "common.env"), **read_env_file(DEPLOY / "api.env"), "API_TOKEN": HOST}
    app = api.create_app()
    app.state.settings = dataclasses.replace(Settings.from_env(env), admin_token=ADMIN, run_log=str(recent),
                                             watchdog_state=str(tmp_path / "watchdog.json"))
    app.state.operations = OperationsStore(tmp_path / "operations.sqlite")
    return TestClient(app)


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def test_the_goals_endpoint_is_the_administrators_only(client: TestClient) -> None:
    assert client.get("/v1/admin/goals").status_code == 401
    assert client.get("/v1/admin/goals", headers=bearer(HOST)).status_code == 401  # the host's own token is not it
    answer = client.get("/v1/admin/goals", headers=bearer(ADMIN))
    assert answer.status_code == 200 and "no-store" in answer.headers["cache-control"]


def test_the_endpoint_serves_the_goals_and_the_watchdogs_last_round(client: TestClient) -> None:
    body = client.get("/v1/admin/goals", headers=bearer(ADMIN)).json()
    assert set(body) == {"generatedAt", "runLog", "windows", "watchdog"} and body["runLog"] == "ok"
    for window in ("24h", "7d"):
        assert (body["windows"][window]["runs"], body["windows"][window]["donePercent"]) == (2, 50.0)
    assert body["windows"]["24h"]["phases"][0]["phase"] == "norms"
    assert body["watchdog"] == {"status": "missing"}  # installed, never ran
    now = datetime.now(UTC).isoformat(timespec="seconds")
    check = {"status": "fail", "detail": "nessuna risposta", "since": now, "failures": 2, "waitingSince": None}
    watchdog.write_state(Path(client.app.state.settings.watchdog_state), {
        "schema": watchdog.SCHEMA, "at": now, "daylex": "on", "ok": False, "alerting": ["api"],
        "checks": {"api": check, "disk": {**check, "status": "ok", "failures": 0}}})
    seen = client.get("/v1/admin/goals", headers=bearer(ADMIN)).json()["watchdog"]
    assert (seen["status"], seen["alerting"], seen["checks"]["api"]["status"]) == ("alert", ["api"], "fail")


def test_without_a_watchdog_state_path_the_console_hears_unconfigured(client: TestClient) -> None:
    client.app.state.settings = dataclasses.replace(client.app.state.settings, watchdog_state="")
    assert client.get("/v1/admin/goals", headers=bearer(ADMIN)).json()["watchdog"] == {"status": "unconfigured"}
