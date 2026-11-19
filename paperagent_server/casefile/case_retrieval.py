"""Case adapter: only live, authorized chunks can enter dense search or rank fusion."""
from __future__ import annotations

import threading
import time

from ..kit.config import CASE_RETRIEVAL_MODE, RETRIEVAL_URL, retrieval_env
from ..kit.retrieval import (
    CANDIDATES,
    BackendUnavailable,
    Candidate,
    LocalBackend,
    RetrievalResult,
    digest,
    rank,
    validate_request,
)

# Ahead of a run's searches the case's chunks are embedded a few at a time: the service answers one request at a
# time and a waiting one gives up after 1 s (busy), so a long call would push the run's own searches to bm25.
# Measured on the CPU service (2026-11-12, journal): 320 chunks in 16-19 s, 17-20 a second, so a batch holds it
# for about a second, and within WARM_LIMIT_S a case of about 3000 chunks of the 5000 allowed: past that, the
# rest is embedded by the searches as before the warm-up.
WARM_BATCH = 24
WARM_PAUSE_S = 0.05  # between two batches: room for a search that waits
WARM_BUSY_S = 1.0
WARM_LIMIT_S = 180.0
WARM_QUERY = 'fascicolo'  # the service scores every call: the cheapest query that is not empty
# The threads whose case is being embedded: their searches meanwhile take bm25 at once, as they would after waiting
# up to 5 s for the service to embed the same chunks (measured: the run's own first search often comes first).
_warming: set[str] = set()
_warming_lock = threading.Lock()


class CaseProvider:
    def __init__(self, store, session: str, *, doc_ids: list[int] | None = None,
                 backend: LocalBackend | None = None) -> None:
        self.store, self.session, self.doc_ids = store, session, doc_ids
        self.backend = backend or LocalBackend(retrieval_env(RETRIEVAL_URL))

    def retrieve(self, query: str, *, limit: int = 5, mode: str = '') -> RetrievalResult:
        mode = mode or _mode()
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
            lexical = [self._candidate(docs, row, {'bm25_rank': float(i), **({'bm25': float(row['bm25'])}
                        if row['bm25'] is not None else {'exact': 1.0})}) for i, row in enumerate(rows, 1)]
            if mode != 'bm25':
                permitted = self._permitted(db, docs)
                if permitted is None:
                    degraded = 'private_candidate_limit'
                elif _is_warming(self.session):
                    degraded = 'private_index_warming'
                else:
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

    def warm(self) -> tuple[str, int]:
        """The case's chunks embedded in the local service before the run searches them: a search that finds them
        missing waits up to 5 s per call and falls back to bm25 while they are embedded (measured: 400 chunks, two
        calls of 5 s each). How it ended (warm, bm25, empty, limit, warming or the service's code), and the chunks.
        One warm-up per thread at a time (already); the case is read under its lock, the service called after."""
        if _mode() == 'bm25':
            return 'bm25', 0
        with _warming_lock:
            if self.session in _warming:
                return 'already', 0
            _warming.add(self.session)
        try:
            with self.store._lock(self.session), self.store._case(self.session) as db:
                if db is None:
                    return 'empty', 0
                docs = {d['id']: d for d in self.store._docs(db)}
                permitted = self._permitted(db, docs) if docs else {}
            if not permitted:
                return ('limit' if permitted is None else 'empty'), 0
            passages = [{'id': c.id, 'text': c.text} for c in permitted.values()]
            return self._embed(passages), len(passages)
        finally:
            with _warming_lock:
                _warming.discard(self.session)

    def _embed(self, passages: list[dict[str, str]]) -> str:
        deadline = time.monotonic() + WARM_LIMIT_S
        start = 0
        while start < len(passages):
            if time.monotonic() > deadline:
                return 'warming'
            try:
                self.backend.call('private', {'scope': digest(self.session), 'query': WARM_QUERY,
                                              'passages': passages[start:start + WARM_BATCH]})
            except BackendUnavailable as exc:
                if str(exc) == 'busy':
                    time.sleep(WARM_BUSY_S)
                    continue
                if str(exc) != 'private_index_warming':
                    return str(exc)
                continue
            start += WARM_BATCH
            time.sleep(WARM_PAUSE_S)
        return 'warm'

    def _candidate(self, docs, row, scores=None) -> Candidate:
        doc = docs[row['doc_id']]
        version = digest(row['text'])
        locator = {'name': doc['name'], 'document': doc['number'], 'document_id': doc['id'],
                   'original_sha256': doc['sha'], 'page': row['page'], 'chunk_id': row['id']}
        return Candidate(f'{doc["sha"]}:{row["page"]}:{row["id"]}:{version}', self.session,
                         version, row['text'], locator, scores or {})

    def _permitted(self, db, docs) -> dict[str, Candidate] | None:
        """Every chunk of `docs`, authorized in SQLite before it reaches the local model or its scoped cache; None
        past the service's limit."""
        where = ','.join('?' for _ in docs)
        all_rows = db.execute(f'SELECT id,doc_id,page,text FROM chunks WHERE doc_id IN ({where}) '
                              'ORDER BY id LIMIT 5001', tuple(docs)).fetchall()
        if len(all_rows) > 5000:
            return None
        return {c.id: c for row in all_rows if (c := self._candidate(docs, row))}


def _is_warming(session: str) -> bool:
    with _warming_lock:
        return session in _warming


def _mode() -> str:
    return retrieval_env(CASE_RETRIEVAL_MODE)
