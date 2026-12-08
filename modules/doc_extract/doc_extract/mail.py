"""E-mail as a person reads it: .eml, .m7m and Outlook's .msg become a header block, a body and the files attached,
which the caller reads again. A message is walked with a stack, never by recursion: a mail of ten thousand
nested multiparts costs a refusal, not the interpreter's stack."""

from __future__ import annotations

import datetime
import io
import mimetypes
import struct
from email import message_from_bytes, policy, utils
from email.message import Message

from . import guard, markup, rtf
from .guard import Damaged, Refused
from .locales import Locale

Mail = tuple[str, list[str], list[tuple[str, bytes]], bool]  # text, notes, files (name, bytes), complete
_SIGNATURES = frozenset(["application/pkcs7-signature", "application/x-pkcs7-signature"])
_IMAGES = (".png", ".jpg", ".jpeg", ".gif", ".bmp")
_STUB = 3  # the plain part is a stub ("view this message in HTML") when the page says this many times more than it
_ATTACH_OLE = 6  # PR_ATTACH_METHOD of an attachment that is an OLE object; 5 is a message, 1 a file
_LZFU = (rb"{\rtf1\ansi\mac\deff0\deftab720{\fonttbl;}{\f0\fnil \froman \fswiss \fmodern \fscript "
         rb"\fdecor MS Sans SerifSymbolArialTimes New RomanCourier{\colortbl\red0\green0\blue0" + b"\r\n" +
         rb"\par \pard\plain\f0\fs20\b\i\u\tab\tx")


def _header(message: Message, name: str) -> str:
    try:
        return " ".join(str(message[name] or "").split())
    except Exception:  # noqa: BLE001 - an address or a date parser raises what its malformation asks: the raw header stands
        raw = next((value for key, value in message.raw_items() if key.lower() == name.lower()), "")
        return " ".join(str(raw).split())


def _when(raw: str, loc: Locale) -> str:
    """A Date header as the locale writes a moment, the offset it was sent at kept; the text itself when it is no date."""
    try:
        stamp = utils.parsedate_to_datetime(raw)
    except (TypeError, ValueError, IndexError):
        return raw
    return loc.moment(stamp)


_HEADERS = (("mail_from", "From"), ("mail_to", "To"), ("mail_cc", "Cc"), ("mail_date", "Date"), ("mail_subject", "Subject"))


def _top(message: Message, loc: Locale) -> list[str]:
    """The header lines worth reading: who, when, what; and what a certified mail receipt (X-Ricevuta) says it is."""
    lines = []
    for label, name in _HEADERS:
        if value := _header(message, name):
            lines.append(f"{loc.say(label)}: {_when(value, loc) if name == 'Date' else value}")
    if receipt := _header(message, "X-Ricevuta"):
        lines.append(loc.say("mail_receipt", receipt=receipt))
    return lines


def _unix(text: str) -> str:
    """Line ends as one: mail and Outlook write CR LF, and a CR left in the text would be read as a character."""
    return text.replace("\r\n", "\n").replace("\r", "\n")


def _decoded(part: Message) -> str:
    raw = part.get_payload(decode=True)
    raw = raw if isinstance(raw, bytes) else b""
    charset = part.get_content_charset() or "utf-8"
    try:
        return _unix(raw.decode(charset, "replace"))
    except LookupError:
        return _unix(guard.decode_text(raw))


def _name(part: Message, number: int, loc: Locale) -> str:
    try:
        given = part.get_filename()
    except Exception:  # noqa: BLE001 - a malformed Content-Disposition: the attachment gets a number for a name
        given = None
    if given:
        return guard.clean_name(given, loc.say("name_numbered_attachment", number=number))
    extension = mimetypes.guess_extension(part.get_content_type()) or ""
    return loc.say("name_numbered_attachment", number=number) + extension


