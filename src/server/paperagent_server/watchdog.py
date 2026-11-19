"""The watchdog (rfc/046 E2): once a minute, is Daylex answering where the lawyers reach it, and is the host healthy?
One round writes one state file, which the admin console reads (operations_api: GET /v1/admin/goals).

    python -m paperagent_server.watchdog      one round; deploy/paperagent-watchdog.timer runs it every INTERVAL_S

The host is shared and Daylex is off on purpose at times (`daylex off`, the maintenance window): then the model, the API
and everything that stops with them are expected to be down, and the public address to say so (503). That is the check's
status OFF, never a failure. A failure is only what differs from what the units say Daylex should be doing now, and it
alerts after WATCHDOG_FAILURES rounds in a row, so a restart or a model loading is not an alert. The alert goes through a
channel (AlertChannel); "nessuno" is the one there is: the journal and the console, nothing leaves this host.
The state holds statuses, unit names and numbers, never a text of a lawyer's.
"""

from __future__ import annotations

import http.client
import json
import logging
import os
import shutil
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, NamedTuple, Protocol

log = logging.getLogger(__name__)

INTERVAL_S = 60  # the timer's period (deploy/paperagent-watchdog.timer); a state older than three of them is stale
SCHEMA = 1
HTTP_TIMEOUT_S = 10
# What the lawyers' app asks the public address for with no key: 401 while Daylex is on (the API answers behind Caddy),
# 503 while it is off (Caddy's own words, deploy/Caddyfile.in). The same test as `daylex status`.
PUBLIC_PATH = "/v1/legal/schema"
PUBLIC_ON, PUBLIC_OFF = 401, 503

OK, FAIL, WAIT, OFF = "ok", "fail", "wait", "off"
CHECKS = ("public", "api", "llm", "units", "disk", "memory")
# Daylex is on or off as these two units are (daylex.sh on|off starts and stops them together).
DAYLEX_UNITS = ("paperagent-llm", "paperagent-api")
# Active exactly while Daylex is on: stopped with the API or with the model (PartOf, StopWhenUnneeded in deploy/*.service).
WITH_DAYLEX_UNITS = ("paperagent-priority", "paperagent-ocr", "paperagent-voice")
# Active on or off: the public address is what the app is told even when Daylex is down.
ALWAYS_UNITS = ("caddy",)
# Not kept up by this check (the grammar and the retrieval run on or off; the backup runs once a day): only `failed` counts.
FAILURE_ONLY_UNITS = ("paperagent-grammar", "paperagent-retrieval", "paperagent-backup")
MODE_ON, MODE_OFF, MODE_CHANGING = "on", "off", "changing"


class Answer(NamedTuple):
    status: int
    body: bytes


class Host(Protocol):
    """What the checks ask of the machine: the one place that touches it, so the checks run against a fake."""

    def unit_state(self, name: str) -> str: ...  # systemctl is-active: active, inactive, activating, failed, ...
    def unit_age(self, name: str) -> float | None: ...  # seconds since it became active
    def http(self, url: str) -> Answer | None: ...  # None: no answer at all
    def disk(self, path: Path) -> tuple[int, float] | None: ...  # (device, percent free), None if the path is not there
    def memory_available_percent(self) -> float: ...
    def now(self) -> datetime: ...


def available_percent(meminfo: str) -> float:
    """MemAvailable (what a process can have without the host swapping) as a percent of MemTotal, from /proc/meminfo."""
    figures = {}
    for line in meminfo.splitlines():
        key, _, rest = line.partition(":")
        if rest.split():
            figures[key] = int(rest.split()[0])
    return 100 * figures["MemAvailable"] / figures["MemTotal"]


class SystemHost:
    def unit_state(self, name: str) -> str:
        done = subprocess.run(["systemctl", "is-active", name], capture_output=True, text=True, timeout=HTTP_TIMEOUT_S,
                              check=False)
        return done.stdout.strip() or "unknown"

    def unit_age(self, name: str) -> float | None:
        done = subprocess.run(["systemctl", "show", name, "--property=ActiveEnterTimestampMonotonic", "--value"],
                              capture_output=True, text=True, timeout=HTTP_TIMEOUT_S, check=False)
        try:
            entered = int(done.stdout.strip()) / 1e6
        except ValueError:
            return None
        return time.monotonic() - entered if entered else None  # the same clock as systemd's: seconds since boot

    def http(self, url: str) -> Answer | None:
        try:
            with urllib.request.urlopen(url, timeout=HTTP_TIMEOUT_S) as response:
                return Answer(response.status, response.read(4096))
        except urllib.error.HTTPError as e:
            return Answer(e.code, e.read(4096))
        except (OSError, ValueError, http.client.HTTPException):  # refused, timed out, name or certificate not valid
            return None

    def disk(self, path: Path) -> tuple[int, float] | None:
        try:
            usage = shutil.disk_usage(path)
            return os.stat(path).st_dev, 100 * usage.free / usage.total
        except OSError:
            return None

    def memory_available_percent(self) -> float:
        return available_percent(Path("/proc/meminfo").read_text(encoding="utf-8"))

    def now(self) -> datetime:
        return datetime.now(UTC)


