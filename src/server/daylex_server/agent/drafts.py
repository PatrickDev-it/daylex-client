"""The document the model is writing, shown while it writes it (rfc/114 §3).

A call that writes text streams its arguments a piece at a time (`ToolArgs`). Read so far with a tolerant JSON parser,
they become the Markdown a reader sees of a document: its title, its pages, their headings, paragraphs, lists and
tables. `Drafts` sends it on as `draft` events, each the text that goes on from the last, or the whole of it again
(`reset`) when what was already shown reads differently now; `call` says which call of the generation wrote it, so the
app gives each call its own card (rfc/117). Like the model's other work, the draft goes to the app only: the planner
never reads it.
"""

from __future__ import annotations

import json
import re
from typing import Any

from .. import protocol
from ..tools import WRITES_TEXT

_SPACE = " \t\r\n"
_ESCAPES = {'"': '"', "\\": "\\", "/": "/", "b": "\b", "f": "\f", "n": "\n", "r": "\r", "t": "\t"}
_PLAIN = re.compile(r'[^"\\]+')
_SCALAR = re.compile(r"-?\d+(?:\.\d+)?(?:[eE][+-]?\d+)?|true|false|null")


class _Cut(Exception):
    """The text stops before a value it has begun."""


class _Reader:
    def __init__(self, text: str) -> None:
        self.text, self.at = text, 0

    def next(self) -> str:
        """The next character that is not a space, "" at the end."""
        while self.at < len(self.text) and self.text[self.at] in _SPACE:
            self.at += 1
        return self.text[self.at] if self.at < len(self.text) else ""

    def value(self) -> tuple[Any, bool]:
        """The value here and whether it is finished: a string, an array or an object cut short is what it holds so
        far; a number or a literal cut short is no value yet (_Cut)."""
        first = self.next()
        if first == "{":
            return self.object()
        if first == "[":
            return self.array()
        if first == '"':
            return self.string()
        scalar = _SCALAR.match(self.text, self.at)
        if scalar is None or scalar.end() >= len(self.text):
            raise _Cut
        self.at = scalar.end()
        return json.loads(scalar.group()), True

    def object(self) -> tuple[dict[str, Any], bool]:
        self.at += 1
        out: dict[str, Any] = {}
        while (mark := self.next()) != "}":
            if mark == ",":
                self.at += 1
                continue
            if mark != '"':
                return out, False
            key, done = self.string()
            if not done or self.next() != ":":
                return out, False
            self.at += 1
            try:
                out[key], done = self.value()
            except _Cut:
                return out, False
            if not done:
                return out, False
        self.at += 1
        return out, True

    def array(self) -> tuple[list[Any], bool]:
        self.at += 1
        out: list[Any] = []
        while (mark := self.next()) != "]":
            if mark == ",":
                self.at += 1
                continue
            if not mark:
                return out, False
            try:
                item, done = self.value()
            except _Cut:
                return out, False
            out.append(item)
            if not done:
                return out, False
        self.at += 1
        return out, True

    def string(self) -> tuple[str, bool]:
        """A string and whether its closing quote is there; an escape cut in half is left out."""
        self.at += 1
        parts: list[str] = []
        text, done = self.text, False
        while self.at < len(text):
            if plain := _PLAIN.match(text, self.at):
                parts.append(plain.group())
                self.at = plain.end()
                continue
            if text[self.at] == '"':
                self.at += 1
                done = True
                break
            escape = text[self.at + 1:self.at + 2]
            if escape == "u":
                code = text[self.at + 2:self.at + 6]
                if len(code) < 4:
                    break
                parts.append(chr(int(code, 16)) if re.fullmatch(r"[0-9a-fA-F]{4}", code) else "")
                self.at += 6
            elif escape:
                parts.append(_ESCAPES.get(escape, escape))
                self.at += 2
            else:
                break
        if not done:
            self.at = len(text)
        # A pair of \u escapes is one character; half a pair at the end is not one yet.
        joined = "".join(parts).encode("utf-16", "surrogatepass").decode("utf-16", "ignore")
        return joined, done


def opened(text: str) -> Any:
    """The value a JSON text still being written stands for so far: what it has not closed is closed where it stops,
    and a key without its value, an unfinished number or literal and a cut escape are left out. None before any."""
    try:
        return _Reader(text).value()[0]
    except _Cut:
        return None


def _cell(value: Any) -> str:
    return " ".join(str(value).split()).replace("|", "\\|")


