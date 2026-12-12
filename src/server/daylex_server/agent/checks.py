"""Deterministic checks around the model: on a proposed call before the app applies it, and
on the finished work before the agent answers.

A 14B model forgets what a paralegal would not: a date the user dictated, the old total still
written in the closing paragraph, the surname left on the cover after an anonymisation. These
checks find such gaps from three things the server already holds - the request, the document
the app sent and the calls of this run - without an extra model call, and hand the model one
precise instruction. A run gets at most one finishing nudge, so a check can never loop.
"""

from __future__ import annotations

import copy
import re
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..casefile.provenance import CaseFile, claim_sentences, classify_claim, is_given, value_origin
from ..docsim import BLOCK_KINDS, DocSim, ToolError, parse_block, read_style
from ..kit.amounts import (
    amount_spans,
    amounts_in,
    derivable,
    figures_in,
    has_amount,
    near_any,
    show_amount,
    whole_pattern,
)
from ..kit.dates import DATE, dates_in, has_date, parse_date, show_date, spelled
from ..kit.evidence import EMPTY_EVIDENCE, EvidenceSet, Origin
from ..kit.identifiers import IDENTIFIERS
from ..kit.italian import close_elisions
from ..kit.lexicon import COMMON_WORDS, ITALIAN_STOPWORDS, PLAN_HEAD, PRIVATE_HEAD
from ..kit.moneywords import one_word
from ..kit.rules import refusal
from ..kit.textmatch import collapse, paragraphs, quote_found, quoted_bounds, sentence_found, sentences, words
from ..legal import terms
from ..legal.temporal import version_dates
from ..tools import EXPORT_TOOLS, MUTATING, RENUMBERS_BLOCKS, RENUMBERS_PAGES, WRITES_TEXT
from . import articles
from .intents import ANONYMISE, OPENS_WITH_WORK


@dataclass
class Call:
    """One tool call of this run and the app's result."""

    name: str
    args: dict[str, Any]
    result: dict[str, Any]

    @property
    def ok(self) -> bool:
        return bool(self.result.get("ok"))


def edits(calls: list[Call]) -> list[Call]:
    """The calls of the run that changed the document in any way and that the app applied."""
    return [c for c in calls if c.ok and c.name in MUTATING]


def writes(calls: list[Call]) -> list[Call]:
    """The calls of the run that wrote text into the document and that the app applied."""
    return [c for c in calls if c.ok and c.name in WRITES_TEXT]


def written_text(calls: list[Call]) -> str:
    """Everything the run wrote into the document, as text."""
    return "\n".join(text_of(c.args) for c in writes(calls))


# A style's values (fonts, colours like #334155, sizes) are not text: no figure or name of the case is in them.
NON_TEXT_KEYS = frozenset({"id", "type", "layout", "accent", "data", "style", "styles"})


def text_of(value: Any) -> str:
    """Every string in a block, page, document or argument object."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(text_of(v) for v in value)
    if isinstance(value, dict):
        return "\n".join(text_of(v) for k, v in value.items() if k not in NON_TEXT_KEYS)
    return ""


def titles(value: Any) -> list[str]:
    """Every title in a document, page, block or argument object: the names a document and its parts carry."""
    if isinstance(value, list):
        return [t for v in value for t in titles(v)]
    if isinstance(value, dict):
        own = [value["title"]] if isinstance(value.get("title"), str) else []
        return own + [t for k, v in value.items() if k != "title" and k not in NON_TEXT_KEYS for t in titles(v)]
    return []


def walk_text(value: Any, fn: Any) -> Any:
    """The same object with fn applied to every string and every dict, text fields only (see NON_TEXT_KEYS)."""
    if isinstance(value, str):
        return fn(value)
    if isinstance(value, list):
        return [walk_text(v, fn) for v in value]
    if isinstance(value, dict):
        return fn({k: v if k in NON_TEXT_KEYS else walk_text(v, fn) for k, v in value.items()})
    return value


_TOTAL_WORDS = re.compile(r"(totale|complessiv|importo|residuo|dovut|ammont|somma|saldo)[^.\n]{0,40}$", re.IGNORECASE)


def _stated_as_total(text: str, cents: int) -> bool:
    """Whether the text presents the amount as a total ("importo complessivo di 18.450 €")."""
    probe = re.compile(r"(?<![\d.,])" + whole_pattern(cents))
    return any(_TOTAL_WORDS.search(text[max(0, m.start() - 60): m.start()]) for m in probe.finditer(text))


def document_blocks(document: dict[str, Any] | None) -> list[tuple[int, int, dict[str, Any]]]:
    """(page, block, block) with the 1-based numbers the tools use."""
    if not isinstance(document, dict):
        return []
    out = []
    for p, page in enumerate(document.get("pages") or [], 1):
        for b, block in enumerate((page or {}).get("blocks") or [], 1):
            if isinstance(block, dict):
                out.append((p, b, block))
    return out


def original_block(document: dict[str, Any] | None, calls: list[Call], page: Any, block: Any) -> dict[str, Any] | None:
    """The block a call addresses, as it was in the request - unless earlier calls in this run
    may have shifted the numbering on that page."""
    for call in calls:
        if call.ok and call.name in RENUMBERS_BLOCKS and call.args.get("page") == page:
            return None
        if call.ok and call.name in RENUMBERS_PAGES:
            return None
    return next((b for p, n, b in document_blocks(document) if p == page and n == block), None)


def apply(document: dict[str, Any] | None, calls: list[Call]) -> dict[str, Any] | None:
    """The request's document with this run's applied calls replayed, as the app applied them: by the app's own
    rules (docsim, pinned to the app by the shared tool cases), so the block numbers the critique reports are
    the ones the model's next call will use. Calls the app refused change nothing; every image it added was
    found in the session."""
    sim = DocSim(document if isinstance(document, dict) else None, attachment=lambda name: True)
    for call in calls:
        if call.ok and call.name in MUTATING:
            sim.execute(call.name, call.args or {})
    return sim.doc


def without_ids(value: Any) -> Any:
    """A document, or any part of one, without the ids of its pages and blocks: two documents that hold the same
    content compare equal, whoever numbered them (a replay gives new ids each time)."""
    if isinstance(value, dict):
        return {k: without_ids(v) for k, v in value.items() if k != "id"}
    if isinstance(value, list):
        return [without_ids(v) for v in value]
    return value


_DETAILS = ("title", "subtitle", "client", "author", "status")


def restoring(document: dict[str, Any] | None, calls: list[Call]) -> list[tuple[str, dict[str, Any]]] | None:
    """The app calls that put back the document a run found, after the run's `calls`: each page they changed written
    again whole (update_page, its blocks with their ids) and the details (update_metadata). [] when the calls changed
    nothing the app holds; None when no such calls bring it back exactly - a document created, a file exported, a
    page added or taken away, the theme, the header or the styles changed, a page or block with no id to keep."""
    done = [c for c in calls if c.ok]
    if any(c.name == "create_document" or c.name in EXPORT_TOOLS for c in done):
        return None
    if not any(c.name in MUTATING for c in done):
        return []
    pages = document.get("pages") if isinstance(document, dict) else None
    if not isinstance(pages, list) or not all(isinstance(p, dict) and p.get("id") and all(
            isinstance(b, dict) and b.get("id") for b in p.get("blocks") or []) for p in pages):
        return None
    found, now = apply(document, []), apply(document, calls)
    if found is None or now is None or [p["id"] for p in found["pages"]] != [p["id"] for p in now["pages"]]:
        return None
    if {k: v for k, v in found.items() if k not in ("pages", "metadata")} != {
            k: v for k, v in now.items() if k not in ("pages", "metadata")}:
        return None
    restore: list[tuple[str, dict[str, Any]]] = []
    if found["metadata"] != now["metadata"]:
        restore.append(("update_metadata", {k: v for k, v in found["metadata"].items() if k in _DETAILS}))
    restore += [("update_page", {"page": number, "title": was["title"], "layout": was["layout"],
                                 "blocks": copy.deepcopy(was["blocks"])})
                for number, (was, page) in enumerate(zip(found["pages"], now["pages"], strict=True), 1) if was != page]
    sim = DocSim(now, attachment=lambda name: True)
    if not all(sim.execute(name, args).get("ok") for name, args in restore) or sim.doc != found:
        return None
    return restore


def unchanged_block(document: dict[str, Any] | None, calls: list[Call], args: dict[str, Any]) -> str | None:
    """update_block that would write back exactly what the block already says."""
    page, block, content = args.get("page"), args.get("block"), args.get("content")
    try:
        now = apply(document, calls)
    except ToolError:
        return None
    current = next((b for p, n, b in document_blocks(now) if p == page and n == block), None)
    if not isinstance(current, dict) or not isinstance(content, dict):
        return None
    style = content.get("style")
    if isinstance(style, dict) and set(read_style(style)) != {key for key, value in style.items() if value is not None}:
        return None  # a style field the app cannot read: its refusal names the field, this one would call it applied
    proposed = parse_block(content)
    if {k: v for k, v in current.items() if k != "id"} != {k: v for k, v in proposed.items() if k != "id"}:
        return None
    return refusal(f"il blocco {block} di pagina {page} dice già esattamente questo, non cambierebbe nulla. "
                   f"La modifica è già applicata: non rimandarla. Riscrivi solo i blocchi che devono avere un contenuto "
                   f"nuovo.")


def unchanged_page(document: dict[str, Any] | None, calls: list[Call], args: dict[str, Any]) -> str | None:
    """update_page that would leave the page exactly as it stands. Applied and answered «Aggiornata la pagina 1»,
    the same page came back seventeen times, until the run ran out of steps (task_bench parere_recesso, rfc/115)."""
    try:
        now = apply(document, calls)
    except ToolError:
        return None
    if now is None:
        return None
    sim = DocSim(now, attachment=lambda name: True)
    if not sim.execute("update_page", args).get("ok") or without_ids(sim.doc) != without_ids(now):
        return None
    return refusal(f"la pagina {args.get('page')} è già esattamente così, non cambierebbe nulla. Il testo è già nel "
                   "documento: non rimandarlo. Se il documento è completo, rispondi all'avvocato in chat; se manca una "
                   "parte, aggiungi solo quella.")


def _row_date(row: Any) -> date | None:
    found = dates_in(str(row[0])) if isinstance(row, list) and row else set()
    return next(iter(found)) if len(found) == 1 else None


def _dated_to_placeholder(text: str, known: str, notes: list[str], case_file: CaseFile | None = None) -> str:
    """A date nobody gave becomes [data]; a day that does not exist is not a date to judge."""
    def dated(m: re.Match[str]) -> str:
        d = parse_date(m)
        if d is None or has_date(known, d) or (case_file is not None and case_file.states(d)):
            return m[0]
        notes.append(f"{m[0]} -> [data]")
        return "[data]"
    return DATE.sub(dated, text)


def _identifiers_to_placeholders(text: str, known: str, notes: list[str], case_file: CaseFile | None = None) -> str:
    """An identifier (IBAN, P.IVA, address...) nobody gave becomes its placeholder."""
    for pattern, placeholder in zip(IDENTIFIERS, _PLACEHOLDERS, strict=True):
        def identifier(m: re.Match[str], placeholder: str = placeholder) -> str:
            core = m.group(0).strip()
            if core in known or (case_file is not None and case_file.states(core)):
                return m[0]
            notes.append(f"{core} -> {placeholder}")
            return placeholder
        text = (_ADDRESS_TAIL if placeholder == "[indirizzo]" else pattern).sub(identifier, text)
    return text


def _one_row(table: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """A table whose rows are the cells of one row, one per column (the 9B, 27-11): that row. The app reads a row
    that is not a list as an empty one."""
    columns, rows = table.get("columns"), table.get("rows")
    if not (isinstance(columns, list) and isinstance(rows, list) and rows and len(rows) == len(columns)
            and not any(isinstance(row, list) for row in rows)):
        return table
    if (note := "le celle della tabella scritte come una riga") not in notes:
        notes.append(note)
    return {**table, "rows": [rows]}


def _fixed_table(table: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """A table whose first column is the date: written gg/mm/aaaa like the rest, and in date order."""
    columns, rows = table.get("columns"), table.get("rows")
    if not (isinstance(columns, list) and columns and "data" in str(columns[0]).lower() and isinstance(rows, list)):
        return table
    written = [r for r in rows if isinstance(r, list) and r and isinstance(r[0], str) and terms.numeric(r[0])]
    if written:
        rows = [[terms.numeric(r[0]), *r[1:]] if any(r is w for w in written) else r for r in rows]
        table = {**table, "rows": rows}
        notes.append("date della tabella scritte come gg/mm/aaaa")
    dated = [r for r in rows if _row_date(r)]
    ordered = sorted(dated, key=_row_date) + [r for r in rows if not _row_date(r)]
    if len(dated) >= 2 and ordered != rows:
        notes.append("righe della tabella messe in ordine di data")
        return {**table, "rows": ordered}
    return table


_WRAPPERS = ("block", "content")


def _unwrapped(block: Any, notes: list[str]) -> Any:
    """A block written in the wrapper of another tool's arguments, as the block: insert_block's {"block": {...}} and
    update_block's {"content": {...}}, what the wrapper holds over what stands beside it (Gemma 4, 27-11: a table's
    columns and rows under "content" reached the app as an empty table). No block has a field of either name."""
    while isinstance(block, dict) and (key := next((k for k in _WRAPPERS if isinstance(block.get(k), dict)), None)):
        if (note := f'blocchi della pagina tolti da {{"{key}": ...}}') not in notes:
            notes.append(note)
        block = {**{k: v for k, v in block.items() if k != key}, **block[key]}
    return block


def _fixed_node(value: Any, known: str, notes: list[str], case_file: CaseFile | None = None) -> Any:
    """What fix_call does to one string or one object of the call (children are already fixed). A block stands in a
    page's blocks, in insert_block's block and in update_block's content."""
    if isinstance(value, str):
        return _identifiers_to_placeholders(_dated_to_placeholder(value, known, notes, case_file), known, notes,
                                            case_file)
    if isinstance(value.get("blocks"), list):
        value = {**value, "blocks": [_unwrapped(block, notes) for block in value["blocks"]]}
    value = {**value, **{key: _unwrapped(value[key], notes) for key in _WRAPPERS if isinstance(value.get(key), dict)}}
    return _fixed_table(_one_row(value, notes), notes)


