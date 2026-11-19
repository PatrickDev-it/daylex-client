"""A Python twin of the app's DocumentToolExecutor + DocumentService: the one model of what the app does
with a tool call, wherever the server or the evals need it.

Same parsing (DocBlock.fromJson drops unknown fields, unknown types become paragraphs), same validation
messages, same 1-based page numbers - so an eval run sees exactly what the app would do with the model's tool
calls, a malformed block shows up as the empty paragraph the user would see, and the critique replays a run's
calls on the document the app really holds. `contract/tool_cases.json` pins both implementations to the same
results: a change to the app's executor fails its Dart test until this twin and the fixtures follow.
"""

from __future__ import annotations

import copy
import itertools
import re
from collections.abc import Callable
from typing import Any

_ids = itertools.count(1)
LAYOUTS = ("cover", "standard", "twoColumn", "premium")
# PageLayout.label: what change_layout reports.
# The name Dart's runtimeType gives a decoded JSON value, as the app's errors say it.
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
            return {k: (v if k in ("id", "type") else sub(v)) for k, v in value.items()}
        return value
    return sub(block)


class ToolError(Exception):
    pass


# What the app's executor says of a call aimed at a page or block that does not exist (document_tools.dart): the
# server's gates recognise a repeated attempt by these words, so docsim builds its messages from them and
# tests/test_fix_srv_b.py fails if the Dart wording drifts. `{n}` is the number the call named.
NO_SUCH_PAGE = "La pagina {n} non esiste"
NO_SUCH_BLOCK = "Il blocco {n} non esiste"


def _wording(template: str) -> re.Pattern[str]:
    return re.compile(r"\b" + re.escape(template).replace(re.escape("{n}"), r"\d+"))


NO_SUCH_PAGE_RE = _wording(NO_SUCH_PAGE)
NO_SUCH_BLOCK_RE = _wording(NO_SUCH_BLOCK)


def page_texts(page: dict[str, Any]) -> list[str]:
    """The page's title, then the text of each of its blocks: the one place a page is read as text."""
    return [page["title"], *(block_text(b) for b in page["blocks"])]


# The tools the app runs on the open document, by name: filled by @_tool, one handler each.
# tests/test_refactor_srv_gates.py pins it to tools.py, so a tool added there gets a handler here.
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
                 attachment: Callable[[str], bool] = lambda name: False) -> None:
        """`attachment` says whether the session has a file by that name: the evals have none, a replay of
        calls the app already ran takes every add_image as found."""
        self.doc = copy.deepcopy(document) if document else None
        if self.doc:
            self.doc["pages"] = [parse_page(p) for p in self.doc.get("pages") or [] if isinstance(p, dict)]
            self.doc["metadata"] = {"title": "", "subtitle": "", "client": "", "author": "", "status": "draft",
                                    **(self.doc.get("metadata") or {})}
            theme = self.doc.get("theme") or {}
            self.doc["theme"] = {"accent": color(theme.get("accent")) or DEFAULT_ACCENT,
                                 "brandName": str(theme.get("brandName") or "")}
        self.approve = approve
        self.attachment = attachment
        self.created = 0

    # -- text helpers used by checks ----------------------------------------------

    def text(self) -> str:
        if not self.doc:
            return ""
        meta = self.doc.get("metadata", {})
        parts = [meta.get("title", ""), meta.get("subtitle", ""), meta.get("client", "")]
        for page in self.doc["pages"]:
            parts += page_texts(page)
        return "\n".join(p for p in parts if p)

    def blocks(self, kind: str | None = None) -> list[dict[str, Any]]:
        if not self.doc:
            return []
        return [b for p in self.doc["pages"] for b in p["blocks"] if kind is None or b["type"] == kind]

    def count(self, find: str) -> int:
        """Occurrences across pages and title/subtitle/client, like countOccurrences."""
        if not self.doc or not find:
            return 0
        meta = self.doc.get("metadata", {})
        texts = [str(meta.get(k, "")) for k in ("title", "subtitle", "client")]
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
        where = f"a pagina {', '.join(pages)}" if pages else "solo nel titolo, nel sottotitolo o nel cliente del documento"
        return f'"{find}" non è a pagina {scope + 1}: è {where}. Ometti "page" per sostituirlo ovunque.'

    # -- tools --------------------------------------------------------------------

    def execute(self, name: str, args: dict[str, Any]) -> dict[str, Any]:
        try:
            return self._execute(name, args)
        except ToolError as e:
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
        pages = [parse_page(p) for p in (a.get("pages") or [])]
        if not pages:
            raise ToolError("Un documento deve avere almeno una pagina.")
        self.doc = {
            "id": new_id(),
            "metadata": {"title": title, "subtitle": str(a.get("subtitle") or ""),
                         "client": str(a.get("client") or ""), "author": str(a.get("author") or ""),
                         "status": "draft"},
            "theme": {"accent": color(a.get("accent")) or DEFAULT_ACCENT, "brandName": str(a.get("brandName") or "")},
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
        page = parse_page(a.get("page"))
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
        if a.get("title") is not None:
            pages[i]["title"] = str(a["title"])
        if a.get("layout") is not None:
            pages[i]["layout"] = a["layout"] if a["layout"] in LAYOUTS else "standard"
        if a.get("blocks") is not None:
            pages[i]["blocks"] = [parse_block(b) for b in (a["blocks"] or [])]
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
        if count == 0:
            raise ToolError(self._not_found(find, scope))
        for k in meta_keys:
            meta[k] = str(meta.get(k, "")).replace(find, replace)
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
        block = parse_block(a.get("block"))
        _insert(doc["pages"][i]["blocks"], a, block)
        return {"ok": True, "summary": f"Inserito un blocco a pagina {i + 1}", "focusPage": i + 1}

    @_tool("update_block")
    def _update_block(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        i, blocks, b = _block_at(a, doc["pages"])
        content = a.get("content")
        if not isinstance(content, dict):
            raise _expected_object(content)
        blocks[b] = parse_block({**content, "id": blocks[b]["id"]})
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

    @_tool("update_metadata")
    def _update_metadata(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        for key in ("title", "subtitle", "client", "author"):
            if a.get(key) is not None:
                doc["metadata"][key] = str(a[key])
        if a.get("status") in ("draft", "review", "approved"):
            doc["metadata"]["status"] = a["status"]
        return {"ok": True, "summary": "Dati aggiornati"}

    @_tool("export_pdf")
    def _export_pdf(self, a: dict[str, Any], doc: dict[str, Any]) -> dict[str, Any]:
        return {"ok": True, "summary": "Salvato in C:/Users/avvocato/Documenti/documento.pdf",
                "data": {"path": "C:/Users/avvocato/Documenti/documento.pdf"}}
