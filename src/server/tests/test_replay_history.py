import pytest

from daylex_server.docsim import DocSim
from evals.legal_workflow_replay import restore_prefix


def test_resume_uses_confirmed_edits_and_the_visible_private_result():
    sim = DocSim({'pages': [{'blocks': [{'type': 'paragraph', 'text': 'Prima'}]}]})
    events = []
    for call_id, source, target, accepted in [('a', 'Prima', 'Seconda', True), ('b', 'Seconda', 'Terza', False)]:
        events.extend([{'type': 'tool_call', 'id': call_id, 'name': 'replace_text',
                        'arguments': {'find': source, 'replace': target}},
                       {'type': 'eval_tool_result', 'callId': call_id, 'result': {'ok': accepted}}])
    turn = {'turn': 1, 'prompt': 'Aggiorna.', 'reply': 'Fatto.', 'historyText': 'Scheda privata.', 'events': events}
    assert restore_prefix([turn], 2, sim)[-1]['text'] == 'Scheda privata.'
    assert sim.blocks('paragraph')[0]['text'] == 'Seconda'
    with pytest.raises(ValueError, match='prerequisite'):
        restore_prefix([turn], 3, sim)
