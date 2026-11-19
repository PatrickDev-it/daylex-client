"""Public legal adapter: source admission and temporal filtering precede rank fusion."""
from __future__ import annotations

from dataclasses import replace

from ..kit.config import RETRIEVAL_MODE, RETRIEVAL_URL, retrieval_env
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
from . import temporal
from .library import REPEALED, Article, Library


class LegalProvider:
    def __init__(self, library: Library, *, acts: tuple[str, ...] = (), as_of: str = '',
                 backend: LocalBackend | None = None) -> None:
        self.library, self.acts, self.as_of = library, acts, as_of
        self.backend = backend or LocalBackend(retrieval_env(RETRIEVAL_URL))
        self.release_id = library.release_id()
        self.scope = 'legal:' + (self.release_id or 'unversioned') + ':' + as_of

    def _candidate(self, act: str, num: str, scores: dict | None = None, *, article=None) -> Candidate | None:
        if self.acts and act not in self.acts or not self.as_of and act in REPEALED:
            return None
        article = article or self.library.article(act, num, self.as_of or None)
        if article is None or self.as_of and article.temporal_status != 'resolved':
            return None
        return Candidate(act + '\x1f' + num, self.scope, digest(article.text), article.text,
                         {'act': act, 'num': num, 'as_of': self.as_of or None, 'url': article.url,
                          'release_id': self.release_id, 'temporal_status': article.temporal_status},
                         scores or {})

    def retrieve(self, query: str, *, limit: int = 5, mode: str = '') -> RetrievalResult:
        mode = mode or retrieval_env(RETRIEVAL_MODE)
        validate_request(query, mode, limit)
        lexical, dense, allowed = [], [], None
        if self.as_of:
            temporal.iso(self.as_of)
            # The resolver rejects conflicting/repealed observations before they can become dense candidates.
            db = self.library._db()
            allowed = []
            if db.execute("SELECT 1 FROM sqlite_master WHERE name='legal_versions'").fetchone():
                for act, num in db.execute('SELECT DISTINCT act,num FROM legal_versions'):
                    if self._candidate(act, num):
                        allowed.append(act + '\x1f' + num)
            for position, result in enumerate(temporal.search(self.library, query, self.as_of, CANDIDATES), 1):
                item = self._candidate(result['act'], result['num'], {'bm25_rank': float(position)})
                if item:
                    lexical.append(item)
        else:
            for article, score in self.library.search_scored(query, CANDIDATES, self.acts):
                item = self._candidate(article.act, article.num, {'bm25': score}, article=article)
                if item:
                    lexical.append(item)
        degraded = ''
        if mode != 'bm25':
            try:
                response = self.backend.call('search', {'query': query, 'release_id': self.release_id,
                                             'acts': self.acts, 'as_of': self.as_of, 'allowed': allowed,
                                             'limit': CANDIDATES})
                if response.get('release_id') != self.release_id:
                    raise BackendUnavailable('dense_index_version_mismatch')
                for row in response['items']:
                    item = self._candidate(row['act'], row['num'], {'dense': float(row['score'])})
                    if item is None or item.version != row['version']:
                        raise BackendUnavailable('dense_candidate_version_mismatch')
                    if 'start' in row or 'end' in row:
                        item = replace(item, passages=((row['start'], row['end']),))
                    dense.append(item)
            except (BackendUnavailable, KeyError, TypeError, ValueError) as exc:
                degraded = str(exc) if isinstance(exc, BackendUnavailable) else 'invalid_dense_candidates'
                dense = []
        return rank(query, lexical, dense, scope=self.scope, mode=mode, limit=limit,
                    backend=self.backend, degraded=degraded)


def retrieve_articles(library: Library, query: str, limit: int = 5) -> list[Article]:
    result = LegalProvider(library).retrieve(query, limit=limit)
    return [a for item in result.items if (a := library.article(item.locator['act'], item.locator['num']))]
