"""Textual Word structure, with explicit limits; never a substitute for Word pagination."""
import io
import zipfile
from xml.etree import ElementTree as ET

W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def read(data: bytes, max_xml: int) -> tuple[str, list[str]]:
    sections = []
    notes = ["DOCX: riferimenti a sezioni testuali, non a pagine fisiche Word; impaginazione non verificata"]
    with zipfile.ZipFile(io.BytesIO(data)) as archive:
        names = [n for n in archive.namelist() if n == "word/document.xml" or
                 (n.startswith("word/") and n.endswith(".xml") and n.split("/")[-1].startswith(
                     ("header", "footer", "footnotes", "endnotes", "comments")))]
        if "word/document.xml" not in names:
            raise ValueError("body absent")
        if sum(archive.getinfo(n).file_size for n in names) > max_xml:
            raise ValueError("XML limit exceeded")
        for name in sorted(names, key=lambda n: (n != "word/document.xml", n)):
            root = ET.fromstring(archive.read(name))
            lines = []

            def paragraph(p):
                return "".join((n.text or "") if n.tag == W+"t" else "\t" if n.tag == W+"tab" else
                               "\n" if n.tag == W+"br" else
                               f" [nota {n.get(W+'id', '?')}] " if n.tag in (W+"footnoteReference", W+"endnoteReference")
                               else "" for n in p.iter())

            def walk(node, lines=lines):
                if node.tag == W+"p":
                    if text := paragraph(node).strip():
                        lines.append(text)
                elif node.tag == W+"tbl":
                    lines.append("[Tabella]")
                    for row in node.findall(W+"tr"):
                        lines.append(" | ".join(" / ".join(paragraph(p) for p in cell.iter(W+"p"))
                                                for cell in row.findall(W+"tc")))
                elif node.tag != W+"del":
                    if node.tag in (W+"footnote", W+"endnote", W+"comment"):
                        lines.append(f"[Nota o commento {node.get(W+'id', '?')}]")
                    for child in node:
                        walk(child)
            walk(root)
            if lines:
                sections.append(f"[{name}]\n" + "\n".join(lines))
            if next(root.iter(W+"del"), None) is not None or next(root.iter(W+"ins"), None) is not None:
                notes.append("Revisioni Word presenti: testo eliminato escluso; verificare le revisioni nell'originale")
            if next(root.iter(W+"altChunk"), None) is not None:
                notes.append("Contenuto incorporato altChunk non estratto")
        if any(n.startswith(("word/media/", "word/embeddings/")) for n in archive.namelist()):
            notes.append("Immagini o oggetti incorporati non trascritti: consultare l'originale")
    return "\n\n".join(sections), list(dict.fromkeys(notes))
