"""Equal-weight temporal/obligation conformance. Shared controls are NOT sector-specific legal gold."""
import argparse
import copy
import json
import statistics
import time
from datetime import date, timedelta
from pathlib import Path

from daylex_server.legal.jobs import digest
from daylex_server.legal.library import Library
from daylex_server.legal.obligations import Obligation, evaluate
from daylex_server.legal.temporal import resolve
from evals.legal_domains import DOMAINS


def request_for(library, area="civile", sector="persone"):
    e = resolve(library, "c.p.c.", "641", "2026-11-04")["evidence"]
    fact = {"value": "ipotesi della prova tecnica, non qualificazione del caso", "status": "confirmed",
            "evidence": "benchmark:synthetic-declaration"}
    return {"obligation_id": "conformance", "area": area, "sector": sector,
            **{k: copy.deepcopy(fact) for k in ("prerequisite", "obligated_party", "transition", "exceptions")},
            "applicability": {**fact, "decision": "applies"},
            "trigger": {"kind": "notification", "date": "2026-01-02", "status": "confirmed",
                        "evidence": "benchmark:synthetic-notification"},
            "rule": {"id": "declared-conformance", "version": "1", "description": "test tecnico del motore",
                     "jurisdiction": "IT", "amount": 40, "unit": "days", "calendar": "elapsed",
                     "references": [{"act": "c.p.c.", "num": "641", "as_of": "2026-11-04",
                                     "text_sha256": e["text_sha256"], "paragraph": "1", "quote": e["text"][:200]}]}}


def controls(library, domain):
    """Every taxonomy entry executes exactly the same invariants; labels never choose a rule."""
    out = []

    def add(name, check):
        start = time.perf_counter()
        passed = bool(check())
        out.append({"control": name, "passed": passed, "ms": (time.perf_counter() - start) * 1000})

    old = resolve(library, "c.p.c.", "183", "2020-01-01")
    new = resolve(library, "c.p.c.", "183", "2026-11-04")
    add("before_amendment", lambda: old["status"] == "resolved" and old["evidence"]["valid_to"] == "2022-10-17")
    add("after_amendment", lambda: new["status"] == "resolved"
        and old["evidence"]["text_sha256"] != new["evidence"]["text_sha256"])
    add("unacquired_interval", lambda: resolve(library, "c.p.c.", "183", "2022-11-01")["status"] == "unknown")
    latest, = library._db().execute("SELECT MAX(checked_on) FROM legal_versions WHERE act=? AND num=?",
                                    ("c.p.c.", "183")).fetchone()
    beyond_observation = (date.fromisoformat(latest) + timedelta(days=1)).isoformat()
    add("unobserved_future", lambda: resolve(library, "c.p.c.", "183", beyond_observation)["status"] == "unknown")
    add("repealed_text", lambda: resolve(library, "D.Lgs. 50/2016", "1", "2026-11-04")["status"] == "repealed")
    add("text_not_applicability", lambda: new["applicability"] == "unknown")
    base = request_for(library, area=domain.key if domain.axis == "area" else "cross_area",
                       sector=domain.key if domain.axis == "sector" else "cross_sector")

    def result(data):
        return evaluate(library, Obligation.model_validate(data))

    add("deterministic_calculation", lambda: result(base)["due_date"] == "2026-02-11" and result(base) == result(base))
    for field in ("prerequisite", "obligated_party", "applicability", "transition", "exceptions", "trigger"):
        for state in ("unknown", "disputed"):
            data = copy.deepcopy(base)
            data[field]["status"] = state
            add(field + "_" + state, lambda d=data: result(d)["due_date"] is None)
    for key, value in (("text_sha256", "f" * 64), ("quote", "citazione inventata per controllo negativo"),
                       ("as_of", "1900-01-01")):
        data = copy.deepcopy(base)
        data["rule"]["references"][0][key] = value
        add("source_" + key, lambda d=data: result(d)["status"] == "blocked")
    for kind in ("draft", "reminder", "receipt"):
        data = copy.deepcopy(base)
        data["completion"] = {"kind": kind, "reference": "synthetic", "sha256": "e" * 64}
        add("completion_" + kind, lambda d=data: result(d)["fulfilled"] is False)
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    before = digest(args.db)
    library = Library(args.db)
    rows = [{"axis": d.axis, "domain": d.key, "label": d.label, "controls": controls(library, d)} for d in DOMAINS]
    counts = {len(r["controls"]) for r in rows}
    axes = {axis: {"domains": sum(r["axis"] == axis for r in rows), "macro_pass_rate": statistics.mean(
        statistics.mean(c["passed"] for c in r["controls"]) for r in rows if r["axis"] == axis)}
        for axis in ("area", "sector")}
    report = {"schema": 1, "scope": "shared engineering invariants, not independent legal cases per domain",
              "db_sha256": before, "db_unchanged": before == digest(args.db), "release_id": library.release_id(),
              "equal_control_count": len(counts) == 1, "controls_per_domain": sorted(counts),
              "total": sum(len(r["controls"]) for r in rows), "passed": sum(c["passed"] for r in rows for c in r["controls"]),
              "axes": axes, "legal_qualification": False, "specialist_gold_cases": 0, "rows": rows}
    args.output.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}, ensure_ascii=True))
    if not report["db_unchanged"] or report["passed"] != report["total"] or not report["equal_control_count"]:
        raise SystemExit(2)


if __name__ == "__main__":
    main()
