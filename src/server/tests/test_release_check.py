"""The release check (rfc/077) judges the host's answer, here a synthetic one: each rule passes on a host as a release
leaves it and names the planted difference."""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from daylex_server import fingerprint
from daylex_server.composition import UNITS, VENVS, Runs, Venv
from daylex_server.operations.operations_api import STATIC
from scripts.release_check import CONSOLE, PACKAGE, applies, file_drift, hold_drift, pins, unit_drift, venv_drift

ROOT = Path(__file__).resolve().parents[1]
LINUX = {"sys_platform": "linux", "os_name": "posix", "platform_python_implementation": "CPython",
         "implementation_name": "cpython"}
HELD_STATES = {Runs.DAYLEX: ["disabled", "inactive"], Runs.WITH_DAYLEX: ["static", "inactive"],
               Runs.BOOT: ["enabled", "active"], Runs.SWITCH: ["enabled", "active"], Runs.ACTIVATED: ["static", ""]}
HELD = {u.name: HELD_STATES[u.runs] for u in UNITS if u.runs in HELD_STATES}
DROPINS = ["/etc/systemd/system/daylex-api.service.d/90-daylex-production-hold.conf",
           "/etc/systemd/system/daylex-llm.service.d/90-daylex-production-hold.conf"]


def test_the_fingerprint_is_the_one_health_reported_before_it_moved() -> None:
    package = ROOT / "daylex_server"
    digest = hashlib.sha256()
    for path in sorted(package.rglob("*.py")):
        digest.update(path.relative_to(package).as_posix().encode() + b"\0" + path.read_bytes())
    assert fingerprint.source_sha(package) == digest.hexdigest()[:12]


def test_the_console_it_looks_for_is_the_one_the_api_serves() -> None:
    """From 09-12 to 10-12 the host had no console linked and the check said every section was ok."""
    assert CONSOLE == f"{PACKAGE}/{STATIC.name}"


def test_a_marker_is_evaluated_for_the_venv_or_refused() -> None:
    assert applies(None, LINUX) and applies(" ", LINUX)
    assert not applies("sys_platform == 'win32'", LINUX)
    assert applies(" sys_platform != 'emscripten' ", LINUX)
    assert applies("implementation_name != 'PyPy' and platform_python_implementation != 'PyPy'", LINUX)
    assert not applies("sys_platform == 'win32' or os_name == 'nt'", LINUX)
    for marker in ("python_version < '3.13'", "platform_release == '6'", "'linux' in sys_platform"):
        with pytest.raises(ValueError, match="marker not understood"):
            applies(marker, LINUX | {"python_version": "3.14"})


def test_the_locks_read_as_pins_with_their_markers() -> None:
    """Every requirement of every venv's lock is a pin, the wheel pinned by its URL too: the check read only `==`, and
    on 09-12 called the OCR's paddlepaddle-gpu installed, not expected."""
    for venv in VENVS:
        lock = (ROOT / "deploy" / venv.lock).read_text(encoding="utf-8")
        assert len(pins(lock)) == sum(line[:1].isalnum() for line in lock.splitlines()), venv.lock
    read = pins((ROOT / "deploy" / "requirements.lock").read_text(encoding="utf-8"))
    assert ("cffi", "2.1.1", " platform_python_implementation != 'PyPy' ") in read
    assert ("typing-extensions", "4.16.0", "") in read
    ocr = pins((ROOT / "deploy" / "ocr-requirements.lock").read_text(encoding="utf-8"))
    assert ("paddlepaddle-gpu", "3.3.1", "") in ocr
    assert pins("# a==1\nPyYAML==6.0.3\n") == [("pyyaml", "6.0.3", "")]


def test_a_venv_holds_its_lock_its_local_packages_and_nothing_else() -> None:
    v = Venv("api", "/opt/x/venv", "requirements.lock", ("mod",), server=True)
    lock = "a==1 \\\n    --hash=sha256:00\nb==2 ; sys_platform == 'win32' \\\n    --hash=sha256:11\n"
    found = {"env": LINUX, "dists": [["A", "1"], ["mod", "0.3.0"], ["daylex-server", "0.1.0"]]}
    local = {"mod": "0.3.0", "daylex-server": "0.1.0"}
    assert venv_drift(v, lock, local, found) == []
    found["dists"] = [["A", "2"], ["mod", "0.1.0"], ["pip", "25.1"]]
    assert venv_drift(v, lock, local, found) == [
        "api: a 2 installed, 1 expected", "api: mod 0.1.0 installed, 0.3.0 expected",
        "api: daylex-server 0.1.0 missing", "api: pip 25.1 installed, not expected"]
    assert venv_drift(v._replace(seed=("pip",)), lock, local, found)[-1] == "api: daylex-server 0.1.0 missing"
    assert venv_drift(v, lock, local, None) == ["api: no venv at /opt/x/venv"]
    assert venv_drift(v, "c==1 ; python_version < '3.13'\n", {}, found) == [
        "api: marker not understood: python_version < '3.13'"]


