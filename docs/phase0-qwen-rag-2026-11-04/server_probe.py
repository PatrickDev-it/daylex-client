"""Run on the GPU host against a selected API package; synthetic text, no private case files."""
import asyncio
import dataclasses
import json
import statistics
import sys
import time
import urllib.request
from pathlib import Path

sys.path.insert(0, sys.argv[1])
from paperagent_server.config import Settings, deploy_env
from paperagent_server.legal.verify import verify
from paperagent_server.llm import LlmClient
from paperagent_server.textmatch import quote_found


async def main():
    props = json.load(urllib.request.urlopen('http://127.0.0.1:8081/props', timeout=10))
    settings = dataclasses.replace(Settings.from_env(deploy_env()).with_model_server(props), lang_bias='')
    client = LlmClient(settings)
    requests = 0
    async def counted(request):
        nonlocal requests
        if request.url.path == '/tokenize':
            requests += 1
    client._http.event_hooks['request'] = [counted]
    payload = ['Il contratto prevede il pagamento della fattura entro trenta giorni dalla consegna. ' * 300]
    timings, counts = [], []
    try:
        for _ in range(25):
            started = time.perf_counter()
            counts.append(await client.count_tokens(payload))
            timings.append(1000 * (time.perf_counter() - started))
    finally:
        await client.close()
    source = 'Il debitore deve corrispondere al creditore la somma prevista dal contratto entro trenta giorni dalla ricezione della fattura.'
    changed = source.replace('deve', 'non deve')
    started = time.perf_counter()
    quote_results = [quote_found(changed, source * 30) for _ in range(100)]
    quote_ms = (time.perf_counter() - started) * 1000
    started = time.perf_counter()
    corpus = verify(Path(settings.legal_db))
    print(json.dumps({'package': sys.argv[1], 'model': settings.model, 'llmBuild': settings.llm_build,
        'tokenization': {'iterations': 25, 'chars': len(payload[0]), 'requests': requests,
                         'consistentCount': len(set(counts)) == 1, 'tokens': counts[0],
                         'coldMs': timings[0], 'warmMedianMs': statistics.median(timings[1:]),
                         'warmP95Ms': sorted(timings[1:])[22]},
        'literalCheck': {'iterations': 100, 'totalMs': quote_ms, 'negationAccepted': any(quote_results)},
        'corpus': {'counts': corpus['counts'], 'verificationMs': (time.perf_counter()-started)*1000}}, indent=2))


asyncio.run(main())
