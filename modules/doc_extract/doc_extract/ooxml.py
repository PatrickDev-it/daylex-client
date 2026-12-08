"""What the three OOXML readers (docx, xlsx, pptx) share. A file saved as Strict Open XML writes the same elements in
other namespaces (`http://purl.oclc.org/ooxml/...` for `http://schemas.openxmlformats.org/...`): `transitional` renames
them, so every walker sees one vocabulary. `classify` says what a package holds that is not text, for `Read.omitted`.
`holds_text` is the guard against a body read as empty that has text in it: a dialect the walkers do not know reads as
nothing, and nothing must never be told as complete."""

from __future__ import annotations

from collections.abc import Callable, Iterable
from xml.etree import ElementTree as ET

from .guard import local

__all__ = ["classify", "diagram", "holds_text", "transitional"]

_A = "{http://schemas.openxmlformats.org/drawingml/2006/main}"
_DGM = "{http://schemas.openxmlformats.org/drawingml/2006/diagram}"
_STRICT, _TRANSITIONAL = b"http://purl.oclc.org/ooxml/", b"http://schemas.openxmlformats.org/"
# Strict namespace -> Transitional one, after the two prefixes. The package's own relationships
# (`/package/2006/relationships`) and the markup-compatibility namespace are the same in both.
_RENAMED = {b"wordprocessingml/main": b"wordprocessingml/2006/main", b"spreadsheetml/main": b"spreadsheetml/2006/main",
            b"presentationml/main": b"presentationml/2006/main",
            b"officeDocument/relationships": b"officeDocument/2006/relationships",
            b"officeDocument/sharedTypes": b"officeDocument/2006/sharedTypes",
            b"officeDocument/math": b"officeDocument/2006/math",
            **{b"drawingml/" + name: b"drawingml/2006/" + name
               for name in (b"main", b"chart", b"diagram", b"picture", b"wordprocessingDrawing",
                            b"spreadsheetDrawing")}}
_MEDIA = (".mp3", ".wav", ".m4a", ".wma", ".mp4", ".m4v", ".mov", ".avi", ".wmv", ".mpg", ".mpeg", ".mkv", ".webm")


def transitional(data: bytes) -> bytes:
    """An OOXML part in its Transitional namespaces: a Strict one is renamed (every URI the standard gives it), any
    other part is returned as it came."""
    if _STRICT not in data:
        return data
    for strict, renamed in _RENAMED.items():
        data = data.replace(_STRICT + strict, _TRANSITIONAL + renamed)
    return data


def classify(names: Iterable[str], root: str) -> tuple[tuple[str, ...], bool]:
    """What the package holds under `root` ("word", "xl", "ppt") that is not text: the kinds of `Read.omitted` (its
    pictures, its charts, its audio and video), and whether it embeds an object, which may hold text."""
    kinds: set[str] = set()
    embedded = False
    for name in names:
        if name.startswith(f"{root}/media/"):
            kinds.add("media" if name.lower().endswith(_MEDIA) else "image")
        elif name.startswith(f"{root}/charts/"):
            kinds.add("chart")
        elif name.startswith(f"{root}/embeddings/"):
            embedded = True
    return tuple(sorted(kinds)), embedded


def diagram(root: ET.Element) -> list[str]:
    """The text of a SmartArt diagram (a diagrams/data part), a line for each point that has some, in the order the
    diagram reads: the tree its connections make, the points under one by their order (srcOrd); a point no
    connection reaches follows."""
    texts: dict[str, str] = {}
    for point in root.iter(_DGM + "pt"):
        body = point.find(_DGM + "t")
        if body is not None and point.get("type", "node") != "pres":
            texts[point.get("modelId", "")] = " ".join(
                said for p in body.iter(_A + "p") if (said := "".join(t.text or "" for t in p.iter(_A + "t")).strip()))
    under: dict[str, list[tuple[int, str]]] = {}
    reached = set()
    for link in root.iter(_DGM + "cxn"):
        if link.get("type", "parOf") == "parOf":
            order = link.get("srcOrd", "0")
            under.setdefault(link.get("srcId", ""), []).append((int(order) if order.isdigit() else 0,
                                                                 link.get("destId", "")))
            reached.add(link.get("destId", ""))
    stack = [i for i in reversed([p.get("modelId", "") for p in root.iter(_DGM + "pt")]) if i not in reached]
    lines: list[str] = []
    seen: set[str] = set()
    while stack:  # depth first, the first point of a level first: without recursion, a diagram is the file's to nest
        ident = stack.pop()
        if ident in seen:
            continue
        seen.add(ident)
        if texts.get(ident):
            lines.append(texts[ident])
        stack.extend(dest for _, dest in sorted(under.get(ident, []), key=lambda link: link[0], reverse=True))
    return lines + [text for ident, text in texts.items() if text and ident not in seen]


def holds_text(root: ET.Element, skip: Callable[[ET.Element], bool] | None = None) -> bool:
    """Whether a part has a text node: an element named `t` (w:t, a:t, m:t) with text in it, outside the subtrees
    `skip` names. A reader that found no text in a part that has some has not understood the part."""
    stack = [root]
    while stack:
        element = stack.pop()
        if skip is not None and skip(element):
            continue
        if local(element.tag) == "t" and (element.text or "").strip():
            return True
        stack.extend(element)
    return False
