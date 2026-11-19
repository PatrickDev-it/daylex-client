"""Grep every tracked text file for each path prefix; classify the hit's file as live or evidence.

usage: python inventory.py <repo-root> <out.json> [ref]   (ref: grep that commit's tree instead of the worktree)
"""
import collections
import json
import re
import subprocess
import sys

root, out_path = sys.argv[1], sys.argv[2]
ref = sys.argv[3] if len(sys.argv) > 3 else None


def git(*args):
    return subprocess.run(['git', '-C', root, *args], capture_output=True, check=True).stdout


files = [f for f in git('ls-files', '-z', *(['--with-tree', ref] if ref else [])).decode('utf-8').split('\0') if f]
if ref:
    files = [f for f in git('ls-tree', '-r', '-z', '--name-only', ref).decode('utf-8').split('\0') if f]

EVIDENCE = re.compile(
    r'^(docs/(?!adr/|rfc/)|src/reports/|diagnostics/(installer-smoke-|thyssen-ab-|admin-visual/|admin-inspection/|desktop-)'
    r'|\.sinapsi/archive/|\.sinapsi/session\.md|\.sinapsi/summary\.md|\.sinapsi/project-map\.md|\.sinapsi/handoff\.md'
    r'|\.sinapsi/lessons\.md|\.sinapsi/rfc/|\.sinapsi/adr/)')
TOKENS = {
    'paper_agent_server': r'paper_agent_server',
    'paper_agent (app)': r'paper_agent(?!_server)(?![A-Za-z0-9_])',
    'download_site': r'download_site',
    'tools/inno': r'tools[/\\]inno',
    'diagnostics/': r'diagnostics[/\\]',
    'docs/<dated>': r'docs[/\\](?!adr|rfc)[A-Za-z0-9]',
    'docs/adr|rfc': r'docs[/\\](adr|rfc)',
    'practices/': r'practices[/\\]',
    'evals/out': r'evals[/\\]out',
    'contract/tool_cases': r'contract[/\\]tool_cases',
    '../ relative': r'\.\.[/\\](paper_agent|download_site|diagnostics|docs)',
    'parents[] climb': r'parents\[[2-9]\]|parent\.parent\.parent',
}
hits = {k: collections.defaultdict(list) for k in TOKENS}
for f in files:
    try:
        data = git('show', f'{ref}:{f}') if ref else open(f'{root}/{f}', 'rb').read()
    except (OSError, subprocess.CalledProcessError):
        continue
    if b'\0' in data[:8192]:
        continue
    for i, line in enumerate(data.decode('utf-8', 'replace').splitlines(), 1):
        for k, pat in TOKENS.items():
            if re.search(pat, line):
                hits[k][f].append(i)
out = {}
for k in TOKENS:
    live = {f: v for f, v in hits[k].items() if not EVIDENCE.match(f)}
    ev = {f: v for f, v in hits[k].items() if EVIDENCE.match(f)}
    out[k] = {'live': live, 'evidence_files': len(ev), 'evidence_lines': sum(map(len, ev.values()))}
    print(f"\n## {k}: live {len(live)} files / {sum(map(len, live.values()))} lines;"
          f" evidence {len(ev)} files / {out[k]['evidence_lines']} lines")
    for f, v in sorted(live.items()):
        print(f"  {f}: {len(v)} L{','.join(map(str, v[:12]))}{'...' if len(v) > 12 else ''}")
with open(out_path, 'w', encoding='utf-8') as fh:
    json.dump(out, fh, indent=1)
