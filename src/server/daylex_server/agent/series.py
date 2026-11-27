"""compila_da_tabella (rfc/047): a page of the open document repeated once for each row of a table of the case file.
The model says which text of the page each column replaces; the code copies the cells, character for character,
and the app receives the page calls it already runs (update_page, add_page). The cells never pass through the
model's writing, and what it is told back is numbers."""

from __future__ import annotations

import copy
import re
from dataclasses import dataclass
from typing import Any

from ..kit.textmatch import fold

MAX_ROWS = 200
_NOT_TEXT = frozenset({"type", "layout", "level", "height", "id"})
BLANK = re.compile(r"_{3,}|\.{4,}|…{2,}")
_SLOT = re.compile(rf"{BLANK.pattern}|\[[^\[\]\n]{{1,60}}\]")
_OWN_TEXT = ("metti nel testo anche le parole vicine che lo distinguono, per esempio «codice fiscale ____»: il server "
             "sostituisce solo lo spazio e le parole restano. Oppure modifica prima la pagina perché ogni spazio abbia "
             "un testo suo, per esempio «[codice fiscale]».")

_REPEAT = re.compile(r"(?:usa (?:la )?pagina (?P<template>[1-9]\d{0,4}) come (?:modello|template) e "
                     r"(?:ripetila|replicala|copiala)|(?:ripeti|replica|copia) (?:la )?pagina (?P<page>[1-9]\d{0,4})) "
                     r"per (?:ogni|ciascuna?) (?:riga|persona|voce|nominativo|record) della tabella "
                     r"(?:in |di |nell['’]allegato )?(?P<file>[\w -]+\.docx)(?:, con (?P<fields>[^.?!;:\n]+))?\.?",
                     re.IGNORECASE)


def labelled_order(request: str):
    """Recognize a complete order to repeat an open page from one named attachment."""
    return _REPEAT.fullmatch(request.strip())


def labelled_arguments(order: re.Match, document: dict, tables: list[list[list[str]]]) -> dict | None:
    """Bind exact bracketed labels to a unique header; defer uncertain mappings to the private reader."""
    page = int(order["template"] or order["page"])
    pages = document.get("pages") or []
    if len(tables) != 1 or page > len(pages):
        return None
    slots = sorted({m.group() for s in _texts(_page(pages[page - 1])) for m in _SLOT.finditer(s)})
    if not slots or not all(s.startswith("[") and fold(s) for s in slots):
        return None
    matches = [(i, row) for i, row in enumerate(tables[0])
               if all(_named(s, [row], len(row)) is not None for s in slots)]
    if len(matches) != 1:
        return None
    index, header = matches[0]
    data = tables[0][index + 1:]
    if (not data or len(data) > MAX_ROWS or any(len(r) != len(header) or not any(c.strip() for c in r) for r in data)
            or any(len(r) >= len(header) for r in tables[0][:index])):
        return None
    if fields := order["fields"]:
        # A qualifier or subset must never silently become permission to fill every field.
        labels = {fold(s) for s in slots}
        fields = re.sub(r"\s+di ciascun[oa]$", "", fields.strip(), flags=re.IGNORECASE)
        names = re.split(r",\s*|\s+e\s+", fields, flags=re.IGNORECASE)
        resolved = [{label for label in labels if label == fold(n) or label.startswith(fold(n) + " ")} for n in names]
        if any(len(group) != 1 for group in resolved) or set.union(*resolved) != labels:
            return None
    return {"allegato": order["file"], "pagina": page, "intestazione": index + 1,
            "campi": [{"testo": s, "colonna": header[_named(s, [header], len(header))]} for s in slots]}


