"""Adversarial contracts for scope, versions, unavailable dense branches and resolvable spans."""
import hashlib
from dataclasses import replace

import pytest
from test_temporal_obligations import NEW, OLD, database

from paperagent_server.casefile import case_retrieval
from paperagent_server.casefile.case_retrieval import CaseProvider
from paperagent_server.casefile.fascicolo import Store
from paperagent_server.kit.evidence import Evidence, EvidencePack, Origin
from paperagent_server.kit.retrieval import BackendUnavailable, Candidate, LocalBackend, digest, fuse, rank
from paperagent_server.kit.retrieval_passages import chunks
from paperagent_server.legal.evidence import citation, verify_citation
from paperagent_server.legal.retrieval import LegalProvider


def item(key='a', scope='tenant-a', text='Il credito non è pagato.'):
    return Candidate(key, scope, digest(text), text)


def test_scope_rejected_before_ranking_even_on_fallback():
    with pytest.raises(ValueError, match='scope'):
        rank('credito', [item()], [item('b', 'tenant-b')], scope='tenant-a', mode='bm25', limit=4)


def test_same_id_cannot_alias_another_version():
    with pytest.raises(ValueError, match='collision'):
        fuse([item()], [item(text='Il credito è pagato.')], 'tenant-a')


def test_fusion_deduplicates_branch_votes_and_is_deterministic():
    result = fuse([item(), item()], [item('b'), item()], 'tenant-a')
    assert [c.id for c in result] == ['a', 'b']
    assert result[0].scores['rrf'] == 1 / 61 + 1 / 62
    assert result == fuse([item(), item()], [item('b'), item()], 'tenant-a')


class Broken:
    def call(self, *_args, **_kwargs):
        raise BackendUnavailable('offline')


def test_rerank_failure_retains_fusion_and_reports_degradation():
    result = rank('credito', [item()], [item('b')], scope='tenant-a', mode='rerank', limit=4, backend=Broken())
    assert result.effective_mode == 'rrf' and result.degraded == 'offline'
    assert len(result.items) == 2


@pytest.mark.parametrize('endpoint', ['https://example.com', 'http://localhost:8086',
                                     'http://127.0.0.1@evil.example', 'http://127.0.0.1/a',
                                     'http://127.0.0.1?target=external'])
def test_private_text_backend_cannot_leave_loopback(endpoint):
    with pytest.raises(ValueError):
        LocalBackend(endpoint)


@pytest.mark.parametrize('mode', ['bm25', 'dense', 'rrf', 'rerank'])
def test_unavailable_historical_source_never_returns_current(tmp_path, mode):
    library = database(tmp_path, [OLD, NEW])
    result = LegalProvider(library, as_of='1900-01-01', backend=Broken()).retrieve('termine', mode=mode)
    assert not result.items
    if mode != 'bm25':
        assert result.effective_mode == 'bm25' and result.degraded


def test_dense_version_mismatch_rejected(tmp_path):
    library = database(tmp_path, [OLD, NEW])
    class WrongVersion:
        def call(self, *_args, **_kwargs):
            return {'release_id': 'fixture', 'items': [{'act': 'c.p.c.', 'num': '183', 'score': .9,
                                                       'version': 'wrong'}]}
    result = LegalProvider(library, backend=WrongVersion()).retrieve('termine', mode='dense')
    assert result.degraded == 'dense_candidate_version_mismatch'
    assert not any(c.scores.get('dense') for c in result.items)


def test_case_authorization_precedes_dense_cache_and_removed_sources(tmp_path):
    store = Store(str(tmp_path))
    store.add('a', 'atto.txt', 'text/plain', b'Credito del cliente A di euro 700.', added=1)
    store.add('b', 'atto.txt', 'text/plain', b'Segreto del cliente B di euro 900.', added=1)
    store.add('a', 'rimosso.txt', 'text/plain', b'Fonte eliminata 300 euro.', added=2)
    store.delete('a', 'rimosso.txt')
    class Inspect:
        def call(self, action, body):
            assert action == 'private'
            assert body['scope'] == digest('a')
            assert len(body['passages']) == 1
            assert '700' in body['passages'][0]['text']
            return {'items': [{'id': body['passages'][0]['id'], 'score': .9}]}
    result = CaseProvider(store, 'a', backend=Inspect()).retrieve('credito', mode='rrf')
    assert len(result.items) == 1 and result.items[0].scope == 'a'
    assert CaseProvider(store, 'a', doc_ids=[]).retrieve('credito').items == ()


