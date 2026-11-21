"""The goals (rfc/046 E1): are the lawyers' runs finishing, how soon do they show text, how long do they take, and where do
the tokens go. Read off the run log (one line per run, numbers only: RunMetrics.entry is its whitelist) for the last 24 hours and
the last 7 days, for the admin console (operations_api: GET /v1/admin/goals) and for scripts/phase_report.py, which prints
the same table. Only a lawyer's runs: sessions "u_", not the benches and the evals that write to the same log.
"""

from __future__ import annotations

import json
import math
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from .agent.runstate import CALL_NUMBERS, Outcome, phase_totals

WINDOWS = {"24h": timedelta(hours=24), "7d": timedelta(days=7)}
LAWYER_SESSIONS = "u_"


def rows(path: Path, since: str, everyone: bool) -> list[dict]:
    """The log's runs from `since` (an ISO time: the log's own ts, which sort as text) on; a lawyer's only, unless
    `everyone`. A line that is not a run (half written, damaged) is skipped."""
    out = []
    with path.open(encoding="utf-8", errors="replace") as handle:
        for line in handle:
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if not isinstance(row, dict):
                continue
            if (everyone or str(row.get("session", "")).startswith(LAWYER_SESSIONS)) and str(row.get("ts", "")) >= since:
                out.append(row)
    return out


def percentile(values: Sequence[float], percent: int) -> float | None:
    """The nearest-rank percentile (the smallest value that `percent` of them are at or under); None without values."""
    if not values:
        return None
    ordered = sorted(values)
    return ordered[max(math.ceil(percent / 100 * len(ordered)), 1) - 1]


def spread(values: Sequence[float]) -> dict[str, Any]:
    return {"n": len(values), "p50": percentile(values, 50), "p90": percentile(values, 90)}


def phase_table(runs: list[dict]) -> list[dict[str, Any]]:
    """One row per phase, the longest in the slot first: its calls, those cut at the output limit or failed, the sums of
    CALL_NUMBERS, and its share (percent) of the tokens written (gen), of the reading time (read) and of the writing
    time (write) of every run that logged its calls."""
    totals = phase_totals([call for run in runs for call in run.get("calls") or []])
    gen = sum(t.get("genN", 0) for t in totals.values()) or 1
    read_ms = sum(t.get("promptMs", 0) for t in totals.values()) or 1
    gen_ms = sum(t.get("genMs", 0) for t in totals.values()) or 1
    return [{"phase": phase, "calls": t["calls"], "capped": t.get("capped", 0), "failed": t.get("failed", 0),
             **{key: t.get(key, 0) for key in CALL_NUMBERS},
             "genPercent": round(100 * t.get("genN", 0) / gen, 1), "readPercent": round(100 * t.get("promptMs", 0) / read_ms, 1),
             "writePercent": round(100 * t.get("genMs", 0) / gen_ms, 1)}
            for phase, t in sorted(totals.items(), key=lambda kv: -kv[1].get("wallMs", 0))]


def outcome_counts(runs: list[dict]) -> dict[str, int]:
    """How the runs ended, the most frequent first."""
    counts: dict[str, int] = {}
    for run in runs:
        name = str(run.get("outcome", "?"))
        counts[name] = counts.get(name, 0) + 1
    return dict(sorted(counts.items(), key=lambda kv: -kv[1]))


def summarize(runs: list[dict]) -> dict[str, Any]:
    """The goals over `runs`: how many finished (outcome done) and the seconds to the first text and to the end. Only the
    runs that logged a number have it: `n` says how many."""
    done = sum(1 for run in runs if run.get("outcome") == Outcome.DONE)
    return {"runs": len(runs), "done": done, "donePercent": round(100 * done / len(runs), 1) if runs else None,
            "firstTextS": spread([run["firstTextS"] for run in runs if isinstance(run.get("firstTextS"), (int, float))]),
            "durationS": spread([run["durationS"] for run in runs if isinstance(run.get("durationS"), (int, float))]),
            "outcomes": outcome_counts(runs), "phases": phase_table(runs)}


def report(run_log: str | Path, now: datetime | None = None) -> dict[str, Any]:
    """The goals of every window (WINDOWS) as of `now`; `runLog` says if there was a log to read."""
    now = now or datetime.now(UTC)
    since = {name: (now - length).isoformat(timespec="seconds") for name, length in WINDOWS.items()}
    try:
        runs = rows(Path(run_log), min(since.values()), everyone=False)
        state = "ok"
    except FileNotFoundError:
        runs, state = [], "missing"
    except OSError:
        runs, state = [], "unreadable"
    return {"generatedAt": now.isoformat(timespec="seconds"), "runLog": state,
            "windows": {name: {"since": start, **summarize([run for run in runs if str(run.get("ts", "")) >= start])}
                        for name, start in since.items()}}
