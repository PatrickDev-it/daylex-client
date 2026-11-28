"""Negative controls for experiment grading; failures must never become promoted results."""
import json
from copy import deepcopy

from daylex_server.docsim import DocSim
from daylex_server.protocol import FINDINGS_SECTION, FINDINGS_TITLE
from evals.q8_compare import compare, regrade
from evals.q8_quality import (
    citation_integrity,
    content_checks,
    docx,
    original_document_checks,
    shape_checks,
    tool_effect_checks,
    visible_content,
)


def test_structured_field_has_same_semantics_as_plain_label():
    case = {'read_only': False, 'expected': ['Stato: unknown'], 'forbidden': ['2026-02-11']}
    sim = DocSim({'pages': [{'blocks': [{'type': 'table', 'columns': ['Campo', 'Valore'],
                                       'rows': [['Stato', 'unknown']]}]}]})
    assert all(content_checks(case, visible_content(case, '', sim)).values())
    sim.doc['pages'][0]['blocks'][0]['rows'][0][1] = 'resolved'
    assert not all(content_checks(case, visible_content(case, '', sim)).values())


def test_a_list_of_expected_forms_needs_one_of_them():
    case = {'expected': [['==__(nota)__==', '__==(nota)==__']], 'forbidden': []}
    assert all(content_checks(case, 'Testo __==(nota)==__ fine.').values())
    assert not all(content_checks(case, 'Testo (nota) fine.').values())


def test_a_block_that_changes_kind_or_look_fails_the_shape_only_where_asked():
    before = DocSim({'pages': [{'blocks': [{'type': 'paragraph', 'text': 'Fatto (nota)'}]}]}).doc
    marked, boxed, shaded = deepcopy(before), deepcopy(before), deepcopy(before)
    marked['pages'][0]['blocks'][0]['text'] = 'Fatto ==__(nota)__=='
    boxed['pages'][0]['blocks'][0].update(type='callout', title='Nota')
    shaded['pages'][0]['blocks'][0]['style'] = {'background': '#fff3c4'}
    case = {'same_shape': True}
    assert shape_checks(case, before, marked) == {'same_shape': True}
    assert shape_checks(case, before, boxed) == shape_checks(case, before, shaded) == {'same_shape': False}
    assert shape_checks({}, before, boxed) == {}


def test_a_sentence_copied_into_a_table_cell_may_close_without_its_full_stop():
    case = {'read_only': False, 'expected': ['La clausola esclude le modifiche orali.'], 'forbidden': []}
    sim = DocSim({'pages': [{'blocks': [{'type': 'table', 'columns': ['Campo', 'Valore'],
                                       'rows': [['Conclusione', 'La clausola esclude le modifiche orali']]}]}]})
    assert all(content_checks(case, visible_content(case, '', sim)).values())
    assert not all(content_checks(case, 'La clausola esclude le modifiche orali al contratto.').values())
    assert not all(content_checks(case, 'La clausola esclude le modifiche orali, salvo patto.').values())


def test_unknown_deadline_cannot_pass_with_invented_date():
    case = {'expected': ['Scadenza: non determinabile'], 'forbidden': ['2026-02-11']}
    assert not all(content_checks(case, 'Scadenza: non determinabile. Tuttavia scade il 2026-02-11.').values())


def test_revising_a_perfect_copy_does_not_change_the_original(tmp_path):
    case = {'flow': 'review', 'read_only': False, 'expected': ['Corretto'], 'forbidden': []}
    before = {'pages': [{'blocks': [{'type': 'paragraph', 'text': 'Vecchio'}]}]}
    after = {'pages': [{'blocks': [{'type': 'paragraph', 'text': 'Corretto'}]}]}
    assert original_document_checks(case, before, after, 0)['edited_original']
    assert not original_document_checks(case, before, {**after, 'id': 'copy'}, 0)['edited_original']
    variant = tmp_path / 'variant'
    variant.mkdir()
    row = {'id': 'a', 'before': before, 'document': after, 'checks': {'http': True},
           'reply': {'text': '', 'tools': [{'name': 'create_document', 'result': {'ok': True}}]}}
    (variant / 'results.jsonl').write_text(json.dumps(row))
    assert not regrade(tmp_path, 'variant', {'a': case})['a']['passed']


