"""Collect immutable CI identity and local evidence without publishing anything."""
import hashlib
import json
import subprocess
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
REPO = 'PatrickDev-it/Daylex'
RUNS = ('42409647107', '42410990670')


def gh(*args):
    return subprocess.check_output(['gh', *args], text=True, encoding='utf-8')


def main():
    runs = []
    artifacts = {}
    for run_id in RUNS:
        run = json.loads(gh('run', 'view', run_id, '--repo', REPO, '--json',
                            'databaseId,status,conclusion,headSha,url,jobs'))
        runs.append(run)
        artifacts[run_id] = json.loads(gh('api', f'repos/{REPO}/actions/runs/{run_id}/artifacts'))
    (HERE / 'github-run.json').write_text(json.dumps(runs, indent=2), encoding='utf-8')
    (HERE / 'github-artifacts.json').write_text(json.dumps(artifacts, indent=2), encoding='utf-8')
    files = []
    locations = [ROOT / 'diagnostics/backtest'] + [ROOT / 'paper_agent/dist' / f'ci-{r}' for r in RUNS]
    for base in locations:
        for file in sorted(base.rglob('*')):
            if not file.is_file() or any(s in file.parts for s in ('new', 'backup', '.git')):
                continue
            if file.suffix not in {'.json', '.xml', '.log', '.zip', '.dmg'}:
                continue
            with file.open('rb') as stream:
                sha = hashlib.file_digest(stream, 'sha256').hexdigest()
            files.append({'path': file.relative_to(ROOT).as_posix(), 'bytes': file.stat().st_size, 'sha256': sha})
    suites = ET.parse(ROOT / 'diagnostics/backtest/linux-final/server-linux.xml').getroot()
    server = [s.attrib for s in suites.iter('testsuite')]
    (HERE / 'evidence.json').write_text(json.dumps({'runs': [
        {'url': r['url'], 'commit': r['headSha'], 'conclusion': r['conclusion']} for r in runs],
        'server': server, 'files': files}, indent=2), encoding='utf-8')
    for run in runs:
        print(f"Run {run['databaseId']}: {run['status']}/{run['conclusion']}")
    print(f"{len(files)} evidence files hashed")
    if any(r['status'] != 'completed' or r['conclusion'] != 'success' for r in runs):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
