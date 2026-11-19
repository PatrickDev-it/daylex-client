"""Where real lawyers' runs spend the model, per phase: calls, tokens, seconds and shares, from the run log.

Read-only, numbers only (the run log holds no text). Only sessions "u_" (a lawyer's), unless --all.
usage: python scripts/phase_report.py runs.jsonl [--since 2026-11-16] [--all]
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paperagent_server.agent.runstate import CALL_NUMBERS
from paperagent_server.goals import outcome_counts, phase_table, rows


def report(runs: list[dict]) -> str:
    """The table: one line per phase, its share of the written tokens, of the reading and writing time. The numbers are
    paperagent_server.goals', the ones the admin console shows."""
    lines = [f"runs {len(runs)}, with per-call phases {sum(1 for r in runs if r.get('calls'))}",
             f"{'phase':18s} {'calls':>5s} {'capped':>6s} {'failed':>6s} " + " ".join(f"{k:>9s}" for k in CALL_NUMBERS)
             + f" {'gen%':>6s} {'read%':>6s} {'write%':>6s}"]
    for row in phase_table(runs):
        lines.append(f"{row['phase']:18s} {row['calls']:5d} {row['capped']:6d} {row['failed']:6d} "
                     + " ".join(f"{row[k]:9d}" for k in CALL_NUMBERS)
                     + f" {row['genPercent']:6.1f} {row['readPercent']:6.1f} {row['writePercent']:6.1f}")
    lines.append("outcomes " + ", ".join(f"{k} {v}" for k, v in outcome_counts(runs).items()))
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
