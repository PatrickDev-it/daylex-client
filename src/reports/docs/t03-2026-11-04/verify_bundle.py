"""Verify recorded T03 engineering evidence; never equate conformance with legal qualification."""
import hashlib
import json
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def read(name):
    return json.loads((ROOT / name).read_text(encoding="utf-8"))


def main():
    hashes = read("artifact-sha256.json")
    for name, expected in hashes.items():
        with (ROOT / name).open("rb") as stream:
            assert hashlib.file_digest(stream, "sha256").hexdigest() == expected, name
    suite = ET.parse(ROOT / "tests-final.xml").getroot().find("testsuite")
    assert int(suite.get("tests")) == 651
    assert int(suite.get("errors")) == int(suite.get("failures")) == 0
    live = read("production-final.json")
    assert live["health"]["ok"] and live["health"]["source"] == "a57bf0bf35a4"
    assert not any(live["health"][k] for k in ("activeRuns", "queued", "generating", "inFlightRequests"))
    assert live["all_source_files_match"] and live["files"] == read("source-after.json")
    assert len(live["files"]) == 73 and live["selected_jobs"] == 23 and live["jobs_unchanged"]
    assert not live["idempotent_publish"]["changed"]
    assert set(live["auth_status"].values()) == {401}
    assert sum(r["successes"] for r in live["loads"]) == 384
    with tarfile.open(ROOT / "deploy-source.tar.gz") as tar:
        for name, sha in live["files"].items():
            assert hashlib.file_digest(tar.extractfile("paperagent_server/" + name), "sha256").hexdigest() == sha
    local, host = read("benchmark-local.json"), read("benchmark-host.json")
    for report in (local, host):
        assert report["total"] == report["passed"] == 1200 and report["controls_per_domain"] == [25]
        assert report["axes"]["area"]["domains"] == 32 and report["axes"]["sector"]["domains"] == 16
        assert report["equal_control_count"] and report["db_unchanged"] and not report["legal_qualification"]
        assert report["db_sha256"] == live["idempotent_publish"]["sha256"]
    before, after = read("retrieval-before.json"), read("retrieval-release.json")
    assert before["dataset_sha256"] == after["dataset_sha256"]
    assert [(r["id"], r["question"], r["found"], r["recall"]) for r in before["rows"]] == [
        (r["id"], r["question"], r["found"], r["recall"]) for r in after["rows"]]
    builder = json.loads(after["library_meta"]["source_records"])["inputs"]["builder"]
    with tarfile.open(ROOT / "build-source.tar.gz") as tar:
        for name, sha in builder.items():
            assert hashlib.file_digest(tar.extractfile("paperagent_server/legal/" + name), "sha256").hexdigest() == sha
    smoke = read("agent-smoke.json")
    assert smoke["public_unauthenticated_status"] == 401
    assert "15 settembre" in smoke["cases"][0]["text"]
    assert "non è verificata" in smoke["cases"][1]["text"]
    assert all(c["events"][-1]["type"] == "done" for c in smoke["cases"])
    assert read("regressions-before.json")["old_2014_deadline"] == "2014-10-10"
    assert read("regressions-after.json")["new_2014_deadline"] == "2014-10-27"
    assert read("regressions-after.json")["judge_override"] == "None"
    print(json.dumps({"engineering_checks_passed": True, "legal_qualification": False,
                      "tests": 651, "equal_weight_controls": 1200, "api_requests": 384,
                      "agent_smoke": "2/2", "artifacts": len(hashes)}, indent=2))


if __name__ == "__main__":
    main()
