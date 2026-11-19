from paperagent_server.agent.semantic_review import validate


def row(label='entailed', evidence=None, index=0):
    return {'index': index, 'label': label, 'evidence': evidence if evidence is not None else [
        {'source_id': 'a', 'quote': 'saldo pagato'}]}


def test_quote_must_belong_to_the_named_source_and_be_literal():
    sources = {'a': 'saldo pagato', 'b': 'saldo insoluto'}
    assert validate({'results': [row()]}, ['saldo pagato'], sources)[0] == ['entailed']
    bad = row(evidence=[{'source_id': 'b', 'quote': 'saldo pagato'}])
    assert validate({'results': [bad]}, ['saldo pagato'], sources)[0] == ['invalid']
    assert validate({'results': [row(evidence=[])]}, ['saldo pagato'], sources)[0] == ['invalid']


def test_conflict_requires_distinct_sources_and_duplicates_clear_nothing():
    sources = {'a': 'saldo pagato', 'b': 'saldo insoluto'}
    conflict = row('conflict')
    assert validate({'results': [conflict]}, ['saldo pagato'], sources)[0] == ['invalid']
    conflict['evidence'].append({'source_id': 'b', 'quote': 'saldo insoluto'})
    assert validate({'results': [conflict]}, ['saldo pagato'], sources)[0] == ['conflict']
    assert validate({'results': [row(), row()]}, ['saldo pagato'], sources)[0] == ['invalid']
    assert validate({'results': []}, ['saldo pagato'], sources)[0] == ['invalid']


def test_evaluation_errors_are_not_removed_from_accuracy_denominator():
    from evals.semantic_judge import summarize
    rows = [{'key': 'a', 'gold': 'entailed', 'label': 'entailed', 'seconds': 1, 'quote_in_sources': True},
            {'key': 'b', 'gold': 'contradicted', 'label': 'error', 'seconds': 2}]
    result = summarize(rows)
    assert result['accuracy'] == .5 and result['missed_contradictions'] == 1
    assert result['invalid_or_error'] == 1


def test_parity_corpus_keeps_all_areas_and_sectors_equal():
    from collections import Counter

    from evals.semantic_parity import EXAMPLES
    counts = Counter(e.aspect for e in EXAMPLES)
    assert len(counts) == 48 and set(counts.values()) == {8}
    assert Counter(e.gold for e in EXAMPLES) == dict.fromkeys(
        ('entailed', 'contradicted', 'insufficient', 'conflict'), 96)


def test_prompt_separates_source_id_from_its_description():
    import json

    from paperagent_server.agent.semantic_review import prompt
    data = json.loads(prompt(['frase'], {'s0': 'testo'}, descriptions={'s0': 'case | atto.pdf | p. 1'}))
    assert data['fonti'] == [{'source_id': 's0', 'description': 'case | atto.pdf | p. 1', 'text': 'testo'}]
