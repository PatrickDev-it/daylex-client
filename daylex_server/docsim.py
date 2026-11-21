"""A Python twin of the app's DocumentToolExecutor + DocumentService: the one model of what the app does
with a tool call, wherever the server or the evals need it.

Same parsing (DocBlock.fromJson drops unknown fields, unknown types become paragraphs), same validation
messages, same 1-based page numbers - so an eval run sees exactly what the app would do with the model's tool
calls, a malformed block shows up as the empty paragraph the user would see, and the critique replays a run's
calls on the document the app really holds. `contract/tool_cases.json` pins both implementations to the same
results: a change to the app's executor fails its Dart test until this twin and the fixtures follow.

The style of rfc/055 is read as the app's style.dart reads it: strictly in a tool call (a StyleError with the app's
message), leniently in a document (what cannot be read is left out). Its fields and values are the registry's
(tools.STYLE_FIELDS), which the app's own test holds its fields to.
"""

from __future__ import annotations

import binascii
import copy
import itertools
import re
from base64 import b64decode
from collections.abc import Callable
from typing import Any

from .tools import PAGE_FIELDS, REGION_SLOTS, STYLE_BASES, STYLE_FIELDS, STYLE_ROLES

_ids = itertools.count(1)
# What the app reads; `premium` reads as `standard` there and is no longer offered (tools._LAYOUT).
LAYOUTS = ("cover", "standard", "twoColumn", "premium")
_DART_TYPES = {str: "String", int: "int", float: "double", bool: "bool", list: "List<dynamic>", type(None): "Null"}


def _expected_object(value: Any) -> ToolError:
    return ToolError(f"Atteso un oggetto, ricevuto {_DART_TYPES.get(type(value), type(value).__name__)}.")


def new_id() -> str:
    return f"id{next(_ids)}"


def color(value: Any) -> str | None:
    """`#RRGGBB`, `RRGGBB` or an int as the app stores it (`#rrggbb`), or None when it is not a colour."""
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return f"#{value & 0xFFFFFF:06x}"
    if not isinstance(value, str):
        return None
    hex_ = value.replace("#", "", 1)
    return f"#{hex_.lower()}" if re.fullmatch(r"[0-9A-Fa-f]{6}", hex_) else None


DEFAULT_ACCENT = "#4a7cff"


def _strings(value: Any) -> list[str]:
    return [str(v) for v in value] if isinstance(value, list) else []


