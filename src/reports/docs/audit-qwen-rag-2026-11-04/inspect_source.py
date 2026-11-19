"""Read-only source inspection with an explicit range/hash ledger (not comprehension proof)."""
import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LEDGER = Path(__file__).with_name('read_ranges.json')
records = json.loads(LEDGER.read_text(encoding='utf-8')) if LEDGER.exists() else {}
for arg in sys.argv[1:]:
    parts = arg.split(':')
    relative = parts[0]
    path = (ROOT / relative).resolve()
    if not path.is_relative_to(ROOT) or '.sinapsi' in path.parts:
        raise ValueError('Only project source outside Sinapsi memory')
    data = path.read_bytes()
    lines = data.decode('utf-8-sig').splitlines()
    start = int(parts[1]) if len(parts) > 1 else 1
    end = min(int(parts[2]), len(lines)) if len(parts) > 2 else len(lines)
    print('\nFILE', relative, 'LINES', start, end, 'OF', len(lines))
    for i in range(start - 1, end):
        print(f'{i+1}: {lines[i]}')
    rec = records.setdefault(relative, {'sha256': hashlib.sha256(data).hexdigest(), 'lines': len(lines), 'ranges': []})
    if rec['sha256'] != hashlib.sha256(data).hexdigest():
        raise ValueError('Source changed during audit: ' + relative)
    rec['ranges'].append([start, end])
    LEDGER.write_text(json.dumps(records, ensure_ascii=False, indent=2)+'\n', encoding='utf-8')
