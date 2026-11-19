"""An article number in the wrong source is a miss; absent sources do not disappear from recall."""
from types import SimpleNamespace

import pytest

from evals.retrieval_baseline import evaluate, ranking_metrics, summarize


def test_source_identity_and_missing_results_affect_ranking():
    expected = {("c.c.", "2043"), ("c.c.", "1218")}
    report = ranking_metrics(expected, [("c.p.", "2043"), ("c.c.", "2043")], 8)
    assert report["recall"] == .5
    assert report["mrr"] == .5
    assert 0 < report["ndcg"] < .5
    assert ranking_metrics(expected, [("c.c.", "2043")], 8)["ndcg"] < 1
    assert ranking_metrics(expected, [], 8)["recall"] == 0


def test_duplicate_retrieved_items_cannot_inflate_recall():
    report = ranking_metrics({("c.c.", "2043")}, [("c.c.", "2043")] * 8, 8)
    assert report["recall"] == report["ndcg"] == 1


def test_missing_corpus_target_stays_in_overall_denominator():
    library = SimpleNamespace(search_articles=lambda query, limit: [], citations=lambda text: [],
                              article=lambda act, num: None, has_act=lambda act: False)
    case = {"id": "x", "category": "privacy", "question": "Q",
            "must_retrieve": [{"source": "gdpr", "num": "6"}]}
    row = evaluate(library, case, 8)
    assert not row["all_targets_available"]
    assert row["recall"] == 0
    assert summarize([row])["n"] == 1
    case["must_retrieve"][0]["source"] = "not-mapped"
    with pytest.raises(ValueError, match="unmapped"):
        evaluate(library, case, 8)
