"""Hash the reviewable local candidate and its test evidence; never publish or read credentials."""
import hashlib
import json
import zipfile
from pathlib import Path

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]

def record(path: Path) -> dict:
    with path.open('rb') as stream:
        digest = hashlib.file_digest(stream, 'sha256').hexdigest()
    return {'file': path.relative_to(ROOT).as_posix(), 'bytes': path.stat().st_size, 'sha256': digest}

artifacts = []
for path in [ROOT / 'paper_agent/dist/daylex-windows-0.1.0-b14.zip',
             ROOT / 'paper_agent/dist/Daylex-mac-0.1.0-b14.zip']:
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        forbidden = [n for n in names if any(p in n.split('/') for p in (
            'server.json', 'admin.env', 'token.env', '.wwebjs_auth', 'operations.sqlite'))]
        if archive.testzip() or forbidden:
            raise RuntimeError('Invalid candidate archive')
        artifacts.append({**record(path), 'entries': len(names), 'zipIntegrity': 'pass', 'credentialFiles': forbidden})
(OUT / 'artifacts.json').write_text(json.dumps(artifacts, indent=2) + '\n', encoding='utf8')

evidence = [OUT / 'ESITO.txt', ROOT / 'paper_agent/pubspec.yaml', ROOT / 'paper_agent/pubspec.lock']
evidence += list((ROOT / 'diagnostics').glob('desktop-*.log'))
evidence += list((ROOT / 'diagnostics').glob('desktop-*.json'))
evidence += [ROOT / 'diagnostics/admin-visual/result.json', ROOT / 'diagnostics/admin-inspection.log']
evidence += list((ROOT / 'paper_agent/lib/features/access').glob('*.dart'))
evidence += list((ROOT / 'paper_agent_server/paperagent_server').glob('operations*.py'))
evidence += [ROOT / 'paper_agent/whatsapp_bridge/package.json', ROOT / 'paper_agent/whatsapp_bridge/package-lock.json']
(OUT / 'evidence.json').write_text(json.dumps([record(p) for p in sorted(set(evidence))], indent=2) + '\n', encoding='utf8')
print(f'PASS: {len(artifacts)} archives and {len(set(evidence))} evidence files hashed.')
