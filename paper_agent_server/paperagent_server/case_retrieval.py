"""Case adapter: only live, authorized chunks can enter dense search or rank fusion."""
from __future__ import annotations

from .retrieval import (
    CANDIDATES,
    CASE_MODE_KEY,
    BackendUnavailable,
    Candidate,
    LocalBackend,
    RetrievalResult,
    configured_mode,
    digest,
    rank,
    validate_request,
)


class CaseProvider:
    def __init__(self, store, session: str, *, doc_ids: list[int] | None = None,
                 backend: LocalBackend | None = None) -> None:
        self.store, self.session, self.doc_ids = store, session, doc_ids
        self.backend = backend or LocalBackend()

    def retrieve(self, query: str, *, limit: int = 5, mode: str = '') -> RetrievalResult:
        mode = mode or configured_mode(CASE_MODE_KEY)
        validate_request(query, mode, limit)
        lexical, dense, degraded = [], [], ''
        with self.store._lock(self.session), self.store._case(self.session) as db:
            if db is None:
                return RetrievalResult((), mode, 'bm25', 'empty_case')
            docs = {d['id']: d for d in self.store._docs(db)
                    if self.doc_ids is None or d['id'] in self.doc_ids}
            if not docs:
                return RetrievalResult((), mode, 'bm25', 'empty_scope')
            rows = self.store._search(db, query, list(docs), CANDIDATES)

            def candidate(row, scores=None):
                doc = docs[row['doc_id']]
                version = digest(row['text'])
                locator = {'name': doc['name'], 'document': doc['number'], 'document_id': doc['id'],
                           'original_sha256': doc['sha'], 'page': row['page'], 'chunk_id': row['id']}
                return Candidate(f'{doc["sha"]}:{row["page"]}:{row["id"]}:{version}', self.session,
                                 version, row['text'], locator, scores or {})

            lexical = [candidate(row, {'bm25_rank': float(i), **({'bm25': float(row['bm25'])}
                        if row['bm25'] is not None else {'exact': 1.0})}) for i, row in enumerate(rows, 1)]
            if mode != 'bm25':
                # Authorize in SQLite before transmitting to the local model or consulting its scoped cache.
                where = ','.join('?' for _ in docs)
                all_rows = db.execute(f'SELECT id,doc_id,page,text FROM chunks WHERE doc_id IN ({where}) '
                                      'ORDER BY id LIMIT 5001', tuple(docs)).fetchall()
                if len(all_rows) > 5000:
                    degraded = 'private_candidate_limit'
                else:
                    permitted = {c.id: c for row in all_rows if (c := candidate(row))}
                    try:
                        result = self.backend.call('private', {'scope': digest(self.session), 'query': query,
                                    'passages': [{'id': c.id, 'text': c.text} for c in permitted.values()]})
                        for row in result['items']:
                            c = permitted[row['id']]
                            dense.append(Candidate(c.id, c.scope, c.version, c.text, c.locator,
                                                   {'dense': float(row['score'])}))
                    except (BackendUnavailable, KeyError, TypeError, ValueError) as exc:
                        dense = []
                        degraded = str(exc) if isinstance(exc, BackendUnavailable) else 'invalid_dense_candidates'
            return rank(query, lexical, dense, scope=self.session, mode=mode, limit=limit,
                        backend=self.backend, degraded=degraded)
