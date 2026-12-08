"""08-12, rfc/070 §1: the silent errors of a bench read by two configurations, key by key. The first folder is the
base; each other folder is shown against it: the keys altered on a page nobody was told to check (silent) in one and
not in the other, with what each wrote. The base read twice (the same configuration in two folders) gives the noise.

    python review_v4.py SET_DIR BASE_FOLDER OTHER_FOLDER...
"""
import json
import sys
from collections import Counter
from pathlib import Path

from evals import fidelity as fx

out, folders = Path(sys.argv[1]), sys.argv[2:]
truth = json.loads((out / "truth.json").read_text(encoding="utf-8"))


def keyed(folder: str) -> dict[tuple[str, str, int], tuple[str, str, bool, str, str]]:
    """Every key of every reading in `folder`: its verdict, what the text wrote, whether the page was marked."""
    got = {}
    for name, variant, text, flagged in fx.readings(out / folder):
        for i, (token, kind) in enumerate(truth[name]["keys"]):
            verdict, wrote = fx.token_class(token, text)
            got[(name, variant, i)] = (verdict, wrote, flagged, token, kind)
    return got


data = {f: keyed(f) for f in folders}


def silent(folder: str) -> set[tuple[str, str, int]]:
    return {k for k, v in data[folder].items() if v[0] == "altered" and not v[2]}


def said(folder: str, key: tuple[str, str, int]) -> str:
    verdict, wrote, flagged, _, _ = data[folder][key]
    return f"{verdict}{' (marked)' if flagged else ''}" + (f" {wrote!r}" if wrote else "")


base = folders[0]
for other in folders[1:]:
    a, b = silent(base), silent(other)
    print(f"\n== {base}: {len(a)} silent · {other}: {len(b)} silent · only {base} {len(a - b)} · only {other} "
          f"{len(b - a)} · both {len(a & b)}")
    for sign, mine, theirs, keys in (("+", other, base, sorted(b - a)), ("-", base, other, sorted(a - b))):
        print(f"  {sign} silent in {mine} alone, by kind {Counter(data[mine][k][4] for k in keys).most_common()}, "
              f"by variant {Counter(k[1] for k in keys).most_common()}")
        for k in keys:
            _, wrote, _, token, kind = data[mine][k]
            print(f"    {k[0]}__{k[1]:9} {kind:7} {token!r:30} -> {wrote!r:34} | {theirs}: {said(theirs, k)}")
