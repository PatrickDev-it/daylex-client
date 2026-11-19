"""Read-only, local diagnostic: change only CORE_BONUS in memory, then restore it."""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "paper_agent_server"))
from evals.retrieval_baseline import FIXTURES, evaluate, summarize
from paperagent_server.legal import library

database = ROOT / "paperagent-backup/legal.sqlite"
cases = [c for c in json.loads((FIXTURES / "gold_cases.json").read_text(encoding="utf-8"))["cases"]
         if c.get("must_retrieve")]
original = library.CORE_BONUS
runs = []
try:
    for bonus in (original, 0.0):
        library.CORE_BONUS = bonus
        rows = [evaluate(library.Library(database), case, 8) for case in cases]
        runs.append({"CORE_BONUS": bonus, "summary": summarize(rows), "rows": rows})
finally:
    library.CORE_BONUS = original
before = {r["id"]: r for r in runs[0]["rows"]}
after = {r["id"]: r for r in runs[1]["rows"]}
changed = [{"id": key, "before": before[key]["recall"], "after": after[key]["recall"]}
           for key in before if before[key]["recall"] != after[key]["recall"]]
report = {"scope": "local lexical component only; no production change", "runs": runs,
          "recall_changes": changed}
(Path(__file__).parent / "priority-ablation.json").write_text(json.dumps(report, ensure_ascii=False, indent=2),
                                                            encoding="utf-8")
print(json.dumps({"summaries": [r["summary"] for r in runs], "recall_changes": changed}, indent=2))
