"""Run the opt-in synthetic Flutter test, keeping the existing server key only in memory."""
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
result = subprocess.run(
    ['ssh', '-o', 'BatchMode=yes', '-o', 'ConnectTimeout=10', 'gpu',
     'sudo cat /etc/paperagent/token.env'], capture_output=True, text=True, check=True,
)
values = dict(line.split('=', 1) for line in result.stdout.splitlines() if '=' in line and not line.startswith('#'))
token = values.get('API_TOKEN', '').strip().strip('"\'')
if not token:
    raise SystemExit('API_TOKEN absent; no test request sent')
env = {**os.environ, 'PAPERAGENT_LIVE': '1', 'PAPERAGENT_TOKEN': token}
log = ROOT / 'diagnostics/backtest/flutter-live.log'
with log.open('w', encoding='utf-8') as output:
    run = subprocess.run(['C:/src/flutter/bin/flutter.bat', 'test', '--no-pub', '--reporter', 'expanded',
                          'test/live_agent_test.dart'], cwd=ROOT / 'paper_agent', env=env,
                         stdout=output, stderr=subprocess.STDOUT, timeout=240)
print(f'Live synthetic test exit={run.returncode}; evidence={log}')
raise SystemExit(run.returncode)