@dataclass(frozen=True)
class Fill:
    """A series ready for the gates: the app calls it stands for, in order, and the numbers the model is told."""

    name: str
    table: int
    calls: list[tuple[str, dict[str, Any]]]
    first: int
    rows: list[int]
    skipped: list[int]
    empty: dict[str, int]
    total: int

    def summary(self, done: int, failed: str | None = None) -> dict[str, Any]:
        """The result the model reads: counts and page numbers only, the reply to the user is its own."""
        pages = f"{self.first}-{self.first + done - 1}" if done > 1 else str(self.first) if done else "nessuna"
        text = (f"Tabella {self.table} di «{self.name}»: {done} pagine compilate su {len(self.calls)} righe "
                f"(righe dati {_spans(self.rows)} di {self.total}), pagine {pages}.")
        if self.skipped:
            text += f" Righe saltate perché vuote o con celle unite: {_spans(self.skipped)}."
        left = [n for n in range(1, self.total + 1) if n not in self.rows and n not in self.skipped]
        if left and self.total <= MAX_ROWS:
            which = (f"la riga {left[0]} non è in «righe» e non è stata copiata" if len(left) == 1 else
                     f"le righe {_spans(left)} non sono in «righe» e non sono state copiate")
            text += (f" La tabella ha {self.total} righe di dati: {which}. Se la richiesta voleva tutta la tabella, "
                     "di' all'avvocato quante righe ha davvero.")
        if empty := {k: v for k, v in self.empty.items() if v}:
            text += " Celle vuote, lasciate vuote nella copia: " + "; ".join(
                f"«{k}» {v}" for k, v in empty.items()) + "."
        if failed is not None:
            text += f" L'app ha rifiutato la pagina successiva: {failed}"
        return {"ok": failed is None, "summary": text}

    def counts(self, done: int) -> dict[str, int]:
        """What the run log keeps: numbers, never a cell."""
        return {"rows": len(self.calls), "pages": done, "skipped": len(self.skipped),
                "empty": sum(self.empty.values())}


