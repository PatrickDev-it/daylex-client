"""Reads the installed host and names how it differs from the commit checked out here (rfc/077).

    python scripts/release_check.py --host trainer --hold held        exit 1, naming each difference

Read only. One Python program runs on the host over ssh, as the login user: it fingerprints the installed package,
lists each venv's distributions with that venv's own python, asks systemd the state of every daylex unit and looks
for the production hold's files. It never reads /etc/daylex/*.env and never starts, stops or writes anything. The
expectations are the commit's: a tree whose src/server or modules/ differ from HEAD is refused.

  source  the installed daylex_server fingerprints as the commit's (app.SOURCE_SHA), and so does a running API
  venvs   each venv of the composition holds its lock (markers evaluated for that venv's python), its modules and
          the server at the versions their manifests declare, and nothing else but what made it
  units   each unit of the composition is installed, enabled and active as it runs while production is held or
          released (or kept off by its own condition); no daylex unit outside the composition
  files   each unit file and drop-in in /etc/systemd/system is deploy/'s, byte for byte
  hold   the hold file and its drop-ins exist while held, and none of them once released
  console the admin console's build is linked into the package (deploy/admin-console.sh): /admin serves its login page
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import inspect
import json
import re
import subprocess
import sys
import tomllib
from collections.abc import Iterable
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / "deploy")]

from production_hold import DROPIN, HOLD, SYSTEMD
from production_hold import UNITS as HELD

from daylex_server import fingerprint
from daylex_server.composition import UNITS, VENVS, Runs, Unit, Venv
from daylex_server.kit.config import read_env_file

PACKAGE = "/opt/daylex/api/daylex_server"
CONSOLE = PACKAGE.rpartition("/")[0] + "/" + re.search(
    r"^readonly admin_console=(\S+)$", (ROOT / "deploy" / "admin-console.sh").read_text(encoding="utf-8"), re.MULTILINE)[1]
PIN = re.compile(r"^([A-Za-z0-9][\w.-]*)(?:\[[^\]]*\])?==([^\s;\\]+)[ \t]*(?:;([^\\\n]*))?", re.MULTILINE)
# A wheel pinned by its URL (ocr-requirements.lock's paddlepaddle-gpu): its version is the one in the file's name.
WHEEL = re.compile(r"^([A-Za-z0-9][\w.-]*) @ \S*/[^/\s-]+-([^-/\s]+)-\S+\.whl[ \t]*(?:;([^\\\n]*))?", re.MULTILINE)
HOST = r'''
import hashlib, json, os, subprocess, sys
from pathlib import Path

ENVIRONMENT = """import importlib.metadata as m, json, os, platform, sys
print(json.dumps({"dists": [[d.metadata["Name"], d.version] for d in m.distributions()], "env": {
    "sys_platform": sys.platform, "os_name": os.name, "platform_system": platform.system(),
    "platform_machine": platform.machine(), "platform_python_implementation": platform.python_implementation(),
    "implementation_name": sys.implementation.name, "python_full_version": platform.python_version(),
    "python_version": ".".join(platform.python_version_tuple()[:2])}}))"""


def run(*argv):
    return subprocess.run(argv, capture_output=True, text=True, timeout=60).stdout


def venv(path):
    python = Path(path, "bin", "python")
    return json.loads(run(str(python), "-I", "-c", ENVIRONMENT)) if python.exists() else None


files = dict(line.split()[:2] for line in run("systemctl", "list-unit-files", "daylex*", "--no-legend", "--plain")
             .splitlines() if line.strip())
active = {}
for block in run("systemctl", "show", "-p", "Id,ActiveState,ConditionResult",
                 *[n for n in files if not n.endswith("@.service")]).split("\n\n"):
    fields = dict(line.split("=", 1) for line in block.splitlines() if "=" in line)
    if fields.get("Id"):
        active[fields["Id"]] = [fields.get("ActiveState", ""), fields.get("ConditionResult", "")]
systemd = Path(CONFIG["systemd"])
package = Path(CONFIG["package"])
facts = {"source": source_sha(package) if package.is_dir() else None,
         "venvs": {path: venv(path) for path in CONFIG["venvs"]},
         "units": {name: [state, *active.get(name, ["", ""])] for name, state in files.items()},
         "files": {p.relative_to(systemd).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
                   for pattern in ("daylex-*", "daylex-*.d/*") for p in systemd.glob(pattern) if p.is_file()},
         "hold": os.path.exists(CONFIG["hold"]),
         "console": os.path.isfile(os.path.join(CONFIG["console"], "login.html")),
         "dropins": sorted(str(p) for p in systemd.glob("*.d/" + CONFIG["dropin"]))}
if active.get("daylex-api.service") == "active":
    import urllib.request
    try:
        health = urllib.request.urlopen("http://127.0.0.1:%s/health" % CONFIG["port"], timeout=5)
        facts["health"] = json.load(health).get("source")
    except (OSError, ValueError) as error:
        facts["health"] = "no answer: %s" % error
print(json.dumps(facts))
'''


def name(text: str) -> str:
    return re.sub(r"[-_.]+", "-", text).lower()


def applies(marker: str | None, env: dict[str, str]) -> bool:
    """An environment marker of the locks, for one venv: `==` and `!=` between a variable and a string, with `and`
    and `or`. Anything else is refused, never guessed."""
    if not marker or not marker.strip():
        return True

    def value(node: ast.expr) -> str:
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            return node.value
        if isinstance(node, ast.Name) and node.id in env:
            return env[node.id]
        raise ValueError(f"marker not understood: {marker.strip()}")

    def truth(node: ast.expr) -> bool:
        if isinstance(node, ast.BoolOp):
            results = [truth(v) for v in node.values]
            return all(results) if isinstance(node.op, ast.And) else any(results)
        if isinstance(node, ast.Compare) and len(node.ops) == 1 and isinstance(node.ops[0], ast.Eq | ast.NotEq):
            return (value(node.left) == value(node.comparators[0])) == isinstance(node.ops[0], ast.Eq)
        raise ValueError(f"marker not understood: {marker.strip()}")

    return truth(ast.parse(marker.strip(), mode="eval").body)


def pins(lock: str) -> list[tuple[str, str, str | None]]:
    return [(name(n), version, marker) for pattern in (PIN, WHEEL) for n, version, marker in pattern.findall(lock)]


def declared(folder: Path) -> tuple[str, str]:
    project = tomllib.loads((folder / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    return name(project["name"]), project["version"]


def venv_drift(v: Venv, lock: str, local: dict[str, str], found: dict | None) -> list[str]:
    """What the venv holds against its lock and its local packages; `found` is the host's answer for it."""
    if found is None:
        return [f"{v.component}: no venv at {v.path}"]
    try:
        wanted = {n: version for n, version, marker in pins(lock) if applies(marker, found["env"])} | local
    except ValueError as error:
        return [f"{v.component}: {error}"]
    have: dict[str, list[str]] = {}
    for n, version in found["dists"]:
        have.setdefault(name(n), []).append(version)
    drift = [f"{v.component}: {n} {' and '.join(sorted(have[n]))} installed, {version} expected"
             for n, version in sorted(wanted.items()) if n in have and have[n] != [version]]
    drift += [f"{v.component}: {n} {version} missing" for n, version in sorted(wanted.items()) if n not in have]
    drift += [f"{v.component}: {n} {' and '.join(have[n])} installed, not expected"
              for n in sorted(have) if n not in wanted and n not in {name(s) for s in v.seed}]
    return drift


