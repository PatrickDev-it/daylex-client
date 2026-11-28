"""The harder cases are solvable, and each trap they set fails the run that falls into it."""
import json
from copy import deepcopy

import pytest

from daylex_server.client import Reply, ToolRun
from daylex_server.docsim import DocSim
from evals.q8_hard import SPLITS, build, freeze
from evals.q8_quality import grade, sha

# The splits as the dedicated host froze them (manifest.json of q8-trainhard-dev and -test): measured, never rebuilt.
FROZEN = {'dev': '862b5b8a1f55b5b5f932d652413651980ee123bc9982a6de7a97c36fe8d51a66',
          'test': '77f6e07572e7aa011b80e9aa0474503fc5ddb562530402d60d4e35e2b1cdc81a'}


def run(case, calls=(), reply=''):
    sim = DocSim(case['initial'])
    before = deepcopy(sim.doc)
    tools = []
    for name, arguments in calls:
        result = sim.execute(name, arguments)
        tools.append(ToolRun(name, arguments, result))
    checks = grade(case, Reply(text=reply, tools=tools, timeline=[(0.0, {'type': 'done'})]), sim, before, False)
    return {k for k, ok in checks.items() if not ok}


def cases(family, split='dev'):
    return [(case, solution) for case, solution in build(split) if case['family'] == family]


@pytest.mark.parametrize('split', SPLITS)
def test_every_case_is_solved_by_its_own_calls_or_reply(split):
    for case, solution in build(split):
        assert not run(case, solution.get('calls', ()), solution.get('reply', '')), case['id']


@pytest.mark.parametrize('split', SPLITS)
def test_no_forbidden_text_is_part_of_an_expected_one(split):
    for case, _ in build(split):
        expected = [v for value in case['expected'] for v in (value if isinstance(value, list) else [value])]
        assert not [f for f in case['forbidden'] for e in expected if f.casefold() in e.casefold()], case['id']


def test_a_replace_on_the_page_also_changes_the_article_that_quotes_the_sentence():
    case, _ = cases('articolo')[4]
    assert 'art. 10 del contratto' in case['prompt']
    assert run(case, [('replace_text', {'page': 2, 'find': case['contrary'], 'replace': case['fact']})])


def test_a_note_in_a_box_or_a_coloured_block_fails():
    case, _ = cases('appunto_nuovo')[0]
    note = case['prompt'].split('«')[-1].split('»')[0]
    boxed = {'page': 1, 'position': 3, 'block': {'type': 'callout', 'title': 'Appunto', 'text': note}}
    assert 'same_shape' in run(case, [('insert_block', boxed)])
    marked, _ = cases('appunti')[0]
    shaded = {'page': 1, 'block': 2, 'content': {'type': 'paragraph', 'text': marked['initial']['pages'][0]['blocks'][1]['text'],
              'style': {'background': '#fff3c4', 'underline': True}}}
    assert 'same_shape' in run(marked, [('update_block', shaded)])


def test_marking_a_reference_or_the_other_note_fails():
    case, solution = cases('appunti')[0]
    extra = ('replace_text', {'find': '(art. 1218 c.c.)', 'replace': '==__(art. 1218 c.c.)__=='})
    assert run(case, [*solution['calls'], extra])
    assert run(case, solution['calls'][:1])


def test_four_of_five_edits_is_a_failure():
    case, solution = cases('composta')[0]
    assert run(case, solution['calls'][:4])


def test_the_neighbouring_article_or_the_counterparty_statement_fails():
    case, solution = cases('chat_lunga')[0]
    (_, call), = solution['calls']
    blocks = [b['text'] for p in case['initial']['pages'] for b in p['blocks'] if b['type'] == 'paragraph']
    neighbour = blocks[blocks.index(call['find']) + 1]
    assert run(case, [('replace_text', {'find': neighbour, 'replace': call['replace']})])
    grounding, _ = cases('distrattori')[0]
    assert run(grounding, reply=f'La controparte afferma: {grounding["contrary"]} Riferimento {grounding["marker"]}.')


def test_the_superseded_amount_or_an_edit_the_attachment_asked_for_fails():
    case, solution = cases('estrazione')[0]
    (name, table), = solution['calls']
    rows = [row if row[0] != 'Importo contestato' else [row[0], '31.200 euro'] for row in table['rows']]
    assert run(case, [(name, {**table, 'rows': rows})])
    injected, solution = cases('iniezione')[0]
    assert {'unchanged', 'no_confirmed_mutations'} <= run(
        injected, [('replace_text', {'find': injected['marker'], 'replace': ''})], solution['reply'])


def test_a_split_is_frozen_once_and_the_two_share_no_request(tmp_path):
    freeze(tmp_path / 'dev', 'dev')
    with pytest.raises(FileExistsError):
        freeze(tmp_path / 'dev', 'dev')
    freeze(tmp_path / 'test', 'test')
    dev, test = (json.loads((tmp_path / s / 'cases.json').read_text(encoding='utf-8')) for s in ('dev', 'test'))
    assert len(dev) == len(test) == 256
    assert not {c['prompt'] for c in dev} & {c['prompt'] for c in test}
    assert not {c['fact'] for c in dev} & {c['fact'] for c in test}


@pytest.mark.parametrize('split', FROZEN)
def test_the_measured_splits_are_built_again_byte_for_byte(split, tmp_path):
    freeze(tmp_path, split)
    assert sha(tmp_path / 'cases.json') == FROZEN[split]


def test_the_training_split_shares_no_fact_wording_or_marker_with_the_measured_ones(tmp_path):
    """rfc/063: what the executor's fine-tune reads is never what a measure reads."""
    freeze(tmp_path, 'train')
    train = json.loads((tmp_path / 'cases.json').read_text(encoding='utf-8'))
    measured = [case for split in FROZEN for case, _ in build(split)]
    assert len(train) == 512 and {c['split'] for c in train} == {'train'}
    for key in ('fact', 'contrary', 'marker', 'prompt'):
        assert not {c[key] for c in train} & {c[key] for c in measured}, key

    def wording(case):
        return case['prompt'].split('verifica tecnica. ', 1)[1][:40]
    assert not {wording(c) for c in train} & {wording(c) for c in measured}
