"""What every reader of an untrusted file keeps: the limits, one field each with its reason; the result a reader
returns; and the hardened ways to open a ZIP, parse XML, run a program. A file is read in memory, never written to
disk under a name it chose, and a limit that is hit ends in a note, never in a crash.

The limits are a `Limits` the caller passes to `read` or `sniff`: they hold for that call alone, in its thread, so
two consumers in one process never change each other's. Anything else keeps the limits in force (`within`), and
without any a call keeps `LIMITS`."""

from __future__ import annotations

import io
import lzma
import os
import re
import signal
import struct
import subprocess
import unicodedata
import zipfile
import zlib
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass, field
from itertools import chain
from typing import Self
from xml.etree import ElementTree as ET
from xml.parsers import expat

_MB = 1024 * 1024
ZIP_CHUNK = 64 * 1024  # the unit an entry is read in, so a lying size is caught when the bytes arrive, not after
ZIP_CD_ENTRY_BYTES = 512  # central directory bytes one entry may take; an end record that undercounts is caught here
XML_CHUNK = 64 * 1024  # the unit an XML part is fed to the parser in, so a limit stops it early


@dataclass(frozen=True)
class Limits:
    """How much of an untrusted file a reader takes before it stops and says so. Each default holds a real document
    of its kind with room to spare and refuses the attack named beside it; a caller changes one with
    `dataclasses.replace(LIMITS, max_parts=50)`."""

    max_text_chars: int = 6_000_000  # the text one document may give: 2000 dense pages
    max_parts: int = 300  # embedded files one container yields: an archive or a mail of more is a dump, not a document
    max_part_bytes: int = 256 * _MB  # one embedded file, and one envelope's content: held whole, often twice (bytes, text)
    max_name_chars: int = 200  # a name for a part: a longer one is an attack on a filesystem or a log, never a title

    max_zip_entries: int = 1000  # a real archive holds tens of files; a million tiny entries cost memory in the index
    max_zip_total: int = 200 * _MB  # everything an archive may unpack to, declared and then counted while reading
    max_zip_ratio: int = 250  # deflate cannot do better than ~1030:1 on zeros; real documents stay below 100:1
    zip_ratio_floor: int = _MB  # a small entry may compress hugely and harm nothing: only a larger one is judged

    max_xml_bytes: int = 64 * _MB  # one XML part; Word's own limit for a body is of the same order
    max_xml_depth: int = 128  # no word processor, spreadsheet or invoice nests this deep; 10000 levels is an attack
    max_tree_elements: int = 1_000_000  # elements a whole tree may hold in memory (about 250 MB)
    max_stream_elements: int = 4_000_000  # elements a sheet may stream past, kept one row at a time: CPU, not memory

    max_cells: int = 1_000_000  # non-empty cells one workbook may give; Excel's own sheet holds 17 billion
    max_cols: int = 16_384  # Excel's last column (XFD); a reference past it is a forged one
    max_cell_chars: int = 32_767  # Excel's own limit for the text of one cell
    max_repeat: int = 1_000  # copies of one repeated non-empty ODS row or cell that are written out
    max_rtf_depth: int = 128  # RTF groups open at once; Word nests tables a dozen deep
    max_tag_chars: int = 4096  # a "<" with no ">" in this many characters is text, not a tag: no more scanning
    max_ber_depth: int = 16  # indefinite-length elements open at once in a CMS envelope; a real one nests 6
    max_ber_items: int = 200_000  # elements one BER constructed value may list (a content cut into 150-byte chunks)
    max_mime_depth: int = 32  # parts inside parts of one message; a forwarded chain of forwarded mails nests less
    max_msg_nest: int = 3  # messages inside messages of one .msg, read in place
    min_inline_image: int = 20 * 1024  # an inline image under this size is a logo or a signature, not a document
    max_image_pixels: int = 64_000_000  # a HEIC is checked at this size before it is decoded: 64 Mpx is 190 MB of RGB
    openssl_timeout_s: float = 60  # an envelope that takes longer than this is not one


LIMITS = Limits()
_IN_FORCE: ContextVar[Limits] = ContextVar("doc_extract_limits", default=LIMITS)


