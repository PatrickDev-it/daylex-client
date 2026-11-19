"""Rebuild the review diff without counting newline-only changes as edited code."""
from pathlib import Path
import difflib
import json
import zipfile

OUT = Path(__file__).resolve().parent
ROOT = OUT.parents[1]


def decoded(value):
    return value.decode('utf-8-sig').replace('\r\n', '\n')


previous = {}
for archive in ['source-before.zip', 'mac-native-before.zip']:
    with zipfile.ZipFile(OUT / archive) as z:
        previous.update({name: z.read(name) for name in z.namelist()})
previous['paper_agent_server/contract/tool_cases.json'] = (OUT / 'tool_cases-before.json').read_bytes()
for area, extension in [('paper_agent/lib', '*.dart'), ('paper_agent/test', '*.dart'),
                        ('paper_agent_server/tests', '*.py')]:
    for file in (ROOT / area).rglob(extension):
        previous.setdefault(file.relative_to(ROOT).as_posix(), b'')

changed = []
diff = []
for name, old in sorted(previous.items()):
    file = ROOT / name
    if not file.is_file():
        continue
    before, after = decoded(old), decoded(file.read_bytes())
    if before == after:
        continue
    changed.append(name)
    diff.extend(difflib.unified_diff(before.splitlines(True), after.splitlines(True),
                                    fromfile='before/' + name, tofile='after/' + name))
(OUT / 'source-diff.patch').write_text(''.join(diff), encoding='utf-8')
(OUT / 'changed-files.json').write_text(json.dumps(changed, indent=2), encoding='utf-8')
with zipfile.ZipFile(OUT / 'changed-source.zip', 'w', zipfile.ZIP_DEFLATED) as archive:
    for name in changed:
        archive.write(ROOT / name, name)
print(json.dumps({'changed_files': len(changed), 'diff_lines': len(diff)}))
