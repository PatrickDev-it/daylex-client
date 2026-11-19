"""Deterministic checks around the model: on a proposed call before the app applies it, and
on the finished work before the agent answers.

A 14B model forgets what a paralegal would not: a date the user dictated, the old total still
written in the closing paragraph, the surname left on the cover after an anonymisation. These
checks find such gaps from three things the server already holds - the request, the document
the app sent and the calls of this run - without an extra model call, and hand the model one
precise instruction. A run gets at most one finishing nudge, so a check can never loop.
"""

from __future__ import annotations

import re
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Any

from ..casefile.provenance import CaseFile, claim_sentences, classify_claim, is_given, value_origin
from ..docsim import DocSim, ToolError, parse_block
from ..kit.amounts import amount_spans, amounts_in, derivable, has_amount, near_any, show_amount, whole_pattern
from ..kit.dates import DATE, dates_in, has_date, parse_date, show_date
from ..kit.evidence import EMPTY_EVIDENCE, EvidenceSet, Origin
from ..kit.identifiers import IDENTIFIERS
from ..kit.lexicon import COMMON_WORDS, PLAN_HEAD, PRIVATE_HEAD
from ..kit.rules import refusal
from ..kit.textmatch import paragraphs
from ..legal import terms
from ..tools import MUTATING, RENUMBERS_BLOCKS, RENUMBERS_PAGES, WRITES_TEXT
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


# -- text helpers -------------------------------------------------------------------------

# The keys of a block that are not its text: an id, the block's kind, its look, an image's bytes.
NON_TEXT_KEYS = frozenset({"id", "type", "layout", "accent", "data"})


def text_of(value: Any) -> str:
    """Every string in a block, page, document or argument object."""
    if isinstance(value, str):
        return value
    if isinstance(value, list):
        return "\n".join(text_of(v) for v in value)
    if isinstance(value, dict):
        return "\n".join(text_of(v) for k, v in value.items() if k not in NON_TEXT_KEYS)
    return ""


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


def unchanged_block(document: dict[str, Any] | None, calls: list[Call], args: dict[str, Any]) -> str | None:
    """update_block that would write back exactly what the block already says."""
    page, block, content = args.get("page"), args.get("block"), args.get("content")
    sim = DocSim(document if isinstance(document, dict) else None, attachment=lambda name: True)
    try:
        for call in calls:
            if call.ok and call.name in MUTATING:
                sim.execute(call.name, call.args)
    except ToolError:
        return None  # if the replay diverges, never refuse a real edit
    current = next((b for p, n, b in document_blocks(sim.doc) if p == page and n == block), None)
    if not isinstance(current, dict) or not isinstance(content, dict):
        return None
    proposed = parse_block(content)
    if {k: v for k, v in current.items() if k != "id"} != {k: v for k, v in proposed.items() if k != "id"}:
        return None
    return refusal(f"il blocco {block} di pagina {page} dice già esattamente questo, non cambierebbe nulla. "
                   f"La modifica è già applicata: non rimandarla. Riscrivi solo i blocchi che devono avere un contenuto "
                   f"nuovo.")


# -- before the app applies a call ----------------------------------------------------------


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


def _fixed_table(table: dict[str, Any], notes: list[str]) -> dict[str, Any]:
    """A table whose first column is the date: written gg/mm/aaaa like the rest, and in date order."""
    columns, rows = table.get("columns"), table.get("rows")
    if not (isinstance(columns, list) and columns and "data" in str(columns[0]).lower() and isinstance(rows, list)):
        return table
    # "3 settembre 2026" in a date column: gg/mm/aaaa like the rest, and sortable.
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


def _fixed_node(value: Any, known: str, notes: list[str], case_file: CaseFile | None = None) -> Any:
    """What fix_call does to one string or one object of the call (children are already fixed)."""
    if isinstance(value, str):
        return _identifiers_to_placeholders(_dated_to_placeholder(value, known, notes, case_file), known, notes,
                                            case_file)
    # {"block": {...}} in a page's block list: the insert_block shape, which the app reads as empty.
    if set(value) == {"block"} and isinstance(value["block"], dict) and "type" in value["block"]:
        if (note := 'blocchi della pagina tolti da {"block": ...}') not in notes:
            notes.append(note)
        return value["block"]
    return _fixed_table(value, notes)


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
    # Names and figures are replaced everywhere unless the user named a page.
    if name == "replace_text" and "page" in args and not re.search(r"\bpagin|\bpage\b", prompt, re.IGNORECASE):
        args = {k: v for k, v in args.items() if k != "page"}
        notes.append("page omesso, così vale per tutto il documento")
    return walk_text(args, lambda value: _fixed_node(value, known, notes, case_file)), notes


