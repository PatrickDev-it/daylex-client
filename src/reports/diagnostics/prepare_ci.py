"""Export an explicit source allowlist; never upload workspace logs, credentials or data."""
import hashlib
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEST = ROOT / 'diagnostics' / 'github-source'
TREES = [
    'paper_agent/lib', 'paper_agent/assets', 'paper_agent/windows', 'paper_agent/macos',
    'paper_agent/test', 'paper_agent/tool', 'paper_agent/integration_test',
    'paper_agent_server/paperagent_server', 'paper_agent_server/tests',
    'paper_agent_server/deploy', 'paper_agent_server/scripts', 'paper_agent_server/contract',
    '.github/workflows',
]
FILES = [
    'paper_agent/pubspec.yaml', 'paper_agent/pubspec.lock', 'paper_agent/l10n.yaml',
    'paper_agent/analysis_options.yaml', 'paper_agent/.metadata', 'paper_agent/build_macos.sh',
    'paper_agent/whatsapp_bridge/bridge.js', 'paper_agent/whatsapp_bridge/package.json',
    'paper_agent/whatsapp_bridge/package-lock.json', 'paper_agent_server/pyproject.toml',
    'diagnostics/verify_windows_installer.ps1', 'diagnostics/ci_macos_node.sh',
    'diagnostics/ci_windows_smoke.ps1',
    'diagnostics/test_macos_runtime.py',
    'paper_agent_server/evals/fixtures/cass_pen_18_09_14.pdf',
]
EXCLUDE = {'ephemeral', 'Pods', 'xcuserdata', '__pycache__', 'node_modules', 'failures', '.DS_Store'}
SECRET = re.compile(rb'-----BEGIN (?:RSA |EC |OPENSSH )?PRIVATE KEY-----|gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{30,}')


def main():
    paths = [ROOT / name for name in FILES]
    paths += [p for tree in TREES for p in (ROOT / tree).rglob('*') if p.is_file()]
    paths += list((ROOT / 'paper_agent_server/evals').glob('*.py'))
    evidence = []
    for path in sorted(set(paths)):
        rel = path.relative_to(ROOT)
        if EXCLUDE.intersection(rel.parts) or path.suffix in {'.pyc', '.log', '.sqlite', '.db', '.pem'}:
            continue
        if path.name in {'token.env', 'admin.env', 'server.json', 'credentials.json'}:
            raise SystemExit(f'Refusing secret file: {rel}')
        data = path.read_bytes()
        if SECRET.search(data):
            raise SystemExit(f'Credential pattern in {rel}; review before uploading')
        target = DEST / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        evidence.append({'path': rel.as_posix(), 'bytes': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
    (DEST / '.gitignore').write_text('**/build/\n**/.dart_tool/\n**/ephemeral/\n**/node_modules/\n**/__pycache__/\n**/*.log\n**/.pytest_cache/\npaper_agent/dist/\n', encoding='utf-8', newline='\n')
    (DEST / '.gitattributes').write_text('* text=auto eol=lf\n*.png binary\n*.ttf binary\n*.ico binary\n*.icns binary\n', encoding='utf-8', newline='\n')
    (ROOT / 'diagnostics/backtest/source-manifest.json').write_text(json.dumps(evidence, indent=2), encoding='utf-8')
    print(f'Prepared {len(evidence)} files, {sum(row["bytes"] for row in evidence)} bytes at {DEST}')


if __name__ == '__main__':
    main()
