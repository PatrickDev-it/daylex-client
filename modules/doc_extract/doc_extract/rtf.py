"""RTF as the text a word processor shows: a tokenizer over groups, not a pattern over the file. The group
stack is a list with a depth cap, so a file of a million "{" costs a refusal and not the interpreter's stack. Hidden
text (\\v) stands between the hidden marks, the headers and footers after the body, each distinct one once under its
marker (`marks`); a file the tokenizer did not read to its end says so."""

from __future__ import annotations

import re

from . import guard
from .locales import Locale
from .marks import heading, hidden, superscript

# A control word of any length: one longer than the 32 letters the format allows is still one word, never text.
_TOKEN = re.compile(rb"\\([a-zA-Z]+)(-?\d{1,10})?\d* ?|\\'([0-9a-fA-F]{2})|\\([^a-zA-Z])|([{}])|([^\\{}]+)")
# Destinations whose content is not the document's text: fonts, colours, styles, metadata, binary pictures, the
# field instructions (the result of a field is read), and the lists' and revisions' tables.
_SKIPPED = frozenset(["fonttbl", "colortbl", "stylesheet", "info", "pict", "objdata", "latentstyles", "listtable",
                      "listoverridetable", "rsidtbl", "generator", "themedata", "colorschememapping", "datastore",
                      "xmlnstbl", "pgptbl", "revtbl", "fldinst", "bkmkstart", "bkmkend", "xe", "tc", "sp", "shprslt",
                      "upr"])
_KEPT = frozenset(["shpinst"])  # an ignorable destination that holds a text box
# What a page repeats, by destination: read apart from the body and written after it under one marker.
_FURNITURE = {"header": "header", "headerl": "header", "headerr": "header", "headerf": "header",
              "footer": "footer", "footerl": "footer", "footerr": "footer", "footerf": "footer"}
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


def _tidy(parts: list[str]) -> str:
    """Pieces of text as lines: no spaces at a line's end, no more than one blank line in a row."""
    lines = (line.rstrip() for line in "".join(parts).split("\n"))
    return re.sub(r"\n{3,}", "\n\n", "\n".join(lines)).strip()


def text(data: bytes, loc: Locale) -> tuple[str, list[str], bool, tuple[str, ...]]:
    """The text of an RTF file, its notes for the reader, whether all its text was read, and what was left out (its
    pictures). It is not complete when an object is embedded in it (its text is not read) or the tokenizer stopped
    before the end of the file."""
    out: list[str] = []
    stack: list[tuple[int, bool, bool, bool]] = []
    notes: list[str] = []
    pending = bytearray()  # \'hh bytes wait to be decoded together: a code page may spend two on one letter
    codec, uc, skip, ignore = "cp1252", 1, 0, False
    raised = False  # \super: a footnote mark or an exponent, written apart from the figure before it
    veiled, veil_from, kept = False, 0, False  # \v: hidden text, from where in `out` it began, and any was kept
    apart: tuple[str, int, int] | None = None  # the header or footer being read: its kind, its depth, its start in `out`
    noted: tuple[int, int] | None = None  # the footnote being read: its depth and its start in `out`
    furniture: list[tuple[str, str]] = []
    start = stray = high = 0  # high is a UTF-16 surrogate waiting for its pair
    pictures = embedded = False
    pos = 0

    def veil(on: bool) -> None:
        """Hidden text begins or ends: the text written since it began goes between the hidden marks."""
        nonlocal veiled, veil_from, kept
        if on == veiled:
            return
        if on:
            veil_from = len(out)
        elif (inner := "".join(out[veil_from:])).strip():
            del out[veil_from:]
            out.append(hidden(inner, loc))
            kept = True
        veiled = on

    def part() -> None:
        """The header or footer group ends: its text leaves the body's, for after it."""
        nonlocal apart
        if apart is not None:
            furniture.append((apart[0], _tidy(out[apart[2]:])))
            del out[apart[2]:]
            apart = None

    def note() -> None:
        """The footnote group ends: its text stays where the note is anchored, in one line between the note marks."""
        nonlocal noted
        if noted is not None:
            said = " ".join("".join(out[noted[1]:]).split())
            del out[noted[1]:]
            if said:
                out.append(f" [{loc.say('note')}: {said}]")
            noted = None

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
            stack.append((uc, ignore, raised, veiled))
            start, skip = 1, 0
        elif brace == b"}":
            if stack:
                uc, ignore, raised, was = stack.pop()
                veil(was)
                if apart is not None and len(stack) < apart[1]:
                    part()
                if noted is not None and len(stack) < noted[0]:
                    note()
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
            name = word[:32].decode("ascii")
            value = int(param) if param else None
            if name in _FURNITURE and first and apart is None and not ignore:
                apart = (_FURNITURE[name], len(stack), len(out))
            elif name == "footnote" and first and noted is None and not (stack and stack[-1][1]):  # starred or not
                ignore, noted = False, (len(stack), len(out))
            elif (first == 2 and name in _KEPT) or (name in _SKIPPED and first):
                ignore = name not in _KEPT
            pictures = pictures or name == "pict"
            embedded = embedded or (name == "objdata" and bool(first))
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
                if name == "plain":
                    veil(False)
            elif name == "v":
                veil(value != 0)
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
    veil(False)
    part()
    if stray:
        notes.append(loc.say("rtf_unbalanced"))
    if stack:
        notes.append(loc.say("rtf_unclosed"))
    stopped = pos != len(data)  # a token no pattern describes: what follows it is not read
    if stopped:
        notes.append(loc.say("rtf_stopped"))
    if pictures or embedded:
        notes.append(loc.say("images_objects"))
    if kept:
        notes.append(loc.say("hidden_text"))
    sections, seen = [], set()
    for key, said in furniture:
        if said and (key, said) not in seen:
            seen.add((key, said))
            sections.append(heading(loc, key) + "\n" + said)
    body = _tidy(out)
    return "\n\n".join([*([body] if body else []), *sections]), notes, not (embedded or stopped), (
        ("image",) if pictures else ())
