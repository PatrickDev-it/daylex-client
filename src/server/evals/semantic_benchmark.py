"""Measure what the deterministic P0 checker does and does not establish on whole sentences."""

from __future__ import annotations

import json
import statistics
import time
from collections import Counter, defaultdict
from pathlib import Path

from paperagent_server.casefile.provenance import ClaimStatus, page_evidence, validate_claims
from paperagent_server.kit.evidence import Evidence, EvidenceSet, Origin

from .harness import parser
from .semantic_gold import EXAMPLES, Example


def measure(example: Example, *, scope: str = "", original_hashes: dict[str, str] | None = None) -> dict[str, object]:
    case = [s for s in example.sources if s.kind == "case"]
    legal = [s for s in example.sources if s.kind == "legal"]
    precedent = [s for s in example.sources if s.kind == "precedent"]
    sources = EvidenceSet(tuple(Evidence.of(Origin.CASE_DOCUMENT, s.text, document=i + 1, name=s.name, page=s.page,
                                            scope=scope, source_sha256=(original_hashes or {}).get(s.name, ""))
                                for i, s in enumerate(case)) +
                          tuple(Evidence.of(Origin.LEGAL_AUTHORITY, s.text, name=s.name, verified=True, scope=scope)
                                for s in legal))
    numbered = [(i + 1, s.name, s.page, s.text) for i, s in enumerate((*case, *precedent))]
    pages = page_evidence(numbered, precedents={i + 1: s.name for i, s in enumerate((*case, *precedent))
                                                  if s.kind == "precedent"}, scope=scope, source_ids=original_hashes)
    started = time.perf_counter_ns()
    results = validate_claims(example.claim, sources, pages)
    elapsed = (time.perf_counter_ns() - started) / 1e6
    statuses = [r.status for r in results]
    decision = (ClaimStatus.UNSUPPORTED if ClaimStatus.UNSUPPORTED in statuses else
                ClaimStatus.TRACEABLE if statuses and all(s == ClaimStatus.TRACEABLE for s in statuses) else
                ClaimStatus.UNKNOWN)
    return {"key": example.key, "aspect": example.aspect, "gold": example.gold,
            "claim": example.claim, "decision": decision, "sentences": len(results), "ms": round(elapsed, 3),
            "reasons": [r.reason for r in results if r.reason],
            "claim_source_ids": [list(r.source_ids) for r in results],
            "evidence": [e.record() for e in {e.source_id: e for e in (*sources.items, *pages)}.values()]}


def main() -> None:
    options = parser(repeat=False)
    options.add_argument("--output", type=Path)
    args = options.parse_args()
    rows = [measure(e) for e in EXAMPLES]
    matrix: dict[str, Counter[str]] = defaultdict(Counter)
    for row in rows:
        matrix[str(row["gold"])][str(row["decision"])] += 1
    times = sorted(float(r["ms"]) for r in rows)
    summary = {"n": len(rows), "gold": dict(Counter(str(r["gold"]) for r in rows)),
               "matrix": {k: dict(v) for k, v in matrix.items()},
               "false_clear": sum(r["gold"] in ("contradicted", "conflict", "insufficient")
                                  and r["decision"] == ClaimStatus.TRACEABLE for r in rows),
               "false_block": sum(r["gold"] == "entailed" and r["decision"] == ClaimStatus.UNSUPPORTED
                                  for r in rows),
               "split_claims": [r["key"] for r in rows if r["sentences"] != 1],
               "ms_p50": round(statistics.median(times), 3),
               "ms_p95": round(times[int(0.95 * (len(times) - 1))], 3)}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.output:
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2),
                               encoding="utf-8")


if __name__ == "__main__":
    main()
