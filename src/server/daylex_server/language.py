"""Italian only: the logit bias that keeps the model out of every other language.

The prompt already asks for Italian; this makes drifting away almost impossible at sampling time:
- other scripts (CJK, kana, Hangul, Cyrillic, Arabic, Hebrew, Indic, Thai, emoji) are banned
  outright, including the lone UTF-8 lead bytes a byte-level model would spell them with;
- English function words (" the", " and", " you", ...) get a strong negative bias, except the
  tokens an Italian legal text itself uses (" I termini", " me", " do atto"), which are learnt
  from a real Italian corpus rather than guessed.

Token ids belong to one model's vocabulary, so the list is built once per model on the server:
    python -m daylex_server.language --gguf MODEL.gguf --db legal.sqlite --out lang_bias.json
and a list built from another file is reused only if it fits this one's vocabulary (exit 0) - two sizes of one family
share it, another family's ids name other tokens:
    python -m daylex_server.language --gguf MODEL.gguf --check lang_bias.json
It needs the `gguf` package (only here, never at runtime) and, to build, the running llama-server.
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

from .kit.config import ENV_DIR, llm_url, read_env_file
from .kit.italian import foreign
from .kit.lexicon import ENGLISH_WORDS, ITALIAN_IN_ENGLISH

BANNED = -100.0
ENGLISH = -8.0
_ITALIAN_MIN_COUNT = 25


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


# The GGUF tokenizer kinds whose pieces read back to bytes: byte-level BPE, and SentencePiece.
_BYTE_LEVEL = {"gpt2"}
_SENTENCEPIECE = {"llama", "gemma4"}
_BYTE_PIECE = re.compile(r"<0x([0-9A-Fa-f]{2})>")


def token_bytes(piece: str, alphabet: dict[str, int] | None) -> bytes | None:
    """The bytes a vocabulary piece writes. A byte-level BPE piece spells each byte with one character of the GPT-2
    `alphabet` (None when it holds another character: a special token); a SentencePiece piece (`alphabet` None) is
    text with "▁" for a space, or "<0xNN>" for one raw byte."""
    if alphabet is None:
        byte = _BYTE_PIECE.fullmatch(piece)
        return bytes([int(byte[1], 16)]) if byte else piece.replace("▁", " ").encode("utf-8")
    try:
        return bytes(alphabet[ch] for ch in piece)
    except KeyError:
        return None


def vocabulary(gguf_path: Path) -> list[bytes | None]:
    """The bytes each token id of the model file writes. Raises ValueError for a tokenizer kind it cannot read,
    rather than building a list that would bias what it never decoded."""
    import gguf

    reader = gguf.GGUFReader(str(gguf_path))
    kind_field = reader.fields["tokenizer.ggml.model"]
    kind = bytes(kind_field.parts[kind_field.data[0]]).decode()
    if kind not in _BYTE_LEVEL | _SENTENCEPIECE:
        raise ValueError(f"{gguf_path.name}: tokenizer {kind!r} not supported ({', '.join(sorted(_BYTE_LEVEL | _SENTENCEPIECE))})")
    alphabet = _bytes_to_unicode() if kind in _BYTE_LEVEL else None
    field = reader.fields["tokenizer.ggml.tokens"]
    return [token_bytes(bytes(field.parts[i]).decode("utf-8"), alphabet) for i in field.data]


def misfits(table: dict, tokens: list[bytes | None]) -> int:
    """How many of a built list's ids write, in this vocabulary, something other than what they were biased for:
    0 when the list was built from this tokenizer, whichever file it was read from; all of them when the sizes
    differ."""
    if table.get("vocab") != len(tokens):
        return len(table["bias"])
    wrong = 0
    for token_id, value in table["bias"]:
        raw = tokens[token_id]
        wrong += raw is None or not (foreign(raw) if value == BANNED else english(raw))
    return wrong


def english(raw: bytes) -> bool:
    text = raw.decode("utf-8", "ignore")
    if not text.startswith(" "):
        return False
    word = text[1:].lower()
    return word in ENGLISH_WORDS and word not in ITALIAN_IN_ENGLISH


def _italian_corpus(db: Path | None, extra: list[str], limit_chars: int = 3_000_000) -> list[str]:
    texts = list(extra)
    if db and db.exists():
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        size = 0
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
    tokens = vocabulary(gguf_path)

    from .agent.context import SYSTEM_PROMPT
    from .agent.playbooks import PLAYBOOKS
    from .tools import LLM_TOOLS

    extra = [SYSTEM_PROMPT, json.dumps(LLM_TOOLS, ensure_ascii=False), *(p.guide for p in PLAYBOOKS)]
    counts: Counter[int] = Counter()
    for text in _italian_corpus(db, extra):
        for start in range(0, len(text), 20000):
            counts.update(_tokenize(llm_url, text[start:start + 20000]))
    italian = {token for token, n in counts.items() if n >= _ITALIAN_MIN_COUNT}

    bias: dict[int, float] = {}
    kept: list[str] = []
    for token_id, raw in enumerate(tokens):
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
        digest.update(handle.read(1 << 24))
    return {
        "model": gguf_path.name,
        "sha256_head": digest.hexdigest(),
        "vocab": len(tokens),
        "banned": sum(1 for v in bias.values() if v == BANNED),
        "english": sum(1 for v in bias.values() if v == ENGLISH),
        "kept_because_italian": sorted(set(kept)),
        "bias": sorted([k, v] for k, v in bias.items()),
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--gguf", type=Path, required=True)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--llm-url", help="default: this host's llama-server, from /etc/daylex/common.env")
    parser.add_argument("--out", type=Path)
    parser.add_argument("--check", type=Path, help="a built list: exit 1 unless it fits this model's vocabulary")
    args = parser.parse_args()
    if args.check:
        table = json.loads(args.check.read_text(encoding="utf-8"))
        wrong = misfits(table, vocabulary(args.gguf))
        print(f"{args.check.name} on {args.gguf.name}: {wrong} of {len(table['bias'])} ids do not fit",
              file=sys.stderr)
        raise SystemExit(1 if wrong else 0)
    if not args.out:
        parser.error("--out is required to build")
    url = args.llm_url or llm_url(read_env_file(ENV_DIR / "common.env"))
    result = build(args.gguf, args.db, url.rstrip("/"))
    args.out.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print(f"vocab {result['vocab']}: {result['banned']} banned, {result['english']} English biased, "
          f"kept as Italian: {' '.join(result['kept_because_italian'])}", file=sys.stderr)


if __name__ == "__main__":
    main()
