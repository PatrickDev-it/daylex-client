"""Reproducible, equally weighted qualification; unsupported coverage prevents promotion."""
from __future__ import annotations

import hashlib
import json
import math
import platform
import statistics
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from .harness import parser
from .legal_domains import DOMAINS
from .multiarea_corpus import OPERATORS, cases, manifest
from .semantic_benchmark import measure


def quantiles(values: list[float]) -> dict:
    """Nearest-rank p95, defined even for a single observation; never hide the sample size."""
    ordered = sorted(values)
    return {"n": len(ordered), "p50": statistics.median(ordered) if ordered else None,
            "p95": ordered[math.ceil(.95 * len(ordered)) - 1] if ordered else None}


def metrics(rows: list[dict]) -> dict:
    structural = [r for r in rows if r["layer"] == "structural"]
    semantic = [r for r in rows if r["layer"] == "semantic"]
    negative = [r for r in semantic if r["gold"] != "entailed"]
    positive = [r for r in rows if r["gold"] == "entailed"]
    matrix = {}
    for label in sorted({r["gold"] for r in rows}):
        matrix[label] = dict(Counter(r["decision"] for r in rows if r["gold"] == label))
    matches = sum(r["decision"] == r["expected_check"] for r in structural)
    unsafe = sum(r["decision"] == "traceable" for r in negative)
    return {"n": len(rows), "families": len({r["family"] for r in rows}), "matrix": matrix,
            "structural_correct": matches, "structural_n": len(structural),
            "structural_accuracy": matches / len(structural) if structural else None,
            "semantic_negative_n": len(negative), "unsafe_if_traceable_meant_entailed": unsafe,
            "semantic_false_clear_rate": unsafe / len(negative) if negative else None,
            "false_block": sum(r["decision"] == "unsupported" for r in positive), "positive_n": len(positive),
            "unknown": sum(r["decision"] == "unknown" for r in rows),
            "checker_ms": quantiles([r["ms"] for r in rows])}


def qualification(rows: list[dict]) -> dict:
    groups = []
    for d in DOMAINS:
        selected_rows = [r for r in rows if (r["axis"], r["domain"]) == (d.axis, d.key)]
        group = metrics(selected_rows)
        reasons = []
        if Counter(r["aspect"] for r in selected_rows) != Counter({op: len(d.scenarios) for op in OPERATORS}):
            reasons.append("incomplete_operator_coverage")
        if group["families"] < len(d.scenarios):
            reasons.append("missing_source_family")
        if not group["structural_n"] or group["structural_correct"] != group["structural_n"]:
            reasons.append("structural_verifier_not_qualified")
        if not group["semantic_negative_n"] or group["unsafe_if_traceable_meant_entailed"]:
            reasons.append("traceability_does_not_establish_entailment")
        reasons.extend(("no_expert_reviewed_legal_tasks", "no_blind_holdout"))
        groups.append({"axis": d.axis, "domain": d.key, "label": d.label, **group,
                       "qualified_for_legal_use": False, "reasons": reasons})
    axes = {}
    for axis in ("area", "sector"):
        selected = [g for g in groups if g["axis"] == axis]
        scores = [g["structural_accuracy"] for g in selected]
        axes[axis] = {"domains": len(selected), "complete": all(s is not None for s in scores),
                      "macro_structural_accuracy": statistics.mean(scores) if all(s is not None for s in scores) else None,
                      "worst_structural_accuracy": min(scores) if all(s is not None for s in scores) else None}
    return {"qualified_for_legal_use": False, "axes": axes, "domains": groups,
            "interpretation": "TRACEABLE checks locators/values, not semantic truth. Synthetic variants are correlated."}


def runtime_manifest() -> dict:
    from paperagent_server.app import SOURCE_SHA
    root = Path(__file__).parents[1]
    files = [*sorted((root / "paperagent_server").rglob("*.py")),
             *(Path(__file__).with_name(name) for name in (
                 "legal_domains.py", "multiarea_corpus.py", "semantic_benchmark.py", "semantic_gold.py",
                 "multiarea_benchmark.py", "multiarea_live.py"))]
    return {"at_utc": datetime.now(UTC).isoformat(), "python": platform.python_version(),
            "platform": platform.platform(), "api_source": SOURCE_SHA,
            "file_sha256": {str(f.relative_to(root)): hashlib.sha256(f.read_bytes()).hexdigest() for f in files}}


def main() -> None:
    options = parser(repeat=False)
    options.add_argument("--output", type=Path, required=True)
    options.add_argument("--require-qualified", action="store_true", help="Nonzero unless all legal gates pass")
    args = options.parse_args()
    dataset = cases()
    dataset_manifest = manifest(dataset)
    rows = []
    for case in dataset:
        row = measure(case.example, scope=case.family, original_hashes=case.record()["sources_sha256"])
        rows.append({**row, "domain": case.domain, "axis": case.axis, "family": case.family,
                     "split": case.split, "layer": case.layer, "expected_check": case.expected_check})
    report = {"runtime": runtime_manifest(), "dataset": {k: v for k, v in dataset_manifest.items() if k != "rows"},
              "summary": metrics(rows), "qualification": qualification(rows), "rows": rows}
    args.output.mkdir(parents=True, exist_ok=True)
    (args.output / "manifest.json").write_text(json.dumps(dataset_manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    (args.output / "offline.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"summary": report["summary"], "axes": report["qualification"]["axes"],
                      "qualified_for_legal_use": False}, ensure_ascii=False, indent=2))
    if args.require_qualified and not report["qualification"]["qualified_for_legal_use"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