class AlertChannel(Protocol):
    """Where an alert goes when a check starts failing and when it stops. One implementation: Nessuno."""

    def raised(self, check: str, detail: str) -> None: ...
    def cleared(self, check: str) -> None: ...


class Nessuno:
    """"Nessuno": the journal, and the console that reads the state; nothing is sent outside this host."""

    def raised(self, check: str, detail: str) -> None:
        log.error("alert %s: %s", check, detail)

    def cleared(self, check: str) -> None:
        log.warning("alert %s: cleared", check)


CHANNELS: dict[str, type[AlertChannel]] = {"nessuno": Nessuno}


class WatchdogError(RuntimeError):
    pass


@dataclass(frozen=True)
class WatchdogSettings:
    state_path: Path
    api_port: int
    llm_port: int
    public_host: str
    min_free_percent: int
    min_memory_percent: int
    failures: int
    grace_s: int
    disks: tuple[Path, ...]
    alert: str

    @classmethod
    def from_env(cls, env: Mapping[str, str] | None = None) -> WatchdogSettings:
        """From the unit's environment (common.env, api.env, watchdog.env); WatchdogError naming every key that is
        missing or not valid. PUBLIC_HOST may be empty: then nothing is public and nothing is checked there."""
        env = os.environ if env is None else env
        keys = ("WATCHDOG_STATE", "API_PORT", "LLM_PORT", "DISK_MIN_FREE_PERCENT", "WATCHDOG_MIN_MEMORY_PERCENT",
                "WATCHDOG_FAILURES", "WATCHDOG_STARTING_GRACE_S", "WATCHDOG_DISKS", "WATCHDOG_ALERT")
        if missing := [k for k in keys if not env.get(k)]:
            raise WatchdogError(f"configurazione incompleta, mancano: {', '.join(missing)} (deploy/*.env)")
        numbers = {}
        for key, (low, high) in {"API_PORT": (1, 65535), "LLM_PORT": (1, 65535), "DISK_MIN_FREE_PERCENT": (1, 99),
                                 "WATCHDOG_MIN_MEMORY_PERCENT": (1, 99), "WATCHDOG_FAILURES": (1, 60),
                                 "WATCHDOG_STARTING_GRACE_S": (INTERVAL_S, 86400)}.items():
            try:
                numbers[key] = int(env[key])
            except ValueError as e:
                raise WatchdogError(f"{key}={env[key]!r} non è un numero intero (da {low} a {high})") from e
            if not low <= numbers[key] <= high:
                raise WatchdogError(f"{key}={numbers[key]} fuori intervallo: da {low} a {high}")
        if env["WATCHDOG_ALERT"] not in CHANNELS:
            raise WatchdogError(f"WATCHDOG_ALERT={env['WATCHDOG_ALERT']!r}: canali noti: {', '.join(CHANNELS)}")
        return cls(state_path=Path(env["WATCHDOG_STATE"]), api_port=numbers["API_PORT"], llm_port=numbers["LLM_PORT"],
                   public_host=env.get("PUBLIC_HOST", ""), min_free_percent=numbers["DISK_MIN_FREE_PERCENT"],
                   min_memory_percent=numbers["WATCHDOG_MIN_MEMORY_PERCENT"], failures=numbers["WATCHDOG_FAILURES"],
                   grace_s=numbers["WATCHDOG_STARTING_GRACE_S"],
                   disks=tuple(Path(p) for p in env["WATCHDOG_DISKS"].split()), alert=env["WATCHDOG_ALERT"])


class Result(NamedTuple):
    status: str
    detail: str


