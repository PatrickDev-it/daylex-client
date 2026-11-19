"""Build equal-token synthetic/public calibration, disjoint from held-out facts."""
from __future__ import annotations

import argparse
import hashlib
import json
from dataclasses import asdict
from pathlib import Path

import httpx

from evals.legal_domains import AREAS, SECTORS
from paperagent_server.agent.context import PROBATIVE_POLICY, SESSION_SCOPE, UI_TERMINOLOGY, compact_tool_result
from paperagent_server.docsim import DocSim
from paperagent_server.legal.library import Library
from paperagent_server.legal.router import historical_sources
from paperagent_server.tools import LLM_TOOLS


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--root', type=Path, required=True)
    parser.add_argument('--chunk', type=int, default=2048)
    parser.add_argument('--name', default='calibration-v2')
    args = parser.parse_args()
    root = args.root
    destination = root / (args.name + '.txt')
    if destination.exists():
        raise FileExistsError(destination)
    library = Library(Path('/opt/paperagent/legal/legal.sqlite'))
    heldout = json.loads((root / 'cases.json').read_text())
    excluded = {c['fact'] for c in heldout}
    excluded |= {scenarios[1][0] for _, _, scenarios in SECTORS}
    system = f'{SESSION_SCOPE}\n{PROBATIVE_POLICY}\n{UI_TERMINOLOGY}'
    tools = {t['function']['name']: t for t in LLM_TOOLS}
    records, texts = [], []
    with httpx.Client(base_url='http://127.0.0.1:8082', timeout=120) as http:
        def post(endpoint, body):
            response = http.post(endpoint, json=body)
            response.raise_for_status()
            return response.json()

        def tokenize(text):
            return post('/tokenize', {'content': text, 'add_special': False, 'parse_special': True})['tokens']

        def prepare(index, area, label, fact, sector, sector_label, sector_fact):
            # Only scenario 0, and official statute text; no held-out fact or private source.
            assert fact not in excluded and sector_fact not in excluded
            matches = [a for a in library.search_articles(label, limit=8)
                       if (a.act, a.num) not in {('c.p.c.', '183'), ('c.p.c.', '641')}]
            selected = matches[:2]
            factual = f'{fact}\n{sector_fact}\nApplicabilità, termini e presupposti restano da verificare.'
            mode = index % 8
            server_tool = mode in (2, 3, 4, 5)
            if server_tool:
                if mode in (2, 5):
                    name = 'cerca_fonti'
                    arguments = {'query': label, 'fonte': 'norme'}
                    if mode == 5:
                        arguments['data_vigenza'] = '2018-01-01'
                        data = historical_sources(library, label, '2018-01-01')
                    else:
                        data = {'fonti': [asdict(a) for a in selected], 'applicabilita': 'da verificare'}
                    user = f'Verifica le fonti per la pratica {label}, settore {sector_label}; fatti: {factual}'
                else:
                    name = 'leggi_allegato' if mode == 3 else 'cerca_negli_allegati'
                    arguments = {'allegato': 'verbale-calibrazione.docx'}
                    arguments.update({'pagine': '1'} if mode == 3 else {'query': fact})
                    data = {'file': 'verbale-calibrazione.docx', 'page': 1, 'text': factual}
                    user = f'Leggi il verbale della pratica {label}, settore {sector_label}, e distingui fatti e verifiche aperte.'
                result = {'ok': True, 'summary': json.dumps(data, ensure_ascii=False)}
                spec = tools[name]['function']['parameters']
                assert set(spec.get('required', [])) <= set(arguments)
                assert all(isinstance(value, str) for value in arguments.values())
                validation = 'canonical_schema_required_fields_and_types; public_or_synthetic_tool_result'
            elif mode in (0, 6):
                name = 'create_document'
                arguments = {'title': f'Nota interna: {label}', 'pages': [{'title': 'Fatti e controlli',
                             'blocks': [{'type': 'paragraph', 'text': factual}]}]}
                sim = DocSim()
                user = f'Crea una nota della pratica, area {label}, settore {sector_label}. Fatti documentati:\n{factual}'
            else:
                name = 'replace_text'
                arguments = {'find': 'DA_VERIFICARE', 'replace': factual}
                sim = DocSim({'metadata': {'title': 'Nota interna'}, 'pages': [
                    {'title': 'Fatti', 'blocks': [{'type': 'paragraph', 'text': 'DA_VERIFICARE'}]}]})
                user = f'Completa soltanto il segnaposto DA_VERIFICARE nella nota della pratica {label}, settore {sector_label}, con questi fatti:\n{factual}'
                user += '\nDocumento aperto: ' + json.dumps(sim.doc, ensure_ascii=False)
            if not server_tool:
                result = sim.execute(name, arguments)
                assert result['ok'], result
                validation = 'executed_with_DocSim'
            messages = [{'role': 'system', 'content': system}, {'role': 'user', 'content': user},
                {'role': 'assistant', 'content': '', 'tool_calls': [{'id': 'calibration-call', 'type': 'function',
                 'function': {'name': name, 'arguments': json.dumps(arguments, ensure_ascii=False)}}]},
                {'role': 'tool', 'tool_call_id': 'calibration-call', 'content': compact_tool_result(result, 1400)},
                {'role': 'assistant', 'content': ('I fatti acquisiti sono distinti dalle verifiche ancora necessarie.' if server_tool
                  else 'La nota è aggiornata. I presupposti giuridici indicati richiedono verifica.')}]
            rendered = post('/apply-template', {'messages': messages, 'tools': [tools[name]],
                                                'add_generation_prompt': False})['prompt']
            ids = tokenize(rendered)
            if len(ids) > args.chunk:
                raise ValueError(f'Untruncated conversation exceeds chunk: {area} {len(ids)} > {args.chunk}')
            # Token quota, not character quota. Fill only the tail with attributed public statute text.
            filler = '\n'.join(a.citation + '\n' + a.text for a in selected)
            if not filler:
                filler = f'{fact}\n{sector_fact}\n{PROBATIVE_POLICY}'
            fill_ids = tokenize('\nFONTI PUBBLICHE PER CALIBRAZIONE, NON QUALIFICAZIONE DEL CASO:\n' + filler)
            ids += (fill_ids * (args.chunk // len(fill_ids) + 1))[:args.chunk - len(ids)]
            text = post('/detokenize', {'tokens': ids})['content']
            if tokenize(text) != ids:
                raise ValueError('Tokenizer round trip does not preserve calibration boundaries')
            texts.append(text)
            records.append({'area': area, 'sector': sector, 'tokens': len(ids), 'text_sha256': hashlib.sha256(text.encode()).hexdigest(),
                            'sources': [asdict(a) for a in selected], 'tool': name, 'validation': validation})

        for i, (area, label, scenarios) in enumerate(AREAS):
            sector, sector_label, sector_scenarios = SECTORS[i % len(SECTORS)]
            prepare(i, area, label, scenarios[0][0], sector, sector_label, sector_scenarios[0][0])
        # Equal area and sector quotas above; four separate general Italian/agent replay chunks.
        for i in range(4):
            prepare(32 + i, 'general', 'organizzazione dello studio',
                    f'La riunione interna numero {i + 101} è rinviata; nessun deposito è attestato.',
                    'general', 'organizzazione interna', 'La bozza richiede il controllo delle fonti prima della firma.')
    destination.write_text(''.join(texts), encoding='utf-8')
    manifest = {'schema': 1, 'tokens': sum(r['tokens'] for r in records), 'chunks': len(records),
                'context': args.chunk, 'private_data': False, 'method': 'imatrix activation calibration, not gradient training',
                'corpus_sha256': hashlib.sha256(destination.read_bytes()).hexdigest(),
                'heldout_sha256': hashlib.sha256((root / 'cases.json').read_bytes()).hexdigest(),
                'records': records}
    (root / (args.name + '-manifest.json')).write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in manifest.items() if k != 'records'}), flush=True)


if __name__ == '__main__':
    main()
