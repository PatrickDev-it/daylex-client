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
    plan = SimpleNamespace(request=prompt, prompt=prompt, public_goals=goals, brief=None)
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


SIX_TOPICS = ("Redigi una relazione per il cliente Alfa S.r.l. di sei pagine, una pagina per ciascun tema: 1) recesso dal "
              "contratto di fornitura; 2) penale per il ritardo nelle consegne; 3) garanzia per i vizi della merce; "
              "4) risoluzione per inadempimento; 5) interessi moratori ex D.Lgs. 231/2002; 6) foro competente. Per ogni "
              "tema cerca le norme applicabili e citale.")


def test_the_topics_a_request_numbers_are_its_topics():
    assert query_plan.topics(SIX_TOPICS) == [
        'recesso dal contratto di fornitura', 'penale per il ritardo nelle consegne', 'garanzia per i vizi della merce',
        'risoluzione per inadempimento', 'interessi moratori ex D.Lgs. 231/2002', 'foro competente']
    assert query_plan.topics('Scrivi due punti: 1) recesso; 2) penale.') == []
    assert query_plan.topics('Quale termine prevede la norma? Rispondi in 3) parole, 1) e 5) esempi.') == []
    assert query_plan.topics('Una diffida per la fattura 12/2026 di 8.200 euro.') == []


def test_only_a_request_that_numbers_its_topics_is_asked_to_spread_its_citations():
    assert query_plan.messages('Quale termine prevede la norma?')[0]['content'] == query_plan.SYSTEM
    system = query_plan.messages(SIX_TOPICS)[0]['content']
    assert system.startswith(query_plan.SYSTEM) and 'almeno una citazione per ciascun tema' in system


def test_every_numbered_topic_reaches_the_evidence():
    # Measured 2026-11-27 on the dedicated host: for six numbered topics, 15 of the 20 candidates were off topic and no
    # article of the c.p.c. reached the model; a search on each topic found the sources of five of them.
    from daylex_server.kit.retrieval import Candidate, RetrievalResult, digest

    def candidate(key):
        return Candidate(key, 'scope', digest(key), key, {'act': 'fixture', 'num': key})

    plan = {'queries': ['recesso contratto fornitura', 'penale ritardo consegne'], 'citations': []}
    # The model's rewrite found art. 1382 c.c. first: it stays ahead of the search on the whole request.
    found = {query: candidate(f'source-{n}') for n, query in enumerate([*query_plan.topics(SIX_TOPICS), *plan['queries']])}

    class Provider:
        scope = 'scope'
        def retrieve(self, query, *, limit, mode):
            others = tuple(candidate(f'{query}-{n}') for n in range(39))
            return RetrievalResult((found[query], *others) if query in found else others, mode, mode)

    result, stats = query_plan.retrieve(Provider(), SIX_TOPICS, plan)
    assert {c.id for c in found.values()} <= {c.id for c in result.items} and len(result.items) == 20
    assert stats['topics'] == 6 and stats['branches'] == 9
    _, single = query_plan.retrieve(Provider(), 'recesso dal contratto di fornitura', plan)
    assert 'topics' not in single and single['branches'] == 3
