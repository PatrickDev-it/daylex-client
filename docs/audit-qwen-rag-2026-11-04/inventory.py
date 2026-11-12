"""Freeze audit coverage and a syntactic source map; never claims dynamic call resolution."""
import ast
import hashlib
import json
from datetime import UTC, datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
ledger = json.loads((HERE / 'read_ranges.json').read_text(encoding='utf-8'))


def record(path):
    raw = path.read_bytes()
    name = path.relative_to(ROOT).as_posix()
    lines = len(raw.decode('utf-8-sig').splitlines())
    seen = ledger.get(name, {})
    covered = set()
    for first, last in seen.get('ranges', []):
        covered.update(range(first, last + 1))
    return {'path': name, 'sha256': hashlib.sha256(raw).hexdigest(), 'lines': lines,
            'inspected_lines': len(covered), 'full_read': len(covered) == lines,
            'unread_lines': [n for n in range(1, lines + 1) if n not in covered],
            'changed_since_read': bool(seen) and seen['sha256'] != hashlib.sha256(raw).hexdigest()}


backend = sorted((ROOT / 'paper_agent_server/paperagent_server').rglob('*.py'))
selected = sorted(ROOT / name for name in ledger if not name.startswith('paper_agent_server/paperagent_server/'))
groups = {'backend_all_python': [record(p) for p in backend],
          'client_selected': [record(p) for p in selected if p.suffix in {'.dart', '.js'}],
          'deploy_selected': [record(p) for p in selected if 'deploy' in p.parts],
          'evals_scripts_selected': [record(p) for p in selected if p.suffix == '.py']}
summary = {k: {'files': len(rows), 'lines': sum(r['lines'] for r in rows),
               'inspected_lines': sum(r['inspected_lines'] for r in rows),
               'fully_read_files': sum(r['full_read'] for r in rows)} for k, rows in groups.items()}
assert all(not row['changed_since_read'] for rows in groups.values() for row in rows)
assert all(row['full_read'] for row in groups['backend_all_python'])

class Symbols(ast.NodeVisitor):
    def __init__(self):
        self.stack, self.rows = [], []

    def visit_ClassDef(self, node):
        self.entry(node, 'class')

    def visit_FunctionDef(self, node):
        self.entry(node, 'function')

    def visit_AsyncFunctionDef(self, node):
        self.entry(node, 'async_function')

    def entry(self, node, kind):
        self.rows.append({'name': '.'.join([*self.stack, node.name]), 'kind': kind,
                          'start': node.lineno, 'end': node.end_lineno,
                          'call_expressions': sorted({ast.unparse(n.func) for n in ast.walk(node)
                                                      if isinstance(n, ast.Call)})})
        self.stack.append(node.name)
        self.generic_visit(node)
        self.stack.pop()


index = []
for path in backend:
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    visitor = Symbols()
    visitor.visit(tree)
    index.append({'path': path.relative_to(ROOT).as_posix(),
                  'imports': [ast.unparse(n) for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom))],
                  'symbols': visitor.rows})
tests = []
for path in sorted((ROOT / 'paper_agent_server/tests').rglob('test_*.py')):
    tree = ast.parse(path.read_text(encoding='utf-8-sig'))
    tests.append({'path': path.relative_to(ROOT).as_posix(),
                  'test_functions': [n.name for n in ast.walk(tree)
                                     if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and n.name.startswith('test_')]})

output = {'checked_at': datetime.now(UTC).isoformat(), 'summary': summary, 'groups': groups,
          'limits': ['Line inspection is not proof of comprehension or branch coverage.',
                     'Backend scope is every .py in paperagent_server, excluding evals/out snapshots.',
                     'Client/deploy/eval source selection is explicit, not the entire repository.',
                     'AST calls include nested expressions; no compiler-resolved or dynamic call graph is claimed.',
                     'No live model, GPU, Flutter tests, external messaging or deployment in this audit.']}
(HERE / 'coverage.json').write_text(json.dumps(output, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
(HERE / 'source-map.json').write_text(json.dumps({'relation_quality': 'syntactic_only', 'backend': index,
                                                'test_catalog': tests}, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
print(json.dumps(summary, indent=2))
print('source_hashes_unchanged=True; backend_symbol_records=' + str(sum(len(x['symbols']) for x in index)))
print('test_files=' + str(len(tests)) + '; test_functions=' + str(sum(len(x['test_functions']) for x in tests)))
