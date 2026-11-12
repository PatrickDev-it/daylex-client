"""Compare the production process/package/configuration and signed app release with this workspace.

Read-only: credentials remain on the server and only explicitly selected non-secret settings are returned.
"""
from __future__ import annotations

import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from paperagent_server.app import _source_sha
from paperagent_server.config import read_env_file
from scripts.release import verify


def main() -> None:
    common = read_env_file(ROOT / "deploy/common.env")
    expected_env = {**common, **read_env_file(ROOT / "deploy/api.env")}
    expected_llm = read_env_file(ROOT / "deploy/llm.env")
    assert "API_TOKEN" not in expected_env  # credentials belong to token.env, never the report
    remote_code = r'''
import hashlib, json, subprocess, urllib.request
from pathlib import Path
keys = KEY_LIST
root = Path('/opt/paperagent/api/paperagent_server')
unit = dict(line.split('=', 1) for line in subprocess.check_output(
    ['systemctl', 'show', 'paperagent-api', '--property=ActiveState', '--property=SubState',
     '--property=MainPID', '--property=WorkingDirectory', '--property=FragmentPath'], text=True).splitlines())
pid = unit['MainPID']
allowed = set(keys) | {'SEMANTIC_AUDIT_MODE'}
process_env = {}
for entry in Path('/proc/' + pid + '/environ').read_bytes().split(b'\0'):
    name, sep, value = entry.partition(b'=')
    key = name.decode(errors='replace')
    if sep and key in allowed:
        process_env[key] = value.decode(errors='replace')
health = json.load(urllib.request.urlopen('http://127.0.0.1:@API_PORT@/health', timeout=10))
files = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
         for p in sorted(root.rglob('*')) if p.is_file() and '__pycache__' not in p.parts}
fragment = Path(unit.pop('FragmentPath'))
props = json.load(urllib.request.urlopen('http://127.0.0.1:@LLM_PORT@/props', timeout=10))
ocr_unit = subprocess.check_output(['systemctl', 'show', 'paperagent-ocr', '--property=ActiveState',
    '--property=CPUQuotaPerSecUSec', '--property=MemoryMax', '--property=CPUAffinity'], text=True)
print(json.dumps({'unit': unit, 'processCwd': str(Path('/proc/' + pid + '/cwd').resolve()),
  'health': health, 'files': files, 'environment': {k: process_env.get(k) for k in keys},
  'semanticAuditMode': process_env.get('SEMANTIC_AUDIT_MODE', 'off'),
  'unitSha256': hashlib.sha256(fragment.read_text().encode()).hexdigest(),
  'llmActive': subprocess.check_output(['systemctl', 'is-active', 'paperagent-llm'], text=True).strip(),
  'capacity': {'slots': props['total_slots'], 'ctx': props['default_generation_settings']['n_ctx']},
  'ocrUnit': ocr_unit,
  'grammarActive': subprocess.check_output(['systemctl', 'is-active', 'paperagent-grammar'], text=True).strip(),
  'grammarUnitSha256': hashlib.sha256(Path('/etc/systemd/system/paperagent-grammar.service').read_text().encode()).hexdigest(),
  'ocrUnitSha256': hashlib.sha256(Path('/etc/systemd/system/paperagent-ocr.service').read_text().encode()).hexdigest()}))
'''.replace("KEY_LIST", repr(sorted(expected_env))).replace("@API_PORT@", common["API_PORT"]).replace(
        "@LLM_PORT@", common["LLM_PORT"])
    result = subprocess.run(["ssh", "gpu", "sudo", "-n", "/opt/paperagent/api/venv/bin/python", "-"],
                            input=remote_code, capture_output=True, text=True, timeout=45, check=True)
    remote = json.loads(result.stdout)
    root = ROOT / "paperagent_server"
    local = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
             for p in sorted(root.rglob("*")) if p.is_file() and "__pycache__" not in p.parts}
    differences = [name for name in sorted(local.keys() | remote["files"].keys())
                   if local.get(name) != remote["files"].get(name)]
    env_differences = {k: {"expected": value, "running": remote["environment"].get(k)}
                       for k, value in expected_env.items() if remote["environment"].get(k) != value}
    channel = f"https://{common['PUBLIC_HOST']}{common['UPDATES_PATH']}"
    with urllib.request.urlopen(channel + "/windows.json", timeout=30) as response:
        release = verify(response.read().decode(), common["RELEASE_PUBLIC_KEY"])
    version = re.search(r"^version:\s*(\S+)\+(\d+)",
                        (ROOT.parent / "paper_agent/pubspec.yaml").read_text(), re.MULTILINE)
    assert version
    artifact = ROOT.parent / "paper_agent/dist" / release["file"]
    digest, size = hashlib.sha256(), 0
    with urllib.request.urlopen(channel + "/" + release["file"], timeout=30) as response:
        while block := response.read(1024 * 1024):
            digest.update(block)
            size += len(block)
    checks = {
        "entirePackageMatches": not differences,
        "runningFingerprintMatches": remote["health"]["source"] == _source_sha(),
        "runningConfigMatches": not env_differences,
        "modelCapacityMatches": remote["capacity"] == {
            "slots": int(expected_llm["LLM_PARALLEL"]),
            "ctx": int(expected_llm["LLM_CTX_SIZE"]) // int(expected_llm["LLM_PARALLEL"])},
        "ocrIsolatedAndActive": "ActiveState=active" in remote["ocrUnit"] and
            remote["ocrUnitSha256"] == hashlib.sha256((ROOT / "deploy/paperagent-ocr.service").read_text().encode()).hexdigest(),
        "grammarConfiguredAndActive": remote["health"].get("documentReviewConfigured") is True and
            remote["grammarActive"] == "active" and remote["grammarUnitSha256"] == hashlib.sha256(
                (ROOT / "deploy/paperagent-grammar.service").read_text().encode()).hexdigest(),
        "unitMatches": remote["unitSha256"] == hashlib.sha256(
            (ROOT / "deploy/paperagent-api.service").read_text().encode()).hexdigest(),
        "servicesActive": remote["unit"]["ActiveState"] == "active" and remote["llmActive"] == "active",
        "workingDirectoryMatches": remote["processCwd"] == remote["unit"]["WorkingDirectory"] == "/opt/paperagent/api",
        "semanticAuditRemainsObservational": remote["semanticAuditMode"] in {"off", "shadow"},
        "signedWindowsBuildMatches": (release["version"], release["build"]) == (version[1], int(version[2])),
        "publicArchiveMatchesSignedManifest": (digest.hexdigest(), size) == (release["sha256"], release["size"]),
        "localArchiveMatches": artifact.is_file() and hashlib.sha256(artifact.read_bytes()).hexdigest() == release["sha256"],
    }
    report = {"checkedAtUTC": datetime.now(UTC).isoformat(), "passed": all(checks.values()),
              "checks": checks, "fileCount": len(local), "differences": differences,
              "configDifferences": env_differences, "production": remote, "windowsRelease": release}
    target = ROOT / "evals/out/production-verification.json"
    target.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"passed": report["passed"], "checks": checks, "files": len(local),
                      "source": remote["health"]["source"], "differences": differences,
                      "configDifferences": env_differences, "windowsBuild": release["build"]}, ensure_ascii=False))
    if not report["passed"]:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