def parse_block(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise _expected_object(raw)
    style = read_style(raw.get("style"))
    block = _block_fields(raw)
    return {**block, "style": style} if style else block


def _block_fields(raw: dict[str, Any]) -> dict[str, Any]:
    block_id = raw.get("id") or new_id()
    kind = raw.get("type")
    if kind == "heading":
        level = raw.get("level")
        level = max(1, min(3, int(level))) if isinstance(level, (int, float)) else 1
        return {"id": block_id, "type": "heading", "text": str(raw.get("text") or ""), "level": level}
    if kind == "bullets":
        return {"id": block_id, "type": "bullets", "items": _strings(raw.get("items"))}
    if kind == "table":
        rows = raw.get("rows") if isinstance(raw.get("rows"), list) else []
        return {"id": block_id, "type": "table", "columns": _strings(raw.get("columns")),
                "rows": [_strings(r) for r in rows], "caption": str(raw.get("caption") or "")}
    if kind == "metrics":
        items = [m for m in (raw.get("items") or []) if isinstance(m, dict)]
        return {"id": block_id, "type": "metrics", "items": [
            {"label": str(m.get("label") or ""), "value": str(m.get("value") or ""), "delta": str(m.get("delta") or "")}
            for m in items]}
    if kind == "quote":
        return {"id": block_id, "type": "quote", "text": str(raw.get("text") or ""), "author": str(raw.get("author") or "")}
    if kind == "callout":
        return {"id": block_id, "type": "callout", "title": str(raw.get("title") or ""), "text": str(raw.get("text") or "")}
    if kind == "image":
        height = raw.get("height")
        return {"id": block_id, "type": "image", "caption": str(raw.get("caption") or ""),
                "height": float(height) if isinstance(height, (int, float)) else 180.0}
    return {"id": block_id, "type": "paragraph", "text": str(raw.get("text") or "")}


def parse_page(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        raise _expected_object(raw)
    layout = raw.get("layout") if raw.get("layout") in LAYOUTS else "standard"
    blocks = [parse_block(b) for b in (raw.get("blocks") or []) if isinstance(b, dict)]
    return {"id": raw.get("id") or new_id(), "title": str(raw.get("title") or ""), "layout": layout, "blocks": blocks}


def checked_block(raw: Any) -> Any:
    """A block of a tool call, its style read strictly: a document drops what it cannot read, a call is told."""
    if isinstance(raw, dict) and raw.get("style") is not None:
        patch_style({}, raw["style"])
    return raw


def checked_page(raw: Any) -> Any:
    """A page of a tool call, each of its blocks read as checked_block reads one."""
    if isinstance(raw, dict):
        for block in raw.get("blocks") or []:
            checked_block(block)
    return raw


# --- The style (rfc/055), as style.dart reads it --------------------------------------------------------------------

class StyleError(Exception):
    """A style the app refuses (its StyleException), with the app's message."""


_HEX = re.compile(r"#?([0-9a-f]{6})")
_ACCENT_TINT = re.compile(r"accent/([0-9]{1,3})")
_SIDES = ("top", "right", "bottom", "left")
_PAGE_SPECS = {"orientation": PAGE_FIELDS["orientation"],
               **{f"margins.{side}": PAGE_FIELDS["margins"]["properties"][side] for side in _SIDES},
               "header": PAGE_FIELDS["header"], "footer": PAGE_FIELDS["footer"]}
_FLAG = {"type": "boolean"}


def _style_value(key: str, spec: dict[str, Any], value: Any) -> Any:
    """`value` as the field `key` stores it, or the app's refusal."""
    if spec["type"] == "boolean":
        if isinstance(value, bool):
            return value
        raise StyleError(f'Stile non valido: "{key}" deve essere true o false.')
    if spec["type"] == "number":
        low, high = spec["minimum"], spec["maximum"]
        if isinstance(value, (int, float)) and not isinstance(value, bool) and low <= value <= high:
            return float(value)
        raise StyleError(f'Stile non valido: "{key}" deve essere un numero da {low} a {high}.')
    if "enum" in spec:
        if isinstance(value, str) and value in spec["enum"]:
            return value
        raise StyleError(f'Stile non valido: "{key}" deve essere uno tra {", ".join(spec["enum"])}.')
    if isinstance(value, str):
        v = value.strip().lower()
        if v in ("accent", "none"):
            return v
        if m := _HEX.fullmatch(v):
            return f"#{m[1]}"
        if (m := _ACCENT_TINT.fullmatch(v)) and 1 <= int(m[1]) <= 100:
            return f"accent/{int(m[1])}"
    raise StyleError(f'Stile non valido: "{key}" deve essere un colore #RRGGBB, "accent", "accent/NN" (da 1 a 100) '
                     'o "none".')


def _style_object(value: Any, what: str) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    raise StyleError(f"Stile non valido: {what} deve essere un oggetto.")


def patch_style(style: dict[str, Any], patch: Any) -> dict[str, Any]:
    """The style `patch` makes of `style`: a field set to null goes back to what is under it."""
    values = dict(style)
    for key, value in _style_object(patch, "lo stile").items():
        spec = STYLE_FIELDS.get(key)
        if spec is None:
            raise StyleError(f'Stile non valido: "{key}" non è un campo di stile. Campi: {", ".join(STYLE_FIELDS)}.')
        if value is None:
            values.pop(key, None)
        else:
            values[key] = _style_value(key, spec, value)
    return values


def read_style(raw: Any) -> dict[str, Any]:
    """A saved style: what cannot be read is left out."""
    values: dict[str, Any] = {}
    for key, value in (raw.items() if isinstance(raw, dict) else ()):
        if key not in STYLE_FIELDS or value is None:
            continue
        try:
            values[key] = _style_value(key, STYLE_FIELDS[key], value)
        except StyleError:
            continue
    return values


def patch_page(page: dict[str, Any], patch: Any) -> dict[str, Any]:
    """The page `patch` makes of `page`: {"margins": {"top": 3}} changes one margin, null restores the base's."""
    values = {k: v for k, v in page.items() if k != "margins"}
    values.update({f"margins.{side}": v for side, v in (page.get("margins") or {}).items()})

    def put(key: str, value: Any) -> None:
        spec = _PAGE_SPECS.get(key)
        if spec is None:
            raise StyleError(f'Stile non valido: "{key}" non è un campo della pagina. Campi: orientation, margins '
                             '(top, right, bottom, left), header, footer.')
        if value is None:
            values.pop(key, None)
        else:
            values[key] = _style_value(key, spec, value)

    for key, value in _style_object(patch, "la pagina").items():
        if key == "margins" and value is not None:
            for side, v in _style_object(value, '"margins"').items():
                put(f"margins.{side}", v)
        elif key == "margins":
            for k in [k for k in values if k.startswith("margins.")]:
                del values[k]
        else:
            put(key, value)
    margins = {side: values[f"margins.{side}"] for side in _SIDES if f"margins.{side}" in values}
    return {**({"orientation": values["orientation"]} if "orientation" in values else {}),
            **({"margins": margins} if margins else {}),
            **{k: values[k] for k in ("header", "footer") if k in values}}


def read_page(raw: Any) -> dict[str, Any]:
    """A saved page setup: each field read alone, what cannot be read left out."""
    page: dict[str, Any] = {}
    for key, value in (raw.items() if isinstance(raw, dict) else ()):
        parts = ([{"margins": {side: v}} for side, v in value.items()] if key == "margins" and isinstance(value, dict)
                 else [{key: value}])
        for part in parts:
            try:
                page = patch_page(page, part)
            except StyleError:
                continue
    return page


def _region(left: str, center: str, right: str, style: dict[str, Any], line: bool,
            logo: dict[str, Any] | None) -> dict[str, Any]:
    """A header or footer as the app writes it: only what it sets."""
    return {**({"left": left} if left else {}), **({"center": center} if center else {}),
            **({"right": right} if right else {}), **({"style": style} if style else {}),
            **({"line": True} if line else {}), **({"logo": logo} if logo else {})}


def _read_logo(raw: Any) -> dict[str, Any] | None:
    if not isinstance(raw, dict) or not isinstance(raw.get("data"), str):
        return None
    try:
        b64decode(raw["data"], validate=True)
    except (binascii.Error, ValueError):
        return None
    height = raw.get("height")
    height = float(height) if isinstance(height, (int, float)) and not isinstance(height, bool) else 40.0
    align = raw.get("align") if raw.get("align") in ("left", "center", "right", "justify") else "left"
    return {"data": raw["data"], "height": min(200.0, max(8.0, height)), "align": align}


def read_region(raw: Any) -> dict[str, Any]:
    if not isinstance(raw, dict):
        return {}
    text = {k: raw[k] if isinstance(raw.get(k), str) else "" for k in ("left", "center", "right")}
    return _region(text["left"], text["center"], text["right"], read_style(raw.get("style")), raw.get("line") is True,
                   _read_logo(raw.get("logo")))


def patch_region(region: dict[str, Any], patch: dict[str, Any]) -> dict[str, Any]:
    """The region a set_header_footer call makes of `region`: left, center, right, style (null for none), line."""
    def text(key: str) -> str:
        value = patch.get(key)
        if value is None:
            return region.get(key, "")
        if isinstance(value, str):
            return value
        raise StyleError(f'Stile non valido: "{key}" deve essere un testo.')

    left, center, right = text("left"), text("center"), text("right")
    style = region.get("style", {})
    if "style" in patch:
        style = {} if patch["style"] is None else patch_style(style, patch["style"])
    line = region.get("line", False) if patch.get("line") is None else _style_value("line", _FLAG, patch["line"])
    return _region(left, center, right, style, line, region.get("logo"))


def read_theme(raw: Any) -> dict[str, Any]:
    """A saved theme. One without a base was saved before rfc/055 and reads as `report`."""
    raw = raw if isinstance(raw, dict) else {}
    theme: dict[str, Any] = {"accent": color(raw.get("accent")) or DEFAULT_ACCENT,
                             "brandName": str(raw.get("brandName") or ""),
                             "base": raw["base"] if raw.get("base") in STYLE_BASES else "report"}
    if page := read_page(raw.get("page")):
        theme["page"] = page
    saved = raw.get("styles") if isinstance(raw.get("styles"), dict) else {}
    if styles := {role: style for role in STYLE_ROLES if (style := read_style(saved.get(role)))}:
        theme["styles"] = styles
    theme.update({slot: read_region(raw[slot]) for slot in REGION_SLOTS if isinstance(raw.get(slot), dict)})
    return theme


_REPORT_REGION = {"size": 7.5, "color": "#64748b", "lineHeight": 1.0, "borderColor": "#e2e8f0", "borderWidth": 0.6,
                  "padding": 8.0}
# The headers and footers of each base (style.dart's styleBases): what a page shows where the document sets none.
BASE_REGIONS: dict[str, dict[str, dict[str, Any]]] = {
    "legal": {
        "header": _region("", "", "", {"size": 10.0, "lineHeight": 1.0, "padding": 6.0, "spaceAfter": 12.0}, False,
                          None),
        "footer": _region("", "{pagina}", "", {"size": 10.0, "lineHeight": 1.0, "padding": 6.0, "spaceBefore": 12.0},
                          False, None),
    },
    "report": {
        "header": _region("{studio}", "", "{sezione}", {**_REPORT_REGION, "spaceAfter": 18.0}, True, None),
        "footer": _region("{titolo} · {cliente}", "", "{pagina} / {pagine}", {**_REPORT_REGION, "spaceBefore": 12.0},
                          True, None),
    },
}


def shown_region(theme: dict[str, Any], slot: str) -> dict[str, Any]:
    """The region a page shows in `slot`: the document's, else the base's; a first page not set repeats the others."""
    if slot in theme:
        return theme[slot]
    if slot in ("firstHeader", "firstFooter"):
        return shown_region(theme, "header" if slot == "firstHeader" else "footer")
    return BASE_REGIONS[theme["base"]].get(slot, {})


def region_texts(theme: dict[str, Any]) -> list[str]:
    """Every text of the headers and footers, as replace_text and the search see them."""
    return [t for slot in REGION_SLOTS if slot in theme for t in (theme[slot].get(k, "") for k in
                                                                     ("left", "center", "right")) if t]


LEGAL_THEME = {"accent": DEFAULT_ACCENT, "brandName": "", "base": "legal"}


def block_text(block: dict[str, Any]) -> str:
    kind = block["type"]
    if kind == "bullets":
        return "\n".join(block["items"])
    if kind == "table":
        return "\n".join([" | ".join(block["columns"]), *(" | ".join(r) for r in block["rows"]), block["caption"]])
    if kind == "metrics":
        return "\n".join(f"{m['label']} {m['value']} {m['delta']}" for m in block["items"])
    if kind == "quote":
        return f"{block['text']} {block['author']}"
    if kind == "callout":
        return f"{block['title']}\n{block['text']}"
    if kind == "image":
        return block["caption"]
    return block["text"]


def _replace_in_block(block: dict[str, Any], find: str, replace: str) -> dict[str, Any]:
    def sub(value: Any) -> Any:
        if isinstance(value, str):
            return value.replace(find, replace)
        if isinstance(value, list):
            return [sub(v) for v in value]
        if isinstance(value, dict):
            return {k: (v if k in ("id", "type", "style") else sub(v)) for k, v in value.items()}
        return value
    return sub(block)


class ToolError(Exception):
    pass


NO_SUCH_PAGE = "La pagina {n} non esiste"
NO_SUCH_BLOCK = "Il blocco {n} non esiste"


def _wording(template: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(template).replace(re.escape("{n}"), r"\d+"))


NO_SUCH_PAGE_RE = _wording(NO_SUCH_PAGE)
NO_SUCH_BLOCK_RE = _wording(NO_SUCH_BLOCK)


def page_texts(page: dict[str, Any]) -> list[str]:
    """The page's title, then the text of each of its blocks: the one place a page is read as text."""
    return [page["title"], *(block_text(b) for b in page["blocks"])]


TOOL_HANDLERS: dict[str, Callable[..., dict[str, Any]]] = {}


def _tool(name: str) -> Callable[[Callable[..., dict[str, Any]]], Callable[..., dict[str, Any]]]:
    def register(handler: Callable[..., dict[str, Any]]) -> Callable[..., dict[str, Any]]:
        TOOL_HANDLERS[name] = handler
        return handler
    return register


def _page_index(a: dict[str, Any], pages: list[dict[str, Any]], key: str = "page") -> int:
    """The 0-based index of the page the call names with the 1-based `key`."""
    value = a.get(key)
    if not isinstance(value, (int, float)):
        raise ToolError(f'Manca "{key}".')
    index = int(value) - 1
    if index < 0 or index >= len(pages):
        raise ToolError(f'{NO_SUCH_PAGE.format(n=int(value))} ({len(pages)} pagine). "{key}" è un numero di '
                        f'pagina; i blocchi di una pagina si numerano a parte con "block".')
    return index


def _position(a: dict[str, Any]) -> int | None:
    value = a.get("position")
    return int(value) - 1 if isinstance(value, (int, float)) else None


def _clamped(at: int | None, size: int) -> int:
    """Where an insert lands: the end when no position was given, else the position kept inside the list."""
    return size if at is None else max(0, min(size, at))


def _insert(blocks: list[dict[str, Any]], a: dict[str, Any], block: dict[str, Any]) -> None:
    blocks.insert(_clamped(_position(a), len(blocks)), block)


def _block_at(a: dict[str, Any], pages: list[dict[str, Any]]) -> tuple[int, list[dict[str, Any]], int]:
    """(page index, its blocks, block index) of the block an update_block / remove_block names."""
    i = 0 if len(pages) == 1 else _page_index(a, pages)
    blocks = pages[i]["blocks"]
    number = a.get("block")
    if not isinstance(number, (int, float)):
        raise ToolError('Manca "block".')
    if not 1 <= int(number) <= len(blocks):
        raise ToolError(f"{NO_SUCH_BLOCK.format(n=int(number))} a pagina {i + 1} ({len(blocks)} blocchi).")
    return i, blocks, int(number) - 1


class DocSim:
    def __init__(self, document: dict[str, Any] | None = None, approve: bool = True,
                 attachment: Callable[[str], bool] = lambda name: False,
                 default_theme: dict[str, Any] | None = None) -> None:
        """`attachment` says whether the session has a file by that name: the evals have none, a replay of
        calls the app already ran takes every add_image as found. `default_theme` is the studio's style, which a
        new document starts from: the server does not know it, and takes the app's own default."""
        self.doc = copy.deepcopy(document) if document else None
        if self.doc:
            self.doc["pages"] = [parse_page(p) for p in self.doc.get("pages") or [] if isinstance(p, dict)]
            self.doc["metadata"] = {"title": "", "subtitle": "", "client": "", "author": "", "status": "draft",
                                    **(self.doc.get("metadata") or {})}
            self.doc["theme"] = read_theme(self.doc.get("theme"))
        self.approve = approve
        self.attachment = attachment
        self.default_theme = copy.deepcopy(default_theme or LEGAL_THEME)
        self.created = 0
        self.exported: list[str] = []

    def text(self) -> str:
        if not self.doc:
            return ""
        meta = self.doc.get("metadata", {})
        parts = [meta.get("title", ""), meta.get("subtitle", ""), meta.get("client", "")]
        for page in self.doc["pages"]:
            parts += page_texts(page)
        return "\n".join(p for p in [*parts, *region_texts(self.doc["theme"])] if p)

    def blocks(self, kind: str | None = None) -> list[dict[str, Any]]:
        if not self.doc:
            return []
        return [b for p in self.doc["pages"] for b in p["blocks"] if kind is None or b["type"] == kind]

    def count(self, find: str) -> int:
        """Occurrences across pages and title/subtitle/client, like countOccurrences."""
        if not self.doc or not find:
            return 0
        meta = self.doc.get("metadata", {})
        texts = [*(str(meta.get(k, "")) for k in ("title", "subtitle", "client")), *region_texts(self.doc["theme"])]
        for page in self.doc["pages"]:
            texts += page_texts(page)
        return sum(t.count(find) for t in texts)

    def _leftovers(self, find: str, replace: str) -> str:
        """The searched text, or a name in it, still found anywhere after a replace."""
        names = [] if "[" in find else re.findall(r"[A-ZÀ-Ý][A-Za-zÀ-ÿ]{3,}", find)
        forms = dict.fromkeys([find, *names])
        found = [(f, self.count(f)) for f in forms if f not in replace]
        return ", ".join(f'"{f}" ×{n}' for f, n in found if n)

    def _not_found(self, find: str, scope: int | None) -> str:
        if scope is None or not self.count(find):
            return f'"{find}" non trovato.'
        pages = [str(i + 1) for i, p in enumerate(self.doc["pages"])
                 if any(t.count(find) for t in page_texts(p))]
        where = (f"a pagina {', '.join(pages)}" if pages else
                 "solo nel titolo, nel sottotitolo o nel cliente del documento, o in intestazione e piè di pagina")
        return f'"{find}" non è a pagina {scope + 1}: è {where}. Ometti "page" per sostituirlo ovunque.'

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._execute(name, args)
        except (ToolError, StyleError) as e:
            return {"ok": False, "summary": str(e)}

    def _execute(self, name: str, a: dict[str, Any]) -> dict[str, Any]:
        if name == "create_document":
            return self._create_document(a)
        if self.doc is None:
            raise ToolError("Nessun documento aperto.")
        handler = TOOL_HANDLERS.get(name)
        if handler is None:
            return {"ok": False, "summary": f'Strumento sconosciuto "{name}".'}
        return handler(self, a, self.doc)

    def _create_document(self, a: dict[str, Any]) -> dict[str, Any]:
        title = str(a.get("title") or "").strip()
        if not title:
            raise ToolError("Manca il titolo.")
        pages = [parse_page(checked_page(p)) for p in (a.get("pages") or [])]
        if not pages:
            raise ToolError("Un documento deve avere almeno una pagina.")
        theme = copy.deepcopy(self.default_theme)
        theme["accent"] = color(a.get("accent")) or theme["accent"]
        if a.get("brandName") is not None:
            theme["brandName"] = str(a["brandName"])
        self.doc = {
            "id": new_id(),
            "metadata": {"title": title, "subtitle": str(a.get("subtitle") or ""),
                         "client": str(a.get("client") or ""), "author": str(a.get("author") or ""),
                         "status": "draft"},
            "theme": theme,
            "pages": pages,
        }
        self.created += 1
        return {"ok": True, "summary": f"Creato un documento di {len(pages)} pagin{'a' if len(pages) == 1 else 'e'}",
                "focusPage": 1,
                "data": {"documentId": self.doc["id"]}}

    @_tool("read_document")
    def _read_document(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "summary": f"Lette {len(doc['pages'])} pagine", "data": copy.deepcopy(doc)}

    @_tool("add_page")
    def _add_page(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        pages = doc["pages"]
        page = parse_page(checked_page(a.get("page")))
        at = _clamped(_position(a), len(pages))
        pages.insert(at, page)
        return {"ok": True, "summary": f"Aggiunta la pagina {at + 1}", "focusPage": at + 1}

    @_tool("delete_page")
    def _delete_page(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        pages = doc["pages"]
        i = _page_index(a, pages)
        if not self.approve:
            return {"ok": False, "summary": "L'utente ha rifiutato questa azione."}
        if len(pages) == 1:
            raise ToolError("Un documento deve avere almeno una pagina.")
        pages.pop(i)
        return {"ok": True, "summary": f"Eliminata la pagina {i + 1}", "focusPage": 1 if i == 0 else i}

    @_tool("update_page")
    def _update_page(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        pages = doc["pages"]
        i = _page_index(a, pages)
        # Every block is read before the page changes: a refused call leaves it as it was.
        blocks = None if a.get("blocks") is None else [parse_block(checked_block(b)) for b in (a["blocks"] or [])]
        if a.get("title") is not None:
            pages[i]["title"] = str(a["title"])
        if a.get("layout") is not None:
            pages[i]["layout"] = a["layout"] if a["layout"] in LAYOUTS else "standard"
        if blocks is not None:
            pages[i]["blocks"] = blocks
        return {"ok": True, "summary": f"Aggiornata la pagina {i + 1}", "focusPage": i + 1}

    @_tool("replace_text")
    def _replace_text(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        pages = doc["pages"]
        find = str(a.get("find") or "")
        replace = str(a.get("replace") or "")
        scope = _page_index(a, pages) if a.get("page") is not None else None
        meta = doc["metadata"]
        meta_keys = ("title", "subtitle", "client") if scope is None else ()
        count = sum(str(meta.get(k, "")).count(find) for k in meta_keys) if find else 0
        for i, page in enumerate(pages):
            if scope is not None and i != scope:
                continue
            count += sum(t.count(find) for t in page_texts(page)) if find else 0
        if scope is None and find:
            count += sum(t.count(find) for t in region_texts(doc["theme"]))
        if count == 0:
            raise ToolError(self._not_found(find, scope))
        for k in meta_keys:
            meta[k] = str(meta.get(k, "")).replace(find, replace)
        if scope is None:
            for slot in REGION_SLOTS:
                if slot in doc["theme"]:
                    region = doc["theme"][slot]
                    region.update({k: region[k].replace(find, replace) for k in ("left", "center", "right")
                                   if k in region})
        for i, page in enumerate(pages):
            if scope is not None and i != scope:
                continue
            page["title"] = page["title"].replace(find, replace)
            page["blocks"] = [_replace_in_block(b, find, replace) for b in page["blocks"]]
        summary = "Sostituita 1 occorrenza" if count == 1 else f"Sostituite {count} occorrenze"
        left = self._leftovers(find, replace)
        if left:
            summary += f". Ancora nel documento: {left}. Se è lo stesso nome o testo, sostituisci anche questo."
        return {"ok": True, "summary": summary, **({"focusPage": scope + 1} if scope is not None else {})}

    @_tool("insert_block")
    def _insert_block(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i = _page_index(a, doc["pages"])
        block = parse_block(checked_block(a.get("block")))
        _insert(doc["pages"][i]["blocks"], a, block)
        return {"ok": True, "summary": f"Inserito un blocco a pagina {i + 1}", "focusPage": i + 1}

    @_tool("update_block")
    def _update_block(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i, blocks, b = _block_at(a, doc["pages"])
        content = a.get("content")
        if not isinstance(content, dict):
            raise _expected_object(content)
        checked_block(content)
        # New content keeps the block's look unless it says otherwise.
        kept = {"style": blocks[b]["style"]} if blocks[b].get("style") else {}
        blocks[b] = parse_block({**kept, **content, "id": blocks[b]["id"]})
        return {"ok": True, "summary": f"Aggiornato il blocco {b + 1} a pagina {i + 1}", "focusPage": i + 1}

    @_tool("remove_block")
    def _remove_block(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i, blocks, b = _block_at(a, doc["pages"])
        blocks.pop(b)
        return {"ok": True, "summary": f"Rimosso il blocco {b + 1} da pagina {i + 1}", "focusPage": i + 1}

    @_tool("add_table")
    def _add_table(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i = _page_index(a, doc["pages"])
        blocks = doc["pages"][i]["blocks"]
        columns = _strings(a.get("columns"))
        twin = next((j for j, b in enumerate(blocks) if b["type"] == "table" and b["columns"] == columns), None)
        if twin is not None:
            raise ToolError(f"La pagina {i + 1} ha già questa tabella (blocco {twin + 1}). Per aggiungere righe "
                            f"chiama update_block sul blocco {twin + 1} con tutte le righe.")
        _insert(blocks, a, parse_block({**a, "type": "table"}))
        return {"ok": True, "summary": f"Aggiunta una tabella a pagina {i + 1}", "focusPage": i + 1}

    @_tool("add_image")
    def _add_image(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i = _page_index(a, doc["pages"])
        if a.get("attachment") is not None and not self.attachment(str(a["attachment"])):
            raise ToolError(f'Allegato "{a["attachment"]}" non trovato.')
        image = parse_block({"type": "image", "caption": a.get("caption"), "height": a.get("height") or 200})
        _insert(doc["pages"][i]["blocks"], a, image)
        return {"ok": True, "summary": f"Aggiunta un'immagine a pagina {i + 1}", "focusPage": i + 1}

    @_tool("change_layout")
    def _change_layout(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        pages = doc["pages"]
        i = _page_index(a, pages)
        pages[i]["layout"] = a.get("layout") if a.get("layout") in LAYOUTS else "standard"
        return {"ok": True, "summary": f"Impaginazione aggiornata a pagina {i + 1}", "focusPage": i + 1}

    @_tool("set_theme")
    def _set_theme(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        accent = color(a.get("accent"))
        if a.get("accent") is not None and accent is None:
            raise ToolError(f'Colore non valido "{a["accent"]}".')
        if accent:
            doc["theme"]["accent"] = accent
        if a.get("brandName") is not None:
            doc["theme"]["brandName"] = str(a["brandName"])
        return {"ok": True, "summary": "Tema aggiornato"}

    @_tool("set_style")
    def _set_style(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        theme = doc["theme"]
        base = theme["base"]
        if "base" in a:
            if a["base"] not in STYLE_BASES:
                raise StyleError(f'Stile non valido: "base" deve essere uno tra {", ".join(STYLE_BASES)}.')
            base = a["base"]
        accent = theme["accent"] if a.get("accent") is None else color(a["accent"])
        if accent is None:
            raise StyleError(f'Colore non valido "{a["accent"]}".')
        page = theme.get("page", {})
        if "page" in a:
            page = {} if a["page"] is None else patch_page(page, a["page"])
        styles = theme.get("styles", {})
        if "styles" in a:
            styles = {}
            if a["styles"] is not None:
                styles = copy.deepcopy(theme.get("styles", {}))
                for role, value in _style_object(a["styles"], '"styles"').items():
                    if role not in STYLE_ROLES:
                        raise StyleError(f'Stile non valido: "{role}" non è un ruolo. Ruoli: {", ".join(STYLE_ROLES)}.')
                    style = {} if value is None else patch_style(styles.get(role, {}), value)
                    if style:
                        styles[role] = style
                    else:
                        styles.pop(role, None)
        theme.update(base=base, accent=accent)
        for key, value in (("page", page), ("styles", styles)):
            if value:
                theme[key] = value
            else:
                theme.pop(key, None)
        return self._saved_as_default(a, {"ok": True, "summary": "Stile aggiornato"})

    @_tool("set_header_footer")
    def _set_header_footer(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        slot = a.get("region")
        if slot not in REGION_SLOTS:
            raise ToolError(f'Manca "region": uno tra {", ".join(REGION_SLOTS)}.')
        theme = doc["theme"]
        region: dict[str, Any] | None
        if a.get("reset") is True:
            region = None
        elif a.get("remove") is True:
            region = {}
        else:
            shown = shown_region(theme, slot)
            # A first page set for the first time starts blank, in the style of the other pages.
            current = theme[slot] if slot in theme else (
                _region("", "", "", shown.get("style", {}), shown.get("line", False), None) if slot.startswith("first")
                else shown)
            region = patch_region(current, a)
            if "logo" in a:
                region.pop("logo", None)
                if a["logo"] is not None:
                    region["logo"] = self._logo(a["logo"])
        if region is None:
            theme.pop(slot, None)
        else:
            theme[slot] = region
        summary = {"header": "Intestazione aggiornata", "footer": "Piè di pagina aggiornato",
                   "firstHeader": "Intestazione della prima pagina aggiornata",
                   "firstFooter": "Piè di pagina della prima pagina aggiornato"}[slot]
        return self._saved_as_default(a, {"ok": True, "summary": summary})

    def _logo(self, value: Any) -> dict[str, Any]:
        """The logo a set_header_footer call names: an attachment of the chat, its height in points and its side."""
        if not isinstance(value, dict):
            raise _expected_object(value)
        name = value.get("attachment")
        if not isinstance(name, str) or not self.attachment(name):
            raise ToolError(f'Allegato "{"" if name is None else name}" non trovato.')
        height = 40 if value.get("height") is None else value["height"]
        if isinstance(height, bool) or not isinstance(height, (int, float)) or not 8 <= height <= 200:
            raise StyleError('Stile non valido: "height" deve essere un numero da 8 a 200.')
        align = "left" if value.get("align") is None else value["align"]
        if align not in ("left", "center", "right"):
            raise StyleError('Stile non valido: "align" deve essere uno tra left, center, right.')
        # The bytes stay in the app; the twin keeps the logo's place.
        return {"data": "", "height": float(height), "align": align}

    @_tool("format_block")
    def _format_block(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i, blocks, b = _block_at(a, doc["pages"])
        block = {k: v for k, v in blocks[b].items() if k != "style"}
        style = {} if a.get("style") is None else patch_style(blocks[b].get("style", {}), a["style"])
        blocks[b] = {**block, "style": style} if style else block
        return {"ok": True, "summary": f"Formattato il blocco {b + 1} a pagina {i + 1}", "focusPage": i + 1}

    def _saved_as_default(self, a: dict[str, Any], done: dict[str, Any]) -> dict[str, Any]:
        """`done`, and the document's style saved as the studio's when the call asks (`saveAsDefault`)."""
        if a.get("saveAsDefault") is not True:
            return done
        self.default_theme = copy.deepcopy(self.doc["theme"])
        return {**done, "summary": f"{done['summary']}. Salvato come stile dello studio: i nuovi documenti partiranno "
                                   "da qui"}

    @_tool("update_metadata")
    def _update_metadata(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        for key in ("title", "subtitle", "client", "author"):
            if a.get(key) is not None:
                doc["metadata"][key] = str(a[key])
        if a.get("status") in ("draft", "review", "approved"):
            doc["metadata"]["status"] = a["status"]
        return {"ok": True, "summary": "Dati aggiornati"}

    def _exported(self, extension: str) -> dict[str, Any]:
        """A file saved on the lawyer's disk, as the app answers it; the twin keeps the formats, in order."""
        self.exported.append(extension)
        path = f"C:/Users/avvocato/Documenti/documento.{extension}"
        return {"ok": True, "summary": f"Salvato in {path}", "data": {"path": path}}

    @_tool("export_pdf")
    def _export_pdf(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        return self._exported("pdf")

    @_tool("export_file")
    def _export_file(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        if not a.get("format"):
            raise ToolError('Manca "format".')
        return self._exported(str(a["format"]))
