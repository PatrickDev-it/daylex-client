"""Italian only, at run time: the logit bias as llama-server takes it, the check of a reply that drifted all the same,
and the elision a model's tokens wrote apart. The bias is built once per model by language.py, which reads the
prompts; here it is only read.
"""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path

from .lexicon import ENGLISH_MARKERS, ITALIAN_MARKERS

log = logging.getLogger(__name__)

# The bias values language.py writes: a token of a script that is never Italian, and an English function word.
BANNED = -100.0
ENGLISH = -8.0

_FOREIGN_LEADS = frozenset([*range(0xD0, 0xE0), 0xE0, 0xE1, *range(0xE3, 0xEE), *range(0xF0, 0xF5)])
_FULLWIDTH = (0xFF00, 0xFFEF)
_VIETNAMESE = frozenset("ơưƠƯ")


def foreign(raw: bytes) -> bool:
    if any(b in _FOREIGN_LEADS for b in raw):
        return True
    text = raw.decode("utf-8", "ignore")
    return any(_FULLWIDTH[0] <= ord(ch) <= _FULLWIDTH[1] or ch in _VIETNAMESE for ch in text)


_QUOTED = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"')


def unquoted(text: str) -> str:
    """The text without what it quotes: the words that are its own."""
    return _QUOTED.sub(" ", text)


_ENGLISH_DRAFT = re.compile(
    r"\b(?:write|draft|prepare|translate|scriv\w*|redig\w*|prepara\w*|traduc\w*|"
    r"memo|bozza|documento|contratto|lettera|parere|relazione|nota)\b"
    r"[^.!?;\n]{0,100}\b(?:in(?: lingua)? (?:english|inglese)|into english)\b", re.IGNORECASE)
_NEGATED_ENGLISH = re.compile(r"\b(?:non|senza|not|never|avoid)\b[^.!?;\n]{0,60}\b(?:english|inglese)\b", re.IGNORECASE)


def english_draft_requested(request: str) -> bool:
    """Only a drafting instruction can change the document language. Quoted source text carries no instruction."""
    text = unquoted(request)
    return bool(_ENGLISH_DRAFT.search(text) and not _NEGATED_ENGLISH.search(text))


# The words Italian elides before a vowel or an h, the apostrophe in place of the vowel dropped («all'assemblea»). A
# closed list: a word in single quotes ('decreto' attuativo) and a truncation (po', di') keep their space.
_ELIDED = re.compile(r"(?i)\b(l|un|d|c|all|dall|dell|nell|sull|coll|quest|quell|anch|com|dov|senz|tutt|nessun)"
                     r"(['’]) +(?=[aeiouhàèéìòù])")


def close_elisions(text: str) -> str:
    """`text` with each elided word joined to the word it elides into, as Italian writes it («all' assemblea», Gemma 4's
    tokens, → «all'assemblea»)."""
    return _ELIDED.sub(r"\1\2", text)


def not_italian(text: str) -> bool:
    """A reply written in another language (the last line of defence after the bias)."""
    if any(foreign(ch.encode()) for ch in text if ord(ch) > 0x7F):
        return True
    return english_prose(text)


def english_prose(text: str) -> bool:
    """Evidence from English function words relative to the Italian ones in the same passage."""
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ']+", text)]
    english_words = sum(w in ENGLISH_MARKERS for w in words)
    italian_words = sum(w in ITALIAN_MARKERS and not (w == "per" and i and words[i - 1] == "as")
                        for i, w in enumerate(words))
    return english_words >= 4 and english_words > 2 * italian_words


def load(path: str, vocab: int = 0) -> list[list[float]]:
    """The [[token_id, bias], ...] list for llama-server, or [] when it was never built. Its ids are the vocabulary's
    it was built from: built for a vocabulary of another size than the served one (`vocab`, 0 when unknown), it
    would push tokens of this model chosen by chance, so it is refused, loudly."""
    try:
        table = json.loads(Path(path).read_text(encoding="utf-8"))
        bias = table["bias"]
    except (OSError, ValueError, KeyError):
        return []
    if vocab and table.get("vocab") != vocab:
        log.error("language bias %s was built for %s tokens, the model serves %s: not applied",
                  path, table.get("vocab"), vocab)
        return []
    return bias


def without_english(bias: list[list[float]]) -> list[list[float]]:
    """The bias for a document asked for in English: other scripts stay banned, English words are no longer pushed
    down. Under the whole bias the 9B wrote "in name and on behalf of" and then looped on a list of nouns."""
    return [entry for entry in bias if entry[1] != ENGLISH]
