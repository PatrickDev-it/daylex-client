"""Behavioral counterexamples from the Fase 0 audit, now required invariants."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from test_runs import ScriptedModel, _settings

from daylex_server.agent.admission import Admission
from daylex_server.agent.pipeline import Phases
from daylex_server.agent.runs import RunManager
from daylex_server.agent.runstate import Phase, Plan, Run, RunMetrics, RunState, Session
from daylex_server.casefile import analysis, matrix
from daylex_server.casefile.fascicolo import Extracted, Store
from daylex_server.casefile.provenance import consultation_evidence
from daylex_server.kit.llm import Completion
from daylex_server.legal.build import SCHEMA
from daylex_server.legal.library import Library
from daylex_server.legal.verify import verify


def plan(prompt='Esamina il caso'):
    return Plan(session_id='audit', history=[], messages=[{'role': 'system', 'content': 's'},
                {'role': 'user', 'content': prompt}], prompt_tokens=10, trimmed=[], prompt=prompt, request=prompt)


async def truncated(tmp):
    bad = 'Il credito documentato ammonta a 9.999,00 euro.'
    class Model(ScriptedModel):
        async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):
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
    assert not published
    assert log['outcome'] == 'stuck'
    assert log['repairAttempts']


async def count_system(tmp):
    cfg = _settings(tmp)
    admission = Admission(cfg, ScriptedModel([]), Library(cfg.legal_db), Store(cfg.fascicoli_dir))
    short = [{'role': 'system', 'content': 'breve'}, {'role': 'user', 'content': 'domanda'}]
    long = [{'role': 'system', 'content': 'lungo ' * 20000}, short[1]]
    a, b = await admission.count(short, frozenset()), await admission.count(long, frozenset())
    fits = await admission.fits_structured(long, 100)
    assert b > a + 30000 and not fits


async def cache_query():
    cache, generated = {}, []
    class Cache:
        def note(self, session, key): return cache.get(key)
        def outline(self, session, index): return [], []
        def save_note(self, session, key, value): cache[key] = value
    class Scheduler:
        settings = SimpleNamespace(model="test", llm_build="test")
        async def gather(self, jobs, metrics, *, phase):
            generated.extend(jobs)
            for i, _ in enumerate(jobs):
                yield {'type': 'part', 'index': i, 'data': {'questione': [
                    {'questione': 'Prescrizione del credito', 'pagina': 1}]}}
    phases = object.__new__(Phases)
    phases.store, phases.scheduler = Cache(), Scheduler()
    pages = [(1, 'sentenza.pdf', 1, 'La prescrizione del credito e la competenza territoriale sono questioni distinte.')]
    states = []
    for prompt in ('Esamina la prescrizione', 'Esamina la competenza territoriale', 'Esamina la prescrizione'):
        p = plan(prompt)
        run = Run(p, RunState.start(p), RunMetrics(), Session('audit'))
        _ = [e async for e in phases._matrix_of(run, pages, 1, 'sentenza')]
        states.append(run.state.matrices[1])
    assert len(generated) == 2
    assert matrix.messages('sentenza', [(1, pages[0][3])], 'prescrizione') != matrix.messages(
        'sentenza', [(1, pages[0][3])], 'competenza')


def fts_health(tmp):
    path = tmp / 'empty-index.sqlite'
    with sqlite3.connect(path) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO acts(id,key,title,main,source) VALUES(1,'audit','Audit',1,'normattiva-api')")
        db.execute("INSERT INTO articles VALUES(1,1,'1','Art. 1','Prescrizione','Il credito si prescrive.')")
        meta = {'built_at': datetime.now(UTC).isoformat(), 'counts': json.dumps(
            {'acts': 1, 'articles': 1, 'rulings': 0, 'gaps': 0}),
            'manifest': json.dumps({n: 'a' * 64 for n in ('codici.akn.zip', 'corte.json.zip', 'extras.json')})}
        db.executemany('INSERT INTO meta VALUES(?,?)', meta.items())
    db.close()
    with pytest.raises(ValueError, match='FTS'):
        verify(path)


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
    assert len(result['links']) == 1 and result['strategies'] == []


def decorated_reference():
    names = {1: 'sentenza.pdf'}
    plain = '[sentenza.pdf, p. 1]\nLa Corte rigetta il ricorso.'
    decorated = '[sentenza.pdf, p. 1 · DIRITTO – parla la Corte]\nLa Corte rigetta il ricorso.'
    args = (names, frozenset(), {1: 'precedente'})
    a = consultation_evidence(plain, *args, attachment=True)
    b = consultation_evidence(decorated, *args, attachment=True)
    assert len(a) == len(b) == 1
    assert a[0].text == b[0].text


def delete_inflight(tmp):
    store = Store(str(tmp / 'race'))
    entered, resume = threading.Event(), threading.Event()
    def slow(*args):
        entered.set()
        if not resume.wait(3): raise TimeoutError('probe synchronization')
        return Extracted(['Documento sintetico per audit.'])
    with patch('daylex_server.casefile.fascicolo.extract_file', slow), ThreadPoolExecutor(1) as pool:
        job = pool.submit(store.add, 'audit', 'audit.txt', 'text/plain', b'synthetic')
        if not entered.wait(3): raise TimeoutError('probe synchronization')
        deleted = store.delete('audit', 'audit.txt')
        resume.set()
        from daylex_server.casefile.fascicolo import AttachmentError
        with pytest.raises(AttachmentError, match="annullata"):
            job.result(timeout=3)
    names = [c['name'] for c in store.cards('audit')]
    assert deleted == 1 and names == []


def negated_quote():
    from daylex_server.kit.textmatch import quote_found, quoted_span
    source = 'Il debitore deve corrispondere al creditore la somma prevista dal contratto entro trenta giorni dalla ricezione della fattura.'
    changed = 'Il debitore non deve corrispondere al creditore la somma prevista dal contratto entro trenta giorni dalla ricezione della fattura.'
    fuzzy = quote_found(changed, source)
    strict = quoted_span(changed, source)
    assert not fuzzy and strict is None



def test_truncated_reply_is_checked(tmp_path):
    asyncio.run(truncated(tmp_path))

def test_actual_system_is_counted(tmp_path):
    asyncio.run(count_system(tmp_path))

def test_matrix_cache_depends_on_query():
    asyncio.run(cache_query())

def test_missing_fts_index_is_rejected(tmp_path):
    fts_health(tmp_path)

def test_unsupported_strategy_is_removed():
    analysis_strategy()

def test_decorated_reference_preserves_evidence():
    decorated_reference()

def test_delete_cancels_inflight_extraction(tmp_path):
    delete_inflight(tmp_path)

def test_negated_quote_is_not_literal():
    negated_quote()

def test_labor_guide_requires_applicable_regime():
    from daylex_server.agent.playbooks import _LAVORO
    assert '2 mensilità per anno' not in _LAVORO
    assert '1 mensilità per anno' not in _LAVORO
    assert '194/2018' in _LAVORO and '150/2020' in _LAVORO


@pytest.mark.parametrize("page,refused", [(1, True), (2, False)])
def test_dispatch_checks_the_page_before_rendering_productions(tmp_path, page, refused):
    from daylex_server.agent.dispatch import Dispatcher
    from daylex_server.kit.llm import ToolCall
    cfg = _settings(tmp_path)
    store = Store(cfg.fascicoli_dir)
    source = ['Il credito della fattura ammonta a 1.000,00 euro.',
              'Un diverso credito ammonta a 7.543,00 euro.']
    with patch('daylex_server.casefile.fascicolo.extract_file', return_value=Extracted(source)):
        store.add('audit', 'fattura.txt', 'text/plain', b'synthetic')
    p = dataclasses.replace(plan('Redigi una nota sul credito.'), doc_names={1: 'fattura.txt'},
                            evidence='\n'.join(source), case_evidence='\n'.join(source))
    run = Run(p, RunState.start(p), RunMetrics(), Session('audit'))
    args = {'title': 'Nota', 'pages': [{'title': 'Credito', 'blocks': [{'type': 'paragraph',
            'text': f'Il credito ammonta a 7.543,00 euro [fattura.txt, p. {page}].'}]}]}
    call = Completion(tool_calls=[ToolCall('c1', 'create_document', json.dumps(args))])
    parsed, _, _ = asyncio.run(Dispatcher(cfg, Library(cfg.legal_db), store)._parse_calls(run, call))
    assert bool(parsed[0].refusal) is refused
    if refused:
        assert parsed[0].refusal.kind == 'provenance'
    else:
        assert '(doc. 1)' in str(parsed[0].args)


def test_structured_budget_stops_generation_for_an_oversized_schema(tmp_path):
    from daylex_server.agent.scheduler import Scheduler
    from daylex_server.kit.llm import LlmError
    model = ScriptedModel([('text', '{}')])
    engine = Scheduler(_settings(tmp_path), model)
    async def go():
        with pytest.raises(LlmError, match='budget'):
            _ = [e async for e in engine.structured([{'role': 'system', 'content': 's'}],
                 {'description': 'x' * 60000}, 100, RunMetrics(), phase=Phase.ANALYSIS)]
        assert model.requests == []
        events = [e async for e in engine.structured([{'role': 'system', 'content': 's'}],
                  {'type': 'object'}, 100, RunMetrics(), phase=Phase.ANALYSIS)]
        assert events[-1] == {'type': 'json', 'data': {}}
    asyncio.run(go())


def test_invalid_unicode_in_structured_model_output_uses_the_recoverable_error(tmp_path):
    from daylex_server.agent.scheduler import Scheduler
    from daylex_server.kit.llm import LlmError, model_json

    model = ScriptedModel([('text', r'{"frasi":["\ud800"]}')])
    engine = Scheduler(_settings(tmp_path), model)
    async def go():
        with pytest.raises(LlmError, match="not JSON"):
            _ = [e async for e in engine.structured([], {}, 64, RunMetrics(), phase=Phase.TARGETED_REPAIR)]
    asyncio.run(go())
    assert model_json(r'{"frasi":["\ud83d\ude00"]}') == {"frasi": ["😀"]}


def test_repeated_token_count_uses_one_request_and_keeps_message_overhead(tmp_path):
    import httpx

    from daylex_server.kit.llm import TEMPLATE_TOKENS_PER_MESSAGE, LlmClient
    calls = []
    def tokenize(request):
        calls.append(json.loads(request.content))
        return httpx.Response(200, json={'tokens': [1, 2, 3]})
    async def go():
        client = LlmClient(_settings(tmp_path))
        await client._http.aclose()
        client._http = httpx.AsyncClient(transport=httpx.MockTransport(tokenize), base_url='http://unused')
        try:
            assert await client.count_tokens(['alpha\nbeta']) == 3 + TEMPLATE_TOKENS_PER_MESSAGE
            assert await client.count_tokens(['alpha', 'beta']) == 3 + 2 * TEMPLATE_TOKENS_PER_MESSAGE
            assert await client.count_tokens(['alpha\nbeta']) == 3 + TEMPLATE_TOKENS_PER_MESSAGE
            assert len(calls) == 1
        finally:
            await client.close()
    asyncio.run(go())


@pytest.mark.parametrize('field', ['titolo', 'mossa', 'contromossa'])
def test_every_strategy_field_checks_figures_and_dates(field):
    pages = [(1, 'contratto.txt', 1, 'Il contratto è stato firmato il 01/01/2026.'),
             (2, 'lettera.txt', 1, 'La controparte contesta la consegna della merce.')]
    link = {'id': 'C1', 'grado': 1, 'titolo': 'Contestazione', 'elementi': [
            {'tipo': 'fatto', 'doc': p[0], 'pagina': 1, 'testo': p[3]} for p in pages],
            'ragionamento': 'La contestazione riguarda il contratto.', 'effetto': 'neutro'}
    strategy = {'parte': 'assistito', 'tipo': 'difesa', 'titolo': 'Contestazione',
                'mossa': 'Verificare la consegna.', 'collegamenti': ['C1'], 'contromossa': ''}
    data = {'parti': {}, 'collegamenti': [link], 'strategie': [strategy], 'norme': []}
    assert len(analysis.validate_analysis(data, pages, '', None)['strategies']) == 1
    for invented in ('Chiedere 999.999,00 euro.', 'La scadenza è il 01/02/2026.'):
        strategy[field] = invented
        result = analysis.validate_analysis(data, pages, '', None)
        assert result['strategies'] == []
        assert invented not in json.dumps(result)


def test_deleted_generation_cannot_commit_after_identical_reupload(tmp_path):
    from daylex_server.casefile.fascicolo import AttachmentError
    store = Store(str(tmp_path))
    entered, resume = threading.Event(), threading.Event()
    def slow(*args):
        entered.set()
        assert resume.wait(5)
        return Extracted(['Vecchio testo da non ripristinare.'])
    with ThreadPoolExecutor(1) as pool:
        with patch('daylex_server.casefile.fascicolo.extract_file', slow):
            job = pool.submit(store.add, 's', 'atto.txt', 'text/plain', b'identical')
            assert entered.wait(5)
            assert store.delete('s') == 1
        with patch('daylex_server.casefile.fascicolo.extract_file', return_value=Extracted(['Nuovo testo valido.'])):
            store.add('s', 'atto.txt', 'text/plain', b'identical')
        resume.set()
        with pytest.raises(AttachmentError, match='annullata'):
            job.result(timeout=5)
    assert store.cited_pages('s', '[atto.txt, p. 1]')[0][3] == 'Nuovo testo valido.'


def test_a_supported_truncated_reply_has_partial_outcome(tmp_path):
    class Model(ScriptedModel):
        async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, tool_choice=None, slot=None):
            yield Completion(text='Il credito ammonta a 1.000,00 euro.', finish_reason='length')
    async def go():
        cfg = _settings(tmp_path)
        manager = RunManager(cfg, Model([]), Library(cfg.legal_db), Store(cfg.fascicoli_dir))
        try:
            prepared = await manager.prepare({'sessionId': 'audit', 'prompt': 'Il credito è di 1.000,00 euro: riepilogalo.',
                                              'history': [], 'attachments': []})
            events = [e async for e in manager.execute(prepared)]
            assert any(e.get('type') == 'text' and '1.000,00' in e.get('text', '') for e in events)
            assert json.loads(Path(cfg.run_log).read_text('utf-8').splitlines()[-1])['outcome'] == 'partial'
        finally:
            manager.ingestion.close()
    asyncio.run(go())


def test_fts_rebuild_passes_but_stale_postings_fail(tmp_path):
    fts_health(tmp_path)
    path = tmp_path / 'empty-index.sqlite'
    with sqlite3.connect(path) as db:
        db.execute("INSERT INTO articles_fts(articles_fts) VALUES('rebuild')")
    before = path.read_bytes()
    assert verify(path)['counts']['articles'] == 1
    assert path.read_bytes() == before
    library = Library(path)
    assert library.search_articles('credito')
    library._db().close()
    with sqlite3.connect(path) as db:
        db.execute("UPDATE articles SET text='La competenza territoriale è inderogabile.' WHERE id=1")
    with pytest.raises(ValueError, match='FTS'):
        verify(path)


def test_literal_quote_cannot_change_numeric_word_boundaries():
    from daylex_server.kit.textmatch import quote_found, quoted_span
    assert not quote_found('euro 100', 'euro 1000')
    assert not quote_found('debitore deve pagare', 'Il debitore non deve pagare')
    assert quoted_span('La somma dovuta ammonta a euro 100', 'La somma dovuta ammonta a euro 1000') is None


def test_a_calculated_balance_is_an_inference_not_a_fabricated_invoice():
    from daylex_server.casefile.provenance import validate_claims
    from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
    sources = EvidenceSet((Evidence.of(Origin.REQUEST, 'La fattura è di 1.000,00 euro; acconto di 200,00 euro.'),))
    result = validate_claims('Il credito residuo è di 800,00 euro.', sources)
    assert result[0].status == 'inference'
    assert result[0].source_ids
    assert validate_claims('La fattura è di 800,00 euro.', sources)[0].status == 'unsupported'
    assert validate_claims('Il credito residuo è di 900,00 euro.', sources)[0].status == 'unsupported'
    assert validate_claims('Il credito residuo è di 36.000,00 euro.', sources)[0].status == 'unsupported'


def test_a_total_the_sentence_shows_with_its_operands_is_an_inference():
    """run_evals crea_diffida, phase A 28-11 p1-9b: the diffida's demand «pari a € 18.450,00, risultante dalla somma
    delle fatture … da € 8.200,00 e … da € 10.250,00» was refused seven times as a case value with no source, and the
    run ran out of steps with no diffida written. The sum of the amounts the sentence states is shown arithmetic, and
    «la somma» names a total as «il totale» does."""
    from daylex_server.casefile.provenance import validate_claims
    from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
    sources = EvidenceSet((Evidence.of(Origin.REQUEST, 'Fattura n. 12/2026 da 8.200 € e fattura n. 19/2026 da '
                                                       '10.250 €, scadute il 31/03/2026.'),))
    demand = ("Con la presente, intimo Vostra Società a pagare l'importo dovuto pari a € 18.450,00 "
              "(diciottomilaquattrocentocinquanta/00), risultante dalla somma delle fatture n. 12/2026 da € 8.200,00 e "
              "n. 19/2026 da € 10.250,00, entrambe scadute il 31/03/2026.")
    assert validate_claims(demand, sources)[0].status == 'inference'
    assert validate_claims('Intimo il pagamento della somma di € 18.450,00.', sources)[0].status == 'inference'
    assert validate_claims(demand.replace('18.450,00', '18.540,00'), sources)[0].status == 'unsupported'
    assert validate_claims('La fattura n. 12/2026 è di € 18.450,00.', sources)[0].status == 'unsupported'


def test_the_double_of_a_caparra_is_an_inference_when_the_claim_names_it():
    """run_evals fix10 parere_caparra: the parere asked for the double of a 5.000 € caparra (art. 1385 c.c.) was
    refused on every create_document until the run ran out of steps, the 10.000 € it named having no literal source."""
    from daylex_server.casefile.provenance import validate_claims
    from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
    sources = EvidenceSet((Evidence.of(Origin.REQUEST, 'Ha versato una caparra confirmatoria di 5.000 € con il '
                                                       'preliminare; può chiedere il doppio della caparra?'),))
    named = validate_claims('Rossi può esigere la somma di 10.000,00 € (doppio della caparra confirmatoria di '
                            '5.000,00 €).', sources)
    assert named[0].status == 'inference' and named[0].source_ids
    assert validate_claims('Rossi può esigere la somma di 10.000,00 €.', sources)[0].status == 'unsupported'
    wrong = validate_claims('Rossi può esigere la somma di 12.000,00 € (doppio della caparra).', sources)
    assert wrong[0].status == 'unsupported'


def test_a_product_the_sentence_shows_with_its_operation_is_an_inference():
    """task_bench parere_recesso (rfc/115): «un corrispettivo di euro 5.400,00 (3 × 1.800,00)», three monthly fees
    of the contract, was refused five times as a case value with no source, and the parere was then written with
    «[importo]» in its place. A count the sentence leaves to infer shows no operation."""
    from daylex_server.casefile.provenance import validate_claims
    from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
    sources = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, 'Canone mensile di euro 1.800,00. In caso di recesso è '
                                                             'dovuto un corrispettivo pari a tre canoni mensili.'),))
    for shown in ('euro 5.400,00 (3 × 1.800,00)', '5.400,00 € (1.800,00 € × 3)', '5.400,00 € (3 x 1.800,00 €)'):
        assert validate_claims(f'Il Cliente può recedere dal contratto pagando un corrispettivo di {shown}.',
                               sources)[0].status == 'inference', shown
    for wrong in ('euro 5.600,00 (3 × 1.800,00)', 'euro 5.400,00 (3 × 1.900,00)', 'euro 5.400,00, tre canoni'):
        assert validate_claims(f'Il Cliente può recedere dal contratto pagando un corrispettivo di {wrong}.',
                               sources)[0].status == 'unsupported', wrong
    # The refusal writes the operation the sentence lacks: told nothing, the 9B sent «(tre canoni mensili, euro
    # 5.400,00)» back three times and the run stuck. What it writes passes.
    pays = 'Il Cliente può recedere dal contratto pagando un corrispettivo di tre canoni mensili, {}.'
    [told] = validate_claims(pays.format('euro 5.400,00'), sources)
    assert told.reason == ('dato del caso senza riscontro: 5.400,00 € (se 5.400,00 € è 3 volte 1.800,00 €, scrivi '
                           "l'operazione nella stessa frase: «5.400,00 € (3 × 1.800,00 €)»)")
    assert validate_claims(pays.format('5.400,00 € (3 × 1.800,00 €)'), sources)[0].status == 'inference'
    # Shown once, the product holds where the text names it again: those two sentences went back seven times, and the
    # run stuck with no parere. Another figure beside it is still refused.
    again = validate_claims('Se il Cliente recede è dovuto al Fornitore un corrispettivo pari a tre canoni mensili, cioè '
                            'euro 5.400,00 (3 × 1.800,00). In assenza di tali condizioni, il recesso immediato non è '
                            'legittimo e il Cliente dovrà corrispondere il corrispettivo di euro 5.400,00. Il Cliente '
                            'può recedere dal contratto pagando un corrispettivo di euro 7.200,00.', sources)
    assert [r.status for r in again] == ['inference', 'inference', 'unsupported']


def test_a_change_between_two_amounts_of_the_case_is_their_difference():
    """task_bench confronto_versioni (rfc/115): «Aumento del corrispettivo (+3.600,00 €)», between the 24.000,00 and
    the 27.600,00 of the two versions, went back as a case value with no source until the run stuck; «differenza»
    would have passed. A change no two amounts of the case give is still refused."""
    from daylex_server.casefile.provenance import validate_claims
    from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
    sources = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, 'Versione 1: corrispettivo di euro 24.000,00 annui. '
                                                             'Versione 2: corrispettivo di euro 27.600,00 annui.'),))
    for change in ('prevede un aumento del corrispettivo di 3.600,00 €', 'costa 3.600,00 € in più',
                   'riduce di 3.600,00 € il margine del cliente'):
        assert validate_claims(f'Il secondo contratto {change}.', sources)[0].status == 'inference', change
    assert validate_claims('Il secondo contratto prevede un aumento del corrispettivo di 4.100,00 €.',
                           sources)[0].status == 'unsupported'
    assert validate_claims('Il secondo contratto vale 3.600,00 €.', sources)[0].status == 'unsupported'


def test_a_total_refused_is_sent_back_with_its_addends_when_the_text_lists_them():
    """task_bench diffida_fatture (rfc/115): the diffida listed the two invoices and asked for «l'importo di euro
    6.100,00»; told only that the figure had no source, the 9B sent the sentence back until the run stuck."""
    from daylex_server.casefile.provenance import validate_claims
    from daylex_server.kit.evidence import Evidence, EvidenceSet, Origin
    sources = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, 'Fattura 2025/201: totale euro 2.440,00. Fattura '
                                                             '2025/219: totale euro 3.660,00.'),))
    listed = 'La fattura 2025/201 è di euro 2.440,00 e la fattura 2025/219 è di euro 3.660,00.\n\n'
    asked = validate_claims(listed + "Intimo il pagamento dell'importo di euro 6.100,00 entro 15 giorni.", sources)[-1]
    assert asked.status == 'unsupported' and asked.reason == (
        'dato del caso senza riscontro: 6.100,00 € (6.100,00 € è la somma di importi che il testo riporta: scrivi gli '
        'addendi nella stessa frase, «2.440,00 € + 3.660,00 € = 6.100,00 €»)')
    shown = "Intimo il pagamento dell'importo di 2.440,00 € + 3.660,00 € = 6.100,00 € entro 15 giorni."
    assert validate_claims(listed + shown, sources)[-1].status == 'inference'
    wrong = validate_claims(listed + "Intimo il pagamento dell'importo di euro 5.100,00 entro 15 giorni.", sources)[-1]
    assert wrong.status == 'unsupported' and wrong.reason == 'dato del caso senza riscontro: 5.100,00 €'
    # A total miscounted is given the count: the 9B sent «la somma di euro 5.100,00» back four times (same case).
    counted = ('5.100,00 € non è la somma di importi che il testo riporta. Quelli che riporta fanno 2.440,00 € + '
               '3.660,00 € = 6.100,00 €: se il totale è questo, scrivilo così, con i suoi addendi')
    miscounted = 'La presente è per la somma di euro 5.100,00 risultante dalle due fatture allegate.'
    assert validate_claims(listed + miscounted, sources)[-1].reason == (
        f'dato del caso senza riscontro: 5.100,00 € ({counted})')
    # The parts of an amount the text lists too are not summed with it.
    parts = EvidenceSet((Evidence.of(Origin.CASE_DOCUMENT, 'Fattura 2025/201: imponibile euro 2.000,00, IVA euro '
                                     '440,00, totale euro 2.440,00. Fattura 2025/219: imponibile euro 3.000,00, IVA '
                                     'euro 660,00, totale euro 3.660,00.'),))
    itemised = ('La fattura 2025/201 è di euro 2.440,00 (imponibile 2.000,00 €, IVA 440,00 €) e la fattura 2025/219 '
                'è di euro 3.660,00 (imponibile 3.000,00 €, IVA 660,00 €).\n\n')
    assert validate_claims(itemised + miscounted, parts)[-1].reason == (
        f'dato del caso senza riscontro: 5.100,00 € ({counted})')
