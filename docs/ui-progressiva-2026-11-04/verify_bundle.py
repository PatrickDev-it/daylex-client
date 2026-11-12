"""Check the saved evidence and artifacts; never a legal qualification."""
from pathlib import Path
import hashlib
import json

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]
manifest = json.loads((OUT / 'manifest.json').read_text('utf-8'))
for name, expected in manifest['files'].items():
    path = (ROOT / name).resolve()
    assert path.is_relative_to(ROOT), name
    assert path.is_file(), name
    assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, name
audit = json.loads((OUT / 'italian-audit.json').read_text('utf-8'))
assert not audit['known_english_terms_found']
health = json.loads((OUT / 'api-health.json').read_text('utf-8'))
assert health['ok'] and health['source'] == 'c02071dfa9b5'
release = json.loads((OUT / 'release-check.json').read_text('utf-8'))
assert release['signature_verified'] and release['build'] == 13
assert json.loads((OUT / 'deployed-source-check.json').read_text('utf-8'))['identical']
assert '+327 ~1: All tests passed!' in (OUT / 'flutter-tests.txt').read_text('utf-8-sig')
assert '697 passed' in (OUT / 'python-tests.txt').read_text('utf-8-sig')
assert 'No issues found!' in (OUT / 'analyze.txt').read_text('utf-8-sig')
assert 'All tests passed!' in (OUT / 'live-app.txt').read_text('utf-8-sig')
probe = json.loads((OUT / 'live-progress.json').read_text('utf-8'))
receipts = [event for event in probe['observed'] if event['kind'] == 'tool_call' and event['status'] == 'done']
assert len(receipts) >= 2 and receipts[0]['ms'] < probe['elapsed_ms']
assert any(event['kind'] == 'pdf_diff' and event['ms'] < probe['elapsed_ms'] for event in probe['observed'])
print(json.dumps({'artifacts': len(manifest['files']), 'engineering_checks': True,
                  'mac_binary_verified': False, 'legal_qualification': False}))
