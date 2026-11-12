"""Shared, scope-bound retrieval contract and deterministic rank fusion.

Backends supply authorized candidates. This module never grants access from an ID or a score.
"""
from __future__ import annotations

import hashlib
import json
import math
import os
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .retrieval_passages import select

MODES = frozenset({'bm25', 'dense', 'rrf', 'rerank'})
CANDIDATES = 40
RRF_K = 60

# deploy/api.env chooses each branch and common.env the service's port. Providers are built deep in the library,
# so they read the environment here, when they search; config.Settings checks the same keys when the API starts,
# so a typo stops the service instead of degrading every search to bm25.
LEGAL_MODE_KEY = 'PAPERAGENT_RETRIEVAL_MODE'
CASE_MODE_KEY = 'PAPERAGENT_CASE_RETRIEVAL_MODE'
ENDPOINT_KEY = 'PAPERAGENT_RETRIEVAL_URL'
DEFAULT_MODE = 'bm25'


def configured_mode(key: str, env: Mapping[str, str] = os.environ) -> str:
    return env.get(key, DEFAULT_MODE)


def configured_endpoint(env: Mapping[str, str] = os.environ) -> str:
    """An explicit URL (an eval's own service) or the host's service on RETRIEVAL_PORT; empty: no dense branch."""
    if ENDPOINT_KEY in env:
        return env[ENDPOINT_KEY]
    return f'http://127.0.0.1:{env["RETRIEVAL_PORT"]}' if env.get('RETRIEVAL_PORT') else ''


def digest(text: str) -> str:
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


@dataclass(frozen=True)
class Candidate:
    id: str
    scope: str
    version: str
    text: str
    locator: dict = field(default_factory=dict)
    scores: dict[str, float] = field(default_factory=dict)
    passages: tuple[tuple[int, int], ...] = ()

    def __post_init__(self) -> None:
        if self.version != digest(self.text):
            raise ValueError('candidate content version mismatch')
        if any(type(value) not in (int, float) or not math.isfinite(value) for value in self.scores.values()):
            raise ValueError('candidate score must be finite')
        for span in self.passages:
            if (len(span) != 2 or any(type(v) is not int for v in span)
                    or not 0 <= span[0] < span[1] <= len(self.text)):
                raise ValueError('candidate passage outside source')

    def record(self) -> dict:
        return {'id': self.id, 'scope_sha256': digest(self.scope), 'version': self.version,
                'text_sha256': digest(self.text), 'locator': self.locator, 'scores': self.scores,
                'passages': [{'start': a, 'end': b, 'unit': 'unicode_code_point'} for a, b in self.passages]}


@dataclass(frozen=True)
class RetrievalResult:
    items: tuple[Candidate, ...]
    requested_mode: str
    effective_mode: str
    degraded: str = ''

    def record(self) -> dict:
        return {'schema': 1, 'requested_mode': self.requested_mode, 'effective_mode': self.effective_mode,
                'degraded': self.degraded or None, 'items': [item.record() for item in self.items],
                'semantic_entailment': None}


def fuse(lexical: list[Candidate], dense: list[Candidate], scope: str) -> list[Candidate]:
    """RRF over identities, with a stable tie break and no duplicate votes within a branch."""
    merged: dict[str, Candidate] = {}
    for branch, rows in (('bm25', lexical), ('dense', dense)):
        seen: set[str] = set()
        for rank, item in enumerate(rows, 1):
            if item.scope != scope:
                raise ValueError('candidate outside authorized scope')
            if item.id in seen:
                continue
            seen.add(item.id)
            prior = merged.get(item.id)
            if prior and (prior.version != item.version or prior.text != item.text or prior.locator != item.locator):
                raise ValueError('candidate identity collision')
            scores = dict(prior.scores if prior else {})
            scores.update(item.scores)
            scores[branch + '_rank'] = float(rank)
            scores['rrf'] = scores.get('rrf', 0.0) + 1.0 / (RRF_K + rank)
            spans = tuple(dict.fromkeys((*(prior.passages if prior else ()), *item.passages)))
            merged[item.id] = replace(item, scores=scores, passages=spans)
    return sorted(merged.values(), key=lambda item: (-item.scores['rrf'], item.id))


