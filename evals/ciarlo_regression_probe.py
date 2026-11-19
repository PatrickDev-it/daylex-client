"""Read-only synthetic reproduction of repair drift; no user documents or tools are executed."""
from __future__ import annotations

import asyncio
import json
import time
from pathlib import Path

import httpx

from paperagent_server.agent.context import SYSTEM_PROMPT
from paperagent_server.agent.critique import claim_problems, claims_problems_note
from paperagent_server.agent.scheduler import Scheduler
from paperagent_server.agent.scope import IntentGate
from paperagent_server.casefile.provenance import problems_note, validate_claims
from paperagent_server.kit.config import Settings, deploy_env
from paperagent_server.kit.evidence import Evidence, EvidenceSet, Origin
from paperagent_server.kit.llm import Completion, LlmClient, model_server_props
from paperagent_server.tools import LLM_TOOLS, capability_catalog

NAME = 'Istanza fissazione udienza Caso_Ente (2).docx'
SOURCE = "I difensori della parte ricorrente chiedono al giudice la fissazione dell'udienza di discussione."
QUESTION = "Ok, ma mi dici cosa mi chiede il documento di istanza?"
INITIAL = "L'istanza chiede al giudice di fissare l'udienza di discussione. [Istanza..., p. 1]"


def deterministic() -> dict:
    evidence = Evidence.of(Origin.CASE_DOCUMENT, SOURCE, name=NAME, document=1, page=1)
    cases = ['Non ho modificato nulla nel documento.',
             'Ho corretto solo la citazione nella risposta, senza modificare il documento.',
             'Il contratto è già presente tra gli allegati.']
    return {'claimFalsePositives': [{'text': text, 'problems': claim_problems(text, [], True)} for text in cases],
            'citationNote': problems_note(validate_claims(INITIAL, EvidenceSet((evidence,)), (evidence,)))}


async def main() -> None:
    settings = Settings.from_env(deploy_env())
    settings = settings.with_model_server(await model_server_props(settings.llm_url))
    async with httpx.AsyncClient() as http:
        health = (await http.get('http://127.0.0.1:8787/health')).json()
        slots = (await http.get(settings.llm_url + '/slots')).json()
    if health['activeRuns'] or any(s['is_processing'] for s in slots):
        raise RuntimeError('Production is busy; no probe started')
    client = LlmClient(settings)
    scheduler = Scheduler(settings, client)
    gate = IntentGate(scheduler, capability_catalog())
    fixture = deterministic()
    base = [{'role': 'system', 'content': SYSTEM_PROMPT}, {'role': 'user', 'content':
        f'FASCICOLO: [{NAME}, p. 1]\n{SOURCE}\nDOCUMENTO APERTO: Istanza di fissazione udienza.\n'
        f'RICHIESTA CORRENTE: {QUESTION}'}]

    async def idle_guard() -> None:
        async with httpx.AsyncClient() as http:
            h = (await http.get('http://127.0.0.1:8787/health')).json()
        if h['activeRuns']:
            raise RuntimeError('User activity detected; stop further probes')

    async def generate(messages: list, seed: int, *, output: int = 220) -> dict:
        start = time.monotonic()
        first = None
        result = Completion()
        async for event in client.stream(messages, LLM_TOOLS, output, {'seed': seed}):
            if first is None:
                first = time.monotonic() - start
            if isinstance(event, Completion):
                result = event
        return {'text': result.text, 'toolCalls': [c.name for c in result.tool_calls],
                'seconds': time.monotonic() - start, 'firstEventS': first,
                'promptTokens': result.prompt_tokens, 'completionTokens': result.completion_tokens,
                'finishReason': result.finish_reason}

    rows = []
    try:
        for seed in (17, 29):
            # Alternate order to expose, rather than conceal, cache/order dependence.
            modes = ['clean', 'legacy-repair', 'bounded-repair']
            if seed == 29:
                modes.reverse()
            for mode in modes:
                await idle_guard()
                messages = list(base)
                if mode != 'clean':
                    note = fixture['citationNote']
                    if mode == 'bounded-repair':
                        note += (f' Il riferimento disponibile è [{NAME}, p. 1]. '
                                 f'La richiesta da soddisfare resta: {QUESTION} '
                                 'Restituisci la risposta completa alla domanda, correggendo il riferimento; '
                                 'il rilievo riguarda la citazione della risposta, non una modifica dell’atto.')
                    messages += [{'role': 'assistant', 'content': INITIAL}, {'role': 'user', 'content': note}]
                result = await generate(messages, seed)
                errors = claim_problems(result['text'], [], True)
                row = {'mode': mode, 'seed': seed, **result, 'nextClaimsCheck': errors}
                if mode == 'legacy-repair' and errors and not result['toolCalls']:
                    await idle_guard()
                    follow = messages + [{'role': 'assistant', 'content': result['text']},
                                         {'role': 'user', 'content': claims_problems_note(errors)}]
                    row['claimsRewrite'] = await generate(follow, seed)
                rows.append(row)
        # Small isolated concurrency probe, not a capacity benchmark or production SLA.
        load = []
        short = [{'role': 'system', 'content': 'Rispondi in italiano in una frase.'},
                 {'role': 'user', 'content': 'Spiega cosa chiede una istanza di fissazione udienza.'}]
        for count in (1, 3):
            for use_gate in (False, True):
                await idle_guard()
                async def one(i: int, use_gate: bool = use_gate) -> dict:
                    started = time.monotonic()
                    admission = 0.0
                    if use_gate:
                        await gate.assess({'prompt': QUESTION}, [(1, NAME, 1, SOURCE)])
                        admission = time.monotonic() - started
                    result = await generate(short, 41 + i, output=48)
                    return {'totalS': time.monotonic()-started, 'intentS': admission,
                            'generationS': result['seconds'], 'tokens': result['completionTokens']}
                result = await asyncio.gather(*(one(i) for i in range(count)))
                load.append({'concurrency': count, 'intent': use_gate, 'rows': result})
    finally:
        await client.close()
    report = {'settings': {'model': settings.model, 'source': health['source'], 'slots': settings.parallel},
              'deterministic': fixture, 'rows': rows, 'load': load,
              'limits': 'Synthetic shortened context; no tools executed; limited seeds; order/cache effects; not full replay.'}
    Path('/tmp/daylex-ciarlo-probe.json').write_text(json.dumps(report, ensure_ascii=False, indent=2))
    print(json.dumps(report, ensure_ascii=False))


if __name__ == '__main__':
    asyncio.run(main())
