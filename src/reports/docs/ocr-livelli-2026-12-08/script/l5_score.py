"""08-12, rfc/071: the saved readings of SET/FOLDER as the checks of OLD and of NEW leave them (l5_marks.py): each
version's text (a look-alike put back) and its marks, on top of what each reading already said. A key altered on a
reading not marked is silent. Reports the silent keys under each, the readings NEW marks and OLD did not, with what was
named and whether an altered key was on them (caught) or none (a false alarm), the keys NEW put right, and the silent
keys NEW leaves.

    python l5_score.py SET FOLDER OLD.json NEW.json
"""
import json
import re
import sys
from collections import Counter
from pathlib import Path

from evals import fidelity as fx


def severity(token: str, kind: str, wrote: str) -> str:
    """`value` when what a person acts on changed: a character of a code, a digit of anything else, a reference's
    section or letter (Sez. V, lett. a)); `form` when only its marks, spaces or the letters of an abbreviation did."""
    flat, bare = re.sub(r"\s+", "", wrote), re.sub(r"\s+", "", token)
    if kind == "code":
        return "form" if re.sub(r"\W", "", bare).upper() in re.sub(r"\W", "", flat).upper() else "value"
    if re.sub(r"\D", "", bare) not in re.sub(r"\D", "", flat):
        return "value"
    for pattern in (r"Se[a-z]{0,2}\.?([A-Z][A-Za-z]*)", r"let+\.?([a-z])\)"):  # Sez. V read Sess. V is form
        want, got = re.findall(pattern, bare), re.findall(pattern, flat)
        if want and want != got[:len(want)]:
            return "value"
    return "form"

bench, folder = Path(sys.argv[1]), sys.argv[2]
old, new = (json.loads(Path(p).read_text(encoding="utf-8")) for p in sys.argv[3:5])
truth = json.loads((bench / "truth.json").read_text(encoding="utf-8"))
silent = {"old": 0, "new": 0}
caught, alarms, mended, left = [], [], [], []


def altered(name: str, text: str) -> dict[str, str]:
    return {token: wrote for token, _ in truth[name]["keys"]
            for verdict, wrote in [fx.token_class(token, text)] if verdict == "altered"}


for name, variant, _, flagged in fx.readings(bench / folder):
    stem = f"{name}__{variant}"
    named_old = [d for page in old[stem]["named"] for d in page]
    named_new = [d for page in new[stem]["named"] for d in page]
    wrong_old, wrong_new = (altered(name, "\n".join(v[stem]["pages"])) for v in (old, new))
    marked_old, marked_new = flagged or bool(named_old), flagged or bool(named_new)
    silent["old"] += 0 if marked_old else len(wrong_old)
    silent["new"] += 0 if marked_new else len(wrong_new)
    mended += [(stem, token, wrote) for token, wrote in wrong_old.items() if token not in wrong_new]
    if marked_new and not marked_old:
        (caught if wrong_new else alarms).append((stem, [d for d in named_new if d not in named_old], wrong_new))
    if not marked_new:
        kinds = dict(truth[name]["keys"])
        left += [(stem, token, wrote, kinds[token], severity(token, kinds[token], wrote))
                 for token, wrote in wrong_new.items()]
print(f"== {bench.name}/{folder}: silent keys {silent['old']} -> {silent['new']}, readings newly marked "
      f"{len(caught) + len(alarms)}: with an altered key {len(caught)}, without {len(alarms)}; keys put right "
      f"{len(mended)}")
for title, rows in (("caught", caught), ("false alarm", alarms)):
    for stem, named, wrong in rows:
        print(f"  {title:11} {stem:28} named {named} | altered {list(wrong)}")
for stem, token, wrote in mended:
    print(f"  put right  {stem:28} {token!r} was {wrote!r}")
for grade in ("value", "form"):
    print(f"  still silent, {grade}: {sum(s == grade for *_, s in left)}, by kind "
          f"{Counter(k for *_, k, s in left if s == grade).most_common()}")
for stem, token, wrote, kind, grade in left:
    print(f"  still silent {grade:5} {kind:7} {stem:28} {token!r} -> {wrote!r}")
