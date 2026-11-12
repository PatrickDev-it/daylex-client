"""Offline audit counterexamples. No network, real model, production data or application edits.

These assertions pin observed limitations, not desired regression expectations.
Invert them when the corresponding implementation has been corrected.
"""
from __future__ import annotations

import asyncio
import dataclasses
import hashlib
import json
import sqlite3
import sys
import tempfile
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / 'paper_agent_server'), str(ROOT / 'paper_agent_server/tests')]
from paperagent_server import analysis, matrix
from paperagent_server.admission import Admission
from paperagent_server.fascicolo import Extracted, Store, as_productions
from paperagent_server.legal.build import SCHEMA
from paperagent_server.legal.library import Library
from paperagent_server.legal.verify import verify
from paperagent_server.llm import Completion
from paperagent_server.pipeline import Phases
from paperagent_server.provenance import EvidenceSet, Origin, consultation_evidence, page_evidence, validate_claims
from paperagent_server.runs import RunManager
from paperagent_server.runstate import Plan, Run, RunMetrics, RunState, Session
from test_runs import ScriptedModel, _settings


def plan(prompt='Esamina il caso'):
    return Plan(session_id='audit', history=[], messages=[{'role': 'system', 'content': 's'},
                {'role': 'user', 'content': prompt}], prompt_tokens=10, trimmed=[], prompt=prompt, request=prompt)


async def truncated(tmp):
    bad = 'Il credito documentato ammonta a 9.999,00 euro.'
    class Model(ScriptedModel):
        async def stream(self, messages, tools, max_tokens, sampling=None, schema=None):
            yield bad
            yield Completion(text=bad, finish_reason='length', prompt_tokens=10, completion_tokens=4096)
    cfg = _settings(tmp)
    manager = RunManager(cfg, Model([]), Library(cfg.legal_db), Store(cfg.fascicoli_dir))
    p = await manager.prepare({'sessionId': 'audit', 'prompt': 'Dimmi il credito: la fattura è di 1.000,00 euro.',
                               'history': [], 'attachments': []})
    events = [e async for e in manager.execute(p)]
    manager.ingestion.close()
    published = any(e.get('type') == 'text' and bad in e.get('text', '') for e in events)
    log = json.loads(Path(cfg.run_log).read_text('utf-8').splitlines()[-1])
    assert published and log['outcome'] == 'done'
    return {'unsubstantiated_text_published': published, 'outcome': log['outcome'],
            'repair_attempts': log.get('repairAttempts', {}), 'model': 'scripted, not Qwen'}


async def count_system(tmp):
    cfg = _settings(tmp)
    admission = Admission(cfg, ScriptedModel([]), Library(cfg.legal_db), Store(cfg.fascicoli_dir))
    short = [{'role': 'system', 'content': 'breve'}, {'role': 'user', 'content': 'domanda'}]
    long = [{'role': 'system', 'content': 'lungo ' * 20000}, short[1]]
    a, b = await admission.count(short), await admission.count(long)
    fits = await admission.fits_structured(long, 100)
    assert a == b and fits
    return {'short_count': a, 'long_count': b, 'long_system_chars': len(long[0]['content']),
            'fits': fits, 'counter': 'test fake len/3; equality proves system omission, not real token estimate'}


async def cache_query():
    cache, generated = {}, []
    class Cache:
        def note(self, session, key): return cache.get(key)
        def outline(self, session, index): return [], []
        def save_note(self, session, key, value): cache[key] = value
    class Scheduler:
        async def gather(self, jobs, metrics):
            generated.extend(jobs)
            for i, _ in enumerate(jobs):
                yield {'type': 'part', 'index': i, 'data': {'questione': [
                    {'questione': 'Prescrizione del credito', 'pagina': 1}]}}
    phases = object.__new__(Phases)
    phases.store, phases.scheduler = Cache(), Scheduler()
    pages = [(1, 'sentenza.pdf', 1, 'La prescrizione del credito e la competenza territoriale sono questioni distinte.')]
    states = []
    for prompt in ('Esamina la prescrizione', 'Esamina la competenza territoriale'):
        p = plan(prompt)
        run = Run(p, RunState.start(p), RunMetrics(), Session('audit'))
        _ = [e async for e in phases._matrix_of(run, pages, 1, 'sentenza')]
        states.append(run.state.matrices[1])
    assert len(generated) == 1 and states[0] == states[1]
    assert matrix.messages('sentenza', [(1, pages[0][3])], 'prescrizione') != matrix.messages(
        'sentenza', [(1, pages[0][3])], 'competenza')
    return {'queries': 2, 'extractions': len(generated), 'same_cached_matrix': states[0] == states[1]}


def page_binding():
    pages = page_evidence([(1, 'fattura.pdf', 1, 'Il credito della fattura ammonta a 1.000,00 euro.'),
                           (1, 'fattura.pdf', 2, 'Un diverso credito ammonta a 7.543,00 euro.')])
    text = 'Il credito ammonta a 7.543,00 euro [fattura.pdf, p. 1].'
    before = validate_claims(text, EvidenceSet(), pages)
    rendered = as_productions(text, {1: 'fattura.pdf'})
    after = validate_claims(rendered, EvidenceSet(), pages)
    assert any(x.status == 'unsupported' for x in before)
    assert any(x.status == 'traceable' for x in after)
    return {'before': [x.status for x in before], 'after': [x.status for x in after], 'rendered': rendered}


