"""Run the P1 conflicting-documents case on the final isolated GPU package."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from .staged_ab import PYTHON, ROOT, service_env, wait_health

FINAL = ROOT / "p1-final"
PORT = 8793


def main() -> None:
    env = service_env("candidate", PORT)
    env.update({"PYTHONPATH": str(FINAL), "RUN_LOG": str(ROOT / "p1-final-runs.jsonl"),
                "FASCICOLI_DIR": str(ROOT / "p1-final-cases"), "SEMANTIC_AUDIT_MODE": "shadow"})
    print("semantic mode", env["SEMANTIC_AUDIT_MODE"], flush=True)
    Path(env["FASCICOLI_DIR"]).mkdir(parents=True, exist_ok=True)
    log_path = ROOT / "p1-final-api.log"
    with log_path.open("wb") as log:
        process = subprocess.Popen(
            [PYTHON, "-m", "uvicorn", "paperagent_server.app:app", "--host", "127.0.0.1",
             "--port", str(PORT), "--no-access-log"], cwd=FINAL, env=env, stdout=log, stderr=log)
        try:
            wait_health(PORT, process)
            evaluation = ([PYTHON, "-m", "evals.run_evals", "--only", "parere_caparra", "--concurrency", "1"]
                          if "--parere" in sys.argv else [PYTHON, "-m", "evals.p1_e2e"])
            result = subprocess.run(
                [*evaluation, "--url", f"http://127.0.0.1:{PORT}",
                 "--token-file", "/etc/paperagent/token.env"],
                cwd=FINAL, env=env, capture_output=True, text=True, timeout=600, check=False)
            print(result.stdout, end="")
            if result.returncode:
                print(result.stderr, end="")
                raise SystemExit(result.returncode)
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
