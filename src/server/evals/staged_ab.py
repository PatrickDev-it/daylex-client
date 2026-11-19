"""Run paired, loopback-only agent evals against deployed and candidate code on the GPU host."""

from __future__ import annotations

import json
import os
import subprocess
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path("/tmp/daylex-semantic-eval")
STAGED = ROOT / "p1"
BASELINE = ROOT / "p0"
PYTHON = "/opt/paperagent/api/venv/bin/python"
CASES = "nota_cliente_semplice,diffida_domanda,domanda_opposizione_di,parere_caparra"


def service_env(label: str, port: int) -> dict[str, str]:
    env = os.environ.copy()
    for name in ("common.env", "api.env", "token.env"):
        for line in (Path("/etc/paperagent") / name).read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                key, value = line.split("=", 1)
                env[key.strip()] = value.strip().strip('"')
    env.update({"API_PORT": str(port), "RUN_LOG": str(ROOT / f"{label}-runs.jsonl"),
                "FASCICOLI_DIR": str(ROOT / f"{label}-cases"),
                "ACCESS_KEYS": str(ROOT / "no-access-keys")})
    return env


def wait_health(port: int, process: subprocess.Popen[bytes]) -> None:
    for _ in range(120):
        if process.poll() is not None:
            raise RuntimeError(f"API exited early: {process.returncode}")
        try:
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=2) as response:
                if response.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError):
            time.sleep(1)
    raise TimeoutError(f"API port {port} not healthy")


def one(label: str, source: Path, port: int) -> dict[str, object]:
    env = service_env(label, port)
    Path(env["FASCICOLI_DIR"]).mkdir(parents=True, exist_ok=True)
    if label == "candidate":
        env["PYTHONPATH"] = str(STAGED)
    else:
        env["PYTHONPATH"] = str(BASELINE)
    if label == "candidate":
        env["SEMANTIC_AUDIT_MODE"] = "shadow"
    else:
        env["SEMANTIC_AUDIT_MODE"] = "off"
    with (ROOT / f"{label}-api.log").open("wb") as log:
        process = subprocess.Popen(
            [PYTHON, "-m", "uvicorn", "paperagent_server.app:app", "--host", "127.0.0.1",
             "--port", str(port), "--no-access-log"], cwd=source, env=env, stdout=log, stderr=log)
        try:
            wait_health(port, process)
            with urllib.request.urlopen(f"http://127.0.0.1:{port}/health", timeout=3) as response:
                provenance = json.load(response)
            bench = subprocess.run(
                [PYTHON, "-m", "evals.run_evals", "--url", f"http://127.0.0.1:{port}",
                 "--token-file", "/etc/paperagent/token.env", "--only", CASES, "--concurrency", "1"],
                cwd=STAGED, env=service_env(label, port), capture_output=True, text=True,
                timeout=1800, check=False)
            (ROOT / f"{label}-eval.log").write_text(bench.stdout + "\nSTDERR\n" + bench.stderr,
                                                      encoding="utf-8")
            rows = []
            run_log = Path(env["RUN_LOG"])
            if run_log.exists():
                rows = [json.loads(line) for line in run_log.read_text(encoding="utf-8").splitlines() if line]
            return {"label": label, "port": port, "returncode": bench.returncode,
                    "health": provenance, "run_log": rows,
                    "eval_stdout": bench.stdout, "eval_stderr": bench.stderr}
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


def main() -> None:
    ROOT.mkdir(parents=True, exist_ok=True)
    results = []
    for label, source, port in (("baseline", BASELINE, 8791),
                                ("candidate", STAGED, 8792)):
        result = one(label, source, port)
        results.append(result)
        (ROOT / "agent-ab.json").write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
        print(label, "exit", result["returncode"], "runs", len(result["run_log"]), flush=True)


if __name__ == "__main__":
    main()