def eml(data: bytes, loc: Locale) -> Mail:
    """Headers, the plain-text body (the HTML one, as text, when there is none) and each attachment as a file; a
    forwarded message is a file too. A detached signature (smime.p7s) and a logo are not."""
    try:
        message = message_from_bytes(data, policy=policy.default)
    except RecursionError as e:
        raise Refused("mail_too_deep") from e
    plain: list[str] = []
    page: list[str] = []
    files: list[tuple[str, bytes]] = []
    notes: list[str] = []
    complete, tiny = True, 0
    stack = [(message, 0)]
    while stack:
        part, depth = stack.pop()
        if depth > guard.limits().max_mime_depth:
            raise Refused("mail_too_deep")
        kind = part.get_content_type()
        if part.is_multipart() and not kind.startswith("message/"):
            stack.extend((child, depth + 1) for child in reversed(part.get_payload()))
            continue
        if kind in _SIGNATURES:
            continue
        try:
            attached = part.get_filename() or part.get_content_disposition() == "attachment"
        except Exception:  # noqa: BLE001 - a malformed Content-Disposition: a text part is read as the body
            attached = False
        if kind in ("text/plain", "text/html") and not attached:
            (plain if kind == "text/plain" else page).append(_decoded(part))
            continue
        if kind.startswith("message/") and kind != "message/rfc822" and part.is_multipart():
            plain.append("".join(str(item) for item in part.get_payload()))  # a delivery report: text, not a file
            continue
        if kind == "message/rfc822" and part.is_multipart():
            inner = part.get_payload(0)
            try:
                raw = inner.as_bytes()
            except Exception:  # noqa: BLE001 - a forwarded message the generator cannot write back out
                notes.append(loc.say("forwarded_unextractable"))
                complete = False
                continue
            name = guard.clean_name(part.get_filename() or (_header(inner, "Subject") or loc.say("name_forwarded"))[:60]
                                    + ".eml", loc.say("name_message"))
        else:
            payload = part.get_payload(decode=True)
            raw = payload if isinstance(payload, bytes) else b""
            name = _name(part, len(files) + tiny + 1, loc)
            if kind.startswith("image/") and len(raw) < guard.limits().min_inline_image and (
                    part.get("Content-ID") or part.get_content_disposition() == "inline"):
                tiny += 1
                continue
        if len(raw) > guard.limits().max_part_bytes:
            notes.append(loc.say("attachment_too_large", name=name))
            complete = False
        elif len(files) >= guard.limits().max_parts:
            notes.append(loc.say("attachments_over"))
            complete = False
            break
        else:
            files.append((name, raw))
    text = "\n\n".join(t.strip() for t in plain if t.strip())
    html = "\n\n".join(t for t in (markup.html_text(h, loc) for h in page) if t)
    body = html if len(text) * _STUB < len(html) else text or html
    head = _top(message, loc)
    if files:
        head.append(loc.say("mail_attachments", names="; ".join(n for n, _ in files)))
    if not body:
        notes.append(loc.say("no_text"))
    return "\n".join(head) + "\n\n" + body, notes, files, complete


# ---- Outlook .msg ---------------------------------------------------------------------------------------------------

def lzfu(data: bytes) -> bytes:
    """The RTF an Outlook message keeps compressed (MS-OXRTFCP): a 4096-byte window that starts holding a fixed
    prefix, literals and (offset, length) copies chosen by a control byte, an offset equal to the write position ends it."""
    size, raw, kind, _ = struct.unpack_from("<4I", data)
    body = data[16:4 + size]
    if kind == 0x414C454D:  # "MELA": not compressed
        return body[:raw]
    if kind != 0x75465A4C or raw > guard.limits().max_text_chars:  # "LZFu"
        raise Damaged("rtf_compressed_unreadable")
    window = bytearray(_LZFU + b" " * (4096 - len(_LZFU)))
    write, i, out = len(_LZFU), 0, bytearray()
    while i < len(body) and len(out) < raw:
        control, i = body[i], i + 1
        for bit in range(8):
            if control >> bit & 1:
                if i + 2 > len(body):
                    return bytes(out)
                token, i = body[i] << 8 | body[i + 1], i + 2
                offset, length = token >> 4, (token & 15) + 2
                if offset == write:
                    return bytes(out)
                chunk = bytearray()
                for k in range(length):
                    chunk.append(window[(offset + k) % 4096])
                    window[(write + k) % 4096] = chunk[-1]
                write = (write + length) % 4096
                out += chunk
            elif i < len(body):
                window[write] = body[i]
                write = (write + 1) % 4096
                out.append(body[i])
                i += 1
    return bytes(out[:raw])


class _Msg:
    """One .msg opened with olefile: its streams read by property id, within the size a part may have."""

    def __init__(self, data: bytes) -> None:
        import olefile
        self.ole = olefile.OleFileIO(io.BytesIO(data))
        self.storages = {"/".join(path) for path in self.ole.listdir(streams=False, storages=True)}

    def stream(self, path: str) -> bytes | None:
        if not self.ole.exists(path) or self.ole.get_size(path) > guard.limits().max_part_bytes:
            return None
        with self.ole.openstream(path) as handle:
            return handle.read()

    def text(self, base: str, pid: str) -> str:
        for suffix, encoding in (("001F", "utf-16-le"), ("001E", "cp1252")):
            if (raw := self.stream(f"{base}__substg1.0_{pid}{suffix}")) is not None:
                return _unix(raw.decode(encoding, "replace").replace("\0", "").strip())
        return ""

    def who(self, base: str, name: str, *addresses: str) -> str:
        """"Name <address>" from the first of these properties that holds an address."""
        address = next((a for a in (self.text(base, pid) for pid in addresses) if "@" in a), "")
        return " ".join(b for b in (self.text(base, name), f"<{address}>" if address else "") if b)

    def props(self, base: str, header: int) -> dict[int, tuple[int, bytes]]:
        raw = self.stream(f"{base}__properties_version1.0") or b""
        body = raw[header:len(raw) - (len(raw) - header) % 16]
        return {pid: (kind, value) for kind, pid, _, value in struct.iter_unpack("<HHI8s", body)}

    def children(self, base: str, prefix: str) -> list[str]:
        return sorted(s for s in self.storages if s.startswith(base + prefix) and "/" not in s[len(base):])


