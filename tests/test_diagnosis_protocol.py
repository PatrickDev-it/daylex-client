from collections import Counter

from evals.evidence_causal import ARMS, cases, supplied
from evals.guided_cases import cases as retrieval_cases


def test_causal_labels_depend_only_on_the_evidence_delivered():
    examples = cases()
    assert len(examples) == 192
    assert set(Counter(e.aspect for e in examples).values()) == {4}
    assert len({e.aspect for e in examples}) == 48
    for e in examples:
        assert supplied(e, 'minimal').sources == e.sources
        assert supplied(e, 'consulted').sources[:-1] == e.sources
        assert supplied(e, 'initial').gold == ('entailed' if e.gold == 'conflict' else 'insufficient')
        assert all(supplied(e, a).claim == e.claim for a in ARMS)


def test_retrieval_questions_keep_independent_equal_domain_axes():
    examples = retrieval_cases()
    assert len({e['id'] for e in examples}) == 96
    assert Counter(e['axis'] for e in examples) == {'area': 64, 'sector': 32}
    assert set(Counter((e['axis'], e['domain']) for e in examples).values()) == {2}
