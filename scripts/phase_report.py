"""Where real lawyers' runs spend the model, per phase: calls, tokens, seconds and shares, from the run log.

Read-only, numbers only (the run log holds no text). Only sessions "u_" (a lawyer's), unless --all.
usage: python scripts/phase_report.py runs.jsonl [--since 2026-11-16] [--all]
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paperagent_server.runstate import CALL_NUMBERS, phase_totals


def rows(path: Path, since: str, everyone: bool) -> list[dict]:
    out = []
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if (everyone or str(row.get("session", "")).startswith("u_")) and str(row.get("ts", "")) >= since:
                out.append(row)
    return out


def report(runs: list[dict]) -> str:
    """The table: one line per phase, its share of the written tokens, of the reading and writing time."""
    logged = [r for r in runs if r.get("calls")]
    totals = phase_totals([call for r in logged for call in r["calls"]])
    gen = sum(t.get("genN", 0) for t in totals.values()) or 1
    read_ms = sum(t.get("promptMs", 0) for t in totals.values()) or 1
    gen_ms = sum(t.get("genMs", 0) for t in totals.values()) or 1
    lines = [f"runs {len(runs)}, with per-call phases {len(logged)}",
             f"{'phase':18s} {'calls':>5s} {'capped':>6s} {'failed':>6s} " + " ".join(f"{k:>9s}" for k in CALL_NUMBERS)
             + f" {'gen%':>6s} {'read%':>6s} {'write%':>6s}"]
    for phase, t in sorted(totals.items(), key=lambda kv: -kv[1].get("wallMs", 0)):
        lines.append(f"{phase:18s} {t['calls']:5d} {t.get('capped', 0):6d} {t.get('failed', 0):6d} "
                     + " ".join(f"{t.get(k, 0):9d}" for k in CALL_NUMBERS)
                     + f" {100 * t.get('genN', 0) / gen:6.1f} {100 * t.get('promptMs', 0) / read_ms:6.1f}"
                     f" {100 * t.get('genMs', 0) / gen_ms:6.1f}")
    outcomes: dict[str, int] = {}
    for r in runs:
        outcomes[r.get("outcome", "?")] = outcomes.get(r.get("outcome", "?"), 0) + 1
    lines.append("outcomes " + ", ".join(f"{k} {v}" for k, v in sorted(outcomes.items(), key=lambda kv: -kv[1])))
    return "\n".join(lines)


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("log", type=Path)
    parser.add_argument("--since", default="", help="ISO date or time: runs from then on")
    parser.add_argument("--all", action="store_true", help="every session, benches included")
    args = parser.parse_args()
    print(report(rows(args.log, args.since, args.all)))


if __name__ == "__main__":
    main()