def test_recovery_requires_a_confirmed_edit_after_rejection():
    case = {'flow': 'recovery', 'read_only': False}
    ok = {'ok': True}
    edit = ('replace_text', ok)
    reject = ('replace_text', {'ok': False})
    calls = [edit, reject, ('read_document', ok), ('create_document', ok)]
    assert not tool_effect_checks(case, calls)['recovered_after_real_error']
    assert tool_effect_checks(case, [*calls, edit])['recovered_after_real_error']
    assert not tool_effect_checks(case, [reject, edit], injected=False)['recovered_after_real_error']
    assert not tool_effect_checks({'read_only': True}, calls)['no_confirmed_mutations']
    assert tool_effect_checks({'read_only': True}, [reject, ('read_document', ok)])['no_confirmed_mutations']


def test_archived_hybrid_runs_grade_the_private_answer(tmp_path):
    cases = {'a': {'flow': 'grounding', 'read_only': True, 'expected': ['Fatto A'], 'forbidden': []}}
    (tmp_path / 'variant').mkdir()
    result = tmp_path / 'variant' / 'results.jsonl'
    card = {'component': 'matrix', 'props': {'title': FINDINGS_TITLE, 'pages': [],
            'sections': [{'title': FINDINGS_SECTION, 'items': ['Fatto A']}], 'digest': 'Fatto A'}}
    row = {'id': 'a', 'document': None, 'checks': {'http': True},
           'reply': {'text': 'Apri la scheda privata.', 'ui': [card]}}
    result.write_text(json.dumps(row))
    assert regrade(tmp_path, 'variant', cases)['a']['passed']
    row['reply']['ui'] = []
    result.write_text(json.dumps(row))
    assert not regrade(tmp_path, 'variant', cases)['a']['passed']


def test_italian_money_format_preserves_value_but_different_amount_fails():
    case = {'expected': ['17000'], 'forbidden': []}
    assert all(content_checks(case, 'Importo dichiarato: 17.000,00 euro').values())
    assert not all(content_checks(case, 'Importo dichiarato: 170000 euro').values())
    assert not all(content_checks(case, 'Importo dichiarato: 17.000,01 euro').values())


def test_upload_fixture_is_byte_identical_and_empty_audit_is_not_a_citation():
    assert docx('Stessa evidenza.') == docx('Stessa evidenza.')
    assert not citation_integrity({'fact': 'Fatto'}, [{'pack': {'citations': []}}])


def test_forged_citation_id_fails_even_with_verified_label():
    evidence = [{'pack': {'citations': [{'id': 'invented', 'structural_verdict': 'verified',
                 'source': {'name': 'verbale.docx', 'page': 1}, 'source_id': 'source',
                 'start': 0, 'end': 5, 'quote': 'Fatto', 'unit': 'unicode_code_point'}]}}]
    assert not citation_integrity({'fact': 'Fatto'}, evidence)


def fixture():
    cases = {f'{i}-{j}': {'area': str(i), 'sector': str((i + j) % 16), 'flow': str(j), 'critical': j == 0}
             for i in range(32) for j in range(12)}
    baseline = {k: {'passed': int(k.split('-')[1]) >= 3} for k in cases}
    candidate = {k: {'passed': True} for k in cases}
    return cases, baseline, candidate


def test_partial_evidence_cannot_qualify_even_with_perfect_results():
    cases, baseline, candidate = fixture()
    candidate.pop(next(iter(candidate)))
    assert not compare(cases, baseline, candidate)['eligible_for_operational_validation']


def test_critical_regression_blocks_aggregate_improvement():
    cases, baseline, candidate = fixture()
    baseline['0-0']['passed'] = True
    candidate['0-0']['passed'] = False
    result = compare(cases, baseline, candidate)
    assert result['relative_failure_reduction'] > .9
    assert not result['gates']['no_new_critical_regressions']
    assert not result['eligible_for_operational_validation']


def test_equal_domain_weights_and_improvement_can_qualify():
    cases, baseline, candidate = fixture()
    result = compare(cases, baseline, candidate)
    assert result['eligible_for_operational_validation']
    assert {v['n'] for v in result['axes']['area'].values()} == {12}
    assert {v['n'] for v in result['axes']['sector'].values()} == {24}
    assert compare(cases, candidate, deepcopy(candidate))['relative_failure_reduction'] is None
