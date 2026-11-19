"""Compact, non-secret experiment status from immutable/raw evidence."""
import argparse
import json
from pathlib import Path


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--failures', action='store_true')
    parser.add_argument('--audit', action='store_true')
    parser.add_argument('--root', type=Path, default=Path('/srv/paperagent/experiments/q8-20261104'))
    args = parser.parse_args()
    root = args.root
    for path in root.glob('*/results.jsonl'):
        raw = path.read_text()
        lines = raw.splitlines(keepends=True)
        partial = bool(lines and not lines[-1].endswith('\n'))
        rows = [json.loads(line) for line in (lines[:-1] if partial else lines)]
        unique = {r['id'] for r in rows}
        duplicates = len(rows) - len(unique)
        print(json.dumps({'variant': path.parent.name, 'n': len(unique), 'raw_rows': len(rows),
                          'duplicates': duplicates, 'incomplete_tail': partial,
                          'passed': sum(r['passed'] for r in rows) if not duplicates else None,
                          'seconds': round(sum(r['seconds'] for r in rows)), 'last': rows[-1]['id'] if rows else None}))
        if args.failures:
            for row in [r for r in rows if not r['passed']][-4:]:
                print(json.dumps({'id': row['id'], 'exception': row.get('exception'),
                     'failed': [k for k, v in row.get('checks', {}).items() if not v],
                     'text': row.get('reply', {}).get('text', '')[:2000],
                     'document': row.get('document')}, ensure_ascii=False))
        if args.audit:
            citation = next((r for r in rows if r['flow'] == 'citation'), None)
            if citation:
                print(json.dumps(citation.get('reply', {}).get('evidence'), ensure_ascii=False)[:6000])


if __name__ == '__main__':
    main()
