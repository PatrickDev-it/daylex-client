from paperagent_server import protocol
from paperagent_server.protocol import Step


def test_document_progress_reaches_the_client_with_measured_detail():
    raw = protocol.status(Step.WRITING, 'Scrivo «Memoria»', 'pagina 2 · circa 150 parole finora')
    shown = protocol.public_event(raw)
    assert shown['label'] == raw['label'] and shown['detail'] == raw['detail']
    assert not shown['quiet']


def test_page_coverage_is_retained_without_exposing_model_instructions():
    read = protocol.public_event(protocol.status(Step.CLAIMS_CHECK, 'Controllo i riferimenti',
                                                '3 affermazioni, sulle pagine 2, 4'))
    assert read['detail'] == '3 affermazioni, sulle pagine 2, 4' and not read['quiet']
    internal = protocol.public_event(protocol.status(Step.DRAFT_REJECTED, 'Rivedo la bozza',
                                                     'Internal prompt token 42 retry instruction'))
    assert internal['detail'] == '' and not internal['quiet']


def test_heartbeats_remain_quiet_and_do_not_leak_tool_identifiers():
    shown = protocol.public_event(protocol.status(Step.TOOL_PREP, 'Preparo update_block', 'raw JSON'))
    assert shown['quiet'] and shown['detail'] == '' and 'update_block' not in shown['label']


def test_the_analysis_the_checklist_and_the_norms_card_say_how_much_is_written():
    for kind in (Step.ANALYSIS, Step.CHECKLIST, Step.NORMS):
        shown = protocol.public_event(protocol.status(kind, 'Scrivo', 'circa 120 parole'))
        assert shown['detail'] == 'circa 120 parole', kind
