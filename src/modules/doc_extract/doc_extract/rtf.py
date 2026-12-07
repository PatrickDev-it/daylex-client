"""RTF as the text a word processor shows: a tokenizer over groups, not a pattern over the file. The group
stack is a list with a depth cap, so a file of a million "{" costs a refusal and not the interpreter's stack."""

from __future__ import annotations

import re

from . import guard
from .locales import Locale
from .marks import superscript

_TOKEN = re.compile(rb"\\([a-zA-Z]{1,32})(-?\d{1,10})? ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")
# Destinations whose content is not the document's text: fonts, colours, styles, metadata, binary pictures, the
# field instructions (the result of a field is read), page furniture, and the lists' and revisions' tables.
_SKIPPED = frozenset(["fonttbl", "colortbl", "stylesheet", "info", "pict", "objdata", "latentstyles", "listtable",
                      "listoverridetable", "rsidtbl", "generator", "themedata", "colorschememapping", "datastore",
                      "xmlnstbl", "pgptbl", "revtbl", "fldinst", "bkmkstart", "bkmkend", "xe", "tc", "sp", "shprslt",
                      "header", "headerl", "headerr", "headerf", "footer", "footerl", "footerr", "footerf", "upr"])
_KEPT = frozenset(["shpinst"])  # an ignorable destination that holds a text box
_SYMBOLS = {"par": "\n", "line": "\n", "sect": "\n", "page": "\n", "tab": "\t", "cell": " | ", "nestcell": " | ",
            "emdash": "—", "endash": "–", "bullet": "•", "lquote": "‘", "rquote": "’", "ldblquote": "“",
            "rdblquote": "”", "emspace": " ", "enspace": " ", "qmspace": " "}
_ROW_ENDS = frozenset(["row", "nestrow"])
# What sets text raised (\super, \up) and what sets it back (\nosupersub, \sub; \plain resets every format).
_RAISE = frozenset(["super", "up", "nosupersub", "sub", "plain"])
_CODECS = {"mac": "mac_roman", "pc": "cp437", "pca": "cp850"}


def _codec(page: int) -> str:
    name = "mac_roman" if page == 10000 else "utf-8" if page == 65001 else f"cp{page}"
    try:
        "".encode(name)
    except LookupError:
        return "cp1252"
    return name


def _shown(text: str, raised: bool) -> str:
    return superscript(text) if raised else text


def text(data: bytes, loc: Locale) -> tuple[str, list[str], bool]:
    """The text of an RTF file, its notes for the reader and whether it was all there."""
    out: list[str] = []
    stack: list[tuple[int, bool, bool]] = []
    notes: list[str] = []
    pending = bytearray()  # \'hh bytes wait to be decoded together: a code page may spend two on one letter
    codec, uc, skip, ignore = "cp1252", 1, 0, False
    raised = False  # \super: a footnote mark or an exponent, written apart from the figure before it
    start = stray = high = 0  # high is a UTF-16 surrogate waiting for its pair
    objects = False
    pos = 0
    while pos < len(data) and (m := _TOKEN.match(data, pos)):
        pos = m.end()
        word, param, hexa, symbol, brace, run = m.groups()
        if hexa is None and pending:
            out.append(_shown(pending.decode(codec, "replace"), raised))
            pending.clear()
        first, start = start, 0
        if brace == b"{":
            if len(stack) >= guard.limits().max_rtf_depth:
                raise guard.Refused("rtf_too_deep")
            stack.append((uc, ignore, raised))
            start, skip = 1, 0
        elif brace == b"}":
            if stack:
                uc, ignore, raised = stack.pop()
            else:
                stray += 1
            skip = 0
        elif hexa is not None:
            if skip:
                skip -= 1
            elif not ignore:
                pending.append(int(hexa, 16))
        elif run is not None:
            if skip:
                run, skip = run[skip:], max(0, skip - len(run))
            if not ignore:
                out.append(_shown(run.replace(b"\r", b"").replace(b"\n", b"").decode(codec, "replace"), raised))
        elif symbol is not None:
            ch = symbol.decode("latin-1")
            if ch == "*" and first:
                ignore, start = True, 2
            elif not ignore:
                out.append({"~": " ", "_": "-", "\n": "\n", "\r": "\n"}.get(ch, "" if ch in "-|:*" else ch))
        else:
            name = word.decode("ascii")
            value = int(param) if param else None
            if (first == 2 and name in _KEPT) or (name in _SKIPPED and first):
                ignore = name not in _KEPT
            objects = objects or name == "pict"
            if name == "bin" and value:
                pos += value
            elif ignore:
                continue
            elif name == "u" and value is not None:
                code = value & 0xFFFF
                skip = uc
                if 0xD800 <= code < 0xDC00:
                    high = code
                elif 0xDC00 <= code <= 0xDFFF and high:
                    out.append(chr(0x10000 + ((high - 0xD800) << 10) + code - 0xDC00))
                    high = 0
                else:
                    out.append(_shown(chr(code), raised) if not 0xD800 <= code <= 0xDFFF else "\ufffd")
            elif name in _RAISE:
                raised = name == "super" or (name == "up" and value != 0)
            elif name == "uc":
                uc = max(0, value or 0)
            elif name == "ansicpg" and value:
                codec = _codec(value)
            elif name in _CODECS:
                codec = _CODECS[name]
            elif name in _ROW_ENDS:
                if out and out[-1] == " | ":
                    out.pop()
                out.append("\n")
            elif name in _SYMBOLS:
                out.append(_SYMBOLS[name])
    if pending:
        out.append(_shown(pending.decode(codec, "replace"), raised))
    if stray:
        notes.append(loc.say("rtf_unbalanced"))
    if stack:
        notes.append(loc.say("rtf_unclosed"))
    if objects:
        notes.append(loc.say("images_objects"))
    lines = (line.rstrip() for line in "".join(out).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip(), notes, not objects