def test_the_units_run_as_the_composition_says_for_the_hold() -> None:
    assert unit_drift(UNITS, HELD, held=True) == []
    released = HELD | {n: [HELD[n][0], "active"] for n in HELD if HELD[n][1] == "inactive"}
    assert unit_drift(UNITS, released, held=False) == []
    assert unit_drift(UNITS, released, held=True)[0] == (
        "daylex-api.service: disabled, active; daylex held wants disabled, inactive")
    planted = {n: s for n, s in HELD.items() if n != "daylex-retrieval.service"} | {
        "daylex-grammar.service": ["disabled", "inactive"], "daylex-vm-stop.timer": ["disabled", "active"],
        "daylex-intent-candidate.service": ["static", "active"]}
    assert unit_drift(UNITS, planted, held=True) == [
        "daylex-grammar.service: disabled, inactive; boot held wants enabled, active",
        "daylex-retrieval.service: not installed",
        "daylex-intent-candidate.service: static, active; evaluation held wants disabled/static, inactive",
        "daylex-vm-stop.timer: on the host, not in the composition"]


def test_a_unit_its_own_condition_keeps_off_is_switched_off_not_drift() -> None:
    released = {n: [s[0], "active" if s[1] == "inactive" else s[1], "yes"] for n, s in HELD.items()}
    voice = "daylex-voice.service"
    assert unit_drift(UNITS, released | {voice: ["static", "inactive", "no"]}, held=False) == []
    assert unit_drift(UNITS, released | {voice: ["static", "inactive", "yes"]}, held=False) == [
        f"{voice}: static, inactive; with-daylex released wants static, active"]


def test_the_unit_files_and_drop_ins_are_deploy_s() -> None:
    """The 09-12 retrieval unit: installed by hand, its index named in two drop-ins deploy/ never shipped."""
    deploy = ROOT / "deploy"
    shipped = {p.relative_to(deploy).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in deploy.rglob("*")
               if p.suffix in {".service", ".socket", ".timer", ".conf"}}
    assert {"daylex-retrieval.service", "daylex-voice.service.d/availability.conf", "private-network.conf",
            "daylex-api.service.d/95-owner-planner.conf"} <= set(shipped)
    host = {n: d for n, d in shipped.items() if "/" not in n and n != "private-network.conf"} | {
        "daylex-voice.service.d/availability.conf": shipped["daylex-voice.service.d/availability.conf"],
        "daylex-api.service.d/private-network.conf": shipped["private-network.conf"],
        "daylex-api.service.d/90-daylex-production-hold.conf": "0" * 64,
        "daylex-intent-candidate.service": "1" * 64}
    assert file_drift(UNITS, host, shipped) == []
    planted = host | {"daylex-retrieval.service": "2" * 64,
                      "daylex-retrieval.service.d/41-rfc035.conf": "3" * 64,
                      "daylex-voice.service.d/availability.conf": "4" * 64}
    assert file_drift(UNITS, planted, shipped) == [
        "daylex-retrieval.service: differs from deploy/",
        "daylex-retrieval.service.d/41-rfc035.conf: not shipped by deploy/",
        "daylex-voice.service.d/availability.conf: differs from deploy/daylex-voice.service.d/availability.conf"]


def test_the_hold_is_there_while_held_and_gone_once_released() -> None:
    assert hold_drift(True, True, DROPINS) == []
    assert hold_drift(False, False, []) == []
    assert hold_drift(True, False, DROPINS[:1]) == ["/etc/daylex/production-hold.json: missing",
                                                   f"{DROPINS[1]}: missing"]
    assert hold_drift(False, True, DROPINS[1:]) == ["/etc/daylex/production-hold.json: still there",
                                                    f"{DROPINS[1]}: still there"]