def limits() -> Limits:
    """The limits of the reading in progress: those its caller passed, else `LIMITS`."""
    return _IN_FORCE.get()


@contextmanager
def within(chosen: Limits | None) -> Iterator[None]:
    """`chosen` in force for what runs inside, in this thread; None keeps the ones in force."""
    if chosen is None:
        yield
        return
    token = _IN_FORCE.set(chosen)
    try:
        yield
    finally:
        _IN_FORCE.reset(token)


class Problem(ValueError):
    """Why a file, or a part of it, was not read: `key` names the sentence in a `Locale`'s messages and `values` fill
    it, so the same problem is told in any language. `str()` is the key, for logs."""

    def __init__(self, key: str, **values: object) -> None:
        super().__init__(key)
        self.key = key
        self.values = values


class Refused(Problem):
    """A file that is hostile or over a limit: nothing is tried again."""


class Damaged(Problem):
    """A file that does not parse: another reader may still read it."""


OMITTED = ("chart", "image", "media")  # what `Read.omitted` may name: the non-text content a reader leaves out


@dataclass
class Read:
    """What a reader got out of a file. `text` flows; `units` has one entry per sheet or slide when the format has
    them; `notes` tell the reader of the text what is missing or approximate; `parts` are (name, media type, bytes)
    of the files inside, which the caller reads again, one level deeper. `complete` is about text alone: False only
    when text may exist that was not read (an embedded document, a part the reader does not know, a cut, a parse that
    stopped). `omitted` names the kinds of non-text content left out (`OMITTED`: a letterhead logo is an "image"), and
    never makes the reading incomplete."""

    text: str = ""
    units: list[str] | None = None
    unit: str = "page"
    notes: list[str] = field(default_factory=list)
    parts: list[tuple[str, str, bytes]] = field(default_factory=list)
    complete: bool = True
    omitted: tuple[str, ...] = ()


class Budget:
    """What a reader may still write: cells and characters. `cut` is set when it stopped short."""

    def __init__(self) -> None:
        self.cells = limits().max_cells
        self.chars = limits().max_text_chars
        self.cut = False

    def take(self, text: str, cells: int = 0) -> bool:
        """Spend a piece of text and the cells it holds; False, and `cut`, when nothing is left for it."""
        if self.chars <= 0 or self.cells <= 0 < cells:
            self.cut = True
            return False
        self.chars -= len(text) + 1
        self.cells -= cells
        return True


