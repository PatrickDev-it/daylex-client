"""Bounded, read-only resource sampling for the synthetic API baseline; no prompts or environment secrets."""
import json
import subprocess
import time
import urllib.request
from datetime import UTC, datetime
from pathlib import Path


def sample():
    gpu = subprocess.check_output([
        "nvidia-smi", "--query-gpu=utilization.gpu,memory.used,power.draw,temperature.gpu",
        "--format=csv,noheader,nounits"], text=True).strip()
    health = json.load(urllib.request.urlopen("http://127.0.0.1:8787/health", timeout=5))
    memory = {}
    for service in ("paperagent-api", "paperagent-llm"):
        pid = subprocess.check_output(["systemctl", "show", service, "--property=MainPID", "--value"], text=True).strip()
        status = Path(f"/proc/{pid}/status").read_text()
        memory[service] = {line.split(":")[0]: line.split(":")[1].strip() for line in status.splitlines()
                           if line.startswith(("VmRSS:", "VmHWM:", "Threads:"))}
    return {"at_utc": datetime.now(UTC).isoformat(), "gpu_columns":
            ["utilization_percent", "used_MiB", "power_W", "temperature_C"], "gpu": gpu, "processes": memory,
            "requests": {k: health.get(k) for k in ("source", "activeRuns", "generating", "queued")}}


if __name__ == "__main__":
    for _ in range(60):
        print(json.dumps(sample()), flush=True)
        time.sleep(5)
