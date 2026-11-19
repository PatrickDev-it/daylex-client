"""The watchdog (rfc/046 E2): what it calls a failure, what it must never call one (Daylex off on purpose, a model that is
still loading), when it alerts, and the state the admin console reads. Run against a fake host: the real one is the
server, and nothing here touches it."""

from __future__ import annotations

import json
import logging
import re
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from paperagent_server import watchdog
from paperagent_server.kit.config import read_env_file
from paperagent_server.watchdog import (
    CHANNELS,
    FAIL,
    OFF,
    OK,
    WAIT,
    Answer,
    WatchdogError,
    WatchdogSettings,
)

DEPLOY = Path(__file__).resolve().parents[1] / "deploy"
T0 = datetime(2026, 11, 16, 3, 0, tzinfo=UTC)
API = "http://127.0.0.1:8787/health"
LLM = "http://127.0.0.1:8081/health"
PUBLIC = "https://api.example.test/v1/legal/schema"
ALL_UNITS = ("paperagent-llm", "paperagent-api", "paperagent-priority", "paperagent-ocr", "paperagent-voice", "caddy",
             "paperagent-grammar", "paperagent-retrieval", "paperagent-backup")


class FakeHost:
    """Daylex on and well, until a test breaks one thing."""

    def __init__(self) -> None:
        self.units = {u: "active" for u in ALL_UNITS}
        self.ages: dict[str, float] = {}
        self.answers: dict[str, Answer | None] = {
            API: Answer(200, b'{"ok": true, "activeRuns": 0}'), LLM: Answer(200, b'{"status":"ok"}'),
            PUBLIC: Answer(401, b'{"detail":"no key"}')}
        self.disks: dict[str, tuple[int, float]] = {"/": (1, 42.0), "/srv/paperagent": (1, 42.0)}
        self.memory = 92.0
        self.clock = T0

    def unit_state(self, name: str) -> str:
        return self.units.get(name, "inactive")

    def unit_age(self, name: str) -> float | None:
        return self.ages.get(name)

    def http(self, url: str) -> Answer | None:
        return self.answers.get(url)

    def disk(self, path: Path) -> tuple[int, float] | None:
        return self.disks.get(path.as_posix())

    def memory_available_percent(self) -> float:
        return self.memory

    def now(self) -> datetime:
        return self.clock

    def daylex_off(self) -> None:
        """What "daylex off" leaves: the model, the API and what stops with them down, the public address saying so."""
        for unit in ("paperagent-llm", "paperagent-api", "paperagent-priority", "paperagent-ocr", "paperagent-voice"):
            self.units[unit] = "inactive"
        self.answers |= {API: None, LLM: None, PUBLIC: Answer(503, b'{"maintenance":true}')}


class RecordingChannel:
    def __init__(self) -> None:
        self.events: list[tuple[str, str]] = []

    def raised(self, check: str, detail: str) -> None:
        self.events.append(("raised", check))

    def cleared(self, check: str) -> None:
        self.events.append(("cleared", check))


@pytest.fixture
def settings(tmp_path: Path) -> WatchdogSettings:
    return WatchdogSettings(state_path=tmp_path / "state.json", api_port=8787, llm_port=8081,
                            public_host="api.example.test", min_free_percent=15, min_memory_percent=10, failures=2,
                            grace_s=600, disks=(Path("/"), Path("/srv/paperagent")), alert="nessuno")


def rounds(settings: WatchdogSettings, host: FakeHost, channel: RecordingChannel, count: int = 1, *,
           previous: dict | None = None, step: int = 60) -> dict:
    state = previous
    for _ in range(count):
        state = watchdog.run_round(settings, host, channel, state)
        host.clock += timedelta(seconds=step)
    assert state is not None
    return state


def statuses(state: dict) -> dict[str, str]:
    return {name: check["status"] for name, check in state["checks"].items()}