# The two characters «\n» where a line ends or a sentence opens: a line break the model escaped twice.
_ESCAPED_BREAK = re.compile(r"(?<=[.;:!?»)\]])[ \t]*\\n|\\n(?=[A-ZÀ-Ý])")


def _spelled(value: Any, notes: list[str]) -> Any:
    """What a call writes, spelled as Italian writes it: an amount's words in one word (fix13 run_evals crea_diffida:
    «diciotto mila»), an elision joined to its word (fix13 Gemma 4: «all' assemblea»). Each change is noted with the
    words it wrote. A line break escaped twice, written as the two characters «\\n» after a sentence or before one
    (q8 fix12 finanziario-review, Spark-X2.5-4B), is a line break."""
    if not isinstance(value, str):
        return value
    if (broken := _ESCAPED_BREAK.sub("\n", value)) != value:
        if (note := "«\\n» scritto come a capo") not in notes:
            notes.append(note)
        value = broken
    for spell, what, word in ((one_word, "importo in lettere scritto in una parola", r"\w+"),
                              (close_elisions, "elisione scritta unita", r"\w+['’]\w+")):
        written = spell(value)
        if written == value:
            continue
        before = set(re.findall(word, value))
        note = f"{what}: " + ", ".join(f"«{w}»" for w in dict.fromkeys(re.findall(word, written)) if w not in before)
        if note not in notes:
            notes.append(note)
        value = written
    return value


def fix_call(prompt: str, document: dict[str, Any] | None, name: str, args: dict[str, Any],
             today: str = "", evidence: str = "", case_file: CaseFile | None = None
             ) -> tuple[dict[str, Any], list[str]]:
    """Deterministic fixes applied before the app sees a call: a date nobody gave becomes [data],
    and a table whose first column is the date is put in date order. Returns the args and what changed.
    `evidence` is the text of the attachments: what they say was given too, as is what `case_file` states."""
    if name not in WRITES_TEXT:
        return args, []
    known = "\n".join([prompt, evidence, text_of(document), today])
    notes: list[str] = []
    fixed = walk_text(args, lambda value: _fixed_node(value, known, notes, case_file))
    # What a call looks for is the document's text as it stands: only what it writes is spelled.
    return {key: value if key == "find" else walk_text(value, lambda node: _spelled(node, notes))
            for key, value in fixed.items()}, notes


_ANONYMISE = re.compile(f"{ANONYMISE.pattern}|segnaposto", re.IGNORECASE)


def _hides_known_fact(prompt: str, document: dict[str, Any] | None, args: dict[str, Any]) -> str | None:
    """replace_text that turns a date or amount the user gave (or the document already had) into a placeholder."""
    find, replace = str(args.get("find") or ""), str(args.get("replace") or "")
    if "[" not in replace or _ANONYMISE.search(prompt):
        return None
    known = prompt + "\n" + text_of(document)
    lost = [show_date(d) for d in sorted(dates_in(find)) if has_date(known, d) and not has_date(replace, d)]
    lost += [show_amount(a) for a in sorted(amounts_in(find)) if has_amount(known, a) and not has_amount(replace, a)]
    lost += [w for w in dict.fromkeys(re.findall(r"\b[A-ZÀ-Ý][a-zà-ÿ]{3,}\b", find))
             if re.search(rf"\b{w}\b", prompt) and w not in replace]
    if not lost:
        return None
    return refusal(f"{', '.join(lost)} viene dalla richiesta o dal documento, quindi è corretto - "
                   f"lascialo. I segnaposto servono solo per i dati che nessuno ha fornito.")