def expand(document: dict[str, Any] | None, args: dict[str, Any], name: str,
           tables: list[list[list[str]]]) -> Fill | str:
    """The series a compila_da_tabella call stands for, on the document as the app holds it now; or why not, for
    the model to correct the call."""
    pages = (document or {}).get("pages") or []
    if not pages:
        return "nessun documento è aperto: crea prima la pagina modello, poi chiama compila_da_tabella."
    page = args.get("pagina")
    if not isinstance(page, int) or not 1 <= page <= len(pages):
        return f"pagina deve essere il numero della pagina modello, da 1 a {len(pages)}."
    if not tables:
        return (f"«{name}» non ha tabelle leggibili: compila_da_tabella legge le tabelle dei .docx, non quelle "
                "dei PDF o delle immagini. Dillo all'avvocato.")
    number = args.get("tabella", 1)
    if not isinstance(number, int) or not 1 <= number <= len(tables):
        return f"tabella deve essere un numero da 1 a {len(tables)}. Tabelle di «{name}»: {_listing(tables)}."
    table = tables[number - 1]
    head = args.get("intestazione", 1)
    if not isinstance(head, int) or not 0 <= head < len(table):
        return f"intestazione deve essere il numero delle righe di intestazione, da 0 a {len(table) - 1}."
    header, data = table[:head], table[head:]
    width = len(header[-1]) if header else max(len(row) for row in data)
    wanted = _range(args.get("righe"), len(data))
    if wanted is None:
        return f"righe deve essere un intervallo come \"1-{len(data)}\": la tabella ha {len(data)} righe di dati."
    if len(wanted) > MAX_ROWS:
        return (f"al massimo {MAX_ROWS} righe per chiamata: invia righe \"{wanted[0]}-{wanted[0] + MAX_ROWS - 1}\", "
                "poi le successive.")
    template = _page(pages[page - 1])
    fields = args.get("campi")
    if not isinstance(fields, list) or not fields:
        return "campi deve elencare, per ogni dato, il testo della pagina modello da sostituire e la sua colonna."
    columns: dict[str, int] = {}
    for item in fields:
        text = str(item.get("testo") or "") if isinstance(item, dict) else ""
        if not text.strip():
            return "ogni campo deve avere testo: il testo esatto della pagina modello da sostituire."
        if text in columns:
            return (f"il testo «{text}» compare in due campi, e ogni testo va sostituito da una colonna sola. Se "
                    f"nella pagina modello gli spazi da riempire sono uguali, {_OWN_TEXT}")
        times = sum(s.count(text) for s in _texts(template))
        if not times:
            return (f"il testo «{text}» non compare nella pagina {page}: copia nei campi il testo esatto della pagina "
                    "modello, carattere per carattere.")
        if times > 1 and not any(ch.isalnum() for ch in text):
            return (f"il testo «{text}» compare {times} volte nella pagina {page}: uno spazio vuoto non dice quale "
                    f"dato va dove, e ogni sua copia riceverebbe lo stesso valore. Quindi {_OWN_TEXT}")
        slots = len(_SLOT.findall(text))
        if slots > 1 and (len(BLANK.findall(text)) > 1 or any(ch.isalnum() for ch in _SLOT.sub("", text))):
            return (f"il testo «{text}» contiene {slots} spazi da riempire, e ognuno è un dato diverso: un campo copre "
                    f"un solo spazio. Quindi {_OWN_TEXT}")
        column = _column(item.get("colonna"), header, width)
        if column is None:
            return (f"la colonna «{item.get('colonna')}» non esiste. Colonne: {_columns(header, width)}."
                    + _heading_row(item.get("colonna"), table, head))
        named = _named(text, header, width)
        if named is not None and named != column:
            return (f"il testo «{text}» nomina la colonna {named + 1}, ma il campo lo manda alla colonna "
                    f"{column + 1}. Colonne: {_columns(header, width)}. Manda la colonna che il testo nomina.")
        columns[text] = column
    pattern = re.compile("|".join(re.escape(t) for t in sorted(columns, key=len, reverse=True)))
    if args.get("lascia_vuoti") is not True:
        names = {fold(cell) for cell in (header[-1] if header else [])[:width]} - {""}
        left = [_around(s, m) for s in (pattern.sub("\0", t) for t in _texts(template)) for m in _SLOT.finditer(s)
                if BLANK.fullmatch(m.group(0)) or fold(m.group(0)) in names]
        if left:
            many = "uno spazio da riempire" if len(left) == 1 else f"{len(left)} spazi da riempire"
            return (f"nelle pagine compilate resterebbe{'' if len(left) == 1 else 'ro'} {many} senza un campo: "
                    + "; ".join(f"«{x}»" for x in left[:3]) + ". Se sono dati della tabella, aggiungi un campo per "
                    "ciascuno; se devono restare vuoti (per esempio una firma a mano), rimanda con lascia_vuoti: true.")
    skipped = [n for n in wanted if len(data[n - 1]) != width or not any(c.strip() for c in data[n - 1])]
    kept = [n for n in wanted if n not in skipped]
    if not kept:
        return f"nessuna riga da copiare tra le righe {_spans(wanted)}: sono vuote o hanno celle unite."
    copies = [_replaced(template, pattern, {t: _value(t, data[n - 1][c].strip()) for t, c in columns.items()})
              for n in kept]
    if args.get("mantieni_modello") is True:
        calls = [("add_page", {"page": p, "position": page + k}) for k, p in enumerate(copies, 1)]
    else:
        calls = [("update_page", {"page": page, **copies[0]}),
                 *(("add_page", {"page": p, "position": page + k}) for k, p in enumerate(copies[1:], 1))]
    empty = {t: sum(not data[n - 1][c].strip() for n in kept) for t, c in columns.items()}
    return Fill(name, number, calls, page + 1 if args.get("mantieni_modello") is True else page, kept, skipped,
                empty, len(data))


def _page(page: dict[str, Any]) -> dict[str, Any]:
    """The template as a new page carries it: no ids, the app gives every copy its own."""
    return {"title": str(page.get("title") or ""), "layout": page.get("layout") or "standard",
            "blocks": [{k: v for k, v in b.items() if k != "id"} for b in page.get("blocks") or [] if isinstance(b, dict)]}


