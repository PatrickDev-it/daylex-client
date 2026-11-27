"""Private real-document multi-turn regression replay, using the real runtime and DocSim.

No mutations of user sessions; no external providers; raw outputs remain private.
Known regression corpus, not an independent legal quality certification.
"""
from __future__ import annotations

import asyncio
import dataclasses
import json
import os
import time
from pathlib import Path

import httpx

from daylex_server.agent.runs import RunManager
from daylex_server.casefile.fascicolo import Store
from daylex_server.client import Reply
from daylex_server.docsim import DocSim
from daylex_server.kit.config import Settings, deploy_env
from daylex_server.kit.llm import Completion, LlmClient, model_server_props
from daylex_server.legal.library import Library
from daylex_server.tools import MUTATING
from evals.harness import parser as shared_parser

CORPUS = Path('/srv/daylex/datasets/legal-cases-v1')


def restore_prefix(prior, start_turn, sim):
    """Restore the editor and chat together before measuring a follow-up turn."""
    prefix = prior[:start_turn - 1]
    if [row['turn'] for row in prefix] != list(range(1, start_turn)):
        raise ValueError('Replay history is missing a prerequisite turn')
    history = []
    for row in prefix:
        confirmed = {e['callId'] for e in row['events'] if e['type'] == 'eval_tool_result'
                     and e['result'].get('ok') is True}
        for e in row['events']:
            if e['type'] != 'tool_call' or e['id'] not in confirmed or e['name'] not in MUTATING:
                continue
            if not sim.execute(e['name'], e['arguments']).get('ok'):
                raise ValueError('An acknowledged editor operation could not be restored')
        history.extend([{'role': 'user', 'text': row['prompt']},
                        {'role': 'assistant', 'text': row.get('historyText', row['reply'])}])
    return history


class TraceClient(LlmClient):
    """Opt-in private evaluation trace, never the production logger."""
    def __init__(self, settings, trace):
        super().__init__(settings)
        self.trace = trace

    async def stream(self, messages, tools, max_tokens, sampling=None, schema=None, **placement):
        with self.trace.open('a', encoding='utf-8') as f:
            f.write(json.dumps({'messages': messages, 'maxTokens': max_tokens}, ensure_ascii=False) + '\n')
        async for event in super().stream(messages, tools, max_tokens, sampling, schema, **placement):
            if isinstance(event, Completion):
                with self.trace.open('a', encoding='utf-8') as f:
                    f.write(json.dumps({'candidate': event.text, 'finish': event.finish_reason}, ensure_ascii=False) + '\n')
            yield event


def prompts(family: str) -> list[str]:
    subject = 'istanza di fissazione dell’udienza' if family == 'ciarlo' else 'documenti allegati'
    return [
        f"Devo riprendere questa pratica dopo diversi giorni e riferire al cliente senza confondere le richieste "
        f"delle parti con ciò che il giudice ha già deciso. Per ora concentrati su {subject}: spiegami che cosa "
        "chiede, chi deve provvedere e cosa non posso considerare già ottenuto. Non modificare il documento. "
        "Vorrei un'esposizione in linguaggio chiaro, con i riferimenti agli allegati effettivamente presenti. "
        "Se un particolare non è scritto, distinguilo da ciò che ricavi per interpretazione; non completarlo "
        "con una soluzione tipica di altre pratiche. Mi serve capire il lavoro che il collega ha svolto.",
        "Ok, ma mi dici quindi il documento cosa mi chiede di fare e cosa non posso fare? "
        "La risposta deve essere sul contenuto, perché devo spiegarlo al cliente. Non sto chiedendo "
        "di correggere un testo o di commentare come hai lavorato: voglio distinguere il risultato richiesto "
        "dal risultato effettivamente documentato. Indica anche ciò che rimane da verificare.",
        "Riprendiamo un punto: quanto hai appena descritto è una decisione già presa dal giudice oppure "
        "una domanda o una tesi dei difensori? Mostrami il passaggio preciso e spiegami perché. "
        "Non modificare gli allegati e non aggiungere fatti che non ci sono.",
        "Ora vorrei passare una consegna al collega che seguirà la pratica. Riassumi in chat in modo "
        "ordinato: lo scopo dei documenti, le posizioni delle parti e i controlli ancora necessari. "
        "Mantieni i dubbi già individuati e non trasformare il riassunto precedente in una nuova fonte. "
        "Non modificare il documento aperto; cita gli allegati da cui ricavi ciascun punto concreto.",
        "Un chiarimento prima di proseguire: posso dire al cliente che l'esito richiesto è già stato "
        "ottenuto? Dimmi soltanto ciò che risulta dagli allegati e quale documento mancherebbe "
        "per sostenere una conclusione più forte. Non modificare il documento.",
        "Prepara nel documento una breve nota interna per il collega, con titolo e tre paragrafi: "
        "scopo della pratica, ciò che risulta dagli allegati, verifiche ancora necessarie. "
        "Attribuisci le affermazioni alle rispettive fonti e non inserire date o esiti non documentati.",
        "Adesso spiegami in chat cosa resta da verificare, senza modificare la nota che hai preparato. "
        "Non voglio il resoconto delle modifiche: voglio i prossimi controlli utili per la pratica.",
    ]


