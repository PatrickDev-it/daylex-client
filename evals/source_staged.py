"""Check source navigation on an isolated API without creating production case files."""
import asyncio
import json
import subprocess

from .presentation_e2e import PORT, ROOT, STAGED
from .source_smoke import evaluate
from .staged_ab import PYTHON, service_env, wait_health


def main():
    env = service_env("source-navigation", PORT)
    env.update({"PYTHONPATH": str(STAGED), "FASCICOLI_DIR": str(ROOT / "source-cases"),
                "ACCESS_KEYS": str(ROOT / "no-access-keys"), "SEMANTIC_AUDIT_MODE": "off"})
    with (ROOT / "source-api.log").open("wb") as log:
        process = subprocess.Popen([PYTHON, "-m", "uvicorn", "paperagent_server.app:app", "--host", "127.0.0.1",
                                    "--port", str(PORT), "--no-access-log"], cwd=STAGED, env=env, stdout=log, stderr=log)
        try:
            wait_health(PORT, process)
            print(json.dumps(asyncio.run(evaluate(f"http://127.0.0.1:{PORT}")), ensure_ascii=False))
        finally:
            process.terminate()
            try:
                process.wait(timeout=15)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)


if __name__ == "__main__":
    main()
