# RFC 077 — The host's composition in one table, and a release check that reads the installed host

> Status: **ACCEPTED** · Classification: **LTS REQUIRED**

## Release criterion
Runtime and deploy: `daylex_server/composition.py` is the one statement of what runs on the host; install.sh,
`check.py --host` and the watchdog read it; `tests/test_composition.py` holds `deploy/` to it.
`python scripts/release_check.py --host <host> --hold held|released` exits 0 on a host a release left as intended.

## Context
What runs on the host lived in five places that did not agree: install.sh's brace lists of units and its enable
lines; the watchdog's `DAYLEX_UNITS`, `WITH_DAYLEX_UNITS`, `FAILURE_ONLY_UNITS` (without `daylex-ocr-model`);
`deploy/modules.txt`; the hardcoded `page_ocr` of the OCR venv; and the unit files themselves. Nothing compared the
installed host with a commit. Read-only, on 08-12: the API venv holds `bounded_planner 0.1.0` (the module is at
0.3.0), `cryptography 50.0.2` and `opentelemetry-api 1.45.2` against the lock, and `pip`. `daylex-ocr-model` is not
installed. Grammar and retrieval are disabled and have never started since boot, although api.env uses both. One-off
units (`daylex-rivelai-20261124`, `daylex-vm-stop`, `daylex-maintenance-end`) are still installed. The idea comes
from the Music project (a platform union test, release_check on the artifact).

## Proposal
- `composition.py`, a leaf on the standard library only. `UNITS` holds each unit file with its component, how it
  runs and its installer, plus `failure_alerts`. The run modes are DAYLEX, WITH_DAYLEX, BOOT, SWITCH, ACTIVATED and
  EVALUATION. `VENVS` holds each venv with its lock, the modules it installs `--no-deps`, its seed and the server.
  The command line (`units`, `boot`, `daylex`, `modules`) is read by install.sh through the host's `python3` and by
  check.py. `modules.txt` is absorbed into it.
- install.sh installs `composition units install.sh`, enables `boot` with `--now`, disables `daylex`; the venvs take
  their modules from it. The start sequence (llm, then api, with health waits) stays procedural.
- The watchdog derives its lists. `daylex-ocr-model` becomes required while Daylex is on (its unit is PartOf api).
- `test_composition`: unit files equal to the table both ways; `[Install]` as the mode requires; every WITH_DAYLEX
  unit pulled in by a DAYLEX unit; every ACTIVATED unit has its timer or socket; every venv a unit starts from is
  declared, with its lock and modules present; install.sh's roots equal the venv paths. Each rule has a planted
  breach.
- `fingerprint.py`, a leaf, owns `SOURCE_SHA`'s algorithm (unchanged value, tested against the old one).
- `scripts/release_check.py` is read only. It refuses a tree that differs from HEAD, then runs one program on the
  host over ssh. That program never reads the env files and starts nothing. It compares four things:
  - **source:** the installed package's fingerprint, and a running API's `/health`, against the commit's blobs;
  - **venvs:** each venv against its lock, with markers evaluated for that venv's python by a strict evaluator that
    refuses anything but `==`, `!=`, `and` and `or`, plus its modules and the server at their declared versions,
    and nothing more except its seed;
  - **units:** each unit's enabled and active state as its mode requires for the expected hold state, and no daylex
    unit outside the table;
  - **hold:** the hold file and the drop-ins of `production_hold.UNITS`.
- `production_hold.DROPIN` names the drop-in once.

## Alternatives
- A JSON or TOML manifest: bash and the watchdog would need a parser; a stdlib module serves both.
- Deriving install.sh's venv roots too: `readonly x=$(...)` hides a failure. They stay literal and are tested.
- Judging SWITCH units (planner socket): the switch lives in `/etc/daylex/owner-planner.env`, which the check does not
  read. Reported only through its absence or foreign state.

## Decision
Accepted with the user's OK (08-12), order 1 → 3 → 4: the check reads the composition.

## Consequences
- Retrieval's installer is "by hand" (`installer=""`) and its unit is BOOT: a release must install and enable it, or
  the composition changes. Grammar likewise BOOT (install-grammar.sh enables it).
- `daylex-intent-candidate` is EVALUATION: allowed absent, never active.
- The first run on the host (held) is expected to fail on the drift listed in Context. It is a list for the release
  (rfc/064), not something to correct by hand outside a release.
