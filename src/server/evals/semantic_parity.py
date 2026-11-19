"""Equal development coverage: 96 supplied-fact families, four labels; not legal gold."""
from .legal_domains import DOMAINS
from .semantic_gold import Example, Source


def examples():
    for domain in DOMAINS:
        for n, (fact, contrary) in enumerate(domain.scenarios):
            key = f'{domain.axis}:{domain.key}:{n}'
            source = Source('case', 'verbale-A.txt', fact)
            for label, sources, claim in (
                ('entailed', (source,), fact),
                ('contradicted', (source,), contrary),
                ('insufficient', (source,), fact + ' Il deposito del verbale è avvenuto il 12/09/2025.'),
                ('conflict', (source, Source('case', 'verbale-B.txt', contrary)), fact),
            ):
                yield Example(key + ':' + label, domain.axis + ':' + domain.key, sources, claim, label)


EXAMPLES = tuple(examples())
