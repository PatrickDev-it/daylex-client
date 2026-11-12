"""Italian only: the logit bias that keeps the model out of every other language.

The prompt already asks for Italian; this makes drifting away almost impossible at sampling time:
- other scripts (CJK, kana, Hangul, Cyrillic, Arabic, Hebrew, Indic, Thai, emoji) are banned
  outright, including the lone UTF-8 lead bytes a byte-level model would spell them with;
- English function words (" the", " and", " you", ...) get a strong negative bias, except the
  tokens an Italian legal text itself uses (" I termini", " me", " do atto"), which are learnt
  from a real Italian corpus rather than guessed.

Token ids belong to one model file, so the list is built once per model on the server:
    python -m paperagent_server.language --gguf MODEL.gguf --db legal.sqlite --out lang_bias.json
It needs the `gguf` package (only here, never at runtime) and the running llama-server.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
import urllib.request
from collections import Counter
from pathlib import Path

from .config import ENV_DIR, llm_url, read_env_file
from .lexicon import ENGLISH_MARKERS, ENGLISH_WORDS, ITALIAN_IN_ENGLISH, ITALIAN_MARKERS

BANNED = -100.0
ENGLISH = -8.0
# How often (in ~1M tokens of Italian law) a token must occur to count as Italian.
_ITALIAN_MIN_COUNT = 25

# UTF-8 lead bytes of the scripts to ban (bytes >= 0xC0 only ever start a character).
# Allowed: C0-CF (accented Latin - foreign client names keep their letters - and Greek),
# E2 (punctuation, €, arrows), EE-EF. E1 goes too: with English pushed down the model
# otherwise drifts into Vietnamese ("của", "lớn"), which lives there.
_FOREIGN_LEADS = frozenset([*range(0xD0, 0xE0), 0xE0, 0xE1, *range(0xE3, 0xEE), *range(0xF0, 0xF5)])
# Fullwidth forms (U+FF00-FFEF) and CJK punctuation spelled with EF: "，" "：" "（".
_FULLWIDTH = (0xFF00, 0xFFEF)
# Vietnamese letters outside E1 (no Italian or European name uses them).
_VIETNAMESE = frozenset("ơưƠƯ")



def _bytes_to_unicode() -> dict[str, int]:
    """GPT-2 byte-level alphabet: the printable character each byte is stored as, reversed."""
    bs = list(range(ord("!"), ord("~") + 1)) + list(range(ord("¡"), ord("¬") + 1)) + list(range(ord("®"), ord("ÿ") + 1))
    cs = bs[:]
    n = 0
    for b in range(256):
        if b not in bs:
            bs.append(b)
            cs.append(256 + n)
            n += 1
    return {chr(c): b for b, c in zip(bs, cs)}


def token_bytes(piece: str, alphabet: dict[str, int]) -> bytes | None:
    try:
        return bytes(alphabet[ch] for ch in piece)
    except KeyError:
        return None  # a special or added token (<|im_start|>, <tool_call>): never touched


def foreign(raw: bytes) -> bool:
    if any(b in _FOREIGN_LEADS for b in raw):
        return True
    text = raw.decode("utf-8", "ignore")
    return any(_FULLWIDTH[0] <= ord(ch) <= _FULLWIDTH[1] or ch in _VIETNAMESE for ch in text)


def english(raw: bytes) -> bool:
    text = raw.decode("utf-8", "ignore")
    if not text.startswith(" "):
        return False  # JSON keys and word pieces ("page", "text") are never preceded by a space
    word = text[1:].lower()
    return word in ENGLISH_WORDS and word not in ITALIAN_IN_ENGLISH




def _italian_corpus(db: Path | None, extra: list[str], limit_chars: int = 3_000_000) -> list[str]:
    texts = list(extra)
    if db and db.exists():
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        size = 0
        # A fixed spread over the whole table, not random(): the same library gives the same bias on every build.
        spread = "(id * 2654435761) % 4294967296"
        for (text,) in con.execute(f"SELECT rubrica || ' ' || text FROM articles ORDER BY {spread}"):
            texts.append(text)
            size += len(text)
            if size > limit_chars:
                break
        for (text,) in con.execute("SELECT text FROM rulings ORDER BY (id * 2654435761) % 4294967296 LIMIT 300"):
            texts.append(text[:6000])
    return texts


def _tokenize(llm_url: str, text: str) -> list[int]:
    request = urllib.request.Request(f"{llm_url}/tokenize", data=json.dumps({"content": text}).encode(),
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=60) as response:
        return json.loads(response.read())["tokens"]


def build(gguf_path: Path, db: Path | None, llm_url: str) -> dict:
    import gguf  # build-time only: not a dependency of the server

    reader = gguf.GGUFReader(str(gguf_path))
    field = reader.fields["tokenizer.ggml.tokens"]
    pieces = [bytes(field.parts[i]).decode("utf-8") for i in field.data]
    alphabet = _bytes_to_unicode()

    # Everything the model reads, so none of its words is penalised.
    from .context import SYSTEM_PROMPT
    from .playbooks import PLAYBOOKS
    from .tools import LLM_TOOLS

    extra = [SYSTEM_PROMPT, json.dumps(LLM_TOOLS, ensure_ascii=False), *(p.guide for p in PLAYBOOKS)]
    # Counted, not just seen: an English quotation inside a ruling must not save " and".
    counts: Counter[int] = Counter()
    for text in _italian_corpus(db, extra):
        for start in range(0, len(text), 20000):
            counts.update(_tokenize(llm_url, text[start:start + 20000]))
    italian = {token for token, n in counts.items() if n >= _ITALIAN_MIN_COUNT}

    bias: dict[int, float] = {}
    kept: list[str] = []
    for token_id, piece in enumerate(pieces):
        raw = token_bytes(piece, alphabet)
        if raw is None:
            continue
        if foreign(raw):
            bias[token_id] = BANNED
        elif english(raw):
            if token_id in italian:
                kept.append(f"{raw.decode('utf-8', 'ignore')}×{counts[token_id]}")
            else:
                bias[token_id] = ENGLISH
    digest = hashlib.sha256()
    with gguf_path.open("rb") as handle:
        digest.update(handle.read(1 << 24))  # the header and vocabulary identify the model
    return {
        "model": gguf_path.name,
        "sha256_head": digest.hexdigest(),
        "vocab": len(pieces),
        "banned": sum(1 for v in bias.values() if v == BANNED),
        "english": sum(1 for v in bias.values() if v == ENGLISH),
        "kept_because_italian": sorted(set(kept)),
        "bias": sorted([k, v] for k, v in bias.items()),
    }




# What a reply quotes: someone else's words, in their language («...», “...”, "..." within a line).
_QUOTED = re.compile(r'«[^»]*»|“[^”]*”|"[^"\n]*"')


def unquoted(text: str) -> str:
    """The text without what it quotes: the words that are its own."""
    return _QUOTED.sub(" ", text)


def not_italian(text: str) -> bool:
    """A reply written in another language (the last line of defence after the bias)."""
    if any(foreign(ch.encode()) for ch in text if ord(ch) > 0x7F):
        return True
    words = [w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ']+", text)]
    english_words = sum(w in ENGLISH_MARKERS for w in words)
    italian_words = sum(w in ITALIAN_MARKERS for w in words)
    return english_words >= 4 and english_words > 2 * italian_words


def load(path: str) -> list[list[float]]:
    """The [[token_id, bias], ...] list for llama-server, or [] when it was never built."""
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))["bias"]
    except (OSError, ValueError, KeyError):
        return []


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gguf", type=Path, required=True)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--llm-url", help="default: this host's llama-server, from /etc/paperagent/common.env")
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    url = args.llm_url or llm_url(read_env_file(ENV_DIR / "common.env"))
    result = build(args.gguf, args.db, url.rstrip("/"))
    args.out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"vocab {result['vocab']}: {result['banned']} banned, {result['english']} English biased, "
          f"kept as Italian: {' '.join(result['kept_because_italian'])}", file=sys.stderr)


if __name__ == "__main__":
    main()
