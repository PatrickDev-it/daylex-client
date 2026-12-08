"""Every area's checks from its own folder (the `check` block of src/<area>/AREA.md) and the modules' (of
modules/README.md), the checks that cross areas, and the tripwire: no live tracked file names a path rfc/048 or
rfc/075 retired, or the PaperAgent name rfc/054 retired, and no file of a reusable package names the product or
imports its code (rfc/061). The modules live on the shelf their links point to (rfc/112): its `vendorable.py` proves
the lock is the shelf's release and the modules its rules 1-3, and exports the pinned sources the host checks.
Exit 1 when anything fails.
usage: python check.py               every check on this computer
       python check.py --host HOST   the tripwire here, the area and cross checks on that host over ssh: the working
                                     tree as it is, untracked files included, in a /tmp folder removed when they end
       python check.py --areas       the area and cross checks only (what the host runs)"""
import argparse
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CROSS = [("server", f'"{sys.executable}" scripts/gen_dart.py --app "{ROOT / "src" / "client" / "app"}" --check')]
RETIRED = re.compile(r"download_site/|docs/(adr|rfc)/|src/modules/|(?i:paper_?agent)")
RECORDS = ("src/reports/", "src/client/", ".sinapsi/", "check.py")
REUSABLE = ("src/client/packages/",)  # the modules are not tracked here: the shelf's rule 3 reads them
PRODUCT = re.compile(r"(?i)daylex|paper_?agent|\bevals\.")
KNOWN = {"src/server/deploy/rename-host.sh": "it undoes the rfc/054 rename of the host; it leaves with its journal on or "
                                             "after 28-11-2026"}
# What the area and cross checks read: the Python areas and the app files gen_dart compares. The modules folder gives
# its README and lock; the modules themselves follow, as the lock pins them (`modules_tar`).
HOST_PATHS = ("check.py", "modules", "src/server", "src/client/app/lib", "src/client/app/test/fixtures",
              "src/client/app/pubspec.yaml")
# The host side: a folder of its own on /tmp (a tmpfs: the disk keeps its backup floor) holding every cache, a venv
# installed as deploy/install.sh installs the agent API (uv as host.env pins it, the lock exported from uv.lock, then
# the composition's modules without resolving again, rfc/076-077) and uv on PATH, the checks at the lowest priority,
# and the folder removed however they end.
ON_HOST = r"""set -euo pipefail
folder=$(mktemp -d /tmp/daylex-check-XXXXXX)
trap 'cd /; rm -rf "$folder"' EXIT
export TMPDIR="$folder/tmp" XDG_CACHE_HOME="$folder/cache" PYTEST_ADDOPTS="--basetemp=$folder/pytest" \
    UV_NO_CONFIG=1 UV_PYTHON_DOWNLOADS=never RUFF_NO_CACHE=true PYTHONDONTWRITEBYTECODE=1
mkdir -p "$TMPDIR" "$XDG_CACHE_HOME"
cd "$folder"
tar -x --ignore-zeros  # two archives back to back: the tree, then the modules the lock pins
low="nice -n 19 ionice -c 3"
deploy="$folder/src/server/deploy"
curl -fsSL -o uv.tar.gz "$(sed -n 's/^UV_URL=//p' "$deploy/host.env")"
echo "$(sed -n 's/^UV_SHA256=//p' "$deploy/host.env")  uv.tar.gz" | sha256sum --check --quiet -
mkdir uv && tar -xzf uv.tar.gz --strip-components=1 -C uv
lock="$deploy/requirements.lock"
modules=$(PYTHONPATH="$folder/src/server" python3 -m daylex_server.composition modules api)
$low uv/uv venv --quiet --python "$(command -v python3)" venv
$low uv/uv pip sync --quiet --python venv/bin/python --require-hashes "$lock"
$low uv/uv pip install --quiet --python venv/bin/python --no-deps $(sed "s#^#$folder/modules/#" <<<"$modules")
$low uv/uv pip install --quiet --python venv/bin/python --constraint <(grep -o '^[^ ]*==[^ ]*' "$lock") \
    "pytest>=8" "ruff>=0.16,<0.17" "reportlab>=4"
$low uv/uv pip check --quiet --python venv/bin/python
PATH="$folder/venv/bin:$folder/uv:$PATH" $low python check.py --areas
"""


def run(where: Path, command: str) -> bool:
    print(f"$ ({where.relative_to(ROOT).as_posix() or '.'}) {command}", flush=True)
    return subprocess.run(command, shell=True, cwd=where).returncode == 0


