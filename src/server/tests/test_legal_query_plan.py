import asyncio
from types import SimpleNamespace

import pytest
from test_temporal_obligations import NEW, OLD, database

from daylex_server.agent.pipeline import Phases
from daylex_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
from daylex_server.legal import query_plan
from daylex_server.legal.retrieval import LegalProvider


def test_a_new_query_can_contribute_evidence_without_agreement_from_the_original_branch():
    from daylex_server.kit.retrieval import Candidate, RetrievalResult, digest

    def candidate(key):
        return Candidate(key, 'scope', digest(key), key, {'act': 'fixture', 'num': key})

    common = [candidate(f'common-{n}') for n in range(40)]
    needle = candidate('distinct-relevant-source')
    class Provider:
        scope = 'scope'
        def retrieve(self, query, *, limit, mode):
            if query == 'original':
                return RetrievalResult(tuple(common), mode, mode)
            return RetrievalResult((*common[:2], needle, *common[2:39]), mode, mode)

    result, _ = query_plan.retrieve(Provider(), 'original', {'queries': ['new perspective'], 'citations': []})
    assert needle.id in {c.id for c in result.items}
    assert {c.id for c in common[:8]} <= {c.id for c in result.items}


class EmptyBackend:
    def call(self, action, data):
        return {'release_id': 'fixture', 'items': []}


def test_model_hints_cannot_inject_text_or_bypass_historical_scope(tmp_path):
    library = database(tmp_path, [OLD, NEW])
    plan = {'queries': [], 'citations': ['art. 183 c.p.c.', 'art. 9999 c.p.c.']}
    provider = LegalProvider(library, as_of='2020-01-01', backend=EmptyBackend())
    result, stats = query_plan.retrieve(provider, 'termine processuale', plan)
    assert len(result.items) == 1 and result.items[0].text == OLD['text']
    assert stats['unresolvedHints'] == 1
    assert NEW['text'] not in query_plan.render(provider, result)
    unknown = LegalProvider(library, as_of='1900-01-01', backend=EmptyBackend())
    assert not query_plan.retrieve(unknown, 'termine processuale', plan)[0].items
    scoped = LegalProvider(library, acts=('c.p.',), backend=EmptyBackend())
    assert not query_plan.retrieve(scoped, 'termine processuale', plan)[0].items


@pytest.mark.parametrize('data', [None, {'queries': [], 'citations': [], 'text': 'norma inventata'},
                                  {'queries': ['x'] * 3, 'citations': []},
                                  {'queries': [], 'citations': [True]}])
def test_query_plan_boundary_rejects_unbounded_or_nontext_instructions(data):
    with pytest.raises(ValueError):
        query_plan.validate(data)


def test_failed_planning_preserves_admitted_messages_and_evidence(tmp_path):
    library = database(tmp_path, [OLD, NEW])
    plan = Plan(session_id='s', history=[], messages=[{'role': 'user', 'content': 'RICHIESTA: termine?'}],
                prompt_tokens=0, trimmed=[], prompt='Quale termine prevede la norma?')
    run = Run(plan, RunState.start(plan), RunMetrics(), Session('s'))
    class Admission:
        async def fits_structured(self, *args):
            return True
    class Scheduler:
        async def structured(self, *args, **kwargs):
            yield {'type': 'json', 'data': {'queries': [], 'citations': [], 'text': 'inventato'}}
    phases = Phases(Scheduler(), Admission(), library, SimpleNamespace())
    async def check():
        return [e async for e in phases.retrieve_law(run)]
    asyncio.run(check())
    assert run.state.messages == plan.messages and not run.state.consulted
    assert run.metrics.legal_retrieval == {'failed': 1}


@pytest.mark.parametrize(("prompt", "goals", "expected"), [
    ("Puoi ricontrollare gli importi?", ("calculate",), False),
    ("Quale termine prevede la norma?", ("answer",), True),
    ("Cerca le fonti applicabili.", ("research",), True),
    ("Evidenzia gli appunti tra parentesi.", ("research",), False),
])
def test_only_relevant_library_work_enters_the_schedule(prompt, goals, expected):
    phases = Phases(None, None, SimpleNamespace(available=True), None)
    plan = SimpleNamespace(request=prompt, prompt=prompt, public_goals=goals)
    assert phases.needs_law(SimpleNamespace(plan=plan)) is expected


@pytest.mark.parametrize('enabled', [False, True])
def test_run_manager_invokes_planning_only_when_configured(tmp_path, monkeypatch, enabled):
    import dataclasses

    import test_runs
    called = []
    original_settings = test_runs._settings
    monkeypatch.setattr(test_runs, '_settings', lambda *args, **kwargs:
                        dataclasses.replace(original_settings(*args, **kwargs), legal_query_planning=enabled))
    async def phase(self, run):
        called.append(run.plan.prompt)
        yield {'type': 'ping'}
    monkeypatch.setattr(Phases, 'retrieve_law', phase)
    test_runs._run(tmp_path, 'Leggi la richiesta.', [('text', 'La richiesta è stata letta.')])
    assert len(called) == int(enabled)