def test_backend_cannot_inject_foreign_private_id(tmp_path):
    store = Store(str(tmp_path))
    store.add('a', 'atto.txt', 'text/plain', b'Credito 700 euro.', added=1)
    class Inject:
        def call(self, *_args):
            return {'items': [{'id': 'foreign', 'score': 1}]}
    result = CaseProvider(store, 'a', backend=Inject()).retrieve('credito', mode='dense')
    assert result.degraded == 'invalid_dense_candidates'
    assert all(c.id != 'foreign' for c in result.items)


def test_citation_offsets_are_unicode_and_preserve_party_voice():
    source = Evidence.of(Origin.PRECEDENT, 'Premessa 😀\nLa parte nega il pagamento.', scope='a',
                         source_sha256='a' * 64, voice='parte ricorrente', name='sentenza.pdf', page=7)
    pack = EvidencePack((source,), 'a')
    ref = pack.quote(source.source_id, 'La parte nega il pagamento.')
    resolved = pack.resolve(ref.id)
    assert resolved['start'] == 11
    assert resolved['source']['voice'] == 'parte ricorrente'
    assert resolved['source']['origin'] == 'precedent'
    assert resolved['semantic_verdict'] == 'not_evaluated'
    assert resolved['original_byte_span'] is None
    assert pack.record()['citations'][0]['id'] == ref.id


@pytest.mark.parametrize('start,end', [(-1, 2), (0, 100), (2, 2), (True, 2)])
def test_invalid_span_is_rejected(start, end):
    source = Evidence.of(Origin.REQUEST, 'abc')
    with pytest.raises(ValueError):
        EvidencePack((source,)).cite(source.source_id, start, end)


def test_snapshot_tamper_and_cross_case_are_rejected():
    source = Evidence.of(Origin.CASE_DOCUMENT, 'Saldo non dovuto.', scope='a')
    with pytest.raises(ValueError, match='identity'):
        EvidencePack((replace(source, text='Saldo dovuto.'),), 'a')
    with pytest.raises(ValueError, match='scope'):
        EvidencePack((source,), 'b')


def test_repeated_quote_requires_explicit_offset():
    source = Evidence.of(Origin.REQUEST, 'no e no')
    pack = EvidencePack((source,))
    with pytest.raises(ValueError, match='ambiguous'):
        pack.quote(source.source_id, 'no')
    assert pack.cite(source.source_id, 5, 7).id != pack.cite(source.source_id, 0, 2).id


def test_snippet_offset_is_not_fabricated_as_a_page_offset():
    source = Evidence.of(Origin.CASE_DOCUMENT, 'Frammento nella pagina.', name='atto.pdf', page=5)
    pack = EvidencePack((source,))
    resolved = pack.resolve(pack.quote(source.source_id, 'Frammento').id)
    assert resolved['page_span'] is None
    assert resolved['locator_kind'] == 'provided_text'


def test_legal_citation_re_resolves_exact_historical_snapshot(tmp_path):
    library = database(tmp_path, [OLD, NEW])
    record = citation(library, 'c.p.c.', '183', '2020-01-01', quote=OLD['text'])
    assert verify_citation(library, record) == record
    assert record['source']['original_sha256'] == 'a' * 64
    for field, value in [('quote', NEW['text']), ('start', 1), ('id', 'citation:' + '0' * 64)]:
        with pytest.raises(ValueError):
            verify_citation(library, {**record, field: value})
    changed = {**record, 'locator': {**record['locator'], 'as_of': '2022-01-01'}}
    with pytest.raises(ValueError):
        verify_citation(library, changed)