def _texts(node: Any, key: str = "") -> list[str]:
    if isinstance(node, str):
        return [] if key in _NOT_TEXT else [node]
    if isinstance(node, dict):
        return [s for k, v in node.items() for s in _texts(v, k)]
    if isinstance(node, list):
        return [s for v in node for s in _texts(v, key)]
    return []


def _replaced(node: Any, pattern: re.Pattern[str], values: dict[str, str], key: str = "") -> Any:
    """A copy of the template with every field replaced in one pass: a value that holds another field's text stays."""
    if isinstance(node, str):
        return node if key in _NOT_TEXT else pattern.sub(lambda m: values[m.group(0)], node)
    if isinstance(node, dict):
        return {k: _replaced(v, pattern, values, k) for k, v in node.items()}
    if isinstance(node, list):
        return [_replaced(v, pattern, values, key) for v in node]
    return copy.deepcopy(node)


def _value(text: str, cell: str) -> str:
    """What a field's text becomes in a copy: the cell; for words around one slot ("codice fiscale ____", "Spett.le
    [nome]"), the words with the slot alone replaced."""
    found = list(_SLOT.finditer(text))
    if len(found) != 1 or found[0].group(0) == text:
        return cell
    return text[:found[0].start()] + cell + text[found[0].end():]


def _named(text: str, header: list[list[str]], width: int) -> int | None:
    """The column a field's text names by its heading ("[codice fiscale]", "Codice fiscale: ____"), if one does."""
    wanted = fold(text)
    found = [i for i, cell in enumerate((header[-1] if header else [])[:width]) if wanted and fold(cell) == wanted]
    return found[0] if len(found) == 1 else None


def _around(text: str, blank: re.Match[str]) -> str:
    """A blank no field covers, with the words before it, a field already placed shown as [campo]."""
    start = max(0, blank.start() - 25)
    return ("…" if start else "") + text[start:blank.end()].replace("\0", "[campo]")


def _column(value: Any, header: list[list[str]], width: int) -> int | None:
    """A column by its number from 1, or by its heading (the one heading that reads so, in any header row)."""
    if isinstance(value, int) or (isinstance(value, str) and value.strip().isdigit()):
        n = int(value)
        return n - 1 if 1 <= n <= width else None
    wanted = fold(str(value or ""))
    found = {i for row in header for i, cell in enumerate(row[:width]) if wanted and fold(cell) == wanted}
    return found.pop() if len(found) == 1 else None


def _heading_row(value: Any, table: list[list[str]], head: int) -> str:
    """A heading the call reads as data (a title row above it, intestazione too low): the intestazione that makes it
    one. The morning of 18-11 the model went on with intestazione 0 and the headings became a page."""
    wanted = fold(str(value or ""))
    found = [i for i, row in enumerate(table) if wanted and any(fold(cell) == wanted for cell in row)]
    if len(found) != 1 or found[0] < head:
        return ""
    return f" «{value}» è nella riga {found[0] + 1} della tabella: manda intestazione {found[0] + 1}."


def _range(value: Any, size: int) -> list[int] | None:
    if value in (None, ""):
        return list(range(1, size + 1))
    m = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+)\s*)?", str(value))
    if not m:
        return None
    start, end = int(m[1]), int(m[2] or m[1])
    return list(range(start, end + 1)) if 1 <= start <= end <= size else None


def _spans(numbers: list[int]) -> str:
    """[1, 2, 3, 7] as "1-3, 7"."""
    runs: list[list[int]] = []
    for n in numbers:
        if runs and n == runs[-1][-1] + 1:
            runs[-1].append(n)
        else:
            runs.append([n])
    return ", ".join(str(r[0]) if len(r) == 1 else f"{r[0]}-{r[-1]}" for r in runs)


def _columns(header: list[list[str]], width: int) -> str:
    names = header[-1] if header else []
    return ", ".join(f"{i} «{names[i - 1].strip()}»" if i <= len(names) else str(i) for i in range(1, width + 1))


def _listing(tables: list[list[list[str]]]) -> str:
    return "; ".join(f"{i} ({len(t)} righe, {max(map(len, t), default=0)} colonne)" for i, t in enumerate(tables, 1))