def _given(prompt: str, evidence: str) -> str:
    """What the user gave: the request, and the attachments' text."""
    return f"{prompt}\n{evidence}" if evidence else prompt


def review_call(prompt: str, document: dict[str, Any] | None, calls: list[Call], name: str,
                args: dict[str, Any], today: str = "", evidence: str = "",
                read: EvidenceSet = EMPTY_EVIDENCE, case_file: CaseFile | None = None,
                unfounded: set[str] | None = None) -> str | None:
    """Tables get no blank rows, rows added to an existing one must come from the request, and a fact
    the user gave (or an attachment holds) is never swapped for a placeholder. The values sent back as made up
    are added to `unfounded`: sent again, the server writes their placeholder (resent_unfounded)."""
    given = _given(prompt, evidence)
    if name == "replace_text":
        return _hides_known_fact(f"{given}\n{read.all_text}", document, args)
    if name in WRITES_TEXT and (unread := _unknown_kind(args) or _unread_block(name, args)):
        return unread
    if name == "add_page" and (blank := _blank_page(prompt, args)):
        return blank
    if name in WRITES_TEXT and (wrong := _wrong_total(args)):
        return wrong
    if name in WRITES_TEXT and (made_up := invented(given, document, [Call(name, args, {"ok": True})], today,
                                                     read, case_file)):
        if unfounded is not None:
            unfounded.update(made_up)
        return refusal(f"{', '.join(made_up)} non ha un riscontro della natura richiesta (fatto del caso o dato "
                       f"normativo). Consulta la fonte pertinente (cerca_fonti, cerca_negli_allegati, "
                       f"leggi_allegato) e attribuisci l'importo alla fonte corretta; "
                       f"altrimenti al suo posto scrivi un segnaposto ([data], [importo], [indirizzo], [P.IVA], [PEC]). "
                       f"Lascia tutto il resto e rimanda la chiamata.")
    content = args if name == "add_table" else args.get("content")
    if name not in ("update_block", "add_table") or not isinstance(content, dict):
        return None
    if name == "update_block" and content.get("type") != "table":
        return None
    if any(isinstance(r, list) and not "".join(map(str, r)).strip() for r in content.get("rows") or []):
        return refusal("la tabella ha una riga vuota. Toglila e rimanda la chiamata.")
    if name == "add_table":
        return None
    old = original_block(document, calls, args.get("page"), args.get("block"))
    if not old or old.get("type") != "table":
        return None
    old_text = text_of(old)
    old_rows = [tuple(map(str, r)) for r in old.get("rows") or [] if isinstance(r, list)]
    new_rows = [tuple(map(str, r)) for r in content.get("rows") or [] if isinstance(r, list)]
    doubled = {r for r in new_rows if new_rows.count(r) > max(1, old_rows.count(r))}
    if doubled:
        return refusal(f"la tabella ha due volte la stessa riga ({' | '.join(next(iter(doubled)))}). "
                       f"Tieni ogni riga una sola volta e rimanda la chiamata.")
    unasked = sorted({d for row in new_rows if row not in old_rows for d in dates_in(" ".join(row))
                      if not has_date(given, d) and not has_date(old_text, d)})
    if not unasked:
        return _now_scheduled(old_rows, new_rows)
    return refusal(f"la tabella ora ha righe datate {', '.join(map(show_date, unasked))}, che l'utente non "
                   f"ha chiesto. Aggiungi solo le righe della richiesta, lascia le altre com'erano e rimanda la chiamata.")


def _blocks_in(value: Any) -> list[Any]:
    """The blocks a call writes, where _fixed_node looks for them: a page's blocks, insert_block's block and
    update_block's content."""
    if isinstance(value, list):
        return [b for v in value for b in _blocks_in(v)]
    if not isinstance(value, dict):
        return []
    own = list(value["blocks"]) if isinstance(value.get("blocks"), list) else []
    own += [value[key] for key in _WRAPPERS if isinstance(value.get(key), dict)]
    return own + [b for v in value.values() for b in _blocks_in(v)]


def _unread(raw: Any) -> str | None:
    """What a block of a call says that the app reads none of (docsim reads a block as the app does): the whole block,
    or a row of its table."""
    written = text_of(raw).strip()
    if not isinstance(raw, dict):
        return written or None
    read = parse_block(raw)
    if written and not text_of(read).strip():
        return written
    if read["type"] != "table" or not isinstance(raw.get("rows"), list):
        return None
    return next((text_of(row).strip() for row, cells in zip(raw["rows"], read["rows"], strict=True)
                 if text_of(row).strip() and not "".join(cells).strip()), None)


def _unread_block(name: str, args: dict[str, Any]) -> str | None:
    """A block, or a row of a table, that the app would read without the text the call wrote in it (27-11: Gemma 4's
    blocks under update_block's content, the 9B's pages written as blocks and rows as one list of strings). The call
    reported done, and the document had empty blocks."""
    blocks = [{**args, "type": "table"}] if name == "add_table" else _blocks_in(args)
    lost = next((text for raw in blocks if (text := _unread(raw))), None)
    if lost is None:
        return None
    return refusal(f"l'app leggerebbe vuoto un blocco («{' '.join(lost.split())[:80]}»): scrivi ogni blocco in una "
                   'delle forme elencate in create_document, ogni riga di tabella come lista di celle ("rows":[["...", '
                   '"..."]]); le pagine vanno in pages, non dentro blocks. Rimanda la chiamata.')


def _unknown_kind(args: dict[str, Any]) -> str | None:
    """A block whose type the app does not know (fix13 Gemma 4: {"type": "paragraph\\",text:"}, the text swallowed
    into the type): the app would read it as an empty paragraph, and the call would report done."""
    kind = next((raw["type"] for raw in _blocks_in(args)
                 if isinstance(raw, dict) and "type" in raw and raw["type"] not in BLOCK_KINDS), None)
    if kind is None:
        return None
    return refusal(f"un blocco ha un tipo che l'app non conosce («{str(kind)[:60]}»). I tipi sono "
                   f"{', '.join(BLOCK_KINDS)}, ognuno nella forma elencata in create_document, con il testo nel suo "
                   f"campo (\"text\", \"items\", \"rows\"). Rimanda la chiamata.")


_BLANK_ASKED = re.compile(r"(?i)\bpagin\w*\s+(?:\w+\s+)?(?:vuot|bianc|in\s+bianco)|\bfogli\w*\s+(?:\w+\s+)?bianc|"
                          r"\bsalt\w*\s+(?:di\s+)?pagina|\binterruzion\w*\s+di\s+pagina")


def _blank_page(prompt: str, args: dict[str, Any]) -> str | None:
    """A page added with no title and no block, which the request does not ask for blank (27-11 run_evals
    carta_intestata: the 9B read «pag. 1 di 3» as three pages and added two empty ones)."""
    page = args.get("page")
    if not isinstance(page, dict) or page.get("blocks") or str(page.get("title") or "").strip() \
            or _BLANK_ASKED.search(prompt):
        return None
    return refusal("questa pagina non ha né titolo né blocchi: aggiungerebbe un foglio bianco che la richiesta non "
                   "chiede. Il numero totale di pagine in un'intestazione o in un piè di pagina è il segnaposto "
                   "{pagine}, non pagine da aggiungere; aggiungi una pagina solo con il suo contenuto.")