def test_private_citation_rejects_deleted_or_foreign_source(tmp_path):
    store = Store(str(tmp_path))
    data = 'Importo 😀 di euro 400 non pagato.'.encode()
    store.add('a', 'atto.txt', 'text/plain', data, added=1)
    sha = hashlib.sha256(data).hexdigest()
    ref = store.citation('a', sha, 1, quote='euro 400 non pagato')
    assert store.citation('a', sha, 1, start=ref['start'], end=ref['end']) == ref
    with pytest.raises(ValueError):
        store.citation('b', sha, 1, quote='euro 400 non pagato')
    store.delete('a', 'atto.txt')
    with pytest.raises(ValueError):
        store.citation('a', sha, 1, quote='euro 400 non pagato')


def test_dense_chunking_covers_tail_and_preserves_exact_spans():
    text = 'testo con numero 123 e negazione non dovuto. ' * 100
    rows = list(chunks(text))
    covered = set()
    for start, end, piece in rows:
        assert piece == text[start:end]
        covered.update(range(start, end))
    assert covered == set(range(len(text)))


def test_rendering_round_trip_preserves_negation_numbers_and_quotation(monkeypatch):
    from paperagent_server.casefile import references

    text = 'Non risultano versati 500 euro: «pagamento non ricevuto» [atto.pdf, p. 2].'
    ids = {'atto.pdf': 'a' * 64}
    visible = references.verified_source_links(text, ids)
    assert references.evidence_notation(visible, ids) == text
    monkeypatch.setattr(references, 'source_links', lambda text, *_: text.replace('Non ', ''))
    with pytest.raises(ValueError, match='rendering'):
        references.verified_source_links(text, ids)


def test_api_citation_authentication_scope_and_tampering(tmp_path):
    from types import SimpleNamespace

    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from paperagent_server import app as api

    library = database(tmp_path, [OLD, NEW])
    store = Store(str(tmp_path / 'cases'))
    data = b'Il saldo non pagato ammonta a euro 500.'
    store.add('tenant-a/session', 'atto.txt', 'text/plain', data, added=1)
    app = FastAPI()
    app.include_router(api.router)
    app.state.runs = SimpleNamespace(library=library, _case_files=lambda: store)
    app.dependency_overrides[api.caller] = lambda: 'tenant-a'
    client = TestClient(app)
    record = client.post('/v1/legal/citations', json={'act': 'c.p.c.', 'num': '183',
                         'as_of': '2020-01-01', 'quote': OLD['text']}).json()
    assert client.post('/v1/legal/citations/resolve', json=record).json() == record
    assert client.post('/v1/legal/citations/resolve', json={**record, 'quote': NEW['text']}).status_code == 422
    payload = {'source_sha256': hashlib.sha256(data).hexdigest(), 'page': 1, 'quote': 'euro 500'}
    ref = client.post('/v1/sessions/session/citations', json=payload)
    assert ref.status_code == 200
    own = client.post('/v1/sessions/session/search', json={'query': 'saldo', 'mode': 'bm25'})
    assert own.status_code == 200 and own.json()['items']
    app.dependency_overrides[api.caller] = lambda: 'tenant-b'
    assert client.post('/v1/sessions/session/citations', json=payload).status_code == 422
    assert client.post('/v1/sessions/session/search', json={'query': 'saldo'}).json()['items'] == []
    app.dependency_overrides.clear()
    for endpoint in ('/v1/legal/citations', '/v1/legal/citations/resolve', '/v1/legal/search',
                     '/v1/sessions/session/citations', '/v1/sessions/session/search'):
        assert client.post(endpoint, json={}).status_code == 401


def test_final_review_every_source_id_resolves(tmp_path):
    import asyncio
    from types import SimpleNamespace

    from paperagent_server.agent.runstate import Plan, RunState
    from paperagent_server.agent.source_review import review_claims

    library = database(tmp_path, [OLD, NEW])
    plan = Plan(session_id='case', history=[], messages=[], prompt_tokens=0, trimmed=[],
                prompt='Testo vigente al 2020-01-01', request='Testo vigente al 2020-01-01')
    state = RunState(messages=[])
    text = f'L’art. 183 c.p.c. recita: «{OLD["text"]}».'
    result = asyncio.run(review_claims(text, plan, state, SimpleNamespace(), library))
    assert result[0].source_ids
    audit = state.evidence_audit
    assert not any(c['unresolved_ids'] for c in audit['claims'])
    citations = {c['id']: c for c in audit['pack']['citations']}
    for claim in audit['claims']:
        for key in claim['citation_ids']:
            assert citations[key]['source_id'] in claim['source_ids']
            assert citations[key]['quote'] in OLD['text']
    assert not audit['legal_qualification']


