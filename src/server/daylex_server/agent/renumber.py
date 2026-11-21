"""Block numbers inside one message and after it: the model numbers every edit on the document as it read it, the
app applies them in order."""

from __future__ import annotations

from typing import Any

from ..tools import INSERTS_BLOCK, REMOVES_BLOCK


def shift_blocks(name: str, args: dict[str, Any],
                 earlier: list[tuple[str, dict[str, Any]]]) -> tuple[dict[str, Any], str] | None:
    """Edits sent together are numbered on the document as the model read it, but the app applies them
    in order: an insert or a removal earlier in the same message moves every later block of its page.
    Only existing blocks are shifted: consecutive inserts (a heading at 6, its paragraph at 7) already
    count in final positions."""
    field = "block"
    target = args.get(field)
    if not isinstance(target, int) or name not in ("update_block", "remove_block"):
        return None
    shift = 0
    for other, other_args in earlier:
        if other_args.get("page") != args.get("page"):
            continue
        if other in INSERTS_BLOCK and isinstance(p := other_args.get("position"), int) and p <= target:
            shift += 1
        elif other in REMOVES_BLOCK and isinstance(b := other_args.get("block"), int) and b < target:
            shift -= 1
    if not shift:
        return None
    return {**args, field: target + shift}, f"blocco {target} diventato {target + shift} per le modifiche precedenti"


def renumbered(name: str, args: dict[str, Any] | None) -> str | None:
    """How block numbers moved, so the next update_block does not overwrite the wrong block."""
    position = (args or {}).get("position")
    if name in INSERTS_BLOCK and isinstance(position, int):
        return (f"Il nuovo blocco è ora il blocco {position}; i blocchi dal vecchio {position} in poi sono scesi di uno "
                f"(il vecchio blocco {position} ora è il {position + 1}).")
    if name in REMOVES_BLOCK and isinstance((args or {}).get("block"), int):
        block = args["block"]
        return f"I blocchi successivi sono saliti di uno (il vecchio blocco {block + 1} ora è il {block})."
    return None
