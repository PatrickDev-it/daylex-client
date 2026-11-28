"""A style call in the shape its tool reads (tools.py), before the app sees it: a field written in another place,
spelling or case is moved where the tool reads it, its value kept. The app refuses, by name, a field it does not read,
and a small model that reads the refusal does not always find the shape: the 9B sent set_style {"styles": {"font":
"Garamond", "size": 13, "line_height": 1.5, "margin_left": 3, "title_align": "center"}} (fix13 run_evals
stile_documento), was refused, and the document never got its style. A field nobody can place stays where it was
written, for the app's refusal to name. A block written with its style (update_block, insert_block, a page's blocks)
is read the same way, and a flag CSS names by its value is that flag: the 9B sent update_block {"style":
{"alignment": "right", "fontStyle": "italic"}} for a signature to set right and in italics, its text unchanged, and
was told the block already said exactly that (r27 run_evals firma_a_destra).

A header or a footer is written once for every page, so a page number written there as a figure ("pag. 2 di 3": the
9B in fix13 carta_intestata, Spark-X2.5-4B in fix12) is the placeholder the app numbers each page with."""

from __future__ import annotations

import re
from typing import Any

from ..tools import BY_NAME, MARGIN_SIDES, REGION_SIDES, STYLE_FIELDS, STYLE_ROLES


def _compact(key: str) -> str:
    """A key without its spelling: line_height, Line-Height and lineHeight are one key."""
    return re.sub(r"[\W_]+", "", key).lower()


# A field by every spelling of its name, and the names CSS gives the same fields.
_FIELDS = {_compact(name): name for name in STYLE_FIELDS} | {
    "fontsize": "size", "fontfamily": "font", "textalign": "align", "alignment": "align", "linespacing": "lineHeight"}
# A flag CSS names by a value, with the values that set it: font-style: italic is italic: true; normal clears it.
_FLAGS = {"fontstyle": ("italic", ("italic", "oblique")), "fontweight": ("bold", ("bold", "bolder", "700", "800", "900")),
          "textdecoration": ("underline", ("underline",)), "texttransform": ("caps", ("uppercase",))}
_CLEARS = ("normal", "none", "400")
# The tools that write blocks; a style object in their call is a block's.
_WRITES_BLOCKS = ("create_document", "add_page", "update_page", "insert_block", "update_block")
_ROLES = {_compact(role): role for role in STYLE_ROLES}
_TITLE = ("title", "titolo")
_SIDES = {spelled: side for side in MARGIN_SIDES for spelled in (f"margin{side}", f"margins{side}", f"{side}margin")}
_MARGINS = ("margin", "margins")


def shaped(name: str, args: dict[str, Any], document: dict[str, Any] | None = None
           ) -> tuple[dict[str, Any], list[str]]:
    """The call in its tool's shape, and a note of what was moved or rewritten. `document` says which role the title
    is: the level of its first heading."""
    moves: list[str] = []
    notes: list[str] = []
    if name == "set_style":
        args = _set_style(args, _title_role(document), moves)
    elif name in ("format_block", "set_header_footer") and isinstance(args.get("style"), dict):
        args = {**args, "style": _style(args["style"], "style", moves)}
    elif name in _WRITES_BLOCKS:
        args = _block_styles(args, "", moves)
    if moves:
        notes.append("campi messi dove lo strumento li legge: " + "; ".join(moves))
    if name == "set_header_footer":
        args = _numbered(args, notes)
    return args, notes


def _title_role(document: dict[str, Any] | None) -> str:
    for page in (document or {}).get("pages") or ():
        for block in page.get("blocks") or ():
            if isinstance(block, dict) and block.get("type") == "heading":
                role = f"heading{block.get('level', 1)}"
                return role if role in STYLE_ROLES else "heading1"
    return "heading1"


def _value(field: str, value: Any) -> Any:
    """`value` as the field takes it, where it is the same value written otherwise: "Garamond", "Times New Roman" for
    a font, "1,5" for a number. Anything else is left for the app to judge."""
    spec = STYLE_FIELDS[field]
    if "enum" in spec and isinstance(value, str):
        word = value.strip().lower()
        return word if word in spec["enum"] else next((w for w in word.split() if w in spec["enum"]), value)
    if spec["type"] == "number" and isinstance(value, str):
        try:
            return float(value.strip().replace(",", "."))
        except ValueError:
            return value
    return value


def _moved(where: str, to: str, written: Any, value: Any, moves: list[str]) -> None:
    if where != to or written != value:
        moves.append(f"{where} → {to}" + (f" («{written}» → «{value}»)" if written != value else ""))


def _field(key: str, value: Any) -> tuple[str, Any]:
    """The field a key written with `value` names, and the value it takes; a key that names none, as written."""
    compact = _compact(key)
    if (flag := _FLAGS.get(compact)) and (word := str(value).strip().lower()) in (*flag[1], *_CLEARS):
        return flag[0], word in flag[1]
    field = _FIELDS.get(compact, key)
    return field, _value(field, value) if field in STYLE_FIELDS else value


def _fields(style: dict[str, Any]) -> list[tuple[str, str, Any, Any]]:
    """Each field of a style object as (written key, field, written value, value), the fields written under their own
    name first: of two spellings of one field, that one is kept. A key that names no field is kept as written."""
    ordered = sorted(style.items(), key=lambda item: item[0] not in STYLE_FIELDS)
    return [(key, field, value, taken) for key, value in ordered for field, taken in (_field(key, value),)]


