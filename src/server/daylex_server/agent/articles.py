"""The articles of the open document, read from their headings ("Art. 13 – Rinnovo"): the passages the context puts
before the overview when a request names an article or its subject, and what an article number the agent gives is
held to. One reading, so the article the model is shown and the article its answer is checked against never differ.
"""

from __future__ import annotations

import re
from collections import Counter
from typing import Any, NamedTuple

from ..kit.lexicon import DOCUMENT_WORDS, ITALIAN_STOPWORDS, VERB_NOUNS, stem
from ..kit.textmatch import sentences
from .intents import EDIT_VERBS

ARTICLE = re.compile(r"\bart(?:icolo|\.)\s*(\d+(?:[- ](?:bis|ter|quater))?)\b", re.IGNORECASE)
HEADING = re.compile(r"(?im)^\s*(?:[#*_]+\s*)?art(?:icolo|\.)\s*(\d+(?:[- ](?:bis|ter|quater))?)\b", re.IGNORECASE)
# What follows the number of a law's article, never a clause's: "art. 1373 c.c.", "art. 18 del D.Lgs. 50/2016".
STATUTE = re.compile(r"\s*(?:c\.\s*(?:c|p)\.|(?:del(?:la)?\s+)?(?:codice|legge|costituzione|decreto|d\.\s*lgs|"
                     r"d\.\s*p\.\s*r|regolamento|direttiva)\b)", re.IGNORECASE)
PASSAGE_CHARS = 1200
# A subject at most this many articles speak of tells one article from the others.
DISTINCTIVE = 2
# The articles a request names by their subject, at most.
TOPIC_HEADINGS = 3


def key(label: str) -> str:
    return label.lower().replace(" ", "-")


def subjects(text: str) -> set[str]:
    """The stems of the words a clause can be named by; an elided word ("dell'") is never one."""
    words = re.findall(r"\b[a-zà-ÿ]{4,}\b(?!['’])", text.lower())
    return {stem(VERB_NOUNS.get(w, w)) for w in words if w not in ITALIAN_STOPWORDS and w not in DOCUMENT_WORDS}


def cited(text: str) -> set[str]:
    """The clause numbers `text` names: "art. 12", never a law's "art. 1373 c.c."."""
    return {key(m[1]) for m in ARTICLE.finditer(text) if not STATUTE.match(text[m.end():])}


class Heading(NamedTuple):
    key: str
    title: str
    subjects: set[str]
    passage: list[tuple[Any, int, str]]


def headings(doc: dict[str, Any] | None) -> list[Heading]:
    """Every article heading of the document in order: its number, its title ("Rinnovo") and the title's subjects,
    and its passage as (page, block, text) - the heading and the block under it. The page title is block 0."""
    found = []
    for page in doc.get("pages", []) if isinstance(doc, dict) else []:
        if not isinstance(page, dict):
            continue
        number = page.get("page")
        candidates = [{"text": page.get("title")}, *(page.get("blocks") or [])]
        for index, block in enumerate(candidates):
            if not isinstance(block, dict):
                continue
            text = str(block.get("text") or block.get("title") or "")
            for match in HEADING.finditer(text):
                passage = [(number, index, text[match.start():match.start() + PASSAGE_CHARS])]
                if index + 1 < len(candidates) and isinstance(following := candidates[index + 1], dict):
                    body = str(following.get("text") or "")
                    if body and not HEADING.match(body):
                        passage.append((number, index + 1, body[:PASSAGE_CHARS]))
                line = text[match.end():].split("\n", 1)[0]
                found.append(Heading(key(match[1]), re.sub(r"^[\s–—:.)-]+", "", line).strip(), subjects(line),
                                     passage))
    return found


def extents(doc: dict[str, Any] | None) -> dict[str, set[tuple[int, int]]]:
    """Every article of the document as the (page, block) places it spans, numbered as the tools number them: from
    its heading to the block before the next article's heading."""
    out: dict[str, set[tuple[int, int]]] = {}
    current: set[tuple[int, int]] | None = None
    for p, page in enumerate(doc.get("pages") or [] if isinstance(doc, dict) else [], 1):
        for b, block in enumerate((page or {}).get("blocks") or [] if isinstance(page, dict) else [], 1):
            if isinstance(block, dict) and (match := HEADING.match(str(block.get("text") or ""))):
                current = out.setdefault(key(match[1]), set())
            if current is not None:
                current.add((p, b))
    return out