@pytest.mark.parametrize('quote', ['', 'citazione inventata'])
def test_semantic_shadow_never_counts_unsupported_quote_as_entailed(quote):
    import asyncio

    from paperagent_server.agent.runstate import Plan, Run, RunMetrics, RunState, Session
    from paperagent_server.agent.semantic_audit import observe

    class Scheduler:
        async def structured(self, *_args, **_kwargs):
            yield {'type': 'json', 'data': {'results': [{'index': 0, 'label': 'entailed',
                                                       'evidence': [{'source_id': 's0', 'quote': quote}]}]}}
    plan = Plan(session_id='s', history=[], messages=[], prompt_tokens=0, trimmed=[],
                evidence='Fattura 17: il saldo non risulta pagato.')
    run = Run(plan, RunState(messages=[]), RunMetrics(), Session('s'))
    async def check():
        async for _ in observe(Scheduler(), run, 'La fattura risulta pagata.'):
            pass
    asyncio.run(check())
    assert run.metrics.semantic_audit['invalidQuotes'] == 1
    assert run.metrics.semantic_audit['entailed'] == 0


def test_embedding_checkpoint_reuses_duplicates_within_and_across_batches():
    import sqlite3
    from types import SimpleNamespace

    from paperagent_server.retrieval_runtime import cached_batch

    calls = []
    def embed(texts):
        calls.append(texts)
        return [SimpleNamespace(tobytes=lambda text=text: text.encode()) for text in texts]
    with sqlite3.connect(':memory:') as cache:
        cache.execute('CREATE TABLE embeddings (key TEXT PRIMARY KEY, vector BLOB NOT NULL)')
        model = SimpleNamespace(embed=embed)
        assert cached_batch(model, cache, ['testo', 'testo', 'altro'], 'model-a') == [b'testo', b'testo', b'altro']
        assert cached_batch(model, cache, ['altro', 'testo'], 'model-a') == [b'altro', b'testo']
        assert len(calls) == 1 and len(calls[0]) == 2
        cached_batch(model, cache, ['testo'], 'model-b')
        assert len(calls) == 2


def test_exact_article_lookup_uses_the_article_index(tmp_path):
    library = database(tmp_path, [OLD, NEW])
    statements = []
    library._db().set_trace_callback(statements.append)
    assert library.article('c.p.c.', '183').text == NEW['text']
    lookup = next(sql for sql in statements if 'FROM articles r' in sql)
    details = [row[-1] for row in library._db().execute('EXPLAIN QUERY PLAN ' + lookup)]
    assert any('articles_num' in detail for detail in details)
    assert not any('SCAN r' in detail for detail in details)


def test_published_dense_index_is_never_overwritten(tmp_path, monkeypatch):
    import sqlite3
    from types import SimpleNamespace

    from paperagent_server import retrieval_runtime as runtime

    library = database(tmp_path, [OLD, NEW])
    output = tmp_path / 'index'
    output.mkdir()
    manifest = output / 'manifest.json'
    manifest.write_text('immutable marker')
    monkeypatch.setattr(runtime, 'Engine', lambda *_: SimpleNamespace(manifest={'release_id': 'fixture'}))
    monkeypatch.setattr(runtime, '_build_index', lambda *_: pytest.fail('published index must not be rebuilt'))
    runtime.build(None, library.path, output)
    assert manifest.read_text() == 'immutable marker'
    with sqlite3.connect(library.path) as db:
        db.execute("UPDATE meta SET value='new-release' WHERE key='release_id'")
    with pytest.raises(ValueError, match='fresh directory'):
        runtime.build(None, library.path, output)
    assert manifest.read_text() == 'immutable marker'