def expected_state(unit: Unit, held: bool) -> tuple[set[str], set[str]] | None:
    """The unit-file states and active states a unit may be in, or None when this check does not judge it."""
    on = {"inactive"} if held else {"active"}
    return {
        Runs.DAYLEX: ({"disabled"}, on),
        Runs.WITH_DAYLEX: ({"static"}, on),
        Runs.BOOT: ({"enabled"}, {"active"}),
        Runs.ACTIVATED: ({"static"}, {"inactive", "active", "activating", ""}),
        Runs.EVALUATION: ({"static", "disabled"}, {"inactive"}),
    }.get(unit.runs)


def unit_drift(units: Iterable[Unit], found: dict[str, list[str]], held: bool) -> list[str]:
    """`found` is each unit's file state, active state and ConditionResult: one its own condition keeps off (the voice
    behind /etc/daylex/disable-gemma-voice) is off by its switch, not drift."""
    drift, table = [], set()
    for unit in units:
        table.add(unit.name)
        expected = expected_state(unit, held)
        if unit.name not in found:
            if unit.runs != Runs.EVALUATION:
                drift.append(f"{unit.name}: not installed")
            continue
        state, active, *condition = found[unit.name]
        if expected is None:
            continue
        files, actives = expected
        if condition == ["no"]:
            actives = actives | {"inactive"}
        if state not in files or active not in actives:
            drift.append(f"{unit.name}: {state}, {active or 'not loaded'}; {unit.runs} "
                         f"{'held' if held else 'released'} wants {'/'.join(sorted(files))}, "
                         f"{'/'.join(sorted(a or 'not loaded' for a in actives))}")
    drift += [f"{n}: on the host, not in the composition" for n in sorted(set(found) - table)]
    return drift


def file_drift(units: Iterable[Unit], installed: dict[str, str], shipped: dict[str, str]) -> list[str]:
    """Each unit file and drop-in in /etc/systemd/system against the commit's deploy/, both as name -> sha256. A drop-in
    is deploy/<unit>.d/<name> or deploy/<name> (private-network.conf); the hold's are hold_drift's. On 09-12 the
    retrieval unit, installed by hand in November, named its index in two drop-ins and never read RETRIEVAL_INDEX."""
    drift = [f"{u.name}: differs from deploy/" for u in units
             if u.runs != Runs.EVALUATION and u.name in installed and installed[u.name] != shipped.get(u.name)]
    for path, digest in sorted(installed.items()):
        folder, _, file = path.rpartition("/")
        if not folder or file == DROPIN:
            continue
        source = path if path in shipped else file if file in shipped else None
        if source is None:
            drift.append(f"{path}: not shipped by deploy/")
        elif shipped[source] != digest:
            drift.append(f"{path}: differs from deploy/{source}")
    return drift


