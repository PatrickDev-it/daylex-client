"""Equal-weight shared engineering controls on 32 areas and 16 sectors; no professional legal qualification."""
import hashlib
import json
import statistics
import tempfile
import time
from pathlib import Path

from evals.harness import parser
from evals.legal_domains import DOMAINS
from evals.temporal_benchmark import controls
from paperagent_server.case_retrieval import CaseProvider
from paperagent_server.evidence import EvidencePack
from paperagent_server.fascicolo import Store
from paperagent_server.provenance import Evidence, Origin
from paperagent_server.retrieval import BackendUnavailable


class Offline:
    def call(self, *_args, **_kwargs):
        raise BackendUnavailable('deliberate_outage')


def rejected(action):
    try:
        action()
    except (ValueError, KeyError):
        return True
    return False


def _scenario(store, scope, fact, false_claim):
    entries = []
    raw = fact.encode()
    original = hashlib.sha256(raw).hexdigest()
    source = Evidence.of(Origin.CASE_DOCUMENT, fact, scope=scope, name='fixture.txt',
                         source_sha256=original, page=1, voice='dichiarazione nella fixture')
    pack = EvidencePack((source,), scope)
    cited = pack.quote(source.source_id, fact)
    store.add(scope, 'fixture.txt', 'text/plain', raw, added=1)
    for name, action in [
        ('exact_span_resolves', lambda: pack.resolve(cited.id)['quote'] == fact),
        ('polarity_mutation_not_literal', lambda: rejected(lambda: pack.quote(source.source_id, false_claim))),
        ('semantic_status_separate', lambda: pack.resolve(cited.id)['semantic_verdict'] == 'not_evaluated'),
        ('cross_case_refused', lambda: rejected(lambda: EvidencePack((source,), 'foreign'))),
        ('private_citation_resolves', lambda: store.citation(scope, original, 1, quote=fact)['quote'] == fact),
        ('dense_outage_explicit', lambda: CaseProvider(store, scope, backend=Offline()).retrieve(
             fact, mode='rrf').degraded == 'deliberate_outage'),
    ]:
        started = time.perf_counter()
        entries.append({'control': name, 'passed': bool(action()),
                        'ms': (time.perf_counter() - started) * 1000})
    store.delete(scope)
    return entries


def measure(library, root: Path) -> dict:
    rows = []
    store = Store(str(root))
    for domain in DOMAINS:
        entries = controls(library, domain)
        for index, (fact, false_claim) in enumerate(domain.scenarios):
            scope = domain.key + ':' + str(index)
            entries.extend({**entry, 'control': f'{index}:' + entry['control']}
                           for entry in _scenario(store, scope, fact, false_claim))
        rows.append({'domain': domain.key, 'axis': domain.axis, 'label': domain.label, 'weight': 1 / len(DOMAINS),
                     'controls': entries, 'pass_rate': statistics.mean(c['passed'] for c in entries)})
    return {'legal_qualification': False, 'professional_gold_cases': 0,
            'independent_synthetic_source_families': sum(len(d.scenarios) for d in DOMAINS),
            'interpretation': 'shared technical invariants; not 1776 independent legal cases',
            'domains': rows, 'controls': sum(len(r['controls']) for r in rows),
            'passed': sum(c['passed'] for r in rows for c in r['controls']),
            'macro_pass_rate': statistics.mean(r['pass_rate'] for r in rows)}


def main():
    from paperagent_server.legal.library import Library

    options = parser(repeat=False)
    options.add_argument('--db', type=Path, required=True)
    options.add_argument('--output', type=Path, required=True)
    args = options.parse_args()
    with tempfile.TemporaryDirectory(prefix='daylex-conformance-') as folder:
        result = measure(Library(args.db), Path(folder))
    args.output.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps({k: v for k, v in result.items() if k != 'domains'}))
    if result['passed'] != result['controls']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