def clip(text: str, limit: int | None = None) -> tuple[str, bool]:
    """The text cut within the limit, and whether it was cut: at a line end when that keeps more than half of the
    limit (a title line before one long paragraph keeps the paragraph), else at the last space, else at the limit."""
    limit = limits().max_text_chars if limit is None else limit
    if len(text) <= limit:
        return text, False
    for mark, floor in (("\n", limit // 2), (" ", 0)):
        if (at := text.rfind(mark, 0, limit)) > floor:
            return text[:at].rstrip(), True
    return text[:limit].rstrip(), True


# What a name must not carry: controls (Cc, which holds the C1 ones), format characters (Cf: the right-to-left
# override, zero-width ones, the soft hyphen) and the line and paragraph separators (Zl, Zp). None of them shows, and
# the override, put before "fdp.exe", makes the name read as "...exe.pdf".
_HIDDEN = frozenset(["Cc", "Cf", "Zl", "Zp"])


def clean_name(name: str, fallback: str) -> str:
    """A name a file chose for itself, safe to show and to store: no directory climbing, none of the characters that
    do not show (`_HIDDEN`), composed (NFC) and its spaces collapsed, the letters of every script kept. Two names that
    differed only by what was removed are one: a caller must not use the cleaned name as a key."""
    parts = [" ".join(unicodedata.normalize("NFC", "".join(c for c in p if unicodedata.category(c) not in _HIDDEN)).split())
             for p in re.split(r"[\\/]+", name)]
    kept = "/".join(p for p in parts if p not in ("", ".", ".."))
    return kept[-limits().max_name_chars:] or fallback


def decode_text(data: bytes) -> str:
    """Text as the writer's own program saved it: a BOM decides, then UTF-8, then the Windows code page."""
    if data[:3] == b"\xef\xbb\xbf":
        return data[3:].decode("utf-8", "replace")
    if data[:2] in (b"\xff\xfe", b"\xfe\xff"):
        return data.decode("utf-16", "replace")
    for encoding in ("utf-8", "cp1252"):
        try:
            return data.decode(encoding)
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


class Archive:
    """A ZIP read in memory within limits: entries counted before they are listed, sizes summed, ratios judged, and
    every byte counted as it arrives. No entry is ever written to disk, so no name can climb out of a directory. The
    limits are those in force when it is opened."""

    def __init__(self, data: bytes) -> None:
        self._limits = bound = limits()
        _count_entries(data, bound)
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError) as e:
            raise Damaged("zip_damaged") from e
        infos = self._zip.infolist()
        if len(infos) > bound.max_zip_entries:
            raise Refused("zip_too_many_entries")
        if sum(i.file_size for i in infos) > bound.max_zip_total:
            raise Refused("zip_too_large")
        for info in infos:
            if info.file_size > bound.zip_ratio_floor and info.file_size > bound.max_zip_ratio * max(info.compress_size, 1):
                raise Refused("zip_ratio")
        self._infos = {i.filename: i for i in infos}
        self.spent = 0

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *_exc: object) -> None:
        self._zip.close()

    def names(self) -> list[str]:
        return [n for n, i in self._infos.items() if not i.is_dir()]

    def has(self, name: str) -> bool:
        return name in self._infos

    def size(self, name: str) -> int:
        return self._infos[name].file_size

    def encrypted(self, name: str) -> bool:
        return bool(self._infos[name].flag_bits & 0x1)

    def read(self, name: str, limit: int | None = None) -> bytes:
        """One entry, at most `limit` bytes, read in chunks: the count that decides is the one of the bytes that come."""
        info = self._infos[name]
        limit = self._limits.max_part_bytes if limit is None else limit
        if info.flag_bits & 0x1:
            raise Refused("file_password")
        if info.file_size > limit:
            raise Refused("file_too_large")
        out = bytearray()
        try:
            with self._zip.open(info) as entry:
                while chunk := entry.read(ZIP_CHUNK):
                    out += chunk
                    if len(out) > limit or self.spent + len(out) > self._limits.max_zip_total:
                        raise Refused("zip_too_large")
        except Refused:
            raise
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError, ValueError, zlib.error,
                lzma.LZMAError) as e:
            raise Damaged("zip_entry_unreadable") from e
        self.spent += len(out)
        return bytes(out)

    def xml(self, name: str) -> bytes:
        """One XML part of a package, at most `max_xml_bytes`."""
        return self.read(name, self._limits.max_xml_bytes)


def _count_entries(data: bytes, bound: Limits) -> None:
    """Refuse an archive that says it holds too many entries before zipfile builds an object for each one."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65_557))
    if end < 0 or end + 22 > len(data):
        raise Damaged("zip_damaged")
    entries, directory = struct.unpack_from("<10xHI", data, end)
    if entries > bound.max_zip_entries or directory > bound.max_zip_entries * ZIP_CD_ENTRY_BYTES:
        raise Refused("zip_too_many_entries")


class _PastProlog(Exception):
    """The root element has started: a DTD can no longer come."""


def refuse_dtd(data: bytes) -> None:
    """No format read here ever writes a DTD, and entities are how an XML file of a few bytes expands to gigabytes:
    one is refused before the document is parsed. expat itself reads the prolog, up to the root element, and reports a
    DOCTYPE in whatever encoding the file declares: searching the bytes for the word misses one where its letters
    have other bytes, and takes the word in a comment or a CDATA section for one."""
    prolog = expat.ParserCreate()

    def refuse(*_args: object) -> None:
        raise Refused("xml_dtd")

    def root(*_args: object) -> None:
        raise _PastProlog

    prolog.StartDoctypeDeclHandler, prolog.StartElementHandler = refuse, root
    try:
        for start in range(0, len(data), XML_CHUNK):
            prolog.Parse(data[start:start + XML_CHUNK], False)
    except Refused:
        raise
    except (_PastProlog, expat.ExpatError, ValueError):  # no DTD, or no XML expat reads: the parser after this says so
        pass


def local(tag: str) -> str:
    """An element's name without its namespace."""
    return tag.rpartition("}")[2]


