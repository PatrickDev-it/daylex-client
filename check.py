"""Every area's checks from its own folder (the `check` block of src/<area>/AREA.md), the checks that cross areas, and
the tripwire: no live tracked file names a path rfc/048 retired, or the PaperAgent name rfc/054 retired, and no file
of a reusable module names the product or imports its code (rfc/061). Exit 1 when anything fails.
usage: python check.py"""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
CROSS = [("server", f'"{sys.executable}" scripts/gen_dart.py --app "{ROOT / "src" / "client" / "app"}" --check')]
RETIRED = re.compile(r"download_site/|docs/(adr|rfc)/|(?i:paper_?agent)")
RECORDS = ("src/reports/", "src/client/", ".sinapsi/", "check.py")
REUSABLE = ("src/modules/", "src/client/packages/")
PRODUCT = re.compile(r"(?i)daylex|paper_?agent|\bevals\.")
KNOWN = {"src/server/deploy/rename-host.sh": "it undoes the rfc/054 rename of the host; it leaves with its journal on or "
                                             "after 28-11-2026"}


def run(where: Path, command: str) -> bool:
    print(f"$ ({where.relative_to(ROOT).as_posix() or '.'}) {command}", flush=True)
    return subprocess.run(command, shell=True, cwd=where).returncode == 0


def area_checks() -> list[str]:
    failed = []
    for manifest in sorted(ROOT.glob("src/*/AREA.md")):
        block = re.search(r"```check\n(.*?)```", manifest.read_text(encoding="utf-8"), re.S)
        for command in block.group(1).splitlines() if block else []:
            if command.strip() and not run(manifest.parent, command.strip()):
                failed.append(f"{manifest.parent.name}: {command.strip()}")
    for area, command in CROSS:
        if not run(ROOT / "src" / area, command):
            failed.append(f"{area}: {command}")
    return failed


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
    failed = area_checks()
    stale = tripwire()
    for line in failed + stale:
        print("FAIL", line)
    sys.exit(1 if failed or stale else 0)


if __name__ == "__main__":
    main()