# An edit a sentence orders; what a quote between «» holds is text to write, never an order.
_EDIT = re.compile(rf"\b(?:{'|'.join(EDIT_VERBS)})(?:l[aoie]|gli|ne)?\b", re.IGNORECASE)


def placed(request: str) -> set[str]:
    """The articles `request` places its edit in: those a sentence ordering an edit cites ("Nell'art. 7 sostituisci
    …"), never one a sentence names where a text only is or stays ("La stessa frase compare nell'art. 18: lì deve
    restare com'è")."""
    bare = re.sub(r"«[^«»]*»", "«»", request)
    return {number for sentence in sentences(bare) if _EDIT.search(sentence) for number in cited(sentence)}


# A request that wants the text changed wherever it is.
_EVERYWHERE = re.compile(r"(?i)\b(?:ovunque|dappertutto|in tutto il documento|ogni volta che|"
                         r"tutte le (?:volte|occorrenze))\b")


def confined(request: str, doc: dict[str, Any] | None) -> tuple[list[str], set[tuple[int, int]]]:
    """The articles `request` confines its edit to and the (page, block) places they span in `doc`: none when it places
    the edit in none, wants the text changed wherever it is or names an article `doc` does not hold. A text outside
    them is a copy the request keeps («La stessa frase compare nell'art. 18: lì deve restare com'è»)."""
    where = set() if _EVERYWHERE.search(request) else placed(request)
    spans = extents(doc)
    if not where or not where <= spans.keys():
        return [], set()
    return sorted(where), set().union(*(spans[number] for number in where))


def designated(text: str, found: list[Heading]) -> list[Heading]:
    """The articles among `found` that `text` names: by number first, then up to TOPIC_HEADINGS whose heading
    carries a subject it names that at most DISTINCTIVE headings share ("il rinnovo" -> "Art. 13 – Rinnovo")."""
    numbers, asked = cited(text), subjects(text)
    shared = Counter(s for h in found for s in h.subjects)
    topical = [h for h in found if h.key not in numbers and any(shared[s] <= DISTINCTIVE for s in h.subjects & asked)]
    return [*(h for h in found if h.key in numbers), *topical[:TOPIC_HEADINGS]]


def misnumbered(text: str, doc: dict[str, Any] | None, asked: set[str] = frozenset()) -> list[str]:
    """The sentences of `text` that give a clause of the open document another article's number, each with the
    number the document gives it. A sentence names one article and a subject that tells articles apart; the
    article it names never speaks of that subject, and the heading of exactly one other article carries it. Two
    articles in one sentence, a law's article, a number the document has no heading for: not this check's. When
    the number is one of `asked`, the articles the request designates, it is the subject that is wrong: the 9B,
    told the subject's number, replaced the reference the request asked for with it."""
    found = headings(doc)
    spoken = {h.key: subjects(" ".join(t for _, _, t in h.passage)) for h in found}
    spread = Counter(s for said in spoken.values() for s in said)
    problems = []
    for sentence in sentences(text):
        numbers = cited(sentence)
        own = next((h for h in found if h.key in numbers), None) if len(numbers) == 1 else None
        if own is None:
            continue
        said = {s for s in subjects(sentence) if spread[s] <= DISTINCTIVE}
        if said & spoken[own.key]:
            continue
        others = [h for h in found if h.key != own.key and h.subjects & said]
        if len(others) == 1 and own.key in asked:
            problems.append(f"«{sentence}»: l'art. {own.key} («{own.title}») è quello che la richiesta chiede di "
                            "richiamare: tieni il numero e dagli l'argomento della sua intestazione, perché nel "
                            f"documento aperto «{others[0].title}» è l'art. {others[0].key}")
        elif len(others) == 1:
            problems.append(f"«{sentence}»: nel documento aperto «{others[0].title}» è l'art. {others[0].key}, "
                            f"mentre l'art. {own.key} è «{own.title}»")
    return problems
