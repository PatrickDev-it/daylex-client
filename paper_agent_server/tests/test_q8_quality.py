"""Negative controls for experiment grading; failures must never become promoted results."""
from copy import deepcopy

from evals.q8_compare import compare
from evals.q8_quality import citation_integrity, content_checks, docx, visible_content
from paperagent_server.docsim import DocSim


def test_structured_field_has_same_semantics_as_plain_label():
    case = {'read_only': False, 'expected': ['Stato: unknown'], 'forbidden': ['2026-02-11']}
    sim = DocSim({'pages': [{'blocks': [{'type': 'table', 'columns': ['Campo', 'Valore'],
                                       'rows': [['Stato', 'unknown']]}]}]})
    assert all(content_checks(case, visible_content(case, '', sim)).values())
    sim.doc['pages'][0]['blocks'][0]['rows'][0][1] = 'resolved'
    assert not all(content_checks(case, visible_content(case, '', sim)).values())


def test_unknown_deadline_cannot_pass_with_invented_date():
    case = {'expected': ['Scadenza: non determinabile'], 'forbidden': ['2026-02-11']}
    assert not all(content_checks(case, 'Scadenza: non determinabile. Tuttavia scade il 2026-02-11.').values())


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
