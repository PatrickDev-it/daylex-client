"""What every reader of an opposing party's file keeps (rfc/051): the limits, one constant each with its reason; the
neutral result a reader returns; and the hardened ways to open a ZIP, parse XML, run a program. A file is read in
memory, never written to disk under a name it chose, and a limit that is hit ends in a note, never in a crash."""

from __future__ import annotations

import io
import lzma
import os
import re
import signal
import struct
import subprocess
import zipfile
import zlib
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from itertools import chain
from xml.etree import ElementTree as ET

from ..kit.limits import MAX_DOCS, MAX_FILE_BYTES

_MB = 1024 * 1024
MAX_TEXT_CHARS = 6_000_000  # what one document may give the model's index: 2000 dense pages, far above a case file's
MAX_PARTS = MAX_DOCS  # embedded files one container yields: past the case file's own number of documents they cannot be added
MAX_PART_BYTES = MAX_FILE_BYTES  # an embedded file above the upload limit could never have been attached on its own
MAX_NAME_CHARS = 200  # a name for a part: a longer one is an attack on a filesystem or a log, never a title

MAX_ZIP_ENTRIES = 1000  # a client's archive holds tens of files; a million tiny entries cost memory in the index alone
MAX_ZIP_TOTAL = 200 * _MB  # everything an archive may unpack to, declared and then counted while reading
MAX_ZIP_RATIO = 250  # deflate cannot do better than ~1030:1 on zeros; real documents stay below 100:1
ZIP_RATIO_FLOOR = _MB  # a small entry may compress hugely and harm nothing, so only a larger one is judged by ratio
ZIP_CHUNK = 64 * 1024  # the unit an entry is read in, so a lying size is caught when the bytes arrive, not after
ZIP_CD_ENTRY_BYTES = 512  # central directory bytes one entry may take; an end record that undercounts is caught here

MAX_XML_BYTES = 64 * _MB  # one XML part; Word's own limit for a body is of the same order
MAX_XML_DEPTH = 128  # no word processor, spreadsheet or invoice nests this deep; 10000 levels is an attack
MAX_TREE_ELEMENTS = 1_000_000  # elements a whole tree may hold in memory (about 250 MB)
MAX_STREAM_ELEMENTS = 4_000_000  # elements a sheet may stream past, kept one row at a time: CPU, not memory
XML_CHUNK = 64 * 1024  # the unit an XML part is fed to the parser in, so a limit stops it early

MAX_CELLS = 1_000_000  # non-empty cells one workbook may give; Excel's own sheet holds 17 billion
MAX_COLS = 16_384  # Excel's last column (XFD); a reference past it is a forged one
MAX_CELL_CHARS = 32_767  # Excel's own limit for the text of one cell
MAX_REPEAT = 1_000  # copies of one repeated non-empty ODS row or cell that are written out
MAX_RTF_DEPTH = 128  # RTF groups open at once; Word nests tables a dozen deep
MAX_TAG_CHARS = 4096  # a "<" with no ">" in this many characters is text, not a tag, and costs no more scanning
MAX_BER_DEPTH = 16  # indefinite-length elements open at once in a CMS envelope; a real one nests 6
MAX_BER_ITEMS = 200_000  # elements one BER constructed value may list (a content cut into chunks of 150 bytes)
MAX_MIME_DEPTH = 32  # parts inside parts of one message; a forwarded chain of forwarded mails nests less
MAX_MSG_NEST = 3  # messages inside messages of one .msg, read in place
MIN_INLINE_IMAGE = 20 * 1024  # an inline image under this size is a logo or a signature, not a document
MAX_IMAGE_PIXELS = 64_000_000  # a HEIC is checked at this size before it is decoded: 64 Mpx is 190 MB of RGB
OPENSSL_TIMEOUT_S = 60  # an envelope that takes longer than this is not one
SOFFICE_TIMEOUT_S = 120  # LibreOffice on a hostile file may never finish: it is killed, with what it started
SOFFICE_PARALLEL = 2  # conversions at once; each LibreOffice takes 300 MB or more


class Refused(ValueError):
    """A file that is hostile or over a limit: the message is the note for the lawyer, and nothing is tried again."""


class Damaged(ValueError):
    """A file that does not parse: another reader may still read it."""


@dataclass
class Read:
    """What a reader got out of a file. `text` flows; `units` has one entry per sheet or slide when the format has
    them; `parts` are embedded files the caller extracts again and appends as sections "— allegato: <nome> —"."""

    text: str = ""
    units: list[str] | None = None
    unit: str = "page"
    notes: list[str] = field(default_factory=list)
    parts: list[tuple[str, str, bytes]] = field(default_factory=list)
    complete: bool = True


class Budget:
    """What a reader may still write: cells and characters. `cut` is set when it stopped short."""

    def __init__(self) -> None:
        self.cells = MAX_CELLS
        self.chars = MAX_TEXT_CHARS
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
    """The text cut at a line end within the limit, and whether it was cut."""
    limit = MAX_TEXT_CHARS if limit is None else limit
    if len(text) <= limit:
        return text, False
    return text[:text.rfind("\n", 0, limit) + 1 or limit].rstrip(), True


