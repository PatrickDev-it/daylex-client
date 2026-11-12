"""Batch CLI: plan, resume, validate and atomically publish legal corpus generations."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sqlite3
import time
import uuid
from contextlib import closing
from pathlib import Path

from ..canonical import canonical
from .acquisition import acquire, specification
from .build import build
from .catalog import ACQUISITIONS
from .jobs import Jobs, atomic_write, digest, sync_dir
from .registry import RAW_SOURCES, record
from .verify import verify


def stage(jobs: Jobs, ids: set[str], base: Path, base_raw: Path) -> Path:
    """Build from immutable inputs; failed or unfinished jobs cannot become a partial release."""
    jobs._require_writer()
    if not ids:
        raise ValueError("empty release plan")
    rows = {row["id"]: row for row in jobs.rows()}
    if any(job not in rows or rows[job]["status"] != "ready" for job in ids):
        raise ValueError("release has unfinished jobs")
    baseline = verify(base, base_raw)
    base_sha = digest(base)
    # The first imported snapshot is also a selectable generation, so the first release can roll back.
    imported = jobs.root / "generations" / (baseline["release_id"] or base_sha)
    if not (imported / "legal.sqlite").exists():
        imported_raw = imported / "raw"
        imported_raw.mkdir(parents=True, exist_ok=True)
        for name in baseline["manifest"]:
            destination = imported_raw / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(base_raw / name, destination)
        atomic_write(imported / "legal.sqlite", base.read_bytes())
    verify(imported / "legal.sqlite", imported / "raw")
    checkpoints = [dict(row) for row in jobs.db.execute("SELECT * FROM checkpoints ORDER BY job,name")
                   if row["job"] in ids]
    identity = {"base_sha256": base_sha, "jobs": sorted(ids),
                "checkpoints": [(r["job"], r["name"], r["sha256"]) for r in checkpoints], "schema": 1,
                "builder": {name: digest(Path(__file__).with_name(name)) for name in
                            ("build.py", "catalog.py", "registry.py", "pipeline.py", "verify.py", "temporal.py")}}
    release = hashlib.sha256(canonical(identity)).hexdigest()
    directory = jobs.root / "generations" / release
    out = directory / "legal.sqlite"
    raw = directory / "raw"
    if out.exists():
        verify(out, raw)
        return out
    raw.mkdir(parents=True, exist_ok=True)
    resources = dict((baseline.get("source_records") or {}).get("resources", {}))
    for name in resources:
        destination = raw / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(base_raw / name, destination)
    # Import verified previous raw bytes, without inventing acquisition timestamps or endpoint receipts.
    for name, source in RAW_SOURCES.items():
        shutil.copyfile(base_raw / name, raw / name)
        resources.setdefault(name, {"source": source, "sha256": digest(raw / name), "role": "legacy_snapshot",
                                    "retrieved_at": None, "base_built_at": baseline["built_at"],
                                    "temporal_coverage": "legacy_snapshot_not_multiversion"})
    extensions = {}
    history = json.loads((base_raw / "temporal.json").read_text(encoding="utf-8")) \
        if (base_raw / "temporal.json").exists() else []
    if (base_raw / "extensions.json").exists():
        extensions.update({a["key"]: (a, articles) for a, articles in
                           json.loads((base_raw / "extensions.json").read_text())})
    for job in sorted(ids):
        parsed = jobs.get(job, "parsed")
        if parsed is None:
            raise ValueError("ready job without parsed checkpoint")
        result = json.loads(parsed[0])
        extensions.update({a["key"]: (a, articles) for a, articles in result["acts"]})
        history.extend(result.get("versions", []))
    for item in checkpoints:
        cached = jobs.get(item["job"], item["name"])  # verifies the immutable object's hash
        name = f"responses/{item['job']}-{item['name']}.bin"
        atomic_write(raw / name, cached[0])
        resources[name] = {**cached[1], "sha256": item["sha256"], "job": item["job"],
                           "role": "derived" if item["name"] == "parsed" else
                           "document" if item["name"] == "archive" or item["name"].startswith("item-")
                           else "metadata"}
    atomic_write(raw / "extensions.json", canonical(list(extensions.values())))
    resources["extensions.json"] = {"role": "derived", "sha256": digest(raw / "extensions.json")}
    history = [json.loads(value) for value in sorted({canonical(r) for r in history})]
    atomic_write(raw / "temporal.json", canonical(history))
    resources["temporal.json"] = {"role": "derived", "sha256": digest(raw / "temporal.json")}
    sources = {"schema": 1, "release_id": release, "inputs": identity, "resources": resources,
               "registry": record(), "jobs": [{"id": job, "spec": json.loads(rows[job]["spec"]),
                                                **json.loads(rows[job]["result"])} for job in sorted(ids)]}
    atomic_write(raw / "sources.json", canonical(sources))
    build(raw, out)
    coverage = coverage_report(out, jobs)
    atomic_write(directory / "coverage.json", canonical(coverage))
    return out


def coverage_report(path: Path, jobs: Jobs | None = None) -> dict:
    checked = verify(path)
    with closing(sqlite3.connect(path)) as db:
        documents = [{"act": row[0], "source": row[1], "version": row[2] or None, "articles": row[3]}
                     for row in db.execute("SELECT a.key,a.source,a.vigenza,count(t.id) FROM acts a "
                                           "LEFT JOIN articles t ON t.act_id=a.id GROUP BY a.id ORDER BY a.key")]
    present = {d["act"] for d in documents}
    resources = (checked.get("source_records") or {}).get("resources", {})
    return {"schema": 1, "release_id": checked["release_id"], "counts": checked["counts"],
            "documents": documents, "registry": record(),
            "resource_counts": {role: sum(r.get("role") == role for r in resources.values())
                                for role in ("document", "metadata", "derived", "legacy_snapshot")},
            "uncovered_catalogue": [a.key for a in ACQUISITIONS if a.key not in present],
            "universal_denominator": None, "universal_coverage": None,
            "historical_multiversion": checked["temporal_versions"] > 0,
            "temporal_observations": checked["temporal_versions"], "legal_qualification": False,
            "jobs": [{k: row[k] for k in ("id", "source", "status", "attempts", "next_at", "error")}
                     for row in jobs.rows()] if jobs else []}


def publish(jobs: Jobs, candidate: Path, target: Path) -> dict:
    """The SQLite file contains its manifest: one atomic replace is the publication commit."""
    jobs._require_writer()
    candidate = candidate.resolve()
    if not candidate.is_relative_to((jobs.root / "generations").resolve()):
        raise ValueError("candidate outside generation store")
    checked = verify(candidate, candidate.parent / "raw")
    expected = digest(candidate)
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists() and digest(target) == expected:
        return {"changed": False, "sha256": expected, "release_id": checked["release_id"]}
    backup = None
    if target.exists():
        previous = digest(target)
        backup = jobs.root / "published" / (previous + ".sqlite")
        backup.parent.mkdir(parents=True, exist_ok=True)
        if not backup.exists():
            atomic_write(backup, target.read_bytes())
        if digest(backup) != previous:
            raise ValueError("publication backup differs")
    # Unique same-directory staging also works when data and the job store are different filesystems.
    temp = target.with_name(target.name + "." + uuid.uuid4().hex + ".tmp")
    try:
        shutil.copyfile(candidate, temp)
        if digest(temp) != expected:
            raise ValueError("publication copy differs")
        os.chmod(temp, 0o644)
        with temp.open("r+b") as stream:
            os.fsync(stream.fileno())
        os.replace(temp, target)
        sync_dir(target.parent)
    finally:
        temp.unlink(missing_ok=True)
    return {"changed": True, "sha256": expected, "release_id": checked["release_id"],
            "previous": str(backup) if backup else None, "activation": "restart API readers after publication"}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("run", "status", "stage", "publish", "retry"))
    parser.add_argument("--state", type=Path, required=True)
    parser.add_argument("--as-of")
    parser.add_argument("--plan", type=Path, help="JSON list of explicit source/spec jobs, including historical articles")
    parser.add_argument("--base", type=Path)
    parser.add_argument("--base-raw", type=Path)
    parser.add_argument("--out", type=Path)
    parser.add_argument("--generation")
    parser.add_argument("--max-seconds", type=float, default=0)
    args = parser.parse_args()
    jobs = Jobs(args.state)
    try:
        if args.command == "status":
            print(json.dumps(jobs.rows(), ensure_ascii=False))
            return
        with jobs.writer():
            if args.command == "publish" and args.generation:
                if not re.fullmatch(r"[a-f0-9]{64}", args.generation) or args.out is None:
                    parser.error("publish requires a full generation digest and --out")
                candidate = args.state / "generations" / args.generation / "legal.sqlite"
                print(json.dumps(publish(jobs, candidate, args.out)))
                return
            if args.plan:
                plan = json.loads(args.plan.read_text(encoding="utf-8"))
                ids = {jobs.enqueue(row["source"], row["spec"]) for row in plan}
            else:
                if not args.as_of:
                    parser.error("--as-of or --plan required")
                ids = {jobs.enqueue(act.source, specification(act, args.as_of)) for act in ACQUISITIONS}
            if args.command == "retry":
                with jobs.db:
                    jobs.db.executemany("UPDATE jobs SET status='pending',next_at=0 WHERE id=? AND status='failed'",
                                        [(job,) for job in ids])
            if args.command in ("run", "retry"):
                deadline = time.monotonic() + args.max_seconds
                while True:
                    jobs.run_once(acquire, ids)
                    rows = [r for r in jobs.rows() if r["id"] in ids]
                    print(json.dumps({"jobs": [{k: r[k] for k in ("id", "status", "attempts", "error")}
                                               for r in rows]}), flush=True)
                    if all(r["status"] in ("ready", "failed") for r in rows) or time.monotonic() >= deadline:
                        break
                    time.sleep(min(5, max(0, deadline - time.monotonic())))
                if any(r["status"] != "ready" for r in rows):
                    raise SystemExit(2)
            if args.command in ("stage", "publish"):
                if args.base is None or args.base_raw is None:
                    parser.error("--base and --base-raw required")
                candidate = stage(jobs, ids, args.base, args.base_raw)
                if args.command == "publish":
                    if args.out is None:
                        parser.error("--out required")
                    print(json.dumps(publish(jobs, candidate, args.out)))
                else:
                    print(json.dumps({"candidate": str(candidate), "sha256": digest(candidate)}))
    finally:
        jobs.close()


if __name__ == "__main__":
    main()