def _row(cells: list[str]) -> str:
    """A table row without its closing bar, so that a cell still being written only grows at the end."""
    return "| " + " | ".join(cells)


def _table(columns: Any, rows: Any, caption: Any = "") -> str:
    """A table once its columns are written (the rows follow them): its header, then its rows as they come."""
    if not isinstance(columns, list) or not columns or rows is None:
        return ""
    lines = [_row([_cell(c) for c in columns]), "|" + " --- |" * len(columns)]
    lines += [_row([_cell(c) for c in row]) for row in rows if isinstance(row, list)] if isinstance(rows, list) else []
    return "\n".join(lines) + (f"\n\n{caption}" if isinstance(caption, str) and caption.strip() else "")


def _block(block: Any) -> str:
    """One block as a reader sees it, from the fields it has so far. Nothing closes after a field that may still
    grow - no italics, no bold, no closing bar - so the text goes on at its end; a heading takes its own level once
    it is written (below the page's title), and its line is written again then."""
    if not isinstance(block, dict):
        return ""

    def field(name: str) -> str:
        value = block.get(name)
        return value if isinstance(value, str) else ""

    def quoted(*lines: str) -> str:
        return "\n".join(f"> {line}" for text in lines if text for line in text.split("\n"))

    kind, text = field("type"), field("text")
    if kind == "heading":
        level = block.get("level")
        return f"{'#' * (2 + (level if level in (1, 2, 3) else 1))} {text}" if text else ""
    if kind == "bullets":
        items = block.get("items") if isinstance(block.get("items"), list) else []
        return "\n".join(f"- {item}" for item in items if isinstance(item, str) and item)
    if kind == "table":
        return _table(block.get("columns"), block.get("rows"), block.get("caption"))
    if kind == "metrics":
        items = block.get("items") if isinstance(block.get("items"), list) else []
        return "\n".join("- " + " ".join(str(m[k]) for k in ("label", "value", "delta") if m.get(k))
                         for m in items if isinstance(m, dict) and m.get("label"))
    if kind == "quote":
        return quoted(text, f"— {field('author')}" if field("author") else "")
    if kind == "callout":
        return quoted(field("title"), text)
    if kind == "image":
        return field("caption")
    return text


def _page(page: Any, title: str = "") -> list[str]:
    if not isinstance(page, dict):
        return []
    title = title or (page.get("title") if isinstance(page.get("title"), str) else "")
    blocks = page.get("blocks") if isinstance(page.get("blocks"), list) else []
    return [f"## {title}" if title else "", *map(_block, blocks)]


def markdown(name: str, arguments: Any) -> str:
    """The text a call of `name` with these arguments (so far) writes, as Markdown; "" for one that writes none."""
    if not isinstance(arguments, dict):
        return ""
    parts: list[str] = []
    if name == "create_document":
        if isinstance(title := arguments.get("title"), str) and title:
            parts.append(f"# {title}")
        if isinstance(subtitle := arguments.get("subtitle"), str) and subtitle:
            parts.append(subtitle)
        for page in arguments.get("pages") or []:
            parts += _page(page)
    elif name == "add_page":
        parts += _page(arguments.get("page"))
    elif name == "update_page":
        parts += _page(arguments, arguments.get("title") if isinstance(arguments.get("title"), str) else "")
    elif name in ("insert_block", "update_block"):
        parts.append(_block(arguments.get("block" if name == "insert_block" else "content")))
    elif name == "add_table":
        parts.append(_table(arguments.get("columns"), arguments.get("rows"), arguments.get("caption")))
    elif name == "replace_text" and isinstance(replace := arguments.get("replace"), str):
        parts.append(replace)
    return "\n\n".join(p for p in parts if p.strip()).strip()


class Drafts:
    """The draft events of one generation: each call that writes text, as it grows."""

    def __init__(self) -> None:
        self.shown = ""
        self.call = 0

    def follow(self, name: str, arguments: str, call: int = 0) -> dict[str, Any] | None:
        """The event for the arguments so far of `name`, the generation's call number `call`, or None when there is
        nothing new to show."""
        if call != self.call:
            self.shown, self.call = "", call
        if name not in WRITES_TEXT or not (text := markdown(name, opened(arguments))) or text == self.shown:
            return None
        reset = not self.shown or not text.startswith(self.shown)
        piece = text if reset else text[len(self.shown):]
        self.shown = text
        return protocol.draft(name, piece, reset, call)
