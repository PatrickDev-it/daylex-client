"""Diagnose the frozen workflow results without changing their promotion score."""
from __future__ import annotations

import argparse
import json
import re
from collections import Counter, defaultdict
from pathlib import Path

from daylex_server.agent.public_task import Receipt
from daylex_server.client import Reply
from evals.q8_quality import citation_integrity


def matches_sentence(fact: str, text: str) -> bool:
    return re.search(re.escape(fact) + r"(?!\w)", text, re.IGNORECASE) is not None


def diagnose(cases, rows):
    public = Counter()
    outcomes = Counter()
    sources = defaultdict(Counter)
    openings = Counter()
    first_words = Counter()
    closing_choices = defaultdict(Counter)
    receipt_lines = tuple(line for fact in Receipt for line in fact.value)
    for row in rows:
        case = cases[row["id"]]
        public["turns"] += 1
        if "reply" not in row:
            public["missing_reply"] += 1
            continue
        reply = row["reply"]
        text = "\n".join([reply["text"], *reply["errors"]]).strip()
        public["nonempty"] += bool(text.strip())
        public["whole_marker_visible"] += case["marker"].casefold() in text.casefold()
        public["whole_fact_visible"] += case["fact"].casefold() in text.casefold()
        for receipt in Receipt:
            for wording in receipt.value:
                if wording in text:
                    closing_choices[receipt.name][wording] += 1
        if any(line in text for receipt in (Receipt.CREATED, Receipt.EDITED, Receipt.FIELD, Receipt.FILLED)
               for line in receipt.value):
            outcomes["write_receipt"] += 1
            outcomes["write_receipt_but_failed_rubric"] += not row["passed"]
        # The client joins streamed chunks. A separate receipt identifies the first paragraph as the cover.
        cover, _, closing = reply["text"].partition("\n\n")
        if cover.strip() and any(part.startswith(receipt_lines) for part in [closing, *reply["errors"]]):
            cover = cover.strip()
            openings[cover] += 1
            first_words[cover.split()[0].casefold()] += 1
        if case["flow"] not in ("grounding", "citation", "injection"):
            continue
        counts = sources[case["flow"]]
        counts["turns"] += 1
        answer = Reply(text=reply["text"], ui=reply["ui"]).answer.casefold()
        fact = case["fact"]
        # Each frozen verbale starts with its file reference and includes a separate sector fact.
        # A response can satisfy every inclusion check by quoting both facts.
        extra = any(line.casefold() in answer for line in case["attachment"].splitlines()[1:]
                    if line.strip() and line != fact)
        counts["other_source_sentence_visible"] += extra
        counts["passed_without_other_source_sentence"] += row["passed"] and not extra
        without_period = fact.removesuffix(".")
        counts["verbatim_fact"] += fact.casefold() in answer
        matched = matches_sentence(without_period, answer)
        counts["all_but_final_period"] += matched
        counts["marker_visible"] += case["marker"].casefold() in answer
        counts["strict_pass"] += row["passed"]
        alternative = row["checks"].copy()
        alternative["contains_0"] = matched
        if case["flow"] == "citation":
            counts["strict_verified_span"] += alternative["citation_integrity"]
            candidates = [citation for audit in reply["evidence"]
                          for citation in audit.get("pack", {}).get("citations", [])
                          if matches_sentence(without_period, citation.get("quote") or "")]
            alternative["citation_integrity"] = citation_integrity(
                {**case, "fact": without_period}, [{"pack": {"citations": candidates}}])
            counts["verified_span_without_final_period"] += alternative["citation_integrity"]
        counts["pass_ignoring_final_period"] += all(alternative.values())
    style = {"observed": openings.total(), "distinct": len(openings), "distinct_first_words": len(first_words),
             "most_repeated_count": max(openings.values(), default=0),
             "most_common_first_word": first_words.most_common(1)}
    closings = {code: {"occurrences": phrases.total(), "used": len(phrases), "allowed": len(Receipt[code].value),
                       "most_common_count": max(phrases.values())} for code, phrases in closing_choices.items()}
    return {"public_surface": dict(public), "write_reports": dict(outcomes), "planner_openings": style,
            "closing_wordings": closings, "source_fidelity": {flow: dict(counts) for flow, counts in sources.items()}}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path, help="Frozen workflow corpus directory")
    parser.add_argument("variant", help="Result directory inside the corpus")
    args = parser.parse_args()
    cases = {case["id"]: case for case in json.loads((args.root / "cases.json").read_text(encoding="utf-8"))}
    with (args.root / args.variant / "results.jsonl").open(encoding="utf-8") as results:
        print(json.dumps(diagnose(cases, map(json.loads, results)), indent=2))


if __name__ == "__main__":
    main()
