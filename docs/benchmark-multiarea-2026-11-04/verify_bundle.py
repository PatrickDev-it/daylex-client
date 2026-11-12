"""Verify artifact integrity separately from the explicitly failed legal qualification."""
import hashlib
import json
import tarfile
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


def read(name):
    return json.loads((HERE / name).read_text(encoding="utf-8"))


after = read("source-after.json")
checks = {"source_hashes": all(hashlib.sha256((ROOT / file).read_bytes()).hexdigest() == digest
                               for file, digest in after.items())}
live = read("source-live-final.json")
checks["deployed_hashes"] = live["all_hashes_match"]
checks["healthy_idle"] = (live["health"]["ok"] and live["health"]["source"] == "5a5c09213bb3"
                          and all(live["health"][k] == 0 for k in ("activeRuns", "queued", "generating")))
tests = ET.parse(HERE / "tests-after.xml").getroot().findall(".//testsuite")
total = sum(int(t.attrib["tests"]) for t in tests)
checks["tests"] = total == 569 and all(int(t.attrib[k]) == 0 for t in tests for k in ("failures", "errors"))
checks["ruff"] = "All checks passed!" in (HERE / "ruff-after.txt").read_text()
manifest = read("manifest.json")
digest = hashlib.sha256(json.dumps(manifest["rows"], ensure_ascii=False, sort_keys=True,
                                   separators=(",", ":")).encode("utf-8")).hexdigest()
checks["corpus_hash"] = digest == manifest["sha256"]
offline = read("offline.json")
checks["offline_source_links"] = all(set(i for group in r["claim_source_ids"] for i in group)
                                     <= {e["source_id"] for e in r["evidence"]} for r in offline["rows"])
baseline = read("live.json")
checks["same_dataset_live"] = baseline["dataset_sha256"] == manifest["sha256"]
with tarfile.open(HERE / "runner-final.tar.gz") as frozen:
    checks["frozen_runner_hashes"] = all(
        hashlib.sha256(frozen.extractfile(name).read()).hexdigest() == sha
        for name, sha in baseline["runtime"]["file_sha256"].items())
rows = [json.loads(line) for line in (HERE / "live-rows.jsonl").read_text(encoding="utf-8").splitlines()]
checks["live_coverage"] = (len(rows) == 864 and Counter(r["concurrency"] for r in rows) == {1: 288, 2: 288, 4: 288}
                           and len({r["key"] for r in rows}) == 288
                           and all(n == 6 for n in Counter((r["concurrency"], r["axis"], r["domain"]) for r in rows).values()))
host, local = read("retrieval-host.json"), read("retrieval-local.json")
checks["same_retrieval_corpus"] = host["db_sha256"] == local["db_sha256"] and host["db_unchanged"]
checks["same_retrieval_results"] = [(r["id"], r["found"]) for r in host["rows"]] == [
    (r["id"], r["found"]) for r in local["rows"]]
fixture = ROOT / "paper_agent_server/evals/fixtures/caucus-v2.3"
raw = (fixture / "gold_cases.json").read_bytes()
checks["external_fixture_unmodified"] = hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\0" + raw).hexdigest() == \
    json.loads((fixture / "provenance.json").read_text())["git_blob_sha"]
checks["operational_smoke"] = read("live-regressions.json")["passed"]
result = {"engineering_checks_passed": all(checks.values()), "checks": checks, "tests": total,
          "legal_qualification": False, "semantic_verifier_qualified": False,
          "overload_http_429": sum(r.get("status_code") == 429 for r in rows),
          "scope": "Artifact/engineering integrity is not legal competence or acceptable production load performance."}
(HERE / "verification.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
print(json.dumps(result, indent=2))
if not all(checks.values()):
    raise SystemExit(1)
