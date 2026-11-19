"""Recompute additional diagnostics from immutable observations; never relax the scoring rule."""
import hashlib
import json
import statistics
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
sys.path.insert(0, str(ROOT / "paper_agent_server"))
from evals.multiarea_live import summarize

raw = (HERE / "live-rows.jsonl").read_bytes()
rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
original = json.loads((HERE / "live.json").read_text(encoding="utf-8"))
report = {"raw_sha256": hashlib.sha256(raw).hexdigest(),
          "scorer_sha256": hashlib.sha256((ROOT / "paper_agent_server/evals/multiarea_live.py").read_bytes()).hexdigest(),
          "same_scoring_rule": "exact A/B/C; completion without errors or tools", "batches": []}
for batch in original["batches"]:
    selected = [r for r in rows if r["concurrency"] == batch["concurrency"]]
    result = summarize(selected, batch["wall_seconds"])
    result["concurrency"] = batch["concurrency"]
    result["regime"] = "overload_single_credential" if batch["concurrency"] > 3 else "within_holder_limit"
    result["axes"] = {}
    for axis in ("area", "sector"):
        groups = [g for g in result["domains"] if g["axis"] == axis]
        scores = [g["accuracy"] for g in groups]
        result["axes"][axis] = {"macro_task_success": statistics.mean(scores), "worst_task_success": min(scores),
                                "domains": len(groups)}
    report["batches"].append(result)
report["wrong_label_rows"] = [r for r in rows if r["label"] is not None and not r["correct"]]
report["overload_rejections"] = sum(r.get("status_code") == 429 for r in rows)
report["quality_not_qualified"] = True
(HERE / "live-analysis.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps([{k: r[k] for k in ("concurrency", "n", "correct", "completed", "format_violations_completed",
                  "wrong_labels", "latency_seconds_completed", "axes")} for r in report["batches"]], indent=2))
