"""Recompute three intervention policies from fixed offline model observations."""
from __future__ import annotations

import argparse
import json
import math
import statistics
from collections import Counter
from pathlib import Path


def compare(data: dict) -> dict:
    policies = {}
    for mode in ("current", "conservative", "selective"):
        source_mode = "current" if mode == "conservative" else mode
        rows = [dict(row) for row in data["rows"] if row["mode"] == source_mode]
        if mode == "conservative":
            for row in rows:
                row["action"] = (
                    "local_review" if row["label"] == "contradicted" and row["quoteValid"]
                    else "keep" if row["label"] == "entailed" else "abstain"
                )
        reviews = [row for row in rows if row["action"] == "local_review"]
        times = sorted(row["seconds"] for row in rows)
        stats = {
            "observations": len(rows), "reviews": len(reviews),
            "trueReviews": sum(row["expectedAction"] == "local_review" for row in reviews),
            "falseReviews": sum(row["expectedAction"] != "local_review" for row in reviews),
            "missed": sum(row["expectedAction"] == "local_review" and row["action"] != "local_review"
                          for row in rows),
            "abstain": sum(row["action"] == "abstain" for row in rows),
            "hypothesisInterventions": sum(row["action"] == "local_review" and
                                           row["key"] in {"hypothesis", "collect-proof"} for row in rows),
            "labels": dict(Counter(row["label"] for row in rows)),
            "latencyP50": statistics.median(times) if times else None,
            "latencyP95": times[math.ceil(.95 * len(times)) - 1] if times else None,
            "unstableLabels": [], "unstableActions": [], "orderChanges": 0, "repeatChanges": 0,
            "byCase": {},
        }
        for key in sorted({row["key"] for row in rows}):
            own = [row for row in rows if row["key"] == key]
            stats["byCase"][key] = {
                "labels": dict(Counter(row["label"] for row in own)),
                "actions": dict(Counter(row["action"] for row in own)),
                "quoteValid": sum(row["quoteValid"] for row in own),
            }
            if len({row["label"] for row in own}) > 1:
                stats["unstableLabels"].append(key)
            if len({row["action"] for row in own}) > 1:
                stats["unstableActions"].append(key)
            for dimension, metric in (("repeat", "orderChanges"), ("reverse", "repeatChanges")):
                for value in (0, 1):
                    pair = [row for row in own if row[dimension] == value]
                    stats[metric] += len({(row["label"], row["action"]) for row in pair}) > 1
        policies[mode] = stats
    return {**data, "policies": policies}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=Path("evals/out/semantic-selective-probe.json"))
    parser.add_argument("--output", type=Path, default=Path("evals/out/semantic-three-policies.json"))
    args = parser.parse_args()
    report = compare(json.loads(args.input.read_text(encoding="utf-8")))
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({name: {key: value for key, value in stats.items() if key != "byCase"}
                      for name, stats in report["policies"].items()}, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