def daylex_mode(host: Host) -> str:
    """on, off or changing, from the two units that are Daylex. Off is both of them stopped (inactive: `daylex off`, or
    the host started without it); changing is a start or a stop under way, or one stopped and not the other; a failed
    unit is a Daylex that should be on and is not, so on."""
    states = {host.unit_state(u) for u in DAYLEX_UNITS}
    if "failed" in states or states == {"active"}:
        return MODE_ON
    return MODE_OFF if states == {"inactive"} else MODE_CHANGING


def check_health(settings: WatchdogSettings, mode: str, host: Host, unit: str, url: str, healthy: str) -> Result:
    """The health of a loopback service: answering as `healthy` ("key=value" of its JSON) while Daylex is on; OFF while
    it is off; WAIT while it changes or its unit became active less than the grace ago (the model takes minutes to
    load)."""
    if mode == MODE_OFF:
        return Result(OFF, "Daylex è spento")
    if mode == MODE_CHANGING:
        return Result(WAIT, "Daylex si sta avviando o fermando")
    answer = host.http(url)
    if answer is None:
        problem = "nessuna risposta"
    elif answer.status != 200:
        problem = f"http {answer.status}"
    else:
        try:
            body = json.loads(answer.body)
        except ValueError:
            body = None
        key, _, expected = healthy.partition("=")
        if isinstance(body, dict) and str(body.get(key)).lower() == expected:
            return Result(OK, f"http 200, {key} {expected}")
        problem = f"http 200, {key} non {expected}"
    age = host.unit_age(unit)
    return Result(WAIT if age is not None and age < settings.grace_s else FAIL, problem)


def check_units(settings: WatchdogSettings, mode: str, host: Host) -> Result:
    required = [*ALWAYS_UNITS] if settings.public_host else []
    if mode == MODE_ON:
        required += [*DAYLEX_UNITS, *WITH_DAYLEX_UNITS]
    down = {u: s for u in required if (s := host.unit_state(u)) != "active"}
    down |= {u: s for u in FAILURE_ONLY_UNITS if (s := host.unit_state(u)) == "failed"}
    if not down:
        return Result(OK, f"{len(required)} unità attive" + (", Daylex spento" if mode == MODE_OFF else ""))
    detail = ", ".join(f"{u} {s}" for u, s in sorted(down.items()))
    if mode == MODE_CHANGING:
        return Result(WAIT, detail)
    return Result(FAIL, detail)


def check_public(settings: WatchdogSettings, mode: str, host: Host) -> Result:
    if not settings.public_host:
        return Result(OFF, "nessun indirizzo pubblico (PUBLIC_HOST vuoto)")
    answer = host.http(f"https://{settings.public_host}{PUBLIC_PATH}")
    if answer is None:
        return Result(FAIL, "l'indirizzo pubblico non risponde")
    expected = {MODE_ON: {PUBLIC_ON}, MODE_OFF: {PUBLIC_OFF}, MODE_CHANGING: {PUBLIC_ON, PUBLIC_OFF}}[mode]
    if answer.status in expected:
        return Result(OK, f"http {answer.status}" + (", Daylex spento" if mode == MODE_OFF else ""))
    return Result(WAIT if mode == MODE_CHANGING else FAIL, f"http {answer.status}, atteso {'/'.join(map(str, sorted(expected)))}")


def check_disk(settings: WatchdogSettings, host: Host) -> Result:
    """The least free of the disks (one reading per device, whatever the paths that sit on it)."""
    seen: dict[int, float] = {}
    for path in settings.disks:
        if (found := host.disk(path)) is not None:
            seen[found[0]] = found[1]
    if not seen:
        return Result(FAIL, "nessun disco leggibile")
    worst = min(seen.values())
    return Result(OK if worst >= settings.min_free_percent else FAIL,
                  f"libero {worst:.1f}% (minimo {settings.min_free_percent}%), {len(seen)} dischi")


def check_memory(settings: WatchdogSettings, host: Host) -> Result:
    available = host.memory_available_percent()
    return Result(OK if available >= settings.min_memory_percent else FAIL,
                  f"disponibile {available:.1f}% (minimo {settings.min_memory_percent}%)")


def run_checks(settings: WatchdogSettings, host: Host) -> tuple[str, dict[str, Result]]:
    """Daylex's mode and the raw result of every check (CHECKS), before the state remembers them."""
    mode = daylex_mode(host)
    return mode, {
        "public": check_public(settings, mode, host),
        "api": check_health(settings, mode, host, "paperagent-api", f"http://127.0.0.1:{settings.api_port}/health",
                            "ok=true"),
        "llm": check_health(settings, mode, host, "paperagent-llm", f"http://127.0.0.1:{settings.llm_port}/health",
                            "status=ok"),
        "units": check_units(settings, mode, host),
        "disk": check_disk(settings, host),
        "memory": check_memory(settings, host),
    }