def fts_health(tmp):
    path = tmp / 'empty-index.sqlite'
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO acts(id,key,title,main) VALUES(1,'audit','Audit',1)")
        db.execute("INSERT INTO articles VALUES(1,1,'1','Art. 1','Prescrizione','Il credito si prescrive.')")
        meta = {'built_at': datetime.now(UTC).isoformat(), 'counts': json.dumps(
            {'acts': 1, 'articles': 1, 'rulings': 0, 'gaps': 0}),
            'manifest': json.dumps({n: 'a' * 64 for n in ('codici.akn.zip', 'corte.json.zip', 'extras.json')})}
        db.executemany('INSERT INTO meta VALUES(?,?)', meta.items())
        # Deliberately no FTS rebuild: external-content SELECT count(*) still sees the base table.
    db.close()
    checked = verify(path)
    library = Library(path)
    hits = library.search_articles('prescrizione credito')
    library._db().close()
    assert checked['counts']['articles'] == 1 and hits == []
    return {'verify_passes': True, 'base_articles': 1, 'matching_search_hits': len(hits),
            'raw_hash_check': 'not requested; independent from FTS defect'}


def analysis_strategy():
    pages = [(1, 'contratto.txt', 1, 'Le parti hanno firmato il contratto di fornitura.'),
             (2, 'lettera.txt', 1, 'La controparte contesta la consegna della merce.')]
    data = {'parti': {'assistito': 'Cliente', 'controparte': 'Fornitore'}, 'collegamenti': [{
        'id': 'C1', 'grado': 1, 'titolo': 'Contratto e contestazione',
        'elementi': [{'tipo': 'fatto', 'doc': p[0], 'pagina': 1, 'testo': p[3]} for p in pages],
        'ragionamento': 'La contestazione riguarda il rapporto contrattuale.', 'effetto': 'neutro'}],
        'strategie': [{'parte': 'assistito', 'tipo': 'attacco', 'titolo': 'Importo inventato',
                      'mossa': 'Chiedere il pagamento del credito di 999.999,00 euro.',
                      'collegamenti': ['C1'], 'contromossa': 'Contestare il pagamento.'}], 'norme': []}
    result = analysis.validate_analysis(data, pages, 'Esamina i documenti', None)
    assert len(result['links']) == 1 and '999.999' in result['strategies'][0]['move']
    return {'links_kept': len(result['links']), 'unsupported_strategy_kept': True,
            'scope': 'structured card validator, synthetic output'}


def decorated_reference():
    names = {1: 'sentenza.pdf'}
    plain = '[sentenza.pdf, p. 1]\nLa Corte rigetta il ricorso.'
    decorated = '[sentenza.pdf, p. 1 · DIRITTO – parla la Corte]\nLa Corte rigetta il ricorso.'
    args = (names, frozenset(), {1: 'precedente'})
    a = consultation_evidence(plain, *args, attachment=True)
    b = consultation_evidence(decorated, *args, attachment=True)
    assert len(a) == 1 and len(b) == 0
    return {'plain_evidence_items': len(a), 'voice_header_evidence_items': len(b)}


def delete_inflight(tmp):
    store = Store(str(tmp / 'race'))
    entered, resume = threading.Event(), threading.Event()
    def slow(*args):
        entered.set()
        if not resume.wait(3): raise TimeoutError('probe synchronization')
        return Extracted(['Documento sintetico per audit.'])
    with patch('paperagent_server.fascicolo.extract', slow), ThreadPoolExecutor(1) as pool:
        job = pool.submit(store.add, 'audit', 'audit.txt', 'text/plain', b'synthetic')
        if not entered.wait(3): raise TimeoutError('probe synchronization')
        deleted = store.delete('audit', 'audit.txt')
        resume.set()
        job.result(timeout=3)
    names = [c['name'] for c in store.cards('audit')]
    assert deleted == 1 and names == ['audit.txt']
    return {'delete_reported': deleted, 'documents_after_worker_finishes': names}


def negated_quote():
    from paperagent_server.textmatch import quote_found, quoted_span
    source = 'Il debitore deve corrispondere al creditore la somma prevista dal contratto entro trenta giorni dalla ricezione della fattura.'
    changed = 'Il debitore non deve corrispondere al creditore la somma prevista dal contratto entro trenta giorni dalla ricezione della fattura.'
    fuzzy = quote_found(changed, source)
    strict = quoted_span(changed, source)
    assert fuzzy and strict is None
    return {'negation_added': True, 'quote_found_accepts': fuzzy,
            'quoted_span_accepts': strict is not None,
            'scope': 'shared matcher used by analysis, matrix, critique and support; not every output lane'}


async def main():
    with tempfile.TemporaryDirectory(prefix='daylex-audit-') as raw:
        tmp = Path(raw)
        results = {}
        for name, action in [('P01_truncated_reply', lambda: truncated(tmp)),
                             ('P02_structured_count', lambda: count_system(tmp)),
                             ('P03_query_cache', cache_query)]:
            results[name] = await action()
        for name, action in [('P04_page_binding', page_binding), ('P05_fts_health', lambda: fts_health(tmp)),
                             ('P06_analysis_strategy', analysis_strategy), ('P07_voice_header', decorated_reference),
                             ('P08_delete_inflight', lambda: delete_inflight(tmp)),
                             ('P09_negated_quote', negated_quote)]:
            results[name] = action()
    output = {'kind': 'observed-limitations', 'network': False, 'production_access': False,
              'checked_at': datetime.now(UTC).isoformat(), 'results': results}
    Path(__file__).with_name('probe-results.json').write_text(json.dumps(output, ensure_ascii=False, indent=2), 'utf-8')
    print(json.dumps(output, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    asyncio.run(main())
