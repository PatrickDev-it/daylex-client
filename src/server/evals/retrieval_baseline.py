"""Source-aware lexical component baseline against unchanged external Caucus Bench labels.

This measures Library.search_articles, NOT the composed agent retrieval or answer correctness.
Unsupported sources remain in the all-case denominator; availability is reported separately.
"""
from __future__ import annotations

import hashlib
import json
import math
import statistics
import time
from pathlib import Path

from paperagent_server.legal.catalog import ACQUISITIONS, num_key
from paperagent_server.legal.library import Library

from .harness import parser
from .multiarea_benchmark import quantiles, runtime_manifest

FIXTURES = Path(__file__).with_name("fixtures") / "caucus-v2.3"
# Translation of external identifiers, not hints injected into a search query.
ACT_NAMES = {
    "cc": "c.c.", "cp": "c.p.", "cpp": "c.p.p.", "cpc": "c.p.c.", "cost": "Cost.", "cds": "c.d.s.",
    "cdc": "cod. consumo", "ccii": "CCII", "ccp": "cod. contratti pubblici", "cad": "CAD",
    "cts": "cod. terzo settore", "tus": "D.P.R. 309/1990", "tui": "D.Lgs. 286/1998", "tue": "D.P.R. 380/2001",
    "tusl": "D.Lgs. 81/2008", "tub": "D.Lgs. 385/1993", "tuf": "D.Lgs. 58/1998", "tuir": "D.P.R. 917/1986",
    "cpriv": "cod. privacy", "l241": "L. 241/1990", "stat": "L. 300/1970", "l689": "L. 689/1981",
    "lpf": "L. 247/2012", **{act.external_id: act.key for act in ACQUISITIONS if act.external_id},
    "dlgs231": "D.Lgs. 231/2001", "dlgs33": "D.Lgs. 33/2013", "tua": "cod. ambiente",
    "cpa": "c.p.a.", "cnav": "cod. nav.",
}


def ranking_metrics(expected: set[tuple[str, str]], found: list[tuple[str, str]], k: int) -> dict:
    seen = set()
    ranks = []
    for rank, item in enumerate(found[:k], 1):
        if item in expected and item not in seen:
            ranks.append(rank)
            seen.add(item)
    ideal = sum(1 / math.log2(i + 1) for i in range(1, min(len(expected), k) + 1))
    return {"recall": len(seen) / len(expected) if expected else None,
            "mrr": 1 / ranks[0] if ranks else 0,
            "ndcg": sum(1 / math.log2(i + 1) for i in ranks) / ideal if ideal else 0}


def evaluate(library: Library, case: dict, k: int) -> dict:
    expected = set()
    availability = []
    for reference in case.get("must_retrieve", []):
        alias = reference["source"]
        if alias not in ACT_NAMES:
            raise ValueError(f"unmapped external identifier: {alias}")
        act = ACT_NAMES[alias]
        citation = library.citations(f"art. {reference['num']} {act}") if act else []
        key = citation[0].act if citation else act
        num = num_key(reference["num"])
        expected.add((key or f"unmapped:{alias}", num))
        available = bool(key and library.article(key, num))
        reason = ("present" if available else "no_adapter" if not key else
                  "article_absent" if library.has_act(key) else "source_absent")
        availability.append({"external_source": alias, "act": key, "article": num,
                             "available": available, "reason": reason})
    started = time.perf_counter()
    found = library.search_articles(case["question"], limit=k)
    ms = 1000 * (time.perf_counter() - started)
    pairs = [(a.act, num_key(a.num)) for a in found]
    return {"id": case["id"], "category": case["category"], "question": case["question"],
            "expected": sorted(expected), "availability": availability, "found": pairs,
            "all_targets_available": all(r["available"] for r in availability),
            **ranking_metrics(expected, pairs, k), "ms": ms}


def summarize(rows: list[dict]) -> dict:
    return {"n": len(rows), **{key: statistics.mean(r[key] for r in rows) if rows else None
                               for key in ("recall", "mrr", "ndcg")},
            "all_targets_available": sum(r["all_targets_available"] for r in rows),
            "zero_recall": sum(r["recall"] == 0 for r in rows), "search_ms": quantiles([r["ms"] for r in rows])}


def main() -> None:
    options = parser(repeat=False)
    options.add_argument("--db", required=True, type=Path)
    options.add_argument("--output", required=True, type=Path)
    options.add_argument("--k", type=int, default=8)
    args = options.parse_args()
    if args.k < 1:
        options.error("k must be positive")
    data_path = FIXTURES / "gold_cases.json"
    raw = data_path.read_bytes()
    corpus = json.loads(raw)
    library = Library(args.db)
    with args.db.open("rb") as stream:
        db_sha = hashlib.file_digest(stream, "sha256").hexdigest()
    selected = [case for case in corpus["cases"] if case.get("must_retrieve")]
    rows = [evaluate(library, case, args.k) for case in selected]
    with args.db.open("rb") as stream:
        unchanged = db_sha == hashlib.file_digest(stream, "sha256").hexdigest()
    report = {"component": "Library.search_articles", "end_to_end_rag": False, "legal_qualification": False,
              "runtime": runtime_manifest(),
              "dataset": json.loads((FIXTURES / "provenance.json").read_text()),
              "dataset_sha256": hashlib.sha256(raw).hexdigest(), "db_sha256": db_sha, "db_unchanged": unchanged,
              "code_sha256": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), "library_meta": library.stats(),
              "k": args.k, "cases_in_external_set": len(corpus["cases"]), "skipped_no_retrieval_target":
              [c["id"] for c in corpus["cases"] if not c.get("must_retrieve")],
              "summary_all": summarize(rows),
              "summary_available_targets": summarize([r for r in rows if r["all_targets_available"]]),
              "categories": {category: summarize([r for r in rows if r["category"] == category])
                             for category in sorted({r["category"] for r in rows})}, "rows": rows}
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("summary_all", "summary_available_targets", "db_unchanged")}, indent=2))
    if not unchanged:
        raise SystemExit("corpus changed during measurement")


if __name__ == "__main__":
    main()
