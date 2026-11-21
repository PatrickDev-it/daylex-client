"""Signed and time-stamped envelopes (rfc/051): .p7m (CAdES, a document signed by the other side or by a court) and
.tsd (RFC 5544, a document with its time stamp) opened by reading their BER, with openssl as the second try. The
signature is not checked: the content is what the lawyer needs to read, and the note says so."""

from __future__ import annotations

import binascii

from . import guard
from .guard import Damaged, Refused

SIGNED_DATA = bytes.fromhex("2a864886f70d010702")  # 1.2.840.113549.1.7.2
TIMESTAMPED_DATA = bytes.fromhex("2a864886f70d010910011f")  # 1.2.840.113549.1.9.16.1.31
_SEQUENCE, _OID, _OCTETS, _CHUNKED, _EXPLICIT0, _IA5 = 0x30, 0x06, 0x04, 0x24, 0xA0, 0x16
Element = tuple[int, int, int]  # tag, start and end of the content


def _header(data: bytes, pos: int, limit: int) -> tuple[int, int, int | None]:
    """(tag, length of the header, length of the content or None when it is open-ended) of the element at `pos`."""
    if pos + 2 > limit:
        raise Damaged("busta non leggibile")
    tag, first = data[pos], data[pos + 1]
    if tag & 0x1F == 0x1F:
        raise Damaged("busta non leggibile")
    if first < 0x80:
        return tag, 2, first
    if first == 0x80:
        return tag, 2, None
    size = first & 0x7F
    if size > 4 or pos + 2 + size > limit:
        raise Damaged("busta non leggibile")
    return tag, 2 + size, int.from_bytes(data[pos + 2:pos + 2 + size], "big")


def _skip(data: bytes, pos: int, limit: int) -> int:
    """The offset just past the element at `pos`, an open-ended one included, found with a counter and not a recursion."""
    open_ = 0
    while True:
        tag, size, length = _header(data, pos, limit)
        if tag == 0 and length == 0:
            if not open_:
                raise Damaged("busta non leggibile")
            open_, pos = open_ - 1, pos + 2
            if not open_:
                return pos
        elif length is None:
            open_, pos = open_ + 1, pos + size
            if open_ > guard.MAX_BER_DEPTH:
                raise Refused("busta con annidamento eccessivo")
        else:
            pos += size + length
            if pos > limit:
                raise Damaged("busta non leggibile")
            if not open_:
                return pos


def _items(data: bytes, start: int, end: int) -> list[Element]:
    """The elements one constructed value holds, each as (tag, start, end) of its content."""
    items: list[Element] = []
    pos = start
    while pos < end:
        tag, size, length = _header(data, pos, end)
        stop = _skip(data, pos, end) if length is None else pos + size + length
        if stop > end:
            raise Damaged("busta non leggibile")
        items.append((tag, pos + size, stop - 2 if length is None else stop))
        pos = stop
        if len(items) > guard.MAX_BER_ITEMS:
            raise Refused("busta con troppi elementi")
    return items


def _root(data: bytes) -> list[Element]:
    """The two parts of a ContentInfo: its type and its content."""
    tag, size, length = _header(data, 0, len(data))
    stop = _skip(data, 0, len(data)) if length is None else size + length
    if tag != _SEQUENCE or stop > len(data):
        raise Damaged("busta non leggibile")
    parts = _items(data, size, stop - 2 if length is None else stop)
    if len(parts) < 2 or parts[0][0] != _OID or parts[1][0] != _EXPLICIT0:
        raise Damaged("busta non leggibile")
    return parts


def _octets(data: bytes, element: Element) -> bytes:
    """An OCTET STRING's bytes, joined when the writer cut it into chunks."""
    out = bytearray()
    stack = [element]
    while stack:
        tag, start, end = stack.pop()
        if tag == _OCTETS:
            out += data[start:end]
        elif tag == _CHUNKED:
            stack.extend(reversed(_items(data, start, end)))
        else:
            raise Damaged("busta non leggibile")
        if len(out) > guard.MAX_PART_BYTES:
            raise Refused("contenuto troppo grande")
    return bytes(out)


def _der(data: bytes) -> bytes:
    """The envelope as bytes: as they are, or from the PEM or bare base64 some mail programs and portals save."""
    if data[:1] == b"\x30":
        return data
    body = b"".join(line for line in data.strip().splitlines() if not line.startswith(b"-----"))
    try:
        return binascii.a2b_base64(body)
    except binascii.Error as e:
        raise Damaged("busta non leggibile") from e


def unwrap(data: bytes) -> tuple[bytes, str] | None:
    """(the content, a file name the envelope gives it or "") of a .p7m or a .tsd; None when it holds none."""
    der = _der(data)
    kind, content = _root(der)[:2]
    oid = der[kind[1]:kind[2]]
    inner = _items(der, content[1], content[2])
    if not inner or inner[0][0] != _SEQUENCE:
        raise Damaged("busta non leggibile")
    fields = _items(der, inner[0][1], inner[0][2])
    if oid == SIGNED_DATA:
        encapsulated = _items(der, *fields[2][1:]) if len(fields) > 2 else []
        held = _items(der, *encapsulated[1][1:]) if len(encapsulated) > 1 else []
        return (_octets(der, held[0]), "") if held else None
    if oid == TIMESTAMPED_DATA:
        uri = next((der[s:e].decode("utf-8", "replace") for t, s, e in fields[1:] if t == _IA5), "")
        found = next((f for f in fields[1:] if f[0] in (_OCTETS, _CHUNKED)), None)
        return (_octets(der, found), uri) if found else None
    raise Damaged("busta di un tipo non previsto")


def openssl(data: bytes) -> bytes | None:
    """The second try for a .p7m: openssl unwraps what the reader above could not, DER or PEM."""
    for form in ("DER", "PEM"):
        done = guard.run(["openssl", "cms", "-verify", "-noverify", "-inform", form, "-binary"],
                         guard.OPENSSL_TIMEOUT_S, data)
        if done is not None and done.returncode == 0 and done.stdout:
            return done.stdout
    return None