def _method(props: dict[int, tuple[int, bytes]]) -> int:
    """How an attachment is kept (PR_ATTACH_METHOD), 0 when its properties do not say."""
    found = props.get(0x3705)
    return struct.unpack("<I", found[1][:4])[0] if found and found[0] == 3 else 0


def _filetime(value: bytes, loc: Locale) -> str:
    """An Outlook FILETIME (UTC) as the locale writes a moment, in the same form as an e-mail's Date."""
    try:
        stamp = datetime.datetime(1601, 1, 1, tzinfo=datetime.UTC) + datetime.timedelta(
            microseconds=struct.unpack("<Q", value)[0] // 10)
    except OverflowError:
        return ""
    return loc.moment(stamp)


def msg(data: bytes, loc: Locale) -> Mail:
    """Outlook's .msg: the header block, the body (plain, else HTML, else the compressed RTF), the attachments as
    files, and a message attached to a message read in place under its own heading."""
    try:
        box = _Msg(data)
    except ImportError:
        return "", [loc.say("msg_missing")], [], False
    except (OSError, ValueError, struct.error, IndexError, KeyError) as e:
        raise Damaged("msg_damaged") from e
    try:
        return _msg(box, loc)
    except (OSError, ValueError, struct.error, IndexError, KeyError, OverflowError) as e:
        raise Damaged("msg_damaged") from e
    finally:
        box.ole.close()


def _msg(box: _Msg, loc: Locale) -> Mail:
    sections: list[str] = []
    files: list[tuple[str, bytes]] = []
    notes: list[str] = []
    complete = True
    work = [("", 0)]
    while work:
        base, depth = work.pop(0)
        props = box.props(base, 24 if depth else 32)
        names = {}
        for recipient in box.children(base, "__recip_version1.0_#"):
            rprops = box.props(recipient + "/", 8)
            kind = struct.unpack("<I", rprops.get(0x0C15, (3, bytes(8)))[1][:4])[0]
            names.setdefault(kind, []).append(box.who(recipient + "/", "3001", "39FE", "3003"))
        sender = box.who(base, "0C1A", "5D01", "0C1F")
        stamp = next((_filetime(props[p][1], loc) for p in (0x0039, 0x0E06) if p in props and props[p][0] == 0x40), "")
        head = [f"{loc.say(label)}: {value}" for label, value in (
            ("mail_from", sender), ("mail_to", "; ".join(names.get(1, [])) or box.text(base, "0E04")),
            ("mail_cc", "; ".join(names.get(2, [])) or box.text(base, "0E03")), ("mail_date", stamp),
            ("mail_subject", box.text(base, "0037"))) if value]
        body = box.text(base, "1000")
        if not body.strip() and (html := box.stream(f"{base}__substg1.0_10130102") or box.stream(f"{base}__substg1.0_1013001E")):
            body = markup.html_text(guard.decode_text(html), loc)
        if not body.strip() and (packed := box.stream(f"{base}__substg1.0_10090102")):
            try:
                body = rtf.text(lzfu(packed), loc)[0]
            except (Damaged, struct.error, Refused):
                notes.append(loc.say("msg_rtf_unreadable"))
                complete = False
        attached = []
        for storage in box.children(base, "__attach_version1.0_#"):
            sprops = box.props(storage + "/", 8)
            name = guard.clean_name(box.text(storage + "/", "3707") or box.text(storage + "/", "3704") or box.text(storage + "/", "3001"),
                                    loc.say("name_numbered_attachment", number=len(files) + 1))
            nested = f"{storage}/__substg1.0_3701000D"
            if _method(sprops) == _ATTACH_OLE:  # an embedded document: its storage is not a message, and holds no file
                notes.append(loc.say("msg_ole_object", name=name))
                complete = False
                continue
            if nested in box.storages:
                if depth < guard.limits().max_msg_nest:
                    work.append((nested + "/", depth + 1))
                else:
                    notes.append(loc.say("embedded_over", name=name))
                    complete = False
                continue
            raw = box.stream(f"{storage}/__substg1.0_37010102")
            if raw is None:
                notes.append(loc.say("attachment_unreadable", name=name))
                complete = False
            elif name.lower().endswith(_IMAGES) and len(raw) < guard.limits().min_inline_image and (
                    box.text(storage + "/", "3712") or 0x7FFE in sprops):
                continue
            elif len(files) >= guard.limits().max_parts:
                notes.append(loc.say("attachments_over"))
                complete = False
                break
            else:
                files.append((name, raw))
                attached.append(name)
        if attached and not depth:
            head.append(loc.say("mail_attachments", names="; ".join(attached)))
        subject = box.text(base, "0037") or loc.say("no_subject")
        title = "" if not depth else loc.say("embedded_message", subject=subject) + "\n"
        sections.append(title + "\n".join(head) + "\n\n" + body.strip())
    return "\n\n".join(sections), notes, files, complete
