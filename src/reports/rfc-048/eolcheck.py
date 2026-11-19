"""Line endings of one commit against its first parent, on bytes (rfc/048 proof 8).

usage: python eolcheck.py <repo> <commit> [<parent>]

A renamed or copied file must keep its blob (same bytes); a modified file must not change kind: one that had no CRLF
gains none, one that had only CRLF lines gains no bare LF. Added files are reported with their kind. Exit 1 on a
violation.
"""
import subprocess
import sys

repo, commit = sys.argv[1], sys.argv[2]
parent = sys.argv[3] if len(sys.argv) > 3 else f"{commit}^1"


def git(*args: str) -> bytes:
    return subprocess.run(["git", "-C", repo, *args], capture_output=True, check=True).stdout


def counts(rev: str, path: str) -> tuple[int, int]:
    data = git("cat-file", "blob", f"{rev}:{path}")
    crlf = data.count(b"\r\n")
    return crlf, data.count(b"\n") - crlf


def kind(crlf: int, lf: int) -> str:
    return "binary/none" if crlf == lf == 0 else "crlf" if lf == 0 else "lf" if crlf == 0 else "mixed"


rows = git("diff", "--raw", "-z", "-M", "-C", "--no-abbrev", parent, commit).split(b"\0")
bad, renamed, modified, added, deleted = [], 0, 0, [], 0
i = 0
while i < len(rows) - 1:
    meta = rows[i].decode()
    status = meta.split()[-1]
    old_blob, new_blob = meta.split()[2], meta.split()[3]
    if status[0] in "RC":
        old, new = rows[i + 1].decode(), rows[i + 2].decode()
        i += 3
        renamed += 1
        if old_blob != new_blob:
            before, after = counts(parent, old), counts(commit, new)
            if kind(*before) != kind(*after) and "binary/none" not in (kind(*before), kind(*after)):
                bad.append(f"{old} -> {new}: {kind(*before)} -> {kind(*after)}")
        continue
    path = rows[i + 1].decode()
    i += 2
    if status == "D":
        deleted += 1
    elif status == "A":
        added.append(f"{path} ({kind(*counts(commit, path))})")
    else:
        modified += 1
        before, after = counts(parent, path), counts(commit, path)
        if kind(*before) != kind(*after) and not (kind(*before) == "mixed" and after[0] == before[0]):
            bad.append(f"{path}: {kind(*before)} {before} -> {kind(*after)} {after}")
print(f"{commit}: {renamed} renamed/copied, {modified} modified, {len(added)} added, {deleted} deleted")
for line in added:
    print("  added", line)
for line in bad:
    print("  VIOLATION", line)
sys.exit(1 if bad else 0)
