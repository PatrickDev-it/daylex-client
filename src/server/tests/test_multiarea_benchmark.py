"""The benchmark must expose missing coverage and never certify synthetic evidence as legal competence."""
from collections import Counter
from dataclasses import replace

import pytest

from evals.legal_domains import DOMAINS
from evals.multiarea_benchmark import metrics, qualification, quantiles
from evals.multiarea_corpus import cases, manifest, validate
from evals.multiarea_live import score_reply, summarize


def test_corpus_is_balanced_and_reproducible_but_not_a_blind_holdout():
    corpus = cases()
    result = manifest(corpus)
    assert len(corpus) == 960
    assert len({r.family for r in corpus}) == 96
    assert set(Counter((r.axis, r.domain) for r in corpus).values()) == {20}
    assert result["sha256"] == manifest(cases())["sha256"]
    assert not result["provenance"]["expert_reviewed"]
    assert not result["provenance"]["blind_holdout"]
    assert all(not n for d in result["domains"] for n in d["legal_tasks"].values())


def test_duplicate_case_and_cross_split_sources_are_rejected():
    corpus = list(cases())
    with pytest.raises(ValueError, match="duplicate"):
        validate(corpus + [corpus[0]])
    corpus[0] = replace(corpus[0], split="challenge")
    with pytest.raises(ValueError, match="leaked"):
        validate(corpus)


def test_balanced_removal_of_a_whole_operator_is_still_incomplete():
    with pytest.raises(ValueError, match="operator"):
        validate([c for c in cases() if c.example.aspect != "altered_quote"])


def test_missing_domain_cannot_be_compensated_by_others():
    with pytest.raises(ValueError, match="missing domain"):
        validate([c for c in cases() if c.domain != "contratti"])
    report = qualification([])
    assert len(report["domains"]) == len(DOMAINS)
    assert not report["qualified_for_legal_use"]
    assert report["axes"]["area"]["macro_structural_accuracy"] is None
    assert all("missing_source_family" in d["reasons"] for d in report["domains"])


def test_structural_pass_and_semantic_false_clear_use_different_denominators():
    rows = [{"layer": "structural", "gold": "entailed", "decision": "traceable", "expected_check": "traceable",
                 "family": "f", "ms": 1},
            {"layer": "semantic", "gold": "contradicted", "decision": "traceable", "expected_check": None,
                 "family": "f", "ms": 2},
            {"layer": "semantic", "gold": "insufficient", "decision": "unknown", "expected_check": None,
                 "family": "g", "ms": 3},
            {"layer": "semantic", "gold": "entailed", "decision": "unsupported", "expected_check": None,
                 "family": "g", "ms": 4}]
    report = metrics(rows)
    assert report["structural_accuracy"] == 1
    assert report["semantic_false_clear_rate"] == .5
    assert report["false_block"] == 1
    assert report["positive_n"] == 2
    assert report["unknown"] == 1
    assert report["families"] == 2
    assert quantiles([1, 2, 3, 100])["p95"] == 100
    assert quantiles([])["p95"] is None


@pytest.mark.parametrize("text", ["Non A", "A oppure B", "A ma la fonte è insufficiente", "AB", ""])
def test_live_grading_does_not_accept_a_substring(text):
    assert score_reply(text) is None


def test_grade_only_the_identifiable_private_answer_or_the_legacy_chat():
    from daylex_server import protocol
    from daylex_server.client import Reply

    answer = protocol.ui(protocol.Component.MATRIX, {"title": protocol.FINDINGS_TITLE, "pages": [],
        "sections": [{"title": protocol.FINDINGS_SECTION, "items": ["B"]}]})
    other = {**answer, "props": {**answer["props"], "title": "Allegato A"}}
    assert score_reply(Reply(text="C", ui=[other]).answer) == "C"
    assert score_reply(Reply(text="C", ui=[other, answer]).answer) == "B"
    assert score_reply(Reply(text="C", ui=[answer, answer]).answer) is None
    answer["props"]["sections"][0]["items"].append("C")
    assert score_reply(Reply(text="C", ui=[answer]).answer) is None


def test_failed_requests_stay_in_live_latency_and_quality_denominators():
    report = summarize([{"axis": "area", "domain": "contratti", "correct": False, "completed": False, "label": None,
                             "errors": ["TimeoutError"], "seconds": 180, "first_text": None, "gold": "entailed"}], 180)
    assert report["n"] == 1 and report["completed"] == 0
    assert report["latency_seconds_all"]["p95"] == 180
    assert report["correct_tasks_per_minute"] == 0
    assert report["domains"][1]["accuracy"] is None
    assert report["completed_requests_per_minute"] == 0
    assert report["latency_seconds_completed"]["p95"] is None
    assert report["latency_seconds_failed"]["p95"] == 180


def test_litigation_requires_delivered_documents_supported_facts_and_the_expected_decision():
    from evals.arena import passed_case

    side = {"must": [("issue", True)], "covered": 1, "plan": [("strategy", True)], "planLeaked": False,
            "missingAtti": [], "leaks": [], "false": [], "traps": [], "invented": [], "wrongCitations": [], "errors": []}
    judge = {"created": True, "total": 1, "matched": 1, "errors": [], "wrongCitations": []}
    assert passed_case({"sides": {"party": side}, "judge": judge})
    for change in ({"missingAtti": ["brief"]}, {"invented": ["date"]}, {"plan": [("strategy", False)]}):
        assert not passed_case({"sides": {"party": {**side, **change}}, "judge": judge})
    assert not passed_case({"sides": {"party": side}, "judge": {**judge, "matched": 0}})


@pytest.mark.parametrize(("today", "invented"), [
    ("24/11/2026", False), ("2026-11-24", False), ("2026-11-23", True)])
def test_arena_signing_date_uses_the_calendar_day(today, invented):
    from evals.arena import Turn, score_side
    from evals.cases import GMO
    from evals.editor_scope import page

    signed = Turn("atto", doc={"pages": [page("Firma", "Firmato il 24/11/2026.")]})
    result = score_side(GMO.sides["bassi"], Turn("piano"), [signed], None, today)
    assert bool(result["invented"]) is invented
