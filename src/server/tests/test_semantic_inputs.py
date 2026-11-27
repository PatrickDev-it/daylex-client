from daylex_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from daylex_server.agent.semantic_audit import sample
from daylex_server.kit.evidence import Evidence, Origin


def run_with(*evidence, sources=''):
    plan = Plan(session_id='test', history=[], messages=[], prompt_tokens=0, trimmed=[], sources=sources)
    return Run(plan, RunState(messages=[], consulted=list(evidence)), RunMetrics(), Session('test'))


def test_consulted_law_is_not_lost_after_admission():
    text = 'La norma richiede forma scritta, salvo la deroga espressa.'
    run = run_with(Evidence.of(Origin.LEGAL_AUTHORITY, text, scope='test'))
    _, sources = sample('La norma richiede forma scritta.', run)
    assert text in sources.values()


def test_a_corrected_document_is_audited_in_its_delivered_state():
    from daylex_server.agent.checks import Call

    old, new = "La fattura è saldata.", "La fattura non è saldata."
    run = run_with()
    run.state.calls = [Call("create_document", {"title": "Nota", "pages": [
        {"blocks": [{"type": "paragraph", "text": old}]}]}, {"ok": True}),
        Call("replace_text", {"find": old, "replace": new}, {"ok": True})]
    assert sample("", run)[0] == [new]


def test_source_tail_is_not_silently_removed():
    text = 'Premessa senza indicazioni. ' * 70 + 'La norma non si applica al caso.'
    _, sources = sample('La norma si applica al caso.', run_with(sources=text))
    assert text in sources.values()


def test_consulted_conflict_keeps_distinct_sources():
    first = Evidence.of(Origin.CASE_DOCUMENT, 'Il saldo è pagato.', name='A.txt', scope='test')
    second = Evidence.of(Origin.CASE_DOCUMENT, 'Il saldo non è pagato.', name='B.txt', scope='test')
    _, sources = sample('Il saldo è pagato.', run_with(first, second, first))
    assert sorted(sources.values()) == sorted([first.text, second.text])


def test_over_budget_does_not_certify_a_truncated_source():
    import asyncio

    from daylex_server.agent.semantic_audit import MAX_SOURCE_CHARS, observe
    run = run_with(sources='x' * (MAX_SOURCE_CHARS + 1))

    class NeverCalled:
        def structured(self, *args, **kwargs):
            raise AssertionError('incomplete evidence must not reach the judge')

    async def check():
        return [event async for event in observe(NeverCalled(), run, 'La norma si applica.')]

    assert asyncio.run(check()) == []
    assert run.metrics.semantic_audit['skippedEvidence'] == 1
    assert run.metrics.semantic_audit['sampled'] == 0


def test_source_packet_does_not_cross_case_scopes():
    from daylex_server.agent.semantic_audit import source_packet
    run = run_with(Evidence.of(Origin.CASE_DOCUMENT, 'Il saldo è pagato.', scope='other'))
    assert not source_packet(run).complete
    assert source_packet(run).sources == {}