class BackendUnavailable(RuntimeError):
    pass


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *_args, **_kwargs):
        raise BackendUnavailable('retrieval_redirect_refused')


def validate_request(query: str, mode: str, limit: int) -> None:
    if not isinstance(query, str) or not query.strip() or len(query) > 12000:
        raise ValueError('invalid retrieval query')
    if mode not in MODES or type(limit) is not int or not 1 <= limit <= CANDIDATES:
        raise ValueError('invalid retrieval mode or limit')


class LocalBackend:
    """Only a loopback CPU service; private source text cannot be configured to leave this host."""
    def __init__(self, endpoint: str | None = None) -> None:
        self.endpoint = endpoint if endpoint is not None else configured_endpoint()
        self._opener = build_opener(ProxyHandler({}), _NoRedirect())
        if self.endpoint:
            parsed = urlparse(self.endpoint)
            if (parsed.scheme != 'http' or parsed.hostname not in ('127.0.0.1', '::1') or parsed.username
                    or parsed.password or parsed.path not in ('', '/') or parsed.query or parsed.fragment):
                raise ValueError('retrieval service must be an uncredentialed loopback HTTP endpoint')

    def call(self, action: str, data: dict, timeout: float = 8.0) -> dict:
        if not self.endpoint:
            raise BackendUnavailable('dense_backend_disabled')
        body = json.dumps(data, ensure_ascii=False).encode()
        if len(body) > 16 * 1024 * 1024:
            raise BackendUnavailable('candidate_payload_limit')
        try:
            request = Request(self.endpoint.rstrip('/') + '/' + action, data=body,
                              headers={'Content-Type': 'application/json'})
            with self._opener.open(request, timeout=timeout) as response:
                result = json.loads(response.read(4 * 1024 * 1024 + 1))
            if not isinstance(result, dict) or result.get('error'):
                raise BackendUnavailable('invalid_backend_response')
            return result
        except HTTPError as exc:
            try:
                code = json.loads(exc.read(1024)).get('error')
            except (ValueError, OSError):
                code = None
            if code in ('busy', 'private_index_warming', 'private_candidate_limit', 'index_version_mismatch'):
                raise BackendUnavailable(code) from exc
            raise BackendUnavailable('dense_backend_unavailable') from exc
        except (URLError, TimeoutError, ValueError, OSError) as exc:
            raise BackendUnavailable('dense_backend_unavailable') from exc


def rank(query: str, lexical: list[Candidate], dense: list[Candidate], *, scope: str, mode: str,
         limit: int, backend: LocalBackend | None = None, degraded: str = '') -> RetrievalResult:
    validate_request(query, mode, limit)
    # Validate the scope even for a single-branch ablation or degraded response.
    fused = fuse(lexical, dense, scope)
    effective = 'bm25' if degraded else mode
    selected = lexical if effective == 'bm25' else dense if effective == 'dense' else fused
    if effective == 'rerank' and selected:
        try:
            selected = [replace(c, passages=select(query, c.text, c.passages)) for c in selected[:CANDIDATES]]
            texts = [c.text[a:b] for c in selected for a, b in c.passages]
            result = (backend or LocalBackend()).call('rerank',
                       {'query': query, 'texts': texts})
            scores = result.get('scores', [])
            if len(scores) != len(texts) or any(
                    type(s) not in (float, int) or not math.isfinite(s) for s in scores):
                raise BackendUnavailable('invalid_rerank_scores')
            position, rescored = 0, []
            for candidate in selected:
                end = position + len(candidate.passages)
                rescored.append(replace(candidate, scores={**candidate.scores,
                                                          'rerank': float(max(scores[position:end]))}))
                position = end
            selected = sorted(rescored,
                              key=lambda c: (-c.scores['rerank'], -c.scores['rrf'], c.id))
        except BackendUnavailable as exc:
            effective, degraded = 'rrf', str(exc)
    return RetrievalResult(tuple(selected[:limit]), mode, effective, degraded)
