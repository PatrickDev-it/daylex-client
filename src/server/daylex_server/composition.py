"""What runs on the dedicated host (rfc/077): every systemd unit deploy/ ships, the component it belongs to, the script
that installs it and when it runs, and every venv with what it is installed from. One table: install.sh installs,
enables and fills the venvs from it, the watchdog watches from it, scripts/release_check.py compares the installed
host with it, and tests/test_composition.py holds deploy/ to it both ways. Standard library only: install.sh reads it
with the host's python3, before any venv exists.

    python -m daylex_server.composition units <installer>   the unit files that installer puts in /etc/systemd/system
    python -m daylex_server.composition boot <installer>    the ones of them it enables at boot
    python -m daylex_server.composition daylex              the units that are Daylex: `daylex on` starts them
    python -m daylex_server.composition modules <venv>      the folders of the root's modules/ that venv installs
"""

from __future__ import annotations

import sys
from enum import StrEnum
from typing import NamedTuple


class Runs(StrEnum):
    DAYLEX = "daylex"  # Daylex itself: `daylex on` starts it, `daylex off` and the hold stop it; never at boot
    WITH_DAYLEX = "with-daylex"  # started and stopped with Daylex by its units (Requires, Wants, PartOf)
    BOOT = "boot"  # enabled at boot, whatever Daylex is doing
    SWITCH = "switch"  # enabled while its switch is on (daylex-personal-planner)
    ACTIVATED = "activated"  # started by a timer or a socket, never by itself
    EVALUATION = "evaluation"  # installed by hand for a measurement, never running in production


class Unit(NamedTuple):
    name: str  # the file in deploy/ and in /etc/systemd/system
    component: str
    runs: Runs
    installer: str  # the deploy/ script that installs it; "" when it is installed by hand
    failure_alerts: bool = False  # outside Daylex, the watchdog alerts when it failed (inside, when it is not active)


class Venv(NamedTuple):
    component: str
    path: str  # on the host
    lock: str  # in deploy/: what it holds besides the modules
    modules: tuple[str, ...] = ()  # folders of the root's modules/, installed --no-deps over the lock
    seed: tuple[str, ...] = ()  # what the tool that made it put there (`python -m venv` puts pip)
    server: bool = False  # the server's own package (pyproject.toml), installed --no-deps


UNITS = (
    Unit("daylex-api.service", "api", Runs.DAYLEX, "install.sh"),
    Unit("daylex-llm.service", "llm", Runs.DAYLEX, "install.sh"),
    Unit("daylex-priority.service", "llm", Runs.WITH_DAYLEX, "install.sh"),
    Unit("daylex-ocr.service", "ocr", Runs.WITH_DAYLEX, "install.sh"),
    Unit("daylex-ocr-model.service", "ocr", Runs.WITH_DAYLEX, "install.sh"),
    Unit("daylex-voice.service", "voice", Runs.WITH_DAYLEX, "install.sh"),
    Unit("daylex-grammar.service", "grammar", Runs.BOOT, "install-grammar.sh", failure_alerts=True),
    Unit("daylex-retrieval.service", "retrieval", Runs.BOOT, "", failure_alerts=True),
    Unit("daylex-tuning.service", "host", Runs.BOOT, "install.sh"),
    Unit("daylex-backup.timer", "backup", Runs.BOOT, "install.sh"),
    Unit("daylex-backup.service", "backup", Runs.ACTIVATED, "install.sh", failure_alerts=True),
    Unit("daylex-watchdog.timer", "watchdog", Runs.BOOT, "install.sh"),
    Unit("daylex-watchdog.service", "watchdog", Runs.ACTIVATED, "install.sh"),
    Unit("daylex-planner.socket", "planner", Runs.SWITCH, "install.sh"),
    Unit("daylex-planner@.service", "planner", Runs.ACTIVATED, "install.sh"),
    Unit("daylex-intent-candidate.service", "intent", Runs.EVALUATION, ""),
)
VENVS = (
    Venv("api", "/opt/daylex/api/venv", "requirements.lock", ("doc_extract", "agent_providers", "bounded_planner"),
         server=True),
    Venv("ocr", "/opt/daylex/ocr/venv", "ocr-requirements.lock", ("page_ocr",)),
    Venv("retrieval", "/opt/daylex/retrieval/venv", "retrieval-requirements.txt", seed=("pip",)),
)


def names(runs: Runs, installer: str | None = None) -> list[str]:
    return [u.name for u in UNITS if u.runs == runs and installer in (None, u.installer)]


def venv(component: str) -> Venv:
    return next(v for v in VENVS if v.component == component)


def main(argv: list[str]) -> int:
    match argv:
        case ["units", installer]:
            lines = [u.name for u in UNITS if u.installer == installer]
        case ["boot", installer]:
            lines = names(Runs.BOOT, installer)
        case ["daylex"]:
            lines = names(Runs.DAYLEX)
        case ["modules", component] if component in {v.component for v in VENVS}:
            lines = list(venv(component).modules)
        case _:
            print(__doc__, file=sys.stderr)
            return 2
    if not lines:
        print(f"nothing for {' '.join(argv)}", file=sys.stderr)
        return 1
    print("\n".join(lines))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
