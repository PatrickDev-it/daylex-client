"""The host's composition (rfc/077) against deploy/: every unit file is in the table and every unit in the table has
its file, each runs as its own file says it can, each venv a unit starts from is declared with what fills it. Each
rule is also shown failing on a planted breach."""

from __future__ import annotations

import re
from pathlib import Path

import pytest

from daylex_server import composition
from daylex_server.composition import UNITS, VENVS, Runs, Unit, Venv, names, venv

ROOT = Path(__file__).resolve().parents[1]
DEPLOY = ROOT / "deploy"
MODULES = ROOT.parents[1] / "modules"
FILES = {p.name for p in DEPLOY.glob("daylex-*") if p.suffix in {".service", ".timer", ".socket"}}


def unit_drift(files: set[str], units: tuple[Unit, ...]) -> list[str]:
    table = {u.name for u in units}
    return sorted([f"{name}: in deploy/, not in the composition" for name in files - table]
                  + [f"{name}: in the composition, no file" for name in table - files])


def text(name: str) -> str:
    return (DEPLOY / name).read_text(encoding="utf-8")


def directives(name: str, key: str) -> set[str]:
    return {word for line in re.findall(rf"^{key}=(.*)$", text(name), re.MULTILINE) for word in line.split()}


def runs_breaches(units: tuple[Unit, ...]) -> list[str]:
    """What a unit file must hold for the way the table says it runs."""
    daylex = [u.name for u in units if u.runs == Runs.DAYLEX]
    pulled = set().union(*(directives(d, "Requires") | directives(d, "Wants") for d in daylex))
    timers = {u.component for u in units if u.name.endswith((".timer", ".socket"))}
    breaches = []
    for unit in units:
        installable = bool(re.search(r"^\[Install\]", text(unit.name), re.MULTILINE))
        if unit.runs in {Runs.DAYLEX, Runs.BOOT, Runs.SWITCH} and not installable:
            breaches.append(f"{unit.name}: {unit.runs} without [Install]")
        if unit.runs in {Runs.WITH_DAYLEX, Runs.ACTIVATED} and installable:
            breaches.append(f"{unit.name}: {unit.runs} with [Install]")
        tied = unit.name in pulled or directives(unit.name, "PartOf") & {*daylex}
        if unit.runs == Runs.WITH_DAYLEX and not tied:
            breaches.append(f"{unit.name}: no Daylex unit pulls it in")
        if unit.runs == Runs.ACTIVATED and unit.component not in timers:
            breaches.append(f"{unit.name}: nothing activates it")
    return breaches


def venv_breaches(units: tuple[Unit, ...], venvs: tuple[Venv, ...]) -> list[str]:
    started = {path for u in units for path in re.findall(r"(/opt/daylex/[\w-]+/venv)/bin/", text(u.name))}
    declared = {v.path for v in venvs}
    return sorted([f"{path}: a unit starts from it, not declared" for path in started - declared]
                  + [f"{path}: declared, no unit starts from it" for path in declared - started])


def test_every_unit_file_is_in_the_composition_and_the_reverse() -> None:
    assert unit_drift(FILES, UNITS) == []
    assert unit_drift(FILES | {"daylex-new.service"}, UNITS) == [
        "daylex-new.service: in deploy/, not in the composition"]
    assert unit_drift(FILES - {"daylex-voice.service"}, UNITS) == ["daylex-voice.service: in the composition, no file"]


def test_each_unit_runs_as_its_file_allows() -> None:
    assert runs_breaches(UNITS) == []
    planted = tuple(u._replace(runs=Runs.WITH_DAYLEX) if u.name == "daylex-retrieval.service" else u for u in UNITS)
    assert runs_breaches(planted) == ["daylex-retrieval.service: with-daylex with [Install]",
                                      "daylex-retrieval.service: no Daylex unit pulls it in"]
    planted = tuple(u._replace(runs=Runs.BOOT) if u.name == "daylex-voice.service" else u for u in UNITS)
    assert runs_breaches(planted) == ["daylex-voice.service: boot without [Install]"]


def test_each_installer_installs_its_units() -> None:
    """install.sh takes its list from the composition; another installer names its unit file."""
    assert "composition units install.sh" in text("install.sh")
    for unit in UNITS:
        if unit.installer and unit.installer != "install.sh":
            assert unit.name in text(unit.installer), unit
    assert {u.installer for u in UNITS} <= {"", *(p.name for p in DEPLOY.glob("*.sh"))}


def test_each_venv_a_unit_starts_from_is_declared_with_what_fills_it() -> None:
    assert venv_breaches(UNITS, VENVS) == []
    assert venv_breaches(UNITS, VENVS[1:]) == ["/opt/daylex/api/venv: a unit starts from it, not declared"]
    for v in VENVS:
        assert (DEPLOY / v.lock).is_file(), v
        for module in v.modules:
            assert (MODULES / module / "pyproject.toml").is_file(), module
    install = text("install.sh")
    for component in ("api", "ocr"):
        assert f"readonly {component}_root={Path(venv(component).path).parent.as_posix()}\n" in install


@pytest.mark.parametrize(("argv", "code", "out"), [
    (["daylex"], 0, "daylex-api.service\ndaylex-llm.service\n"),
    (["boot", "install.sh"], 0, "daylex-tuning.service\ndaylex-backup.timer\ndaylex-watchdog.timer\n"),
    (["modules", "ocr"], 0, "page_ocr\n"),
    (["modules", "retrieval"], 1, ""),
    (["modules", "nowhere"], 2, ""),
    (["boot"], 2, ""),
])
def test_the_command_line_answers_install_sh(argv: list[str], code: int, out: str,
                                             capsys: pytest.CaptureFixture[str]) -> None:
    assert composition.main(argv) == code
    assert capsys.readouterr().out == out


def test_install_sh_starts_the_units_that_are_daylex() -> None:
    assert names(Runs.DAYLEX) == ["daylex-api.service", "daylex-llm.service"]
    assert "systemctl disable --quiet $daylex" in text("install.sh")


def runtime_drift(unit: str, seconds: int) -> list[str]:
    found = re.findall(r"^RuntimeMaxSec=(\S+)$", unit, re.MULTILINE)
    return [] if found == [str(seconds)] else [f"RuntimeMaxSec {found}, the budget asks {seconds}"]


def test_the_planner_unit_ends_a_grace_after_the_budget_it_serves() -> None:
    """rfc/086: one budget bounds a request, and the unit that runs the worker is killed a grace after it."""
    from daylex_server.agent.public_task import PLANNER_BUDGET, UNIT_GRACE
    seconds, unit = PLANNER_BUDGET + UNIT_GRACE, text("daylex-planner@.service")
    assert runtime_drift(unit, seconds) == []
    assert runtime_drift(unit, seconds + 1) == [f"RuntimeMaxSec ['{seconds}'], the budget asks {seconds + 1}"]
    assert runtime_drift(unit.replace(f"RuntimeMaxSec={seconds}", ""), seconds) == [
        f"RuntimeMaxSec [], the budget asks {seconds}"]
