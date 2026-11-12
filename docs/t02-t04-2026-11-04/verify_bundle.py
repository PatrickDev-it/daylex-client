"""Verify recorded engineering evidence without claiming legal qualification."""
import hashlib
import json
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def main():
    for name, expected in read("artifact-sha256.json").items():
        with (ROOT / name).open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == expected, name
    suite = ET.parse(ROOT / "tests-final.xml").getroot().find("testsuite")
    assert int(suite.get("tests")) == 593
    assert int(suite.get("errors")) == int(suite.get("failures")) == 0
    live = read("production-final.json")
    assert live["health"]["ok"] and live["all_source_files_match"]
    assert live["files"] == read("source-after.json")
    assert live["jobs_unchanged"] and live["idempotent_publish"]["changed"] is False
    before, local, host = (read(name) for name in
                           ("retrieval-before.json", "retrieval-release.json", "retrieval-host.json"))
    assert before["dataset_sha256"] == local["dataset_sha256"] == host["dataset_sha256"]
    assert local["db_sha256"] == host["db_sha256"] == live["idempotent_publish"]["sha256"]
    assert local["db_unchanged"] and host["db_unchanged"]
    assert [(r["id"], r["question"]) for r in before["rows"]] == [
        (r["id"], r["question"]) for r in local["rows"]]
    assert [(r["id"], r["found"], r["recall"]) for r in local["rows"]] == [
        (r["id"], r["found"], r["recall"]) for r in host["rows"]]
    assert local["summary_all"]["all_targets_available"] == 132
    coverage = read("coverage-release.json")
    assert len(coverage["jobs"]) == 11 and all(j["status"] == "ready" for j in coverage["jobs"])
    assert not coverage["uncovered_catalogue"]
    assert coverage["universal_coverage"] is None and not coverage["legal_qualification"]
    print(json.dumps({"engineering_checks_passed": True, "legal_qualification": False,
                      "tests": 593, "ready_jobs": 11, "corpus_counts": coverage["counts"],
                      "recall_before": before["summary_all"]["recall"],
                      "recall_after": local["summary_all"]["recall"]}, indent=2))


if __name__ == "__main__":
    main()