# A request to anonymise, or one that names the placeholders: a "[...]" may then replace a name.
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
    if name in WRITES_TEXT and (wrong := _wrong_total(args)):
        return wrong
    # Stopped before it lands: fixing an invented detail afterwards costs a rewrite of every block.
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
    # A row's date counts as given when the request or an attachment has it, as everywhere else.
    unasked = sorted({d for row in new_rows if row not in old_rows for d in dates_in(" ".join(row))
                      if not has_date(given, d) and not has_date(old_text, d)})
    if not unasked:
        return _now_scheduled(old_rows, new_rows)
    return refusal(f"la tabella ora ha righe datate {', '.join(map(show_date, unasked))}, che l'utente non "
                   f"ha chiesto. Aggiungi solo le righe della richiesta, lascia le altre com'erano e rimanda la chiamata.")


def _tables(value: Any) -> list[dict[str, Any]]:
    if isinstance(value, list):
        return [t for v in value for t in _tables(v)]
    if not isinstance(value, dict):
        return []
    own = [value] if isinstance(value.get("columns"), list) and isinstance(value.get("rows"), list) else []
    return own + [t for k, v in value.items() if k != "rows" for t in _tables(v)]


_DEDUCTION = re.compile(r"acconto|pagat|versat|incassat|detrazion|nota di credito|storno|ricevut",
                        re.IGNORECASE)