def _stamp(moment: datetime) -> str:
    return moment.isoformat(timespec="seconds")


def settle(settings: WatchdogSettings, now: datetime, results: Mapping[str, Result],
           previous: Mapping[str, Any] | None) -> dict[str, dict[str, Any]]:
    """Every check's state: its status, since when, and the rounds it has failed in a row. A WAIT that has lasted the
    grace is a FAIL, and stays one while it lasts: a start that never ends is not a start."""
    before = (previous or {}).get("checks", {})
    checks = {}
    for name, result in results.items():
        last = before.get(name, {})
        waiting = (last.get("waitingSince") or _stamp(now)) if result.status == WAIT else None
        status, detail = result
        if waiting and (now - datetime.fromisoformat(waiting)).total_seconds() > settings.grace_s:
            status, detail = FAIL, f"{detail} (da oltre {settings.grace_s} s)"
        checks[name] = {"status": status, "detail": detail, "waitingSince": waiting,
                        "since": last["since"] if last.get("status") == status else _stamp(now),
                        "failures": last.get("failures", 0) + 1 if status == FAIL else 0}
    return checks


def run_round(settings: WatchdogSettings, host: Host, channel: AlertChannel,
              previous: Mapping[str, Any] | None) -> dict[str, Any]:
    """The new state, and the channel told of every check that starts or stops alerting (a check alerts after
    `settings.failures` rounds failed in a row)."""
    now = host.now()
    mode, results = run_checks(settings, host)
    checks = settle(settings, now, results, previous)
    alerting = [n for n, c in checks.items() if c["failures"] >= settings.failures]
    before = (previous or {}).get("alerting", [])
    for name in alerting:
        if name not in before:
            channel.raised(name, checks[name]["detail"])
    for name in before:
        if name not in alerting:
            channel.cleared(name)
    return {"schema": SCHEMA, "at": _stamp(now), "daylex": mode, "ok": not alerting, "alerting": alerting,
            "checks": checks}


def write_state(path: Path, state: Mapping[str, Any]) -> None:
    """Whole or not at all: the console reads while a round writes. Readable by the API's own user."""
    temporary = path.with_name(f".{path.name}.tmp")
    temporary.write_text(json.dumps(state, sort_keys=True) + "\n", encoding="utf-8")
    if os.name != "nt":
        temporary.chmod(0o644)
    os.replace(temporary, path)


def read_state(path: str | Path, *, now: datetime | None = None) -> dict[str, Any]:
    """What the console shows of the watchdog: the state of the last round and `status`: unconfigured (no path),
    missing (nothing written yet: not installed, or it never ran), invalid, stale (older than three rounds: the
    watchdog itself is not running), alert or ok."""
    if not path:
        return {"status": "unconfigured"}
    try:
        state = json.loads(Path(path).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return {"status": "missing"}
    except (OSError, ValueError):
        return {"status": "invalid"}
    if not isinstance(state, dict) or state.get("schema") != SCHEMA or not isinstance(state.get("checks"), dict):
        return {"status": "invalid"}
    try:
        age = ((now or datetime.now(UTC)) - datetime.fromisoformat(state["at"])).total_seconds()
    except (KeyError, ValueError, TypeError):
        return {"status": "invalid"}
    status = "stale" if age > 3 * INTERVAL_S else "ok" if state.get("ok") else "alert"
    return {**state, "status": status, "ageS": round(age)}


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(levelname)s: %(message)s")
    try:
        settings = WatchdogSettings.from_env()
    except WatchdogError as e:
        log.error("%s", e)
        return 1
    last = read_state(settings.state_path)  # a missing or damaged state is a first round, never a stop
    state = run_round(settings, SystemHost(), CHANNELS[settings.alert](),
                      last if last["status"] in ("ok", "alert", "stale") else None)
    try:
        write_state(settings.state_path, state)
    except OSError as e:
        log.error("lo stato non è scrivibile: %s", e.strerror or type(e).__name__)
        return 1
    log.info("daylex %s, %s", state["daylex"], "ok" if state["ok"] else f"alerting: {', '.join(state['alerting'])}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