def area_checks() -> list[str]:
    failed = []
    # The modules are not an area (rfc/075): they sit at the root, and their README carries their checks.
    for manifest in [*sorted(ROOT.glob("src/*/AREA.md")), ROOT / "modules" / "README.md"]:
        block = re.search(r"```check\n(.*?)```", manifest.read_text(encoding="utf-8"), re.S)
        for command in block.group(1).splitlines() if block else []:
            if command.strip() and not run(manifest.parent, command.strip()):
                failed.append(f"{manifest.parent.name}: {command.strip()}")
    for area, command in CROSS:
        if not run(ROOT / "src" / area, command):
            failed.append(f"{area}: {command}")
    return failed


def snapshot() -> str:
    """The working tree's HOST_PATHS as a git tree, untracked files included and ignored ones not, through an index of
    its own: the repository's index, refs and stash are not touched."""
    git_path = subprocess.run(["git", "rev-parse", "--git-path", "check-snapshot-index"], cwd=ROOT, capture_output=True,
                              text=True, check=True).stdout.strip()
    index = ROOT / git_path
    env = {**os.environ, "GIT_INDEX_FILE": str(index)}
    try:
        subprocess.run(["git", "add", "--all", "--", *HOST_PATHS], cwd=ROOT, env=env, check=True)
        return subprocess.run(["git", "write-tree"], cwd=ROOT, env=env, capture_output=True, text=True,
                              check=True).stdout.strip()
    finally:
        index.unlink(missing_ok=True)


def vendorable(*args: str, **kwargs) -> subprocess.CompletedProcess:
    """The shelf's `vendorable.py`, found through the links of the modules the lock pins (rfc/112)."""
    pins = json.loads((ROOT / "modules" / "lock.json").read_text(encoding="utf-8"))
    shelves = {(ROOT / "modules" / module).resolve().parent for module in pins}
    script = next(iter(shelves)) / "vendorable.py"
    if len(shelves) != 1 or not script.is_file():
        sys.exit("modules/: the links do not lead to one shelf; run python -I <shelf>/vendorable.py link .")
    return subprocess.run([sys.executable, "-I", str(script), *args], **kwargs)


def module_checks() -> list[str]:
    """Here, before anything runs elsewhere: the links lead to the release the lock pins, and the modules keep the
    shelf's rules 1-3 (rule 4 runs on the host, with the area checks)."""
    pins = json.loads((ROOT / "modules" / "lock.json").read_text(encoding="utf-8"))
    print("$ vendorable.py link, check --quick", flush=True)
    failed = [] if vendorable("link", str(ROOT)).returncode == 0 else ["modules: the lock is not the shelf's release"]
    failed += [] if vendorable("check", "--quick", *pins).returncode == 0 else ["modules: the shelf's rules 1-3"]
    return failed


def host_checks(host: str) -> list[str]:
    tree = snapshot()
    modules = vendorable("export", str(ROOT), stdout=subprocess.PIPE)
    if modules.returncode:
        return ["modules: the shelf holds no source the lock pins"]
    print(f"$ ssh {host}: area and cross checks of tree {tree[:12]} and the pinned modules", flush=True)
    with subprocess.Popen(["ssh", "-o", "BatchMode=yes", host, "bash -c " + shlex.quote(ON_HOST)],
                          stdin=subprocess.PIPE) as done:
        archived = subprocess.run(["git", "archive", tree], cwd=ROOT, stdout=done.stdin).returncode == 0
        done.stdin.write(modules.stdout)
        done.stdin.close()
    return [] if archived and done.returncode == 0 else [f"{host}: area and cross checks"]


def tripwire() -> list[str]:
    files = subprocess.run(["git", "ls-files", "-z"], cwd=ROOT, capture_output=True, check=True).stdout.decode()
    found = []
    for name in filter(None, files.split("\0")):
        reusable = name.startswith(REUSABLE)
        if (name.startswith(RECORDS) and not reusable) or name in KNOWN:
            continue
        try:
            text = (ROOT / name).read_text(encoding="utf-8")
        except (UnicodeDecodeError, FileNotFoundError):
            continue
        found += [f"{name}:{n}: {line.strip()[:120]}" for n, line in enumerate(text.splitlines(), 1)
                  if RETIRED.search(line) or (reusable and PRODUCT.search(line))]
    print(f"tripwire: {len(found)} live lines name a retired path or, in a reusable module, the product"
          + "".join(f"\n  known: {k} ({v})" for k, v in KNOWN.items()))
    return found


def main() -> None:
    parser = argparse.ArgumentParser(description="Every area's checks, the cross checks and the tripwire.")
    where = parser.add_mutually_exclusive_group()
    where.add_argument("--host", help="ssh name of the host that runs the area and cross checks")
    where.add_argument("--areas", action="store_true", help="the area and cross checks only")
    args = parser.parse_args()
    failed = [] if args.areas else module_checks()
    failed += host_checks(args.host) if args.host else area_checks()
    stale = [] if args.areas else tripwire()
    for line in failed + stale:
        print("FAIL", line)
    sys.exit(1 if failed or stale else 0)


if __name__ == "__main__":
    main()
