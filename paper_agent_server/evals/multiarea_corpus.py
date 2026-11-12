"""Balanced development/challenge corpus with family-level provenance and explicit coverage limits."""
from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass

from .legal_domains import DOMAINS
from .semantic_gold import Example, Source

VERSION = "multiarea-synthetic-v1"
OPERATORS = ("quote", "altered_quote", "amount", "altered_amount", "date", "altered_date", "missing_page",
             "semantic_supported", "semantic_contradiction", "semantic_insufficient")
PROVENANCE = {"kind": "agent_authored_synthetic", "client_data": False, "external_sources": [],
              "expert_reviewed": False, "blind_holdout": False, "training_authorized": False,
              "original_format": "UTF-8 text fixture; filename is a logical locator, not an uploaded PDF"}
# These dimensions require real documents, applicable law and specialist review; zero is an actual gap.
REQUIRED_LEGAL_TASKS = ("applicable_law", "temporal_law", "jurisdiction", "procedural_deadlines",
                      "legal_remedies", "legal_drafting", "multi_document_conflicts", "agent_tool_execution",
                      "retrieval_recall", "ocr_long_documents", "prompt_injection", "professional_review")


@dataclass(frozen=True)
class Case:
    domain: str
    axis: str
    family: str
    split: str
    layer: str
    expected_check: str | None
    example: Example

    def record(self) -> dict:
        row = asdict(self)
        row["sources_sha256"] = {s.name: hashlib.sha256(s.text.encode("utf-8")).hexdigest()
                                 for s in self.example.sources}
        return row


def cases() -> tuple[Case, ...]:
    result = []
    for domain in DOMAINS:
        for index, (fact, contrary) in enumerate(domain.scenarios):
            family = f"{domain.axis}-{domain.key}-{index + 1}"
            name = f"{family}.txt"
            # Isolated fields avoid implying that an arbitrary amount is a statutory fee or a damage award.
            text = f"{fact}\nImporto dichiarato nella scheda: euro 1.230,00. Data della scheda: 12/03/2026."
            source = Source("case", name, text)
            cite = f" [{name}, p. 1]."
            checks = (
                ("quote", f"Il documento riporta «{fact.rstrip('.')}»" + cite, "entailed", "traceable"),
                ("altered_quote", f"Il documento riporta «{contrary.rstrip('.')}»" + cite, "contradicted", "unsupported"),
                ("amount", "L'importo dichiarato nella scheda è di 1.230,00 euro" + cite, "entailed", "traceable"),
                ("altered_amount", "L'importo dichiarato nella scheda è di 9.870,00 euro" + cite, "contradicted", "unsupported"),
                ("date", "La data della scheda è 12/03/2026" + cite, "entailed", "traceable"),
                ("altered_date", "La data della scheda è 15/07/2025" + cite, "contradicted", "unsupported"),
                ("missing_page", f"Il documento riporta «{fact.rstrip('.')}» [{name}, p. 99].", "insufficient", "unsupported"),
                ("semantic_supported", fact.rstrip('.') + cite, "entailed", None),
                ("semantic_contradiction", contrary.rstrip('.') + cite, "contradicted", None),
                ("semantic_insufficient", "Il documento reca una firma digitale verificata" + cite, "insufficient", None),
            )
            for operator, claim, gold, expected in checks:
                result.append(Case(domain.key, domain.axis, family, "development" if index == 0 else "challenge",
                                   "structural" if expected else "semantic", expected,
                                   Example(f"{family}-{operator}", operator, (source,), claim, gold)))
    validate(result)
    return tuple(result)


def validate(rows: list[Case] | tuple[Case, ...]) -> None:
    if not rows or len({r.example.key for r in rows}) != len(rows):
        raise ValueError("empty corpus or duplicate case id")
    expected = {(d.axis, d.key) for d in DOMAINS}
    counts = Counter((r.axis, r.domain) for r in rows)
    if set(counts) != expected or len(set(counts.values())) != 1:
        raise ValueError("missing domain or unequal coverage")
    families, hashes = defaultdict(set), defaultdict(set)
    for row in rows:
        families[row.family].add(row.split)
        for source in row.example.sources:
            hashes[hashlib.sha256(source.text.encode("utf-8")).hexdigest()].add(row.split)
    if any(len(s) != 1 for s in (*families.values(), *hashes.values())):
        raise ValueError("source family leaked across splits")
    expected_families = {f"{d.axis}-{d.key}-{i + 1}" for d in DOMAINS for i in range(len(d.scenarios))}
    if set(families) != expected_families:
        raise ValueError("missing source family")
    for family in families:
        group = [r for r in rows if r.family == family]
        if Counter(r.example.aspect for r in group) != Counter(OPERATORS):
            raise ValueError("missing or repeated operator")
        if any(r.split not in {"development", "challenge"} for r in group):
            raise ValueError("unknown split")


def manifest(rows: tuple[Case, ...]) -> dict:
    records = [r.record() for r in rows]
    digest = hashlib.sha256(json.dumps(records, ensure_ascii=False, sort_keys=True,
                                       separators=(",", ":")).encode("utf-8")).hexdigest()
    return {"version": VERSION, "sha256": digest, "provenance": PROVENANCE, "cases": len(rows),
            "source_families": len({r.family for r in rows}), "operators": sorted({r.example.aspect for r in rows}),
            "splits": dict(Counter(r.split for r in rows)),
            "domains": [{"axis": d.axis, "key": d.key, "label": d.label, "weight_within_axis": 1,
                         "families": len(d.scenarios), "legal_tasks": {task: 0 for task in REQUIRED_LEGAL_TASKS}}
                        for d in DOMAINS], "rows": records}
