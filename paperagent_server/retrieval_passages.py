"""Bounded exact source windows used by retrieval, never generated summaries."""
from __future__ import annotations

import re

from .lexicon import ITALIAN_STOPWORDS, REQUEST_WORDS

PASSAGES_PER_CANDIDATE = 3


def chunks(text: str, size: int = 1100, overlap: int = 160):
    if not 0 <= overlap < size:
        raise ValueError('invalid passage window')
    start = 0
    while start < len(text):
        end = min(len(text), start + size)
        if end < len(text):
            split = text.rfind(' ', start + size // 2, end)
            if split > start:
                end = split
        yield start, end, text[start:end]
        if end == len(text):
            break
        start = max(start + 1, end - overlap)


def select(query: str, text: str, preferred: tuple[tuple[int, int], ...] = ()) -> tuple[tuple[int, int], ...]:
    """Keep dense evidence first, then lexical windows; preserve original offsets."""
    terms = set(re.findall(r'\w+', query.casefold())) - ITALIAN_STOPWORDS - REQUEST_WORDS
    windows = list(chunks(text))
    ranked = sorted(windows, key=lambda r: (-len(terms & set(re.findall(r'\w+', r[2].casefold()))), r[0]))
    spans = []
    for start, end in (*preferred, *((a, b) for a, b, _ in ranked)):
        # An external backend may select a wider interval; split it with the same bounded policy.
        for a, b, _ in chunks(text[start:end]):
            span = (start + a, start + b)
            if span not in spans:
                spans.append(span)
            if len(spans) == PASSAGES_PER_CANDIDATE:
                return tuple(spans)
    return tuple(spans)
