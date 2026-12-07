"""A second engine as a check on the first: a page is marked when a figure or code the first engine wrote is not in
the second engine's text. How many of the first engine's silent errors would that mark, and how many right pages.

    python crosscheck.py SET_DIR FIRST SECOND [SECOND...]
"""
import json
import re
import sys
from pathlib import Path

from evals.fidelity import readings, token_class

FIGURE = re.compile(r"[A-Z0-9][A-Z0-9.,/\-]*\d[A-Z0-9.,/\-]*[A-Z0-9]")


def squeeze(text: str) -> str:
    return re.sub(r"[\s|]+", "", text)


def figures(text: str) -> set[str]:
    return {m for m in FIGURE.findall(squeeze_lines(text)) if sum(c.isdigit() for c in m) >= 3}


def squeeze_lines(text: str) -> str:
    # spaces inside a figure (an IBAN in groups) are dropped, words stay apart
    return re.sub(r"(?<=[0-9A-Z]) (?=[0-9A-Z])", "", text)


def main() -> None:
    out, first, seconds = Path(sys.argv[1]), sys.argv[2], sys.argv[3:]
    truth = json.loads((out / "truth.json").read_text(encoding="utf-8"))
    other = {s: {(n, v): t for n, v, t, _ in readings(out / s)} for s in seconds}
    rows = []
    for name, variant, text, flagged in readings(out / first):
        verdicts = [token_class(token, text)[0] for token, _ in truth[name]["keys"]]
        wrong = sum(v in ("altered", "missing") for v in verdicts)
        silent = 0 if flagged else sum(v == "altered" for v in verdicts)
        mine = figures(text)
        disagree = {s: any(f not in squeeze(other[s].get((name, variant), "")) for f in mine) for s in seconds}
        rows.append((name, variant, flagged, wrong, silent, disagree))
    print(f"{len(rows)} pages; already marked {sum(r[2] for r in rows)}; with a wrong or missing key {sum(r[3] > 0 for r in rows)}; "
          f"silent errors {sum(r[4] for r in rows)} on {sum(r[4] > 0 for r in rows)} pages")
    rules = {s: (lambda d, s=s: d[s]) for s in seconds}
    if len(seconds) > 1:
        rules["any"] = lambda d: any(d.values())
        rules["all"] = lambda d: all(d.values())
    for label, rule in rules.items():
        marked = [r for r in rows if not r[2] and rule(r[5])]
        caught = sum(r[4] for r in marked)
        right = sum(r[3] == 0 for r in marked)
        unmarked = sum(not r[2] for r in rows)
        print(f"{label:16} newly marked {len(marked):3}/{unmarked} unmarked pages; silent errors caught {caught:3}; "
              f"of those pages all keys right {right}")


if __name__ == "__main__":
    main()
