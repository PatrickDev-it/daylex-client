"""Textual Word structure, with explicit limits; never a substitute for Word pagination."""
import io
import re
import zipfile
from collections.abc import Iterator
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"
BODY = "word/document.xml"
DOCTYPE = "<!DOCTYPE"
TABLE = "[Tabella]"
# The lines `read` writes about the file, not from its text: the part a section comes from, a table, a note.
MARKER = re.compile(r"(?m)^\[(?:word/[^\]\n]+\.xml|Tabella|Nota o commento [^\]\n]+)\]$")


def _paragraph(p: ET.Element) -> str:
    return "".join((n.text or "") if n.tag == W+"t" else "\t" if n.tag == W+"tab" else
                   "\n" if n.tag == W+"br" else
                   f" [nota {n.get(W+'id', '?')}] " if n.tag in (W+"footnoteReference", W+"endnoteReference")
                   else "" for n in p.iter())


def _outer_paragraphs(node: ET.Element) -> Iterator[ET.Element]:
    """The paragraphs under `node` that no other paragraph holds, in document order. A paragraph's text already has
    the ones nested in it (a text box), so each is read once: reading them all again is quadratic in the nesting."""
    stack = list(reversed(node))
    while stack:
        n = stack.pop()
        if n.tag == W+"p":
            yield n
        else:
            stack.extend(reversed(n))


def _rows(table: ET.Element) -> list[list[str]]:
    """A table's rows, each its cells' text: a cell of several paragraphs joined by " / "."""
    return [[" / ".join(_paragraph(p) for p in _outer_paragraphs(cell)) for cell in row.findall(W+"tc")]
            for row in table.findall(W+"tr")]


def _part(archive: zipfile.ZipFile, name: str) -> ET.Element:
    """A Word part as a tree. Word never writes a DTD, so one is refused before parsing, in either encoding a part
    may use: entities are how an XML file of a few bytes expands to gigabytes."""
    data = archive.read(name)
    if any(DOCTYPE.encode(e) in data for e in ("utf-8", "utf-16-le", "utf-16-be")):
        raise ValueError("DTD in a Word part")
    return ET.fromstring(data)


def read(data: bytes, max_xml: int) -> tuple[str, list[str]]:
    sections = []
    notes = ["DOCX: riferimenti a sezioni testuali, non a pagine fisiche Word; impaginazione non verificata"]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [n for n in archive.namelist() if n == BODY or
                 (n.startswith("word/") and n.endswith(".xml") and n.split("/")[-1].startswith(
                     ("header", "footer", "footnotes", "endnotes", "comments")))]
        if BODY not in names:
            raise ValueError("body absent")
        if sum(archive.getinfo(n).file_size for n in names) > max_xml:
            raise ValueError("XML limit exceeded")
        for name in sorted(names, key=lambda n: (n != BODY, n)):
            root = _part(archive, name)
            lines = []
            stack = [root]
            while stack:  # depth-first in document order, without recursion: nesting depth is the file's to choose
                node = stack.pop()
                if node.tag == W+"p":
                    if text := _paragraph(node).strip():
                        lines.append(text)
                elif node.tag == W+"tbl":
                    lines.append(TABLE)
                    lines.extend(" | ".join(row) for row in _rows(node))
                elif node.tag != W+"del":
                    if node.tag in (W+"footnote", W+"endnote", W+"comment"):
                        lines.append(f"[Nota o commento {node.get(W+'id', '?')}]")
                    stack.extend(reversed(node))
            if lines:
                sections.append(f"[{name}]\n" + "\n".join(lines))
            if next(root.iter(W+"del"), None) is not None or next(root.iter(W+"ins"), None) is not None:
                notes.append("Revisioni Word presenti: testo eliminato escluso; verificare le revisioni nell'originale")
            if next(root.iter(W+"altChunk"), None) is not None:
                notes.append("Contenuto incorporato altChunk non estratto")
        if any(n.startswith(("word/media/", "word/embeddings/")) for n in archive.namelist()):
            notes.append("Immagini o oggetti incorporati non trascritti: consultare l'originale")
    return "\n\n".join(sections), list(dict.fromkeys(notes))


def tables(data: bytes, max_xml: int) -> list[list[list[str]]]:
    """The tables of the body in order, each as rows of cell texts: the "[Tabella]" blocks `read` writes, the n-th
    table being the n-th "[Tabella]" of the body (rfc/047). A table inside a cell stays in that cell's text."""
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        if archive.getinfo(BODY).file_size > max_xml:
            raise ValueError("XML limit exceeded")
        root = _part(archive, BODY)
    found: list[list[list[str]]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        if node.tag == W+"tbl":
            found.append(_rows(node))
        elif node.tag not in (W+"p", W+"del"):
            stack.extend(reversed(node))
    return found