def _tables(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [t for v in value for t in _tables(v)]
    if not isinstance(value, dict):
        return []
    own = [value] if isinstance(value.get("columns"), list) and isinstance(value.get("rows"), list) else []
    return own + [t for k, v in value.items() if k != "rows" for t in _tables(v)]


_DEDUCTION = re.compile(r"accont[oi]|pagat|versat|incassat|detrazion|nota di credito|storno|ricevut",
                        re.IGNORECASE)
_CLAUSE_END = re.compile(r"[.;!?|](?=\s|$)")


def _caption_totals(caption: str) -> list[tuple[int, bool]]:
    """The amount each «totale» of a caption names - the first one after it in its clause, not the acconto or the
    residuo that follow - and whether that «totale» names the deductions («Totale acconti: 5.000,00 €»)."""
    named = []
    for m in re.finditer(r"totale", caption, re.IGNORECASE):
        clause = _CLAUSE_END.split(caption[m.start():], maxsplit=1)[0]
        if spans := amount_spans(clause):
            start, _, amount = spans[0]
            named.append((amount, bool(_DEDUCTION.search(clause[:start]))))
    return named


def _wrong_total(args: dict[str, Any]) -> str | None:
    """A table whose TOTAL (row or caption) is not the sum of its amounts. A total row sums the rows above it:
    what follows the last one (the acconto and the saldo of a payment schedule) is none of its addends. A total that
    names the acconti or the payments may state theirs (phase A 28-11 p1-9b diffida_acconto: «Totale fatture: 18.450,00
    € | Totale acconti: 5.000,00 € | Importo residuo: 13.450,00 €» refused four times, the diffida left unchanged)."""
    for table in _tables(args):
        rows = [r for r in table["rows"] if isinstance(r, list) and r]
        marked = [i for i, r in enumerate(rows) if re.search(r"totale", " ".join(map(str, r)), re.IGNORECASE)]
        totals = [rows[i] for i in marked]
        items = [r for i, r in enumerate(rows[:marked[-1]] if marked else rows) if i not in marked]
        width = max((len(r) for r in items), default=0)
        for col in reversed(range(width)):
            values = [amounts_in(str(r[col])) if col < len(r) else set() for r in items]
            if len(items) >= 2 and all(len(v) == 1 for v in values):
                break
        else:
            continue
        minus = [bool(_DEDUCTION.search(" ".join(map(str, r))) or re.search(r"[-−–]\s*€?\s*\d", str(r[col])))
                 for r in items]
        gross = sum(next(iter(v)) for v, m in zip(values, minus) if not m)
        right = gross - sum(next(iter(v)) for v, m in zip(values, minus) if m)
        stated = [(a, bool(_DEDUCTION.search(" ".join(map(str, r)))))
                  for r in totals if col < len(r) for a in amounts_in(str(r[col]))]
        stated += _caption_totals(str(table.get("caption") or ""))
        wrong = next(((a, deduction) for a, deduction in stated
                      if not near_any(a, (right, gross, gross - right) if deduction else (right, gross))), None)
        if wrong:
            total = show_amount(right)
            paid = f" e gli acconti {show_amount(gross - right)}" if wrong[1] and gross != right else ""
            return refusal(f"gli importi della tabella danno {total}{paid}, non {show_amount(wrong[0])}. "
                           f"Scrivi {total} come totale qui e ovunque è indicata la somma dovuta, e rimanda la chiamata.")
    return None


_PENDING = re.compile(r"da fissare|da definire|da calendarizzare|\[data\]", re.IGNORECASE)


def _now_scheduled(old_rows: list[tuple[str, ...]], new_rows: list[tuple[str, ...]]) -> str | None:
    """An old undated row ("udienza ... da fissare") kept next to the new dated row for the same event."""
    words = lambda row: {w.lower() for w in re.findall(r"[A-Za-zÀ-ÿ]{5,}", " ".join(row))}
    added = [r for r in new_rows if r not in old_rows and dates_in(" ".join(r))]
    for row in new_rows:
        if row in old_rows and not dates_in(" ".join(row)) and _PENDING.search(" ".join(row)):
            for new in added:
                if len(words(row) & words(new)) >= 2:
                    return refusal(f"la riga \"{' | '.join(c for c in row if c)}\" è lo stesso evento della "
                                   f"nuova riga del {' '.join(new[:1])}: ora ha una data, quindi sostituisci quella riga invece "
                                   f"di tenerle entrambe, e rimanda la chiamata.")
    return None


_CAPITALS = re.compile(r"^\W*[A-ZÀ-Ù]{4,}")
_WORD = re.compile(r"[a-zà-ù]+|\d+(?:\.\d{3})*(?:,\d+)?", re.IGNORECASE)

_QUOTE_CHARS = 180


def private_sections(prompt: str) -> tuple[str, str]:
    """(notes, public): the facts the request marks as confidential, and the request without anything confidential."""
    notes: list[str] = []
    public: list[str] = []
    state = "public"
    for paragraph in paragraphs(prompt):
        first = paragraph.strip().split("\n", 1)[0]
        head = first.split(":", 1)[0] if ":" in first[:80] else ""
        if head and PRIVATE_HEAD.search(head):
            state = "plan" if PLAN_HEAD.search(head) else "notes"
            paragraph = paragraph.split(":", 1)[1]
        elif (head and _CAPITALS.match(head)) or OPENS_WITH_WORK.match(first):
            state = "public"
        {"notes": notes, "public": public, "plan": []}[state].append(paragraph)
    return "\n\n".join(notes), "\n\n".join(public)


def private_leak(prompt: str, text: str, vocabulary: str = "") -> str | None:
    """An atto goes to the opponent: words that only the confidential notes contain must not reach it.
    A word is matched on its stem - all but the last three letters, at least five - so "pagare a rate" catches
    "pagamento rateale" and "affittato" catches "affitto", but "stabilimento" no longer catches "stabilito".
    `vocabulary` is legal text (the guides, the verified sources): a word found there is the law's, not the
    client's secret."""
    notes, public = private_sections(prompt)
    if not notes:
        return None
    # A public date and a public mention of instalments do not establish the private offer.
    written = terms.instalments(text)
    restricted = terms.instalments(notes).keys() - terms.instalments(public).keys()
    if exposed := [phrase for key, phrase in written.items() if key in restricted]:
        return refusal("La quantità «" + exposed[0] + "» compare nelle note riservate. "
                       "Riformula questo passaggio usando i soli fatti del fascicolo comunicabili al destinatario.")
    known = {w[:n] for w in (x.lower() for x in _WORD.findall(f"{public}\n{vocabulary}")) for n in range(3, len(w) + 1)}
    markers: dict[str, str] = {}
    for word in (x.lower() for x in _WORD.findall(notes)):
        if word in COMMON_WORDS or (word.isalpha() and len(word) < 3) or (word[0].isdigit() and len(word) < 3):
            continue
        key = word[:max(5, len(word) - 3)] if word.isalpha() else word
        if key not in known:
            markers.setdefault(key, word)
    found = dict.fromkeys(w for w in (x.lower() for x in _WORD.findall(text))
                          if (w if w[0].isdigit() else next((w[:n] for n in range(3, len(w) + 1) if w[:n] in markers),
                                                            None)) in markers)
    if not found:
        return None
    shown = ", ".join(f"«{w}»" for w in list(found)[:6])
    comes = "viene" if len(found) == 1 else "vengono"
    pattern = re.compile(r"(?i)\b(?:" + "|".join(re.escape(w) for w in found) + r")\b")
    sentences = [s.strip() for s in re.split(r"(?<=[.;:])\s+|\n+", text) if pattern.search(s)]
    quoted = " ".join(f"«{s[:_QUOTE_CHARS]}{'…' if len(s) > _QUOTE_CHARS else ''}»" for s in sentences[:4])
    return refusal(f"l'atto va alla controparte e al giudice, ma {shown} {comes} dalle note che la richiesta "
                   f"indica come RISERVATE. Le note riservate orientano la strategia: nell'atto non si scrivono, non si "
                   f"richiamano e non si lasciano intuire (nemmeno nelle conclusioni). Togli o riscrivi senza quei fatti questi "
                   f"passaggi: {quoted} Poi rimanda la chiamata; se una parola viene in realtà da un fatto pubblico, lasciala.")


def _missing_facts(prompt: str, document: dict[str, Any] | None, calls: list[Call], request: str = "") -> list[str]:
    """`request` is the user's words alone, without the deadlines the server added: the terms they gave
    ("entro 15 giorni") are asked of the document, the server's "40 giorni" are not. Data pasted into the request
    (a service's JSON result) is given, never asked: its timestamps and identifiers are no facts to write. The
    document is also read as the run leaves it, so a text any tool placed counts; and a date is asked for as the
    request writes it (q8_hard composta: «…il 7 ottobre 2026.» put in a caption, the note asked for «07/10/2026» and
    the 9B rewrote the dictated paragraph to match)."""
    written = f"{text_of(document)}\n{text_of(apply(document, calls))}\n{written_text(calls)}"
    prose = PASTED_DATA.sub(" ", prompt)
    missing = [spelled(prose, d) for d in sorted(dates_in(prose)) if not has_date(written, d)]
    missing += [show_amount(a) for a in sorted(amounts_in(prose)) if not has_amount(written, a)]
    if not _ANONYMISE.search(prompt) and not _RENAME.search(prompt):
        missing += [n for n in dict.fromkeys(m[1].strip() for m in _PERSON.finditer(prose))
                    if n.lower() not in written.lower()]
    request = request or prompt
    if not _RENAME.search(request) and not _CHANGED_TERM.search(request):
        have = terms.durations(written)
        missing += [shown for key, shown in terms.durations(PASTED_DATA.sub(" ", request)).items() if key not in have]
    missing += [f"«{value}»" for value, found in given_verbatim(request) if not found(value, written)]
    return list(dict.fromkeys(missing))


def _contained(value: str, written: str) -> bool:
    return value in written


def _as_quoted(quote: str, written: str) -> bool:
    # In one string (AS_QUOTED): a box titled "Scadenza:" that holds "2026-02-11" is two, not «Scadenza: 2026-02-11».
    return any(collapse(quote) in collapse(line) for line in written.splitlines())


def _as_dictated(value: str, written: str) -> bool:
    # A dictated sentence is written as a sentence of its own; a dictated value (a reference) may go on in a row.
    return (sentence_found if value.endswith(".") else quote_found)(value, written)


def given_verbatim(request: str) -> list[tuple[str, Callable[[str, str], bool]]]:
    """What the request gives for the document to carry as it is, each with how the document is held to it: the
    texts it quotes to write, the fields of its data it names, the facts it dictates, the references it keeps."""
    return [*((quote, _as_quoted) for quote in quoted_to_write(request)),
            *((value, _contained) for value in fields_to_write(request)),
            *((value, _as_dictated) for value in dictated(request)),
            *((code, _contained) for code in codes_to_keep(request))]


# A clause that opens on a writing verb and quotes its words: "Riporta «Scadenza: X» e «Adempimento: Y»",
# "aggiungi la dicitura «Riservata»", an item of a list ("…; 5) aggiungi in fondo il paragrafo «…»": q8_hard
# composta). "La sentenza riporta «...»" and "non scrivere «...»" open on something else.
_QUOTED_TO_WRITE = re.compile(r"(?i)(?:^|[.;:!?\n]\s*|\b(?:e|ed|poi|quindi)\s+)(?:(?:\d{1,2}|[a-z])\)\s*)?"
                              r"(?:riport|trascriv|specific|scriv|inserisc|aggiung|indic|mett|us)[a-z]*\b"
                              r"[^«».;!?\n]{0,60}(«[^«»\n]{1,200}»(?:\s*(?:,|e|ed)\s*«[^«»\n]{1,200}»)*)")


def quoted_to_write(request: str) -> list[str]:
    """The words a request quotes for the document to carry as they are."""
    return [q for m in _QUOTED_TO_WRITE.finditer(request) for q in re.findall(r"«([^«»\n]+)»", m[1])]


# A clause that opens on a removing verb and quotes what goes: "4) elimina il paragrafo «…»", "togli la frase «…»".
# The words between verb and quote are kept to tell what goes from where it goes: "togli la virgola dopo «…»" and
# "elimina dalla frase «…» la parola …" quote a text that stays.
_QUOTED_TO_REMOVE = re.compile(r"(?i)(?:^|[.;:!?\n]\s*|\b(?:e|ed|poi|quindi)\s+)(?:(?:\d{1,2}|[a-z])\)\s*)?"
                               r"(?:elimin|togli|rimuov|cancell)[a-z]*\b([^«».;!?\n]{0,60})«([^«»\n]{1,300})»")
_A_PLACE = re.compile(r"(?i)\b(?:da|dal|dallo|dalla|dai|dagli|dalle|dall|in|nel|nello|nella|nei|negli|nelle|nell|dopo|"
                      r"prima|tra|fra|accanto|vicino|sopra|sotto)\b")
_REMOVED_WORDS = 4


def quoted_to_remove(request: str) -> list[str]:
    """The texts `request` quotes for the document to lose, a sentence or more each: a single word it removes may
    rightly stay elsewhere in the document."""
    return [m[2] for m in _QUOTED_TO_REMOVE.finditer(request)
            if not _A_PLACE.search(m[1]) and len(m[2].split()) >= _REMOVED_WORDS]


def _not_removed(request: str, document: dict[str, Any] | None, calls: list[Call]) -> list[str]:
    """Each text `request` quotes to take out that the document as the run leaves it still holds, with its place -
    in the articles the request places its edit in, when it places it in some (q8_hard ambiente-composta on src27:
    «4) elimina il paragrafo «Nota provvisoria: …»» closed with that paragraph on a page the run added)."""
    if not (quotes := quoted_to_remove(request)):
        return []
    current = apply(document, calls)
    _, inside = articles.confined(request, current)
    held = [(p, b, text_of(block)) for p, b, block in document_blocks(current) if not inside or (p, b) in inside]
    return [f"«{quote}» (pagina {where[0]} blocco {where[1]})" for quote in quotes
            if (where := next(((p, b) for p, b, text in held if quote_found(quote, text)), None))]


# How a quoted text is written: said before the first draft and again by the closing check, in the same words.
AS_QUOTED = "un testo tra «» va scritto così com'è in una sola riga o cella, due punti compresi: non separare etichetta e valore"


def _label(text: Any) -> str:
    """A label as a box title or a cell writes it, with or without its colon: "Scadenza:" is "Scadenza"."""
    return collapse(str(text or "")).removesuffix(":").rstrip()


def parted(quote: str, value: Any) -> str | None:
    """Where a written object holds a quoted «label: value» with the label apart from the value - a box titled with
    the label that holds the value, a table row of the two cells, a metrics item - and what it must hold instead."""
    label, colon, rest = (collapse(part) for part in quote.partition(":"))
    if not (colon and label and rest):
        return None
    if isinstance(value, list):
        return next((found for v in value if (found := parted(quote, v))), None)
    if not isinstance(value, dict):
        return None
    if value.get("type") == "callout" and [_label(value.get("title")), collapse(str(value.get("text") or ""))] == [
            label, rest]:
        return f"il riquadro «{value['title']}» ha per testo «{value['text']}»: il suo testo sia «{quote}»"
    # q8 fix12 credito-obligation_known: Spark-X2.5-4B wrote «Scadenza: 2026-02-11» as the metrics item
    # {"label": "Scadenza", "value": "2026-02-11"}, which the app shows as a figure under its caption.
    if [_label(value.get("label")), collapse(str(value.get("value") or ""))] == [label, rest]:
        return f"la voce «{value['label']}» ha per valore «{value['value']}»: scrivi «{quote}» intero in un paragrafo"
    # A table block, or add_table's arguments: its columns, without a type.
    for row in value.get("rows") or () if value.get("type") == "table" or "columns" in value else ():
        cells = [collapse(str(cell)) for cell in row] if isinstance(row, list) else []
        if any([_label(cells[i]), cells[i + 1]] == [label, rest] for i in range(len(cells) - 1)):
            return f"la riga «{' | '.join(map(str, row))}» divide «{quote}»: scrivilo intero in una cella"
    return next((found for v in value.values() if (found := parted(quote, v))), None)


def verbatim_note(request: str) -> str:
    """What the request gives for the document to carry as it is, named before the first draft: a 9B told only by
    the closing check kept «Scadenza: 2026-02-11» as the table row "Scadenza | 2026-02-11"."""
    given = list(dict.fromkeys(value for value, _ in given_verbatim(request)))
    return f"Testi da riportare: {', '.join(f'«{v}»' for v in given)} - {AS_QUOTED}." if given else ""


def as_given(request: str, name: str, args: dict[str, Any]) -> tuple[dict[str, Any], list[str]]:
    """The call with each passage the request gives word for word (verbatim_texts) written as the request writes it,
    where the call holds the same words spelled otherwise: "all' assemblea" for "all'assemblea" (Gemma 4 12B, q8
    fix12 societario-create), a slip of the pen in a long sentence ("riconsegina", locazioni-extract). From the first
    word to the last: a word cut at either end is another word. The passage keeps the case it opens with, as a
    sentence written inside another does; never the text a replace_text looks for. Returns the args and a note of
    each passage rewritten."""
    given = [value[found[0].start():found[-1].end()] for value in verbatim_texts(request)
             if (found := list(re.finditer(r"[^\W_]+", value)))]
    if name not in WRITES_TEXT or not given:
        return args, []
    return _respelled(given, name, args)


# A request that asks for the spelling corrected: a word changed by a letter or two is then its point.
_RESPELLS = re.compile(r"(?i)\b(?:refus|battitur|ortograf|grammatic|svist|typo)\w*")
# A request that asks for its sources' words as they stand: «come compaiono nel verbale allegato».
_AS_THEY_STAND = re.compile(r"(?i)\bcome\s+(?:compai|figur|(?:è|sono)\s+scritt|si\s+legg)\w*")


def as_held(request: str, document: dict[str, Any] | None, name: str, args: dict[str, Any], sources: str = ""
            ) -> tuple[dict[str, Any], list[str]]:
    """The call with each sentence of the open document, or of the attachments' text `sources`, it writes back with a
    slip of the pen written as the source holds it: correcting the sentence the request gave, Spark-X2.5-4B wrote back
    the document's «L'inventario segnala l'assenza dei gioielli…» as «segnale» (q8 fix12 finanziario-review); asked
    for the verifier's conclusion «come compaiono nel verbale allegato», the 9B wrote the record's «La
    corrispondenenza documenta…» as «corrispondenza» (q8_hard concorrenza-estrazione on src27). The attachments only
    where the request asks for their words as they stand: a scan's misread word is not written into a draft. Eight
    words at least, a word in fifteen (quoted_bounds); not where the request asks for the spelling corrected, nor where
    a word the call wrote instead is the request's. Returns the args and a note of each sentence written back."""
    sources = sources if WORD_FOR_WORD.search(request) or _AS_THEY_STAND.search(request) else ""
    if name not in WRITES_TEXT or not (document or sources) or _RESPELLS.search(request):
        return args, []
    held = [s[found[0].start():found[-1].end()] for s in sentences(f"{text_of(document)}\n{sources}")
            if len(found := list(re.finditer(r"[^\W_]+", s))) >= 8]
    return _respelled(list(dict.fromkeys(held)), name, args, frozenset(words(request)))


# The editor's inline marks (**, *, __, ==): how a passage is formatted, never a slip in its words.
_MARK_RUNS = re.compile(r"\*+|_+|=+")


def _wordwise(written: str, spelled: str) -> str | None:
    """`written` with each word as `spelled` writes it, and what lies between the words - spaces, punctuation, the
    editor's marks - as written; None when the two do not have the same number of words."""
    mine, theirs = (list(re.finditer(r"[^\W_]+", text)) for text in (written, spelled))
    if len(mine) != len(theirs):
        return None
    parts, at = [], 0
    for word, spelling in zip(mine, theirs):
        parts += [written[at:word.start()], spelling[0]]
        at = word.end()
    return "".join([*parts, written[at:]])


def _respelled(passages: list[str], name: str, args: dict[str, Any], keep: frozenset[str] = frozenset()
               ) -> tuple[dict[str, Any], list[str]]:
    """The call with each of `passages` it holds spelled otherwise (quoted_bounds) written as the passage is, unless
    a word the call wrote instead is one of `keep`. The passage keeps the case it opens with, as a sentence written
    inside another does; never the text a replace_text looks for."""
    notes: list[str] = []
    # Each passage's words once: a case file's sentences are checked against every text the call writes.
    worded = [(passage, said, set(said)) for passage in passages for said in [words(passage)]]

    def fixed(text: str) -> str:
        present = set(words(text))
        for passage, said, kinds in worded:
            # A passage the text lacks more words of than quoted_bounds takes slips cannot be in it.
            if len(kinds - present) > max(1, len(said) // 15) or (bounds := quoted_bounds(passage, text)) is None:
                continue
            start, end = bounds
            written = text[start:end]
            ends = [words(written)[0], words(written)[-1]]
            if ends != [said[0], said[-1]] or (set(words(written)) - kinds) & keep:
                continue
            spelled = written[0] + passage[1:] if written[0].lower() == passage[0].lower() else passage
            # Marks the call puts inside the passage format it as the request asks: only its words are respelled
            # (q8_hard appunti: the 9B's «(appunto: …)__== Si richiama…», its closing marks taken for a slip and dropped).
            if _MARK_RUNS.findall(written) != _MARK_RUNS.findall(passage) and (
                    spelled := _wordwise(written, spelled)) is None:
                continue
            if spelled != written:
                notes.append(f"«{written}» -> «{spelled}»")
                text = f"{text[:start]}{spelled}{text[end:]}"
        return text

    if name == "replace_text":
        return {**args, "replace": fixed(str(args.get("replace", "")))}, notes
    return walk_text(args, lambda value: fixed(value) if isinstance(value, str) else value), notes


# A verb that keeps or writes what follows it in the document as it is.
_KEEPS = r"\b(?:conserv|riport|trascriv|mantien|copi|inserisc|indic)[a-z]*\b"
# A field of the data the request carries, named by its own key after such a verb: "conserva integralmente
# text_sha256". Only a key in the data's spelling (snake_case) names one: "riporta lo stato" does not.
_FIELD_TO_WRITE = re.compile(rf"(?i){_KEEPS}[^.;!?\n]{{0,30}}?\b([a-z][a-z0-9]*_[a-z0-9_]+)\b")
_DATA_FIELD = re.compile(r'"([a-z][a-z0-9]*_[a-z0-9_]+)"\s*:\s*"([^"\n]{1,200})"')
# A reference after such a verb, in its own spelling: "Conservare il riferimento PRATICA-706-31". Upper-case letters
# and figures joined by "-" or "/"; "la pratica PRATICA-706-31", without the verb, only names it.
_CODE_TO_KEEP = re.compile(rf"(?i){_KEEPS}[^.;!?\n]{{0,40}}?(?-i:\b([A-Z]+(?:[-/][A-Z0-9]+)+)\b)")


def fields_to_write(request: str) -> list[str]:
    """The values of the request's own data that it names, by their key, for the document to carry as they are."""
    named = {m[1] for m in _FIELD_TO_WRITE.finditer(request)}
    return [value for key, value in _DATA_FIELD.findall(request) if key in named]


def codes_to_keep(request: str) -> list[str]:
    """The references the request's own words ask the document to keep; a code inside pasted data is given."""
    return [m[1] for m in _CODE_TO_KEEP.finditer(PASTED_DATA.sub(" ", request)) if any(c.isdigit() for c in m[1])]


WORD_FOR_WORD = re.compile(r"(?i)\b(?:esattament|esatt[aoei]\b|alla lettera|letteral|testual|parola per parola|"
                           r"integralment|fedelment|trascriv|senza interpretar)\w*")
# "fatto Il ricorso chiede...": a sentence given as the value of a lower-case label in a list of values.
LABELLED = re.compile(r"^[a-zà-ÿ][^A-ZÀ-Ý\n]{0,40}?\s([A-ZÀ-Ý].*)$")
# Data pasted into a request (a service's JSON result): words in it are not the request's instructions.
PASTED_DATA = re.compile(r"\{.*\}", re.DOTALL)
_OPENS_ON_ARTICLE = re.compile(r"(?:Il|Lo|La|L['’]|I|Gli|Le|Un|Una|Uno)\b")


def dictated(request: str) -> list[str]:
    """What a request dictates for the document word for word: the list a word-for-word cue opens with a colon in its
    own sentence - "Riporta esattamente questi fatti: A. B.", "Trascrivi senza interpretare: riferimento X; fatto A."
    - each sentence that opens on an article and each labelled value. Items joined by ";" belong to the list; after
    it, a sentence that opens otherwise ("Conservare il riferimento", "Non aggiungere norme") is the request again."""
    prose = PASTED_DATA.sub(" ", request)
    found = []
    for cue in WORD_FOR_WORD.finditer(prose):
        head, colon, tail = prose[cue.end():].partition(":")
        if not colon or "«" in head or len(sentences(head)) > 1:
            continue
        listed = True
        for item in sentences(tail):
            value = labelled[1] if (labelled := LABELLED.match(item)) else item
            if not (listed or _OPENS_ON_ARTICLE.match(value)):
                break
            if labelled or _OPENS_ON_ARTICLE.match(value):
                # The ";" that joins the list is not the value's; the ".." of a sentence closing a value is one ".".
                found.append(re.sub(r"[.;]{2,}$", ".", value.removesuffix(";")))
            listed = item.endswith(";")
    return [value for value in dict.fromkeys(found) if len(words(value)) >= 2]


_NAMING = re.compile(r"\d{1,3}(?:\.\d{3})+|\d{3,}|[^\W\d_]{4,}(?!['’])")


def naming(text: str) -> set[str]:
    """The words of a text that name something: figures, and words of four letters or more that are no stopword."""
    return {token.replace(".", "") for token in _NAMING.findall(text.lower())} - ITALIAN_STOPWORDS


_GUILLEMETS = re.compile(r"«([^»]+)»")


def _asked_verbatim(request: str) -> list[str]:
    """The sentences a request gives to be written as they are, from its first word-for-word cue ("esattamente",
    "trascrivi"...) outside pasted data: whole, after a colon, inside «», as an item of a list after a colon
    ("riferimento X; fatto Il ricorso chiede...") or the value of its label. A sentence that quotes «» asks for its
    quotes, not for itself; one that holds a cue says how to write ("conserva integralmente text_sha256") and gives
    only what follows its colon."""
    prose = PASTED_DATA.sub(" ", request)
    if (cue := WORD_FOR_WORD.search(prose)) is None:
        return []
    found = []
    for s, quoted in [*((s, False) for s in sentences(prose[cue.start():]) if "«" not in s),
                      *((q, True) for m in _GUILLEMETS.finditer(prose) for q in sentences(m[1]))]:
        head, colon, after = s.rpartition(":")
        says_how = not quoted and WORD_FOR_WORD.search(head if colon else s)
        given = [after, *after.split(";")] if colon or not says_how else []
        for part in given if says_how else [s, *given]:
            part = part.strip()
            found += [part, *(m[1] for m in [LABELLED.match(part)] if m)]
    return [re.sub(r"\.{2,}$", ".", p) for p in found]


def verbatim_texts(request: str) -> list[str]:
    """Every text of five naming words or more the request gives word for word: what it gives the document to carry
    (given_verbatim) and each sentence from its word-for-word cue on (_asked_verbatim). The one list both hold a call
    to: as_given writes a slip of the pen in one as the request does, drifted refuses a sentence that only nearly copies
    one - read apart, a sentence given by «...» under "usando esattamente questa formulazione" was refused twice for
    «corrispondenza» and let through the third time, never respelled (q8 fix13 concorrenza-review, Gemma 4 12B).
    Broader than given_verbatim, which the document must carry: a sentence after the cue may be an instruction, which
    a call need not write but must not write nearly. Fewer words may be another sentence on them («Stato: unknown» in
    'uno stato "unknown"', the 9B)."""
    found = [*(value for value, _ in given_verbatim(request)), *_asked_verbatim(request)]
    return [text for text in dict.fromkeys(found) if len(naming(text)) >= 5]


_CHANGED_TERM = re.compile(r"\b(?:riduc|ridur|ridott|accorci|allung|aument|prolung|proroga|anzich|modific)\w*"
                           r"|\bda\s+\w+\s+a\s+\w+\s+(?:giorn|mes|ann)", re.IGNORECASE)
DROPS_NORMS = re.compile(r"\b(?:togli|elimin|rimuov|cancell|sostitu|espung|non\s+(?:citar|richiam|menzion)|"
                         r"senza\s+(?:citar|richiam)|errat|sbagliat|inesatt|non\s+(?:c'entra|pertinent|applicabil)|"
                         r"sproposit|impropri|al\s+posto|invece|anzich)\w*", re.IGNORECASE)


_PERSON = re.compile(r"(?:\b(?:Avv|Dott|Dott\.ssa|Ing|Geom|Prof|Sig|Sig\.ra|Notaio)\.?|\bcliente)\s+"
                     r"((?:[A-ZÀ-Ý][a-zà-ÿ']+ ?){2,3})")
_RENAME = re.compile(r"sostituisci|cambia|rinomina|al posto d|invece d|correggi il nome", re.IGNORECASE)


_FIGURE = re.compile(r"(?<![\d.,/])(\d{1,3}(?:\.\d{3})+(?:,\d{2})?|\d+,\d{2})(?![\d/])")


def _operands(text: str) -> dict[int, int]:
    """Amounts summed or subtracted into a result: {1845000: 2155000} for "18.450 € + 3.100 € = 21.550 €"."""
    found: dict[int, int] = {}
    for m in re.finditer(r"=", text):
        right = _FIGURE.search(text, m.end(), m.end() + 40)
        if not right:
            continue
        total = next(iter(amounts_in(right[0] + " €")))
        left = text[max(0, m.start() - 160): m.start()]
        if not re.search(r"[+−-]", left):
            continue
        for operand in _FIGURE.findall(left):
            amount = next(iter(amounts_in(operand + " €")))
            if amount != total:
                found[amount] = total
    return found


def stale_figures(document: dict[str, Any] | None, calls: list[Call], given: str = ""
                  ) -> list[tuple[int, int, str]]:
    """A figure an update_block took out of a block but that other untouched blocks still state: the page and block
    that still state it, with what to tell the model."""
    touched = {(c.args.get("page"), c.args.get("block")) for c in calls if c.ok and c.name == "update_block"}
    rewritten_pages = {c.args.get("page") for c in calls if c.ok and c.name == "update_page"}
    replaced = "\n".join(str(c.args.get("find", "")) for c in calls if c.ok and c.name == "replace_text")
    stale = []
    for i, call in enumerate(calls):
        if not call.ok or call.name != "update_block":
            continue
        old = original_block(document, calls[:i], call.args.get("page"), call.args.get("block"))
        if old is None:
            continue
        new_text = text_of(call.args.get("content"))
        superseded: dict[int, int | None] = {a: None for a in amounts_in(text_of(old)) if not has_amount(new_text, a)}
        superseded.update(_operands(new_text))
        for amount, total in sorted(superseded.items()):
            if has_amount(replaced, amount):
                continue
            for p, b, block in document_blocks(document):
                if (p, b) in touched or p in rewritten_pages or not has_amount(text_of(block), amount):
                    continue
                if total and (has_amount(text_of(block), total) or not _stated_as_total(text_of(block), amount)):
                    continue
                stale.append((p, b, f"{show_amount(amount)} (cambiato a pagina {call.args.get('page')} blocco "
                                    f"{call.args.get('block')}) è ancora scritto a pagina {p} blocco {b}"))
    before = amounts_in(text_of(document))
    for call in calls:
        if not call.ok or call.name not in ("insert_block", "add_table"):
            continue
        new_text = text_of(call.args)
        stated = amounts_in(new_text)
        for new in sorted(a for a in stated if a not in before and not has_amount(given, a)):
            for total in sorted(before):
                if not any(near_any(total - m, (new,)) or near_any(total + m, (new,)) for m in stated - {new}):
                    continue
                for p, b, block in document_blocks(document):
                    if block.get("type") == "table" or (p, b) in touched or p in rewritten_pages \
                            or not has_amount(text_of(block), total) \
                            or has_amount(replaced, total) or not _stated_as_total(text_of(block), total):
                        continue
                    stale.append((p, b, f"{show_amount(total)} (ora {show_amount(new)}) è ancora chiesto a "
                                        f"pagina {p} blocco {b}"))
    return list(dict.fromkeys(stale))


_LEFT = re.compile(r'"([^"]+)" ×\d+')
_LEFT_MARK = re.compile(r"(?:Ancora nel documento|Still in the document):")


def _reported_left(call: Call) -> list[str]:
    """The forms a replace_text result reports as still in the document after it."""
    summary = str(call.result.get("summary", ""))
    mark = _LEFT_MARK.search(summary) if call.name == "replace_text" else None
    return [] if mark is None else _LEFT.findall(summary[mark.end():])


def _kept(forms: list[str], calls: list[Call], request: str, document: dict[str, Any] | None) -> list[str]:
    """The `forms` the run leaves only outside the articles `request` confines its edit to: the copies it keeps."""
    current = apply(document, calls) if forms and request else None
    where, inside = articles.confined(request, current) if current else ([], set())
    if not where:
        return []
    return [form for form in forms if not any(form in text_of(block) and (p, b) in inside
                                              for p, b, block in document_blocks(current))]


def _leftover_names(calls: list[Call], request: str = "", document: dict[str, Any] | None = None) -> list[str]:
    """Forms a replace_text result reported as still present and no later call replaced, but for the copies `request`
    keeps (see `_kept`)."""
    left: list[str] = []
    for i, call in enumerate(calls):
        for form in _reported_left(call):
            later = [c for c in calls[i + 1:] if c.ok and c.name == "replace_text" and form in str(c.args.get("find"))]
            if not later and form not in left:
                left.append(form)
    kept = _kept(left, calls, request, document)
    return [form for form in left if form not in kept]


def kept_copies(calls: list[Call], request: str, document: dict[str, Any] | None) -> str:
    """For the last call, a replace_text whose result reports a text still in the document only where `request` keeps
    it, the note that it stays: the result's «sostituisci anche questo» sent the 9B after the art. 18 copy the request
    keeps, refused each time until its steps ran out (q8_hard famiglia-articolo, the edit itself made)."""
    if not calls or not (kept := _kept(_reported_left(calls[-1]), calls, request, document)):
        return ""
    return ("La richiesta lascia com'è il testo fuori dagli articoli in cui chiede la modifica: "
            + ", ".join(f'"{form}"' for form in kept) + " resta dov'è, non sostituirlo.")


def _still_contains(left: list[str]) -> str:
    return ("il documento contiene ancora " + ", ".join(f'"{f}"' for f in left)
            + " (replace_text senza page, se è lo stesso nome)")


def replaced_before(calls: list[Call], name: str, args: dict[str, Any], result: dict[str, Any], request: str = "",
                    document: dict[str, Any] | None = None) -> str:
    """A replace_text that found nothing because an earlier call of this run already replaced all of that text,
    answered with that call and with what the replacements left (the copies `request` keeps aside): sent again, the
    same replacement only spends the steps the rest of the work needs."""
    find = args.get("find")
    if name != "replace_text" or result.get("ok") or not find:
        return ""
    done = next((c for c in reversed(calls) if c.ok and c.name == "replace_text" and c.args.get("find") == find), None)
    if done is None or find in _reported_left(done):
        return ""
    left = _leftover_names(calls, request, document)
    return (f'"{find}" è già sostituito con "{done.args.get("replace", "")}" da una tua modifica precedente: non '
            f"ripeterla" + (f"; {_still_contains(left)}." if left else "."))


_PLACEHOLDERS = ("[indirizzo]", "[P.IVA]", "[codice fiscale]", "[IBAN]", "[PEC]", "[telefono]")
_ADDRESS_TAIL = re.compile(IDENTIFIERS[0].pattern + r"(?:\s*[-–,]?\s*\d{5}\s+[A-ZÀ-Ý][\w' ]{1,30}?(?:\s*\([A-Z]{2}\))?(?=[\s,.;]|$))?")


def _version_starts(sentence: str) -> set[int]:
    """Where the dates of a norm's version begin: provenance holds each to the version the server verified."""
    try:
        return {start for start, _, _ in version_dates(sentence)}
    except ValueError:
        return set()


def invented(prompt: str, document: dict[str, Any] | None, calls: list[Call], today: str,
             read: EvidenceSet = EMPTY_EVIDENCE, case_file: CaseFile | None = None) -> list[str]:
    """Dates, amounts and identifiers the agent wrote that nobody gave it. A date must have been given as it is:
    unlike the analysis card, which may reason on a deadline counted from a given date, a document states only
    the dates of the case and those the server computed (TERMINI CALCOLATI, part of the request; the days block
    among the sources, terms.counted_dates).
    A legal figure is allowed only in a legal claim; it cannot justify an amount attributed to this case. A case
    figure stays the case's in a sentence that also cites the law, and the whole case file answers for one the run's
    passages do not hold (is_given)."""
    written = written_text(calls)
    sources = read
    case = "\n".join([prompt, text_of(document), today, sources.case_text])
    case_amounts = derivable(figures_in("\n".join([prompt, text_of(document), today]))) | figures_in(
        sources.case_text)
    legal = sources.legal_text
    case_dates, legal_dates, legal_amounts = dates_in(case), dates_in(legal), amounts_in(legal)
    case_dates = case_dates | terms.counted_dates(legal)
    found: list[str] = []
    for sentence in claim_sentences(written):
        default = classify_claim(sentence)
        versions = _version_starts(sentence)
        for match in DATE.finditer(sentence):
            if match.start() in versions:
                continue
            day = parse_date(match)
            legal_value = value_origin(sentence, match.start(), default) == Origin.LEGAL_AUTHORITY
            if day is not None and not is_given(day, legal_value, case_dates, legal_dates, case_file):
                found.append(show_date(day))
        for start, _, amount in amount_spans(sentence):
            legal_value = value_origin(sentence, start, default) == Origin.LEGAL_AUTHORITY
            if not is_given(amount, legal_value, case_amounts, legal_amounts, case_file):
                found.append(show_amount(amount))
        for pattern in IDENTIFIERS:
            found += [m[0].strip() for m in pattern.finditer(sentence) if m[0].strip() not in case
                      and not (case_file is not None and case_file.states(m[0].strip()))]
    found = list(dict.fromkeys(found))
    return found


# A block the request asks for by its kind, and how to write it: its name, then the instruction.
_ASKED_KINDS = {"table": (re.compile(r"(?i)\buna\s+tabella\b"), "una tabella",
                          "metti questi dati in una tabella (un blocco table con le colonne chieste)"),
                "callout": (re.compile(r"(?i)\bun\s+(?:callout|riquadro|box)\b"), "un riquadro",
                            "scrivi quel contenuto in un riquadro (un blocco callout)")}
_DECLINED = re.compile(r"(?i)\b(?:senza|non|niente)\b[^.;:]{0,20}$")


def asked_kinds(request: str) -> list[str]:
    """The kinds of block the request asks for as new ones: "con una tabella di due colonne", "metti le fatture in
    una tabella", "aggiungi in fondo alle conclusioni un callout con i tre punti chiave"; not the one already there
    ("alla tabella", "il riquadro") nor one it declines ("senza una tabella")."""
    return [kind for kind, (asked, _, _) in _ASKED_KINDS.items()
            if any(not _DECLINED.search(request[max(0, m.start() - 30):m.start()]) for m in asked.finditer(request))]


def _has_kind(value: Any, kind: str) -> bool:
    if isinstance(value, list):
        return any(_has_kind(v, kind) for v in value)
    if isinstance(value, dict):
        return value.get("type") == kind or any(_has_kind(v, kind) for v in value.values())
    return False


def finish_note(prompt: str, document: dict[str, Any] | None, calls: list[Call], today: str = "",
                asked: str | None = None, evidence: str = "", request: str = "",
                norms: Sequence[str] = (), read: EvidenceSet = EMPTY_EVIDENCE,
                case_file: CaseFile | None = None, lean: bool = False) -> str | None:
    """What the agent left undone, as one instruction - or None when the work is complete. `lean` (rfc/063) keeps
    what holds whatever was asked - no made-up data, no old figure left beside the new one - and leaves to the model
    what reading the request decides: its facts, kinds, norms, names and removals.

    `asked` is the part of the request that asks for the work, when it differs from the whole request: in a
    litigation request the case file and the client's confidential notes are context, and demanding that each of
    their dates and figures reach the atto would push confidential facts into a document served on the opponent.
    `evidence` is the text of the attachments: a fact from there is given (never demanded in the document, as
    the attachments hold far more than any one atto uses). `request` is the user's words without the server's
    deadlines, `norms` the norms they cited that the document does not (the caller holds the library) and `read`
    what the model read in the sources (see `invented`)."""
    if not writes(calls):
        return None
    problems = []
    given = _given(prompt, evidence)
    wanted = (request if asked is None else asked) or prompt
    if made_up := invented(given, document, calls, today, read, case_file):
        problems.append("questi dati non sono nella richiesta, negli allegati né nel documento, quindi non vanno inventati: "
                        + ", ".join(made_up) + " - sostituisci solo questi con un segnaposto come [data], [importo], "
                        "[indirizzo], [P.IVA], [PEC], salvo che siano un calcolo corretto; lascia ogni data, importo "
                        "e nome dato dall'utente esattamente com'è")
    if stale := stale_figures(document, calls, given):
        problems.append("una cifra vecchia è ancora scritta altrove: " + "; ".join(note for _, _, note in stale))
    if not lean:
        problems += _unanswered(prompt, document, calls, asked, request, wanted, norms)
    if not problems:
        return None
    return ("CONTROLLO PRIMA DI CHIUDERE - " + "; ".join(problems)
            + ". Correggi ora con gli strumenti, poi rispondi con un breve riepilogo in italiano.")


def _unanswered(prompt: str, document: dict[str, Any] | None, calls: list[Call], asked: str | None, request: str,
                wanted: str, norms: Sequence[str]) -> list[str]:
    """What the request asks that the run left out (finish_note), read from the request's own words."""
    problems = []
    if missing := _missing_facts(prompt if asked is None else asked, document, calls,
                                 request if asked is None else asked):
        quoted = any(item.startswith("«") for item in missing)
        apart = [found for item in missing if item.startswith("«")
                 and (found := parted(item[1:-1], [c.args for c in writes(calls)]))]
        problems.append("questi dati della richiesta non sono ancora nel documento: " + ", ".join(missing)
                        + " - scrivi ciascuno nella frase o nella tabella a cui appartiene"
                        + (f" ({AS_QUOTED})" if quoted else "") + (": " + "; ".join(apart) if apart else ""))
    # Held to the document as the run leaves it: a later call can take the asked block away (run_evals
    # parere_stato_revisione, phase A 28-11: the callout written, then rewritten as a paragraph by the repair).
    left = apply(document, calls)
    for kind in asked_kinds(wanted):
        if not _has_kind(left, kind):
            _, name, how = _ASKED_KINDS[kind]
            problems.append(f"la richiesta chiede {name} e il documento non ne ha: {how}")
    if norms:
        problems.append("queste norme citate nella richiesta non sono nel documento: " + ", ".join(norms)
                        + " - citale dove si applicano, con il loro contenuto dalle FONTI VERIFICATE")
    if left := _leftover_names(calls, wanted, document):
        problems.append(f"dopo le tue sostituzioni {_still_contains(left)}")
    if kept := _not_removed(wanted, document, calls):
        problems.append("la richiesta chiede di eliminare " + ", ".join(kept) + ", che è ancora nel documento: togli il "
                        "blocco con remove_block, o il solo passo con replace_text se il blocco dice anche altro")
    return problems


def resent_unfounded(prompt: str, document: dict[str, Any] | None, name: str, args: dict[str, Any], today: str,
                     evidence: str, read: EvidenceSet, case_file: CaseFile | None,
                     unfounded: set[str]) -> tuple[dict[str, Any], list[str]]:
    """A date or an amount the facts check already sent back (`unfounded`), sent again as it was: the server writes
    the placeholder its refusal asked for ([data], [importo]) instead of asking for one more rewrite of the whole
    document. A check the model cannot satisfy never blocks the work, and the made-up value never reaches it
    (rfc/044). The same rule as review_call; never the text a replace_text looks for. Returns the args and a note
    of each value replaced."""
    again = set(invented(_given(prompt, evidence), document, [Call(name, args, {"ok": True})], today, read,
                         case_file)) & unfounded
    if not again:
        return args, []
    notes: list[str] = []

    def fixed(text: str) -> str:
        spans = [(start, end, "[importo]") for start, end, amount in amount_spans(text)
                 if show_amount(amount) in again]
        spans += [(m.start(), m.end(), "[data]") for m in DATE.finditer(text)
                  if (day := parse_date(m)) is not None and show_date(day) in again]
        out, last = [], 0
        for start, end, placeholder in sorted(spans):
            if start < last:
                continue
            out += [text[last:start], placeholder]
            notes.append(f"{text[start:end].strip()} non trovato nel fascicolo, già segnalato: scritto {placeholder}")
            last = end
        return "".join([*out, text[last:]])

    if name == "replace_text":
        return {**args, "replace": fixed(str(args.get("replace", "")))}, notes
    return walk_text(args, lambda value: fixed(value) if isinstance(value, str) else value), notes