def xml_events(data: bytes, limit: int | None = None) -> Iterator[tuple[str, ET.Element, ET.Element | None]]:
    """("start" | "end", element, parent) in document order, fed to the parser in chunks and checked as they come:
    depth and element count stop a hostile file where it stands. After an "end" the caller may `del parent[-1]` to
    free what it has read: the one element it has finished is the parent's last."""
    refuse_dtd(data)
    bound = limits()
    limit = bound.max_stream_elements if limit is None else limit
    parser = ET.XMLPullParser(events=("start", "end"))
    stack: list[ET.Element] = []
    count = 0
    for start in chain(range(0, len(data), XML_CHUNK), [None]):
        try:
            if start is None:
                parser.close()
            else:
                parser.feed(data[start:start + XML_CHUNK])
        except ValueError as e:  # a declared encoding expat cannot read (any multi-byte one, UTF-7): not XML it reads
            raise ET.ParseError(str(e)) from e
        for event, element in parser.read_events():
            if event == "start":
                count += 1
                if count > limit:
                    raise Refused("xml_too_many_elements")
                stack.append(element)
                if len(stack) > bound.max_xml_depth:
                    raise Refused("xml_too_deep")
                yield event, element, stack[-2] if len(stack) > 1 else None
            else:
                stack.pop()
                yield event, element, stack[-1] if stack else None


def xml_tree(data: bytes, limit: int | None = None) -> ET.Element:
    """A whole XML part as a tree, within the same limits."""
    root = None
    for _, element, _ in xml_events(data, limits().max_tree_elements if limit is None else limit):
        root = element if root is None else root
    if root is None:
        raise Damaged("xml_empty")
    return root


Marks = dict[str, tuple[str, str]]


def flow(root: ET.Element, marks: Marks | None = None, skip: Callable[[ET.Element], bool] | None = None) -> str:
    """The text of a subtree in document order, without recursion. `marks[tag]` is (before, after): what is written
    around that element's content (a tab, a line break); `skip` drops an element's content but keeps its tail."""
    marks = marks or {}
    out: list[str] = []
    stack: list[ET.Element | str] = []

    def enter(element: ET.Element, tail: bool) -> None:
        if tail and element.tail:
            stack.append(element.tail)
        before, after = marks.get(element.tag, ("", ""))
        if skip is not None and skip(element):
            return
        if after:
            stack.append(after)
        stack.extend(reversed(element))
        if element.text:
            stack.append(element.text)
        if before:
            stack.append(before)

    enter(root, False)
    while stack:
        item = stack.pop()
        if isinstance(item, str):
            out.append(item)
        else:
            enter(item, True)
    return "".join(out)


def run(command: list[str], timeout: float, data: bytes | None = None, env: dict[str, str] | None = None,
        cwd: str | None = None) -> subprocess.CompletedProcess[bytes] | None:
    """A program with no shell and a deadline. On the deadline the whole tree it started is killed, for a launcher
    that hands the work to a child leaves the child running when only the launcher is killed. None when it cannot
    start or overruns; the caller says so, and no file of ours is left open under it."""
    own_group = ({"start_new_session": True} if os.name == "posix"
                 else {"creationflags": subprocess.CREATE_NEW_PROCESS_GROUP})
    try:
        process = subprocess.Popen(command, stdin=subprocess.PIPE if data is not None else subprocess.DEVNULL,
                                   stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env, cwd=cwd, **own_group)
    except OSError:
        return None
    try:
        out, err = process.communicate(data, timeout=timeout)
    except subprocess.TimeoutExpired:
        _kill_tree(process)
        try:
            process.communicate(timeout=5)
        except (subprocess.TimeoutExpired, OSError, ValueError):
            process.kill()
        return None
    return subprocess.CompletedProcess(command, process.returncode, out, err)


def _kill_tree(process: subprocess.Popen[bytes]) -> None:
    if os.name == "posix":
        try:
            os.killpg(process.pid, signal.SIGKILL)
        except OSError:
            process.kill()
    else:
        subprocess.run(["taskkill", "/F", "/T", "/PID", str(process.pid)], capture_output=True, check=False, timeout=10)
        process.kill()