def test_a_healthy_daylex_is_all_ok(settings: WatchdogSettings) -> None:
    state = rounds(settings, FakeHost(), RecordingChannel())
    assert state["daylex"] == "on" and state["ok"] and state["alerting"] == []
    assert statuses(state) == dict.fromkeys(watchdog.CHECKS, OK)


def test_daylex_off_on_purpose_is_reported_off_and_never_alerts(settings: WatchdogSettings) -> None:
    host, channel = FakeHost(), RecordingChannel()
    host.daylex_off()
    state = rounds(settings, host, channel, 5)
    assert state["daylex"] == "off" and state["ok"] and channel.events == []
    assert statuses(state) == {"public": OK, "api": OFF, "llm": OFF, "units": OK, "disk": OK, "memory": OK}
    assert "spento" in state["checks"]["public"]["detail"]


def test_the_public_address_says_what_daylex_is_doing(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.answers[PUBLIC] = Answer(503, b"")  # off at the door, on behind it: the app is told it is not working
    assert rounds(settings, host, RecordingChannel())["checks"]["public"]["status"] == FAIL
    host = FakeHost()
    host.daylex_off()
    host.answers[PUBLIC] = Answer(401, b"")  # the other way round
    assert rounds(settings, host, RecordingChannel())["checks"]["public"]["status"] == FAIL
    host = FakeHost()
    host.answers[PUBLIC] = None  # DNS, certificate, ports, caddy
    assert rounds(settings, host, RecordingChannel())["checks"]["public"]["status"] == FAIL


def test_no_public_host_means_nothing_is_checked_there(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.units["caddy"] = "inactive"
    state = rounds(WatchdogSettings(**{**settings.__dict__, "public_host": ""}), host, RecordingChannel())
    assert state["ok"] and state["checks"]["public"]["status"] == OFF and state["checks"]["units"]["status"] == OK


def test_a_failure_alerts_at_the_second_round_once_and_clears_when_it_ends(settings: WatchdogSettings) -> None:
    host, channel = FakeHost(), RecordingChannel()
    host.answers[API] = None  # up for the units, deaf to the world
    first = rounds(settings, host, channel)
    assert first["checks"]["api"]["failures"] == 1 and first["ok"] and channel.events == []
    second = rounds(settings, host, channel, previous=first)
    assert second["alerting"] == ["api"] and not second["ok"] and channel.events == [("raised", "api")]
    third = rounds(settings, host, channel, previous=second)
    assert third["checks"]["api"]["failures"] == 3 and channel.events == [("raised", "api")]
    host.answers[API] = Answer(200, b'{"ok": true}')
    fourth = rounds(settings, host, channel, previous=third)
    assert fourth["ok"] and channel.events == [("raised", "api"), ("cleared", "api")]
    assert fourth["checks"]["api"]["failures"] == 0


def test_a_health_answer_that_says_not_ok_is_a_failure(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.answers[LLM] = Answer(503, b'{"error":"Loading model"}')
    assert rounds(settings, host, RecordingChannel())["checks"]["llm"]["status"] == FAIL
    host.answers[LLM] = Answer(200, b"not json")
    assert rounds(settings, host, RecordingChannel())["checks"]["llm"]["status"] == FAIL
    host.answers[API] = Answer(200, b'{"ok": false}')
    assert rounds(settings, host, RecordingChannel())["checks"]["api"]["status"] == FAIL


def test_a_model_that_is_loading_waits_and_after_the_grace_it_fails(settings: WatchdogSettings) -> None:
    host, channel = FakeHost(), RecordingChannel()
    host.units["paperagent-llm"] = "activating"  # daylex on: the model loads for minutes, the API is not up yet
    host.units["paperagent-api"] = "inactive"
    host.answers |= {LLM: Answer(503, b'{"error":"Loading model"}'), API: None, PUBLIC: Answer(503, b"")}
    state = rounds(settings, host, channel, 5)  # five minutes
    assert state["daylex"] == "changing" and state["ok"] and channel.events == []
    assert {statuses(state)[c] for c in ("api", "llm")} == {WAIT} and statuses(state)["units"] == OK
    assert state["checks"]["public"]["status"] == OK  # while it changes, 401 and 503 are both true
    state = rounds(settings, host, channel, 7, previous=state)  # past the ten minutes
    assert statuses(state)["llm"] == FAIL and "da oltre 600 s" in state["checks"]["llm"]["detail"]
    state = rounds(settings, host, channel, 2, previous=state)
    assert statuses(state)["llm"] == FAIL and "llm" in state["alerting"]  # it stays failed, it does not flap


def test_a_unit_that_became_active_a_minute_ago_is_given_the_grace(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.answers[API] = None
    host.ages["paperagent-api"] = 30.0
    assert rounds(settings, host, RecordingChannel())["checks"]["api"]["status"] == WAIT
    host.ages["paperagent-api"] = 3600.0
    assert rounds(settings, host, RecordingChannel())["checks"]["api"]["status"] == FAIL


def test_a_failed_unit_is_a_failure_even_when_daylex_looks_off(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.daylex_off()
    host.units["paperagent-api"] = "failed"  # it died: that is not "daylex off"
    state = rounds(settings, host, RecordingChannel())
    assert state["daylex"] == "on" and state["checks"]["units"]["status"] == FAIL
    assert "paperagent-api failed" in state["checks"]["units"]["detail"]


def test_a_unit_that_is_down_while_daylex_is_on_is_named(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.units["paperagent-ocr"] = "inactive"
    host.units["caddy"] = "failed"
    state = rounds(settings, host, RecordingChannel())
    assert state["checks"]["units"]["status"] == FAIL
    assert state["checks"]["units"]["detail"] == "caddy failed, paperagent-ocr inactive"


def test_the_grammar_the_retrieval_and_the_backup_alert_only_when_failed(settings: WatchdogSettings) -> None:
    host = FakeHost()
    for unit in ("paperagent-grammar", "paperagent-retrieval", "paperagent-backup"):
        host.units[unit] = "inactive"
    assert rounds(settings, host, RecordingChannel())["checks"]["units"]["status"] == OK
    host.units["paperagent-backup"] = "failed"
    state = rounds(settings, host, RecordingChannel())
    assert state["checks"]["units"]["status"] == FAIL and "paperagent-backup failed" in state["checks"]["units"]["detail"]


def test_the_disk_alerts_below_the_limit_and_reads_a_device_once(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.disks = {"/": (1, 14.9), "/srv/paperagent": (1, 14.9)}
    state = rounds(settings, host, RecordingChannel())
    assert state["checks"]["disk"]["status"] == FAIL and "1 dischi" in state["checks"]["disk"]["detail"]
    host.disks = {"/": (1, 40.0), "/srv/paperagent": (2, 15.0)}  # a second device: the least free counts, 15 is enough
    state = rounds(settings, host, RecordingChannel())
    assert state["checks"]["disk"]["status"] == OK and "15.0%" in state["checks"]["disk"]["detail"]
    host.disks = {}
    assert rounds(settings, host, RecordingChannel())["checks"]["disk"]["status"] == FAIL


def test_the_memory_alerts_below_the_limit(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.memory = 9.9
    assert rounds(settings, host, RecordingChannel())["checks"]["memory"]["status"] == FAIL
    host.memory = 10.0
    assert rounds(settings, host, RecordingChannel())["checks"]["memory"]["status"] == OK


def test_the_available_memory_is_read_from_proc_meminfo() -> None:
    meminfo = "MemTotal:       131072000 kB\nMemFree:         1000000 kB\nMemAvailable:   65536000 kB\nHugePages_Total:       0\n"
    assert watchdog.available_percent(meminfo) == 50.0


def test_the_state_holds_no_text_but_statuses_and_numbers(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.answers[API] = Answer(200, b'{"ok": false, "detail": "Rossi contro Bianchi"}')
    dump = json.dumps(rounds(settings, host, RecordingChannel()), ensure_ascii=False)
    assert "Rossi" not in dump and "Bianchi" not in dump


def test_the_state_file_is_written_whole_and_read_back(settings: WatchdogSettings) -> None:
    state = rounds(settings, FakeHost(), RecordingChannel())
    watchdog.write_state(settings.state_path, state)
    assert [p.name for p in settings.state_path.parent.iterdir()] == ["state.json"]
    back = watchdog.read_state(settings.state_path, now=T0 + timedelta(seconds=90))
    assert back["status"] == "ok" and back["ageS"] == 90 and back["checks"] == state["checks"]


def test_what_the_console_is_told_when_there_is_no_state(settings: WatchdogSettings) -> None:
    assert watchdog.read_state("") == {"status": "unconfigured"}
    assert watchdog.read_state(settings.state_path) == {"status": "missing"}
    settings.state_path.write_text("{not json", encoding="utf-8")
    assert watchdog.read_state(settings.state_path) == {"status": "invalid"}
    settings.state_path.write_text('{"schema": 99, "checks": {}}', encoding="utf-8")
    assert watchdog.read_state(settings.state_path) == {"status": "invalid"}
    settings.state_path.write_text(json.dumps({"schema": 1, "checks": {}, "at": "ieri"}), encoding="utf-8")
    assert watchdog.read_state(settings.state_path) == {"status": "invalid"}


def test_a_state_older_than_three_rounds_means_the_watchdog_is_not_running(settings: WatchdogSettings) -> None:
    host = FakeHost()
    host.answers[API] = None
    host.ages["paperagent-api"] = 9999.0
    state = rounds(settings, host, RecordingChannel(), 2)
    watchdog.write_state(settings.state_path, state)
    written = T0 + timedelta(seconds=60)  # the second round's time
    assert watchdog.read_state(settings.state_path, now=written + timedelta(seconds=60))["status"] == "alert"
    assert watchdog.read_state(settings.state_path, now=written + timedelta(seconds=181))["status"] == "stale"


def test_the_only_alert_channel_is_nessuno_and_sends_nothing_outside() -> None:
    assert set(CHANNELS) == {"nessuno"}
    seen: list[logging.LogRecord] = []

    class Collect(logging.Handler):  # on the module's own logger: the API's logging setup may stop it propagating
        def emit(self, record: logging.LogRecord) -> None:
            seen.append(record)

    handler = Collect(logging.WARNING)
    watchdog.log.addHandler(handler)
    try:
        channel = CHANNELS["nessuno"]()
        channel.raised("api", "http 503")
        channel.cleared("api")
    finally:
        watchdog.log.removeHandler(handler)
    assert [r.levelname for r in seen] == ["ERROR", "WARNING"]
    assert "http 503" in seen[0].getMessage()


def env_of_deploy(**override: str) -> dict[str, str]:
    return {**read_env_file(DEPLOY / "common.env"), **read_env_file(DEPLOY / "watchdog.env"), **override}


def test_the_deploy_files_hold_every_key_the_watchdog_reads() -> None:
    settings = WatchdogSettings.from_env(env_of_deploy())
    assert (settings.failures, settings.min_free_percent, settings.alert) == (2, 15, "nessuno")
    assert settings.state_path.as_posix() == "/run/paperagent-watchdog/state.json"
    assert settings.public_host and settings.disks


def test_a_bad_setting_stops_the_watchdog_and_is_named() -> None:
    with pytest.raises(WatchdogError, match="WATCHDOG_ALERT='email'.*nessuno"):
        WatchdogSettings.from_env(env_of_deploy(WATCHDOG_ALERT="email"))
    with pytest.raises(WatchdogError, match="WATCHDOG_FAILURES=0"):
        WatchdogSettings.from_env(env_of_deploy(WATCHDOG_FAILURES="0"))
    with pytest.raises(WatchdogError, match="WATCHDOG_MIN_MEMORY_PERCENT='molta'"):
        WatchdogSettings.from_env(env_of_deploy(WATCHDOG_MIN_MEMORY_PERCENT="molta"))
    env = env_of_deploy()
    del env["WATCHDOG_STATE"], env["WATCHDOG_DISKS"]
    with pytest.raises(WatchdogError, match="WATCHDOG_STATE, WATCHDOG_DISKS"):
        WatchdogSettings.from_env(env)


def test_one_round_by_hand_writes_the_state_and_survives_a_damaged_one(tmp_path: Path, monkeypatch) -> None:
    state_path = tmp_path / "state.json"
    for key, value in env_of_deploy(WATCHDOG_STATE=str(state_path), PUBLIC_HOST="api.example.test",
                                    WATCHDOG_DISKS="/").items():
        monkeypatch.setenv(key, value)
    host = FakeHost()
    host.disks = {"/": (1, 50.0)}
    monkeypatch.setattr(watchdog, "SystemHost", lambda: host)
    state_path.write_text("{damaged", encoding="utf-8")
    assert watchdog.main() == 0
    assert watchdog.read_state(state_path, now=host.clock)["status"] == "ok"
    monkeypatch.setenv("WATCHDOG_ALERT", "email")
    assert watchdog.main() == 1


def test_the_units_are_the_ones_the_deploy_files_define() -> None:
    names = {p.stem for p in DEPLOY.glob("*.service")} | {"caddy"}
    watched = {*watchdog.DAYLEX_UNITS, *watchdog.WITH_DAYLEX_UNITS, *watchdog.FAILURE_ONLY_UNITS}
    assert {u.removesuffix(".service") for u in watched} - names == set()
    # What stops with Daylex is really tied to it in the unit files, and what is watched for failure only is not.
    llm = (DEPLOY / "paperagent-llm.service").read_text(encoding="utf-8")
    assert "Requires=paperagent-priority.service" in llm
    for unit in ("ocr", "voice"):
        assert "PartOf=paperagent-api.service" in (DEPLOY / f"paperagent-{unit}.service").read_text(encoding="utf-8")


def test_the_watchdog_is_wired_into_the_install_and_asks_for_the_state_it_writes() -> None:
    install = (DEPLOY / "install.sh").read_text(encoding="utf-8")
    assert re.search(r"paperagent-\{[^}]*\bwatchdog\b[^}]*\}\.service", install)
    assert re.search(r"paperagent-\{[^}]*\bwatchdog\b[^}]*\}\.timer", install)
    assert "enable --quiet --now paperagent-watchdog.timer" in install
    assert '"${here}/watchdog.env" /etc/paperagent/watchdog.env' in install
    timer = (DEPLOY / "paperagent-watchdog.timer").read_text(encoding="utf-8")
    assert f"OnUnitActiveSec={watchdog.INTERVAL_S}s" in timer
    unit = (DEPLOY / "paperagent-watchdog.service").read_text(encoding="utf-8")
    assert "ExecStart=/opt/paperagent/api/venv/bin/python -m paperagent_server.watchdog" in unit
    assert "EnvironmentFile=/etc/paperagent/common.env" in unit and "EnvironmentFile=/etc/paperagent/watchdog.env" in unit
    # The state is where the unit's RuntimeDirectory is, and the API (another user) can read it there.
    state = Path(read_env_file(DEPLOY / "common.env")["WATCHDOG_STATE"])
    assert state.parent == Path("/run") / re.search(r"^RuntimeDirectory=(\S+)$", unit, re.MULTILINE).group(1)
    assert "RuntimeDirectoryMode=0755" in unit and "RuntimeDirectoryPreserve=yes" in unit
    # systemctl over dbus from a DynamicUser fails on the host, and every unit then reads as unknown: a fixed user.
    assert not re.search(r"^DynamicUser=", unit, re.MULTILINE)
    assert re.search(r"^User=paperagent-watchdog$", unit, re.MULTILINE)
    assert "useradd --system --user-group --no-create-home --shell /usr/sbin/nologin paperagent-watchdog" in install
    assert not {"WATCHDOG_STATE"} & set(read_env_file(DEPLOY / "watchdog.env"))  # written once, in common.env