def hold_drift(held: bool, exists: bool, dropins: list[str]) -> list[str]:
    wanted = {f"{SYSTEMD.as_posix()}/{unit}.service.d/{DROPIN}" for unit in HELD} if held else set()
    drift = [] if exists == held else [f"{HOLD.as_posix()}: {'missing' if held else 'still there'}"]
    drift += [f"{p}: missing" for p in sorted(wanted - set(dropins))]
    drift += [f"{p}: {'not the hold' if held else 'still there'}" for p in sorted(set(dropins) - wanted)]
    return drift


def git(*argv: str, binary: bool = False) -> str | bytes:
    out = subprocess.run(["git", *argv], cwd=ROOT, capture_output=True, check=True).stdout
    return out if binary else out.decode()


def commit_files(folder: str, suffixes: tuple[str, ...]) -> list[tuple[str, bytes]]:
    """The commit's files under `folder`, relative to it, from their blobs: a Windows checkout's line endings are not
    what the host gets."""
    listing = git("ls-tree", "-r", "HEAD", "--", folder)
    blobs = [(path.removeprefix(folder + "/"), sha)
             for mode, kind, sha, path in (line.split(None, 3) for line in listing.splitlines())
             if kind == "blob" and path.endswith(suffixes)]
    if not blobs:
        sys.exit(f"HEAD holds no {folder}/*{'|'.join(suffixes)}: run from src/server of a checkout")
    batch = subprocess.run(["git", "cat-file", "--batch"], cwd=ROOT, check=True, capture_output=True,
                           input="".join(f"{sha}\n" for _, sha in blobs).encode()).stdout
    files, offset = [], 0
    for path, _ in blobs:
        header_end = batch.index(b"\n", offset)
        size = int(batch[offset:header_end].split()[2])
        files.append((path, batch[header_end + 1:header_end + 1 + size]))
        offset = header_end + 1 + size + 1
    return files


def commit_source() -> str:
    return fingerprint.fingerprint(commit_files("daylex_server", (".py",)))


def commit_units() -> dict[str, str]:
    """deploy/'s unit files and drop-ins, as the host's `files` fact names them."""
    return {path: hashlib.sha256(data).hexdigest()
            for path, data in commit_files("deploy", (".service", ".socket", ".timer", ".conf"))}


def host_facts(host: str, port: str) -> dict:
    config = {"package": PACKAGE, "console": CONSOLE, "venvs": [v.path for v in VENVS], "hold": HOLD.as_posix(), "systemd": SYSTEMD.as_posix(),
              "dropin": DROPIN, "port": port}
    program = inspect.getsource(fingerprint) + f"\nCONFIG = {config!r}\n" + HOST
    out = subprocess.run(["ssh", host, "python3", "-"], input=program, capture_output=True, text=True, check=True,
                         timeout=300).stdout
    return json.loads(out)


def report(facts: dict, source: str, units: dict[str, str], held: bool) -> dict[str, list[str]]:
    modules = ROOT.parents[1] / "modules"
    sections = {"source": [] if facts["source"] == source else [f"installed {facts['source']}, commit {source}"]}
    if "health" in facts and facts["health"] != source:
        sections["source"].append(f"running {facts['health']}, commit {source}")
    sections["venvs"] = []
    for v in VENVS:
        local = dict(declared(modules / m) for m in v.modules) | (dict([declared(ROOT)]) if v.server else {})
        lock = (ROOT / "deploy" / v.lock).read_text(encoding="utf-8")
        sections["venvs"] += venv_drift(v, lock, local, facts["venvs"].get(v.path))
    sections["units"] = unit_drift(UNITS, facts["units"], held)
    sections["files"] = file_drift(UNITS, facts["files"], units)
    sections["hold"] = hold_drift(held, facts["hold"], facts["dropins"])
    sections["console"] = [] if facts["console"] else [f"{CONSOLE}: no admin console, /admin answers 500"]
    return sections


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="The installed host against the commit checked out here.")
    parser.add_argument("--host", required=True, help="ssh name of the dedicated host")
    parser.add_argument("--hold", required=True, choices=("held", "released"), help="the production hold expected")
    args = parser.parse_args()
    if dirty := git("status", "--porcelain", "--", ".", "../../modules").strip():
        sys.exit(f"the tree differs from HEAD, commit first:\n{dirty}")
    port = read_env_file(ROOT / "deploy" / "common.env")["API_PORT"]
    sections = report(host_facts(args.host, port), commit_source(), commit_units(), args.hold == "held")
    print(f"commit {git('rev-parse', '--short', 'HEAD').strip()}, host {args.host}, production {args.hold}")
    for section, drift in sections.items():
        print(f"{'ok  ' if not drift else 'FAIL'} {section}" + "".join(f"\n       {line}" for line in drift))
    sys.exit(1 if any(sections.values()) else 0)
