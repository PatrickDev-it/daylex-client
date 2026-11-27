"""Text compared the way a reader compares it: the same words whatever the case, the accents and the punctuation,
and a sentence that does not end at "art." or "Cass.". Every check that asks "does the document say this?" or
"which sentence is this?" goes through here, so two checks never disagree on what a word or a sentence is."""

from __future__ import annotations

import re
import unicodedata
from difflib import SequenceMatcher


def words(text: str) -> list[str]:
    """The words of the text, lower case and without accents: "credibilita'", typed on a keyboard without them
    or written so by a judgment's PDF, is the "credibilità" of the page."""
    bare = "".join(c for c in unicodedata.normalize("NFKD", text.lower()) if not unicodedata.combining(c))
    return re.findall(r"[0-9a-z]+", bare)


def collapse(text: str) -> str:
    """The text with every run of whitespace (line breaks included) turned into one space, and trimmed."""
    return " ".join(text.split())


def fold(text: str) -> str:
    """The text as its words joined by one space: what `in` compares."""
    return " ".join(words(text))


def quote_found(quote: str, text: str) -> bool:
    """Literal normalized token sequence. OCR recovery belongs to quoted_span, never to this verdict."""
    q = words(quote)
    if len(q) < 2:
        return False
    t = words(text)
    return f" {' '.join(q)} " in f" {' '.join(t)} "


def sentence_found(sentence: str, text: str) -> bool:
    """A sentence given word for word that the text holds as a sentence: its words end one of the text's sentences,
    whatever label opens it ("Fatto: Il ricorso..."). "...delle opere eseguite." does not hold "...delle opere.",
    nor "...nel contenzioso (rif. X)." "...nel contenzioso."."""
    said = sentences(sentence)
    return quote_found(sentence, text) and bool(said) and any(
        f" {fold(s)}".endswith(f" {fold(said[-1])}") for s in sentences(text))


_NEGATIONS = frozenset({"non", "ne", "nessun", "nessuno", "nessuna", "mai", "senza", "nulla", "niente", "neppure",
                        "nemmeno", "neanche"})


def _slip(written: str, page: str) -> bool:
    """One word written for another by a slip («agevile» for «agevole»): nearly the same letters, not a figure
    nor a negation."""
    return (not any(c.isdigit() for c in written + page) and not {written, page} & _NEGATIONS
            and SequenceMatcher(None, written, page, autojunk=False).ratio() >= 0.75)


def quoted_span(quote: str, text: str) -> str | None:
    """The text's own words for a quote of it: copied verbatim, or with a slip of the pen - a word in fifteen
    misspelled, the first or last word cut - in a passage long enough to tell (eight words). Word for word in
    the same places: a word added, dropped or replaced, a figure or a negation changed is another passage."""
    bounds = quoted_bounds(quote, text)
    return text[bounds[0]:bounds[1]] if bounds else None


def quoted_bounds(quote: str, text: str) -> tuple[int, int] | None:
    """Where quoted_span's passage starts and ends in the text, for a fix made in place."""
    q = words(quote)
    spans = [(w, m.start(), m.end()) for m in re.finditer(r"[^\W_]+", text) for w in words(m[0])]
    t = [w for w, _, _ in spans]
    if len(q) < 2 or not t:
        return None
    match = SequenceMatcher(None, t, q, autojunk=False).find_longest_match(0, len(t), 0, len(q))
    start = match.a - match.b
    if not match.size or start < 0 or start + len(q) > len(t):
        return None
    slips = 0
    for i, (page, written) in enumerate(zip(t[start:start + len(q)], q)):
        edge = (not any(c.isdigit() for c in page + written) and not {page, written} & _NEGATIONS
                and ((i == len(q) - 1 and page.startswith(written)) or (i == 0 and page.endswith(written))))
        if page == written or edge:
            continue
        if not _slip(written, page):
            return None
        slips += 1
    if slips > (0 if len(q) < 8 else max(1, len(q) // 15)):
        return None
    return spans[start][1], spans[start + len(q) - 1][2]


ABBREVIATIONS = ("art", "Art", "artt", "Artt", "Ill", "Ecc", "Cass", "Sez", "sent", "ord", "doc", "cfr", "pag", "pagg",
                 "Lgs", "lgs")
CODES = ("cod", "proc", "pen", "civ")
_SENTENCE = re.compile(r"(?:[^.;!?\n]|(?<=\d)\.(?=\d)|(?<=\b[a-zA-Z])\.|"
                       + "|".join(rf"(?<=\b{a})\." for a in ABBREVIATIONS) + "|"
                       + "|".join(rf"(?<=\b{a})\.(?!\s+[A-ZÀ-Ý])" for a in CODES) + r")+[.;!?]?")


def sentences(text: str) -> list[str]:
    """The sentences of the text, each with its closing mark, without the spaces around it."""
    return [s for s in (m.strip() for m in _SENTENCE.findall(text)) if s]


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """Where each sentence is in the text, for a fix made in place."""
    out = []
    for m in _SENTENCE.finditer(text):
        start, end = m.start() + len(m[0]) - len(m[0].lstrip()), m.end() - len(m[0]) + len(m[0].rstrip())
        if start < end:
            out.append((start, end))
    return out


def paragraphs(text: str) -> list[str]:
    """The paragraphs of the text: the blocks between blank lines."""
    return re.split(r"\n\s*\n", text)


def stems(text: str, size: int = 7, shortest: int = 5, skip: frozenset[str] = frozenset()) -> list[str]:
    """The stems of the text's longer words, in order and once each: "confisca per equivalente" -> ["confisc",
    "equival"]. The first `size` letters stand for the word, so "risarcimento" finds "risarcire"."""
    found = (w for w in re.findall(rf"[^\W_]{{{shortest},}}", text.lower()) if w not in skip)
    return list(dict.fromkeys(w[:size] for w in found))
