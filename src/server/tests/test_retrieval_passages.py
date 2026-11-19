"""Passage evidence must survive article-level fusion and reranking."""
from dataclasses import replace

import pytest

from paperagent_server.kit.retrieval import Candidate, digest, fuse, rank


def test_full_article_is_not_silently_sent_to_a_prefix_only_reranker():
    text = ('Introduzione estranea. ' * 100) + 'La consegna richiede il collaudo scritto.'

    class Backend:
        def call(self, action, data):
            assert any('collaudo scritto' in t and len(t) <= 1100 for t in data['texts'])
            return {'scores': [1.0 for _ in data['texts']]}

    item = Candidate('a', 'public', digest(text), text)
    rank('collaudo scritto', [item], [], scope='public', mode='rerank', limit=1, backend=Backend())


def test_tail_passage_survives_fusion_and_is_scored_without_article_prefix():
    text = ('Introduzione estranea. ' * 100) + 'La consegna richiede il collaudo scritto.'
    start = text.index('La consegna')
    lexical = Candidate('a', 'public', digest(text), text)
    dense = replace(lexical, passages=((start, len(text)),))
    assert fuse([lexical], [dense], 'public')[0].passages == dense.passages

    class Backend:
        def call(self, action, data):
            assert action == 'rerank'
            assert any(t == text[start:] for t in data['texts'])
            assert all(len(t) < len(text) for t in data['texts'])
            return {'scores': [1.0 if 'collaudo' in t else 0.0 for t in data['texts']]}

    result = rank('collaudo scritto', [lexical], [dense], scope='public',
                  mode='rerank', limit=1, backend=Backend())
    assert result.items[0].text == text
    assert result.items[0].scores['rerank'] == 1
    assert result.items[0].record()['passages'][0]['unit'] == 'unicode_code_point'


@pytest.mark.parametrize('span', [(-1, 3), (0, 100), (3, 3), (True, 3)])
def test_invalid_span_is_rejected(span):
    with pytest.raises(ValueError, match='passage'):
        Candidate('a', 's', digest('fonte'), 'fonte', passages=(span,))