def _style(style: dict[str, Any], where: str, moves: list[str]) -> dict[str, Any]:
    """A style object with each field under its own name."""
    out: dict[str, Any] = {}
    for key, field, written, value in _fields(style):
        if field in out:
            moves.append(f"{where}.{key} tralasciato: {where}.{field} è già scritto")
            continue
        out[field] = value
        _moved(f"{where}.{key}", f"{where}.{field}", written, value, moves)
    return out


def _block_styles(value: Any, where: str, moves: list[str]) -> Any:
    """A call that writes blocks, the style of each block in it with each field under its own name."""
    if isinstance(value, list):
        return [_block_styles(item, f"{where}[{i}]", moves) for i, item in enumerate(value)]
    if not isinstance(value, dict):
        return value
    inner = {key: f"{where}.{key}" if where else key for key in value}
    return {key: _style(item, inner[key], moves) if key == "style" and isinstance(item, dict)
            else _block_styles(item, inner[key], moves) for key, item in value.items()}


def _place(key: str, value: Any, title: str) -> list[tuple[str, tuple[str, ...], Any, Any]] | None:
    """Where in a set_style call a field written as `key` goes, as (where below `key` it was written, path, value
    written, value placed); None where nobody can say."""
    compact = _compact(key)
    roles = {**_ROLES, **dict.fromkeys(_TITLE, title)}
    if compact in roles and isinstance(value, dict):
        return [(f".{k}", ("styles", roles[compact], field), w, v) for k, field, w, v in _fields(value)]
    if (field := _field(key, value))[0] in STYLE_FIELDS:
        return [("", ("styles", "body", field[0]), value, field[1])]
    if side := _SIDES.get(compact):
        return [("", ("page", "margins", side), value, value)]
    if compact in _MARGINS and isinstance(value, dict):
        return [(f".{side}", ("page", "margins", side), v, v) for side, v in value.items()]
    if compact in _MARGINS and isinstance(value, (int, float)) and not isinstance(value, bool):
        return [("", ("page", "margins", side), value, value) for side in MARGIN_SIDES]
    if compact == "orientation":
        return [("", ("page", "orientation"), value, value)]
    for prefix in sorted(roles, key=len, reverse=True):
        if compact.startswith(prefix) and (field := _FIELDS.get(compact[len(prefix):])):
            return [("", ("styles", roles[prefix], field), value, _value(field, value))]
    return None


def _put(tree: dict[str, Any], path: tuple[str, ...], value: Any) -> bool:
    """`value` at `path`, unless the call already holds something there: what is written in place wins."""
    *parents, last = path
    for part in parents:
        tree = tree.setdefault(part, {})
        if not isinstance(tree, dict):
            return False
    if last in tree:
        return False
    tree[last] = value
    return True


def _set_style(args: dict[str, Any], title: str, moves: list[str]) -> dict[str, Any]:
    styles, page = args.get("styles", {}), args.get("page", {})
    if not isinstance(styles, dict) or not isinstance(page, dict):
        return args  # null puts the styles or the page back to the base: nothing to place a field into
    declared = BY_NAME["set_style"].parameters["properties"]
    out = {key: value for key, value in args.items() if key in declared and key not in ("styles", "page")}
    tree: dict[str, Any] = {"styles": {}, "page": dict(page)}
    loose: list[tuple[str, str, Any, dict[str, Any]]] = []
    for key, value in styles.items():
        if key in STYLE_ROLES and isinstance(value, dict):
            tree["styles"][key] = _style(value, f"styles.{key}", moves)
        elif key in STYLE_ROLES:
            tree["styles"][key] = value
        else:
            loose.append((f"styles.{key}", key, value, tree["styles"]))
    loose += [(key, key, value, out) for key, value in args.items() if key not in declared]
    for where, key, value, written in loose:
        placed = _place(key, value, title)
        if placed is None:
            written[key] = value
            continue
        for below, path, w, v in placed:
            if _put(tree, path, v):
                _moved(where + below, ".".join(path), w, v, moves)
            else:
                moves.append(f"{where + below} tralasciato: {'.'.join(path)} è già scritto")
    for key in ("styles", "page"):
        if tree[key] or key in args:
            out[key] = tree[key]
    return out


# A page number as a figure, and the number of pages after it: "pag. 2 di 3", "Pagina 3", "Pag.1/4". The words before
# and between are kept as written.
_PAGE_NUMBER = re.compile(r"(?i)\b(pag(?:ina|\.)?\s*)(\d+|\{pagina\})(?:(\s*(?:di|/|su)\s*)\d+)?\b")


def _numbered(args: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    out = dict(args)
    for side in REGION_SIDES:
        text = args.get(side)
        if not isinstance(text, str):
            continue
        numbered = _PAGE_NUMBER.sub(lambda m: f"{m[1]}{{pagina}}" + (f"{m[3]}{{pagine}}" if m[3] else ""), text)
        if numbered != text:
            out[side] = numbered
            notes.append(f"numero di pagina scritto con i segnaposto: «{text}» → «{numbered}»")
    return out
