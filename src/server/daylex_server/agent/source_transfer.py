"""Private postconditions for values explicitly requested in a document derived from an open source."""

import re
from dataclasses import dataclass
from datetime import date

from ..docsim import DocSim, block_text
from ..kit.amounts import amount_spans
from ..kit.dates import MONTH_NAMES, MONTHS
from ..kit.lexicon import PRIVATE_HEAD
from ..tools import MUTATING
from .checks import Call, private_sections

_FIELD = re.compile(
    r"\b(?P<lead>con|e|riporta(?:ndo)?|indica(?:ndo)?|includ(?:i|endo)|inser(?:isci|endo)|specifica(?:ndo)?)\s+"
    r"(?:(?:il|la)\s+|l['’])?(data|giorno|importo|costo|ammontare|totale)\s+"
    r"(?:di\s+|de(?:l(?:la|lo|le|li)?\s+|i\s+|gli\s+|ll['’]))([\wÀ-ÿ-]+)", re.IGNORECASE)
_DAY = re.compile(rf"(?<![\d/])(\d{{1,2}})(?:°?\s+({MONTH_NAMES})(?:\s+(\d{{4}}))?"
                  r"|/(\d{1,2})(?:/(\d{4}))?)(?![\w/])", re.IGNORECASE)
_CLAUSE = re.compile(r"[;!?\n]|\.(?!\d)")
_NEGATED = re.compile(r"\b(?:non|senza|ometti|escludi|tralascia)\s+(?:\w+\s+){0,2}$", re.IGNORECASE)
_BLANK = re.compile(r"^\s+(?:da compilare|da riempire|in bianco|vuot[oa])\b", re.IGNORECASE)
_UNCERTAIN = re.compile(r"\b(?:non|annullat\w*|ipotetic\w*|ipotizzat\w*|smentit\w*)\b", re.IGNORECASE)
_BINDING = re.compile(r"(?:[\s:|,*_=-]|\b(?:è|era|si|ha|avrà|avuto|luogo|stato|stata|"
                      r"fissat[oa]|previst[oa]|programmat[oa]|svolt[oa]|tenut[oa]|effettuat[oa]|"
                      r"ammonta|pari|a|al|alla|per|il|in|data|di|del|giorno)\b)*", re.IGNORECASE)
READ_PENDING = "Manca una rilettura verificabile della bozza creata nell’editor."
FIELDS_PENDING = "Il confronto con la fonte non conferma tutti i dati richiesti nella bozza."
_NOTE = re.compile(
    r"(?:non modificare (?:l['’]originale|il documento originale)[.,]\s*)?"
    r"(?:crea|prepara|redigi|scrivi) una nota (?:separata |distinta )?", re.IGNORECASE)


def _values(text, kind):
    if kind == "importo":
        return {cents: text[start:end] for start, end, cents in amount_spans(text)}
    found = {}
    for m in _DAY.finditer(text):
        month = MONTHS.index(m[2].lower()) + 1 if m[2] else int(m[4])
        year = m[3] or m[5]
        try:
            day = date(int(year or 2000), month, int(m[1]))
        except ValueError:
            continue
        found[(day.day, day.month, year)] = m[0]
    return found


@dataclass(frozen=True)
class SourceField:
    kind: str
    subject: str
    value: object | None
    wording: str

    def values_in(self, body):
        found = {}
        for line in _CLAUSE.split(body):
            subject = re.search(rf"\b{re.escape(self.subject)}\b", line, re.IGNORECASE)
            if not subject:
                continue
            values = _values(line, self.kind)
            if values and (_UNCERTAIN.search(line) or len(values) > 1):
                return {}
            for key, phrase in values.items():
                position = line.find(phrase, subject.end())
                if position < 0 or not _BINDING.fullmatch(line[subject.end():position]):
                    return {}
                found[key] = phrase
        return found

    def instruction(self):
        if self.value is None:
            return f"Il valore di {self.kind} per {self.subject} non è univoco nella fonte."
        return f"Riporta nel corpo, per {self.subject}, {self.kind}: {self.wording}."


def _body(document):
    sim = DocSim(document)
    parts = []
    for page in sim.doc["pages"]:
        if PRIVATE_HEAD.search(page["title"]):
            parts.append("NOTE RISERVATE:")
        for block in page["blocks"]:
            for line in block_text(block).splitlines():
                if len(line) <= 80 and ":" not in line and PRIVATE_HEAD.search(line):
                    parts.append("NOTE RISERVATE:")
                else:
                    parts.append(line)
    return "\n\n".join(parts)


def requested_fields(request, document):
    if not document:
        return ()
    fields = []
    source = None
    for clause in _CLAUSE.split(request):
        previous = None
        for match in _FIELD.finditer(clause):
            if match["lead"].lower() == "e" and (previous is None or clause[previous:match.start()].strip(" ,")):
                continue
            if _NEGATED.search(clause[:match.start()]) or _BLANK.match(clause[match.end():]):
                previous = None
                continue
            previous = match.end()
            if source is None:
                _, source = private_sections(_body(document))
            kind = "data" if match[2].lower() in {"data", "giorno"} else "importo"
            field = SourceField(kind, match[3].casefold(), None, "")
            values = field.values_in(source)
            if len(values) == 1:
                (value, wording), = values.items()
                field = SourceField(kind, field.subject, value, wording)
            fields.append(field)
    return tuple(dict.fromkeys(fields))


def fields_only_note(request, fields):
    """Accept only a complete note order whose entire content is an explicit list of source fields."""
    if not fields:
        return False
    order = request.strip().removesuffix(".").rstrip()
    opening = _NOTE.match(order)
    if not opening:
        return False
    remaining = order[opening.end():].strip()
    for i, field in enumerate(fields):
        match = _FIELD.match(remaining)
        if (not match or match[3].casefold() != field.subject
                or match["lead"].casefold() != ("con" if i == 0 else "e")):
            return False
        remaining = remaining[match.end():].strip()
    return not remaining


def note_arguments(fields):
    if not fields or any(field.value is None for field in fields):
        return None
    title = "Nota – " + ", ".join(dict.fromkeys(field.subject for field in fields))
    blocks = [{"type": "paragraph", "text": f"{field.kind.capitalize()} {field.subject}: {field.wording}."}
              for field in fields]
    return {"title": title, "pages": [{"title": title, "blocks": blocks}]}


def transfer_gap(fields, calls: list[Call]) -> str:
    """Compare the actual editor snapshot after the last write, bound to the destination's acknowledged ID."""
    if not fields:
        return ""
    target = snapshot = None
    for call in calls:
        if call.result.get("ok") is not True:
            continue
        data = call.result.get("data")
        if call.name in MUTATING:
            snapshot = None
            if call.name == "create_document":
                target = data.get("documentId") if isinstance(data, dict) else None
        elif call.name == "read_document":
            snapshot = data if target and isinstance(data, dict) and data.get("id") == target else None
    if not snapshot or not isinstance(snapshot.get("pages"), list):
        return READ_PENDING
    _, body = private_sections(_body(snapshot))
    for field in fields:
        if field.value is None or set(field.values_in(body)) != {field.value}:
            return field.instruction()
    return ""