def clean_name(name: str, fallback: str) -> str:
    """A name a file chose for itself, safe to show and to store: no directory climbing, no control characters."""
    parts = [re.sub(r"[\x00-\x1f\x7f]", "", p).strip() for p in re.split(r"[\\/]+", name)]
    kept = "/".join(p for p in parts if p not in ("", ".", ".."))
    return kept[-MAX_NAME_CHARS:] or fallback


def decode_text(data: bytes) -> str:
    """Text as the lawyer's own program wrote it: a BOM decides, then UTF-8, then the Windows code page."""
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
    every byte counted as it arrives. No entry is ever written to disk, so no name can climb out of a directory."""

    def __init__(self, data: bytes) -> None:
        _count_entries(data)
        try:
            self._zip = zipfile.ZipFile(io.BytesIO(data))
        except (zipfile.BadZipFile, OSError, ValueError, NotImplementedError) as e:
            raise Damaged("archivio ZIP danneggiato") from e
        infos = self._zip.infolist()
        if len(infos) > MAX_ZIP_ENTRIES:
            raise Refused("archivio con troppi file")
        if sum(i.file_size for i in infos) > MAX_ZIP_TOTAL:
            raise Refused("archivio troppo grande una volta decompresso")
        for info in infos:
            if info.file_size > ZIP_RATIO_FLOOR and info.file_size > MAX_ZIP_RATIO * max(info.compress_size, 1):
                raise Refused("archivio con compressione anomala (zip bomb)")
        self._infos = {i.filename: i for i in infos}
        self.spent = 0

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
        limit = MAX_PART_BYTES if limit is None else limit
        if info.flag_bits & 0x1:
            raise Refused("file protetto da password")
        if info.file_size > limit:
            raise Refused("file troppo grande")
        out = bytearray()
        try:
            with self._zip.open(info) as entry:
                while chunk := entry.read(ZIP_CHUNK):
                    out += chunk
                    if len(out) > limit or self.spent + len(out) > MAX_ZIP_TOTAL:
                        raise Refused("archivio troppo grande una volta decompresso")
        except Refused:
            raise
        except (zipfile.BadZipFile, RuntimeError, NotImplementedError, EOFError, OSError, ValueError, zlib.error,
                lzma.LZMAError) as e:
            raise Damaged("voce dell'archivio non leggibile") from e
        self.spent += len(out)
        return bytes(out)


def _count_entries(data: bytes) -> None:
    """Refuse an archive that says it holds too many entries before zipfile builds an object for each one."""
    end = data.rfind(b"PK\x05\x06", max(0, len(data) - 65_557))
    if end < 0 or end + 22 > len(data):
        raise Damaged("archivio ZIP danneggiato")
    entries, directory = struct.unpack_from("<10xHI", data, end)
    if entries > MAX_ZIP_ENTRIES or directory > MAX_ZIP_ENTRIES * ZIP_CD_ENTRY_BYTES:
        raise Refused("archivio con troppi file")


DOCTYPE = "<!DOCTYPE"
_DTD = tuple(DOCTYPE.encode(e) for e in ("utf-8", "utf-16-le", "utf-16-be", "utf-32-le", "utf-32-be"))


def refuse_dtd(data: bytes) -> None:
    """No format read here ever writes a DTD, and entities are how an XML file of a few bytes expands to gigabytes:
    one is refused before parsing, in every encoding an XML parser can be told to read."""
    if any(marker in data for marker in _DTD):
        raise Refused("XML con DTD rifiutato")


def local(tag: str) -> str:
    """An element's name without its namespace."""
    return tag.rpartition("}")[2]


def xml_events(data: bytes, limit: int | None = None) -> Iterator[tuple[str, ET.Element, ET.Element | None]]:
    """("start" | "end", element, parent) in document order, fed to the parser in chunks and checked as they come:
    depth and element count stop a hostile file where it stands. After an "end" the caller may `del parent[-1]` to
    free what it has read: the one element it has finished is the parent's last."""
    refuse_dtd(data)
    limit = MAX_STREAM_ELEMENTS if limit is None else limit
    parser = ET.XMLPullParser(events=("start", "end"))
    stack: list[ET.Element] = []
    count = 0
    for start in chain(range(0, len(data), XML_CHUNK), [None]):
        if start is None:
            parser.close()
        else:
            parser.feed(data[start:start + XML_CHUNK])
        for event, element in parser.read_events():
            if event == "start":
                count += 1
                if count > limit:
                    raise Refused("XML con troppi elementi")
                stack.append(element)
                if len(stack) > MAX_XML_DEPTH:
                    raise Refused("XML con annidamento eccessivo")
                yield event, element, stack[-2] if len(stack) > 1 else None
            else:
                stack.pop()
                yield event, element, stack[-1] if stack else None


def xml_tree(data: bytes, limit: int | None = None) -> ET.Element:
    """A whole XML part as a tree, within the same limits."""
    root = None
    for _, element, _ in xml_events(data, MAX_TREE_ELEMENTS if limit is None else limit):
        root = element if root is None else root
    if root is None:
        raise Damaged("XML vuoto")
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