def _wrong_total(args: dict[str, Any]) -> str | None:
    """A table whose TOTAL (row or caption) is not the sum of its amounts."""
    for table in _tables(args):
        rows = [r for r in table["rows"] if isinstance(r, list) and r]
        totals = [r for r in rows if re.search(r"totale", " ".join(map(str, r)), re.IGNORECASE)]
        items = [r for r in rows if r not in totals]
        width = max((len(r) for r in items), default=0)
        for col in reversed(range(width)):
            values = [amounts_in(str(r[col])) if col < len(r) else set() for r in items]
            if len(items) >= 2 and all(len(v) == 1 for v in values):
                break
        else:
            continue
        # A payment on account, a credit note or a negative figure is taken off, not added.
        minus = [bool(_DEDUCTION.search(" ".join(map(str, r))) or re.search(r"[-−–]\s*€?\s*\d", str(r[col])))
                 for r in items]
        gross = sum(next(iter(v)) for v, m in zip(values, minus) if not m)
        right = gross - sum(next(iter(v)) for v, m in zip(values, minus) if m)
        stated = [a for r in totals if col < len(r) for a in amounts_in(str(r[col]))]
        caption = str(table.get("caption") or "")
        if re.search(r"totale", caption, re.IGNORECASE):
            stated += list(amounts_in(caption))
        wrong = [a for a in stated if not near_any(a, (right, gross))]
        if wrong:
            total = show_amount(right)
            return refusal(f"gli importi della tabella danno {total}, non {show_amount(wrong[0])}. "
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


# -- what the lawyer marked as confidential ---------------------------------------------------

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
            paragraph = paragraph.split(":", 1)[1]  # "(solo per lo studio)" is not a fact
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
    # The sentences themselves: a 14B model told only the words tends to keep the sentence and swap a synonym.
    pattern = re.compile(r"(?i)\b(?:" + "|".join(re.escape(w) for w in found) + r")\b")
    sentences = [s.strip() for s in re.split(r"(?<=[.;:])\s+|\n+", text) if pattern.search(s)]
    quoted = " ".join(f"«{s[:_QUOTE_CHARS]}{'…' if len(s) > _QUOTE_CHARS else ''}»" for s in sentences[:4])
    return refusal(f"l'atto va alla controparte e al giudice, ma {shown} {comes} dalle note che la richiesta "
                   f"indica come RISERVATE. Le note riservate orientano la strategia: nell'atto non si scrivono, non si "
                   f"richiamano e non si lasciano intuire (nemmeno nelle conclusioni). Togli o riscrivi senza quei fatti questi "
                   f"passaggi: {quoted} Poi rimanda la chiamata; se una parola viene in realtà da un fatto pubblico, lasciala.")


# -- before the agent answers -----------------------------------------------------------------


def _missing_facts(prompt: str, document: dict[str, Any] | None, calls: list[Call], request: str = "") -> list[str]:
    """`request` is the lawyer's words alone, without the deadlines the server added: the terms they gave
    ("entro 15 giorni") are asked of the document, the server's "40 giorni" are not."""
    written = f"{text_of(document)}\n{written_text(calls)}"
    missing = [show_date(d) for d in sorted(dates_in(prompt)) if not has_date(written, d)]
    missing += [show_amount(a) for a in sorted(amounts_in(prompt)) if not has_amount(written, a)]
    if not _ANONYMISE.search(prompt) and not _RENAME.search(prompt):
        missing += [n for n in dict.fromkeys(m[1].strip() for m in _PERSON.finditer(prompt))
                    if n.lower() not in written.lower()]
    request = request or prompt
    if not _RENAME.search(request) and not _CHANGED_TERM.search(request):
        have = terms.durations(written)
        missing += [shown for key, shown in terms.durations(request).items() if key not in have]
    return missing


# "Riduci il termine a 10 giorni", "da 15 a 10 giorni": the old term is meant to go.
_CHANGED_TERM = re.compile(r"\b(?:riduc|ridur|ridott|accorci|allung|aument|prolung|proroga|anzich|modific)\w*"
                           r"|\bda\s+\w+\s+a\s+\w+\s+(?:giorn|mes|ann)", re.IGNORECASE)
# "Togli il riferimento all'art. 2043", "l'art. 1453 è sbagliato": a norm the lawyer names to take it out.
DROPS_NORMS = re.compile(r"\b(?:togli|elimin|rimuov|cancell|sostitu|espung|non\s+(?:citar|richiam|menzion)|"
                         r"senza\s+(?:citar|richiam)|errat|sbagliat|inesatt|non\s+(?:c'entra|pertinent|applicabil)|"
                         r"sproposit|impropri|al\s+posto|invece|anzich)\w*", re.IGNORECASE)


# People the user names with a title or as the client: "Avv. Giulia Bianchi", "cliente Mario Rossi".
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


def _stale_figures(document: dict[str, Any] | None, calls: list[Call], given: str = "") -> list[str]:
    """A figure an update_block took out of a block but that other untouched blocks still state."""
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
        # Figures taken out of the block, and old figures now only an operand of the new total
        # ("18.450,00 € + 3.100,00 € = 21.550,00 €"): elsewhere they are stale.
        superseded: dict[int, int | None] = {a: None for a in amounts_in(text_of(old)) if not has_amount(new_text, a)}
        superseded.update(_operands(new_text))
        for amount, total in sorted(superseded.items()):
            if has_amount(replaced, amount):
                continue
            for p, b, block in document_blocks(document):
                if (p, b) in touched or p in rewritten_pages or not has_amount(text_of(block), amount):
                    continue
                if total and (has_amount(text_of(block), total) or not _stated_as_total(text_of(block), amount)):
                    continue  # already updated, or there it is an item (an invoice), not the total
                stale.append(f"{show_amount(amount)} (cambiato a pagina {call.args.get('page')} blocco "
                             f"{call.args.get('block')}) è ancora scritto a pagina {p} blocco {b}")
    # A NEW block that settles a new figure ("acconto di 5.000 €, residuo 13.450 €") supersedes the old
    # total (18.450 € = 13.450 + 5.000) wherever an untouched block still demands it.
    before = amounts_in(text_of(document))
    for call in calls:
        if not call.ok or call.name not in ("insert_block", "add_table"):
            continue
        new_text = text_of(call.args)
        stated = amounts_in(new_text)
        # The acconto the user gave is an operand, never the new figure.
        for new in sorted(a for a in stated if a not in before and not has_amount(given, a)):
            for total in sorted(before):
                if not any(near_any(total - m, (new,)) or near_any(total + m, (new,)) for m in stated - {new}):
                    continue
                # Prose that demands the old total; the invoice table keeps its (still true) sum.
                for p, b, block in document_blocks(document):
                    if block.get("type") == "table" or (p, b) in touched or p in rewritten_pages \
                            or not has_amount(text_of(block), total) \
                            or has_amount(replaced, total) or not _stated_as_total(text_of(block), total):
                        continue
                    stale.append(f"{show_amount(total)} (ora {show_amount(new)}) è ancora chiesto a pagina {p} "
                                 f"blocco {b}")
    return list(dict.fromkeys(stale))


_LEFT = re.compile(r'"([^"]+)" ×\d+')
# The app's replace_text result; older app builds wrote it in English.
_LEFT_MARK = re.compile(r"(?:Ancora nel documento|Still in the document):")


def _leftover_names(calls: list[Call]) -> list[str]:
    """Forms a replace_text result reported as still present and no later call replaced."""
    left: list[str] = []
    for i, call in enumerate(calls):
        summary = str(call.result.get("summary", ""))
        mark = _LEFT_MARK.search(summary) if call.name == "replace_text" else None
        if mark is None:
            continue
        for form in _LEFT.findall(summary[mark.end():]):
            later = [c for c in calls[i + 1:] if c.ok and c.name == "replace_text" and form in str(c.args.get("find"))]
            if not later and form not in left:
                left.append(form)
    return left


_PLACEHOLDERS = ("[indirizzo]", "[P.IVA]", "[codice fiscale]", "[IBAN]", "[PEC]", "[telefono]")
# An address with its postcode and town ("Via Roma, 1 - 20100 Milano (MI)"), replaced as one.
_ADDRESS_TAIL = re.compile(IDENTIFIERS[0].pattern + r"(?:\s*[-–,]?\s*\d{5}\s+[A-ZÀ-Ý][\w' ]{1,30}?(?:\s*\([A-Z]{2}\))?(?=[\s,.;]|$))?")


def invented(prompt: str, document: dict[str, Any] | None, calls: list[Call], today: str,
             read: EvidenceSet = EMPTY_EVIDENCE, case_file: CaseFile | None = None) -> list[str]:
    """Dates, amounts and identifiers the agent wrote that nobody gave it. A date must have been given as it is:
    unlike the analysis card, which may reason on a deadline counted from a given date, a document states only
    the dates of the case and those the server computed (TERMINI CALCOLATI, part of the request).
    A legal figure is allowed only in a legal claim; it cannot justify an amount attributed to this case. A case
    figure stays the case's in a sentence that also cites the law, and the whole case file answers for one the run's
    passages do not hold (is_given)."""
    written = written_text(calls)
    sources = read
    case = "\n".join([prompt, text_of(document), today, sources.case_text])
    case_amounts = derivable(amounts_in("\n".join([prompt, text_of(document), today]))) | amounts_in(
        sources.case_text)
    legal = sources.legal_text
    case_dates, legal_dates, legal_amounts = dates_in(case), dates_in(legal), amounts_in(legal)
    found: list[str] = []
    for sentence in claim_sentences(written):
        default = classify_claim(sentence)
        for match in DATE.finditer(sentence):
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


def finish_note(prompt: str, document: dict[str, Any] | None, calls: list[Call], today: str = "",
                asked: str | None = None, evidence: str = "", request: str = "",
                norms: Sequence[str] = (), read: EvidenceSet = EMPTY_EVIDENCE,
                case_file: CaseFile | None = None) -> str | None:
    """What the agent left undone, as one instruction - or None when the work is complete.

    `asked` is the part of the request that asks for the work, when it differs from the whole request: in a
    litigation request the case file and the client's confidential notes are context, and demanding that each of
    their dates and figures reach the atto would push confidential facts into a document served on the opponent.
    `evidence` is the text of the attachments: a fact from there is given (never demanded in the document, as
    the attachments hold far more than any one atto uses). `request` is the lawyer's words without the server's
    deadlines, `norms` the norms they cited that the document does not (the caller holds the library) and `read`
    what the model read in the sources (see `invented`)."""
    if not writes(calls):
        return None  # a question or a failed attempt: nothing to complete
    problems = []
    given = _given(prompt, evidence)
    if made_up := invented(given, document, calls, today, read, case_file):
        problems.append("questi dati non sono nella richiesta, negli allegati né nel documento, quindi non vanno inventati: "
                        + ", ".join(made_up) + " - sostituisci solo questi con un segnaposto come [data], [importo], "
                        "[indirizzo], [P.IVA], [PEC], salvo che siano un calcolo corretto; lascia ogni data, importo "
                        "e nome dato dall'utente esattamente com'è")
    if missing := _missing_facts(prompt if asked is None else asked, document, calls,
                                 request if asked is None else asked):
        problems.append("questi dati della richiesta non sono ancora nel documento: " + ", ".join(missing)
                        + " - scrivi ciascuno nella frase o nella tabella a cui appartiene")
    if norms:
        problems.append("queste norme citate nella richiesta non sono nel documento: " + ", ".join(norms)
                        + " - citale dove si applicano, con il loro contenuto dalle FONTI VERIFICATE")
    if stale := _stale_figures(document, calls, given):
        problems.append("una cifra vecchia è ancora scritta altrove: " + "; ".join(stale))
    if left := _leftover_names(calls):
        problems.append("dopo le tue sostituzioni il documento contiene ancora " + ", ".join(f'"{f}"' for f in left)
                        + " (replace_text senza page, se è lo stesso nome)")
    if not problems:
        return None
    return ("CONTROLLO PRIMA DI CHIUDERE - " + "; ".join(problems)
            + ". Correggi ora con gli strumenti, poi rispondi con un breve riepilogo in italiano.")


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