async def main(args):
    os.umask(0o077)
    output = (args.output or CORPUS / 'evaluations' / args.variant) / args.family
    output.mkdir(parents=True, exist_ok=True, mode=0o700)
    env = deploy_env()
    # Replay has its own in-process client. A managed installation has no bootstrap token on disk.
    env['API_TOKEN'] = 'private-replay-in-process-inert-credential'
    settings = Settings.from_env(env)
    settings = settings.with_model_server(await model_server_props(settings.llm_url))
    settings = dataclasses.replace(settings, fascicoli_dir=str(output / 'casefiles'),
                                   run_log=str(output / 'runs.jsonl'), web_search_provider='off',
                                   intent_gate_mode=args.intent_mode, planner_provider='local',
                                   operations_db='', capability_llm_url='', voice_llm_url='',
                                   brave_search_api_key='', capture_prompts=False)
    manifest = json.loads((CORPUS / 'manifest.json').read_text())
    docs = [d for d in manifest['documents'] if d['case_family'] == args.family]
    if not docs:
        raise ValueError('the selected corpus family has no documents')
    client = TraceClient(settings, output / 'private-trace.jsonl') if args.trace else LlmClient(settings)
    store = Store(settings.fascicoli_dir)
    manager = RunManager(settings, client, Library(settings.legal_db), store)
    session = 'regression-' + args.family
    for d in docs:
        store.add(session, d['name'], 'application/vnd.openxmlformats-officedocument.wordprocessingml.document',
                  (CORPUS / 'originals' / (d['sha256'] + '.docx')).read_bytes())
    document = None
    if args.family == 'ciarlo':
        text = next(text for _, name, _, text in store.pages(session) if name.startswith('Istanza'))
        document = {'metadata': {'title': 'Istanza di fissazione udienza'}, 'pages': [
            {'title': 'Istanza', 'blocks': [{'type': 'paragraph', 'text': text}]}]}
    sim = DocSim(document)
    history, rows = [], []
    if args.history_from:
        prior = json.loads((CORPUS / 'evaluations' / args.history_from / args.family / 'replay.json').read_text())
        history = restore_prefix(prior, args.start_turn, sim)
    try:
        for i, prompt in enumerate(prompts(args.family)):
            if i + 1 < args.start_turn:
                continue
            if args.turns and i >= args.turns:
                break
            async with httpx.AsyncClient() as http:
                h = (await http.get('http://127.0.0.1:8787/health')).json()
            if h['activeRuns'] or h['generating'] or h['queued']:
                raise RuntimeError('Live user activity; replay paused before next turn')
            before = json.dumps(sim.doc, sort_keys=True)
            begin = time.monotonic()
            plan = None
            events = []
            reply_ready = None
            timed_out = False
            try:
                async with asyncio.timeout(240):
                    plan = await manager.prepare({'sessionId': session, 'prompt': prompt, 'history': history,
                                                  'document': sim.doc, 'attachments': []})
                    async for event in manager.execute(plan):
                        events.append(event)
                        if event['type'] == 'text' and reply_ready is None:
                            reply_ready = time.monotonic() - begin
                        if event['type'] == 'tool_call':
                            result = sim.execute(event['name'], event['arguments'])
                            events.append({'type': 'eval_tool_result', 'callId': event['id'], 'result': result})
                            manager.submit_tool_result(session, event['id'], result)
            except TimeoutError:
                timed_out = True
                events.append({'type': 'error', 'message': 'Evaluation deadline exceeded (240 seconds)'})
            reply = ''.join(e.get('text', '') for e in events if e['type'] == 'text')
            history_text = Reply(text=reply, ui=[e for e in events if e['type'] == 'ui']).history_text
            row = {'turn': i + 1, 'prompt': prompt, 'reply': reply, 'events': events, 'historyText': history_text,
                   'intentMode': settings.intent_gate_mode, 'maxOutputTokens': settings.max_output_tokens,
                   'reading': getattr(plan, 'reading', None), 'promptTokens': getattr(plan, 'prompt_tokens', None),
                   'seconds': time.monotonic() - begin,
                   'replyReadySeconds': reply_ready, 'timedOut': timed_out,
                   'changed': before != json.dumps(sim.doc, sort_keys=True),
                   'historyChars': sum(len(x['text']) for x in history),
                   'sourceHashes': [d['sha256'] for d in docs]}
            rows.append(row)
            history.extend([{'role': 'user', 'text': prompt}, {'role': 'assistant', 'text': history_text}])
            (output / 'replay.json').write_text(json.dumps(rows, ensure_ascii=False, indent=2))
            print(json.dumps({k: row[k] for k in ('turn', 'seconds', 'changed', 'historyChars')}), flush=True)
    finally:
        await client.close()


if __name__ == '__main__':
    parser = shared_parser(repeat=False)
    parser.add_argument('--variant', required=True)
    parser.add_argument('--family', required=True)
    parser.add_argument('--output', type=Path, help='private output root; one directory per family')
    parser.add_argument('--trace', action='store_true', help='also retain full private model traces')
    parser.add_argument('--turns', type=int, default=0)
    parser.add_argument('--intent-mode', choices=['off', 'enforce'], default='enforce')
    parser.add_argument('--start-turn', type=int, default=1)
    parser.add_argument('--history-from')
    asyncio.run(main(parser.parse_args()))