def _two_documents(tmp_path):
    store = Store(str(tmp_path))
    store.add('a', 'atto.txt', 'text/plain', b'Credito del cliente A di euro 700.', added=1)
    store.add('a', 'fattura.txt', 'text/plain', b'Fattura n. 12 del cliente A.', added=2)
    store.add('b', 'atto.txt', 'text/plain', b'Segreto del cliente B di euro 900.', added=1)
    return store


def test_a_case_is_embedded_ahead_a_few_chunks_at_a_time_and_only_its_own(tmp_path, monkeypatch):
    # Measured 2026-11-12: a 400-chunk case made its first two searches wait 5 s each and fall back to bm25.
    monkeypatch.setenv('PAPERAGENT_CASE_RETRIEVAL_MODE', 'rrf')
    monkeypatch.setattr(case_retrieval, 'WARM_BATCH', 1)
    monkeypatch.setattr(case_retrieval, 'WARM_PAUSE_S', 0)
    calls = []

    class Record:
        def call(self, action, body):
            calls.append((action, body['scope'], [p['text'] for p in body['passages']]))
            return {'items': []}

    assert CaseProvider(_two_documents(tmp_path), 'a', backend=Record()).warm() == ('warm', 2)
    assert [(a, s) for a, s, _ in calls] == [('private', digest('a'))] * 2
    assert all(len(texts) == 1 and 'B' not in texts[0] for _, _, texts in calls)


def test_a_busy_service_is_asked_again_and_a_failing_one_ends_the_warm_up(tmp_path, monkeypatch):
    monkeypatch.setenv('PAPERAGENT_CASE_RETRIEVAL_MODE', 'rrf')
    monkeypatch.setattr(case_retrieval, 'WARM_BUSY_S', 0)
    monkeypatch.setattr(case_retrieval, 'WARM_PAUSE_S', 0)
    answers = [BackendUnavailable('busy'), {'items': []}]

    class Busy:
        def call(self, *_args):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer

    assert CaseProvider(_two_documents(tmp_path), 'a', backend=Busy()).warm() == ('warm', 2) and not answers

    class Down:
        def call(self, *_args):
            raise BackendUnavailable('dense_backend_unavailable')

    assert CaseProvider(_two_documents(tmp_path), 'a', backend=Down()).warm() == ('dense_backend_unavailable', 2)


def test_with_lexical_search_only_nothing_is_embedded(tmp_path, monkeypatch):
    monkeypatch.setenv('PAPERAGENT_CASE_RETRIEVAL_MODE', 'bm25')

    class Never:
        def call(self, *_args):
            raise AssertionError('no call expected')

    assert CaseProvider(_two_documents(tmp_path), 'a', backend=Never()).warm() == ('bm25', 0)
    assert CaseProvider(_two_documents(tmp_path), 'nessuno', backend=Never()).warm() == ('bm25', 0)


def test_while_its_case_is_embedded_a_search_takes_bm25_at_once(tmp_path, monkeypatch):
    # Measured on staging: a run's first search came 5 s after it started, before the warm-up ended, and waited
    # another 5 s for the service to embed the same chunks.
    monkeypatch.setenv('PAPERAGENT_CASE_RETRIEVAL_MODE', 'rrf')
    monkeypatch.setattr(case_retrieval, 'WARM_PAUSE_S', 0)
    store = _two_documents(tmp_path)
    seen = []

    class Searching:
        def call(self, action, body):
            if body['query'] == case_retrieval.WARM_QUERY:
                seen.append(CaseProvider(store, 'a', backend=Never()).retrieve('credito', mode='rrf').degraded)
                assert CaseProvider(store, 'a', backend=Never()).warm() == ('already', 0)
            return {'items': []}

    class Never:
        def call(self, *_args):
            raise AssertionError('a search during the warm-up never waits on the service')

    assert CaseProvider(store, 'a', backend=Searching()).warm() == ('warm', 2)
    assert seen == ['private_index_warming']
    assert not case_retrieval._is_warming('a')
