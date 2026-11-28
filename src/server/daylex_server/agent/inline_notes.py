"""Local selection and tool arguments for inline notes in the open editor."""
from __future__ import annotations

import re

from ..casefile.document_review import printed_inline
from ..kit.textmatch import words
from ..tools import INLINE_HIGHLIGHT
from .checks import document_blocks, text_of

_MARK = r"(?:evidenzia(?:re)?|sottolinea(?:re)?)"
# Notes are written in parentheses: "tra parentesi" may go unsaid for notes, never for "il testo".
_ALL = re.compile(rf"(?:(?:puoi|potresti|per favore|ti chiedo di)\s+)?(?:nel documento aperto[,\s]+)?"
                  rf"(?P<marks>{_MARK}(?:\s+ed?\s+{_MARK})?)\s+"
                  r"(?:tutt[ie]\s+)?(?P<subject>gli appunti|le note|il testo|le annotazioni)"
                  r"(?P<parentheses>,?\s+(?:che sono\s+)?(?:tra|fra|in)\s+parentesi)?"
                  r"(?:,?\s+nel documento aperto)?(?:,?\s+per favore)?[.!?]?", re.IGNORECASE)
_SELECTED = re.compile(r"\b(?:evidenzia\w*|sottolinea\w*)\b.{0,120}\b(?:parentesi|appunti|annotazioni)\b", re.IGNORECASE)
_SECONDARY = re.compile(r"\b(?:nell['’]allegato|negli allegati|sul(?:l['’]allegato| documento secondario)|"
                        r"nel documento secondario|nei documenti secondari)\b", re.IGNORECASE)
_SECONDARY_ONE = re.compile(r"\b(?:nel|sul) documento secondario\b", re.IGNORECASE)
_NOTE = re.compile(r"\([^()\n]+\)")
_REFERENCE = re.compile(r"\(\s*(?:(?i:artt?\.|cfr\.|v\.|doc\.|allegat[oi]\b)|[A-Z]{2,}\s*\))")
_FORMAT = re.compile(r"\b(?:evidenzia\w*|sottolinea\w*|formatta\w*)\b", re.IGNORECASE)
LEGACY = "Per evidenziare solo gli appunti occorre aprire il documento nella versione aggiornata di Daylex."
SECONDARY = "Apri il documento secondario nell’editor per applicarvi la formattazione. Gli allegati del fascicolo sono in sola lettura."


def scope_problem(request: str, features: frozenset[str], secondary_open: bool = False) -> str:
    if not _FORMAT.search(request):
        return ""
    if _SECONDARY.search(_SECONDARY_ONE.sub("", request) if secondary_open else request):
        return SECONDARY
    if _SELECTED.search(request) and "evidenzia" in request.lower() and INLINE_HIGHLIGHT not in features:
        return LEGACY
    return ""


def whole_command(request: str) -> bool:
    return _ALL.fullmatch(_SECONDARY_ONE.sub("nel documento aperto", request.strip())) is not None


def selected(request: str) -> bool:
    return bool(_SELECTED.search(request))


def replacements(request: str, document: dict | None, secondary_open: bool = False) -> list[dict] | None:
    """Only a whole, unqualified instruction on a plain document. Mixed or scoped instructions use the agent."""
    match = _ALL.fullmatch((_SECONDARY_ONE.sub("nel documento aperto", request) if secondary_open else request).strip())
    if not match or not document or (match["subject"].lower() == "il testo" and not match["parentheses"]):
        return None
    marks = match["marks"].lower()
    first = ("==" if "evidenzia" in marks else "") + ("__" if "sottolinea" in marks else "")
    calls = []
    for number, page in enumerate(document.get("pages") or [], 1):
        if not isinstance(page, dict):
            return None
        found = {}
        for text in text_of({"title": page.get("title"), "blocks": page.get("blocks")}).splitlines():
            if "(" not in text and ")" not in text:
                continue
            # Existing markup or nested parentheses require a local review of the actual ranges.
            if any(c in text for c in ("==", "__", "*")) or any(c in _NOTE.sub("", text) for c in "()"):
                return None
            for note in _NOTE.findall(text):
                if match["subject"].lower() != "il testo" and _REFERENCE.match(note):
                    # A reference or acronym is not necessarily an annotation. Let the local executor select it.
                    return None
                found[note] = first + note + first[::-1]
        calls.extend({"page": number, "find": note, "replace": value} for note, value in found.items())
    # Notes the request did not place in parentheses may be elsewhere: the agent selects them.
    return calls if calls or match["parentheses"] else None


_ORDINALS = ("primo", "secondo", "terzo", "quarto", "quinto", "sesto", "settimo", "ottavo", "nono", "decimo")
_ORDINAL = re.compile(rf"\b({'|'.join(_ORDINALS)})\b", re.IGNORECASE)
_PARAGRAPHS = re.compile(rf"\b(?:{'|'.join(_ORDINALS)})(?:\s*(?:,|\be\b)\s*(?:(?:nel|del|al|il)\s+)?"
                         rf"(?:{'|'.join(_ORDINALS)}))*\s+paragraf[oi]\b", re.IGNORECASE)
_MARKS = (("evidenzi", "=="), ("sottoline", "__"))
_OF_NOTES = re.compile(r"\b(?:appunt\w*|annotazion\w*|note)\b", re.IGNORECASE)
# Words in brackets that no one writes as a note: a definition, «(di seguito «il Contratto»)», or one name or figure,
# «(Roma)», «(2026)»; «(verificare)» is one.
_DEFINITION = re.compile(r"^\(\s*(?:di seguito|d['’]ora in (?:poi|avanti)|nel seguito|in seguito|c\.d\.|cosiddett\w*|"
                         r"ossia|cioè)\b", re.IGNORECASE)


def _clauses(request: str) -> list[str]:
    """The clauses of the request that ask for marks: «Lascia senza segni il primo paragrafo» is not one of them."""
    return [c for c in re.split(r"[.;!?\n]", request) if _FORMAT.search(c)]


def _wrapped(note: str, marks: list[str]) -> list[str]:
    """The note with the marks around it, outside or inside its brackets, in either order."""
    orders = [marks] if len(marks) == 1 else [marks, marks[::-1]]
    inner = note[1:-1]
    return [form for order in orders for left in ["".join(order)] for right in [left[::-1]]
            for form in (f"{left}{note}{right}", f"({left}{inner}{right})")]


def _touched(note: str, text: str) -> bool:
    return any(form in text for mark in ("==", "__", "**") for form in (f"{mark}{note}", f"({mark}{note[1:-1]}",
                                                                     f"{note}{mark}", f"{note[1:-1]}{mark})"))


def unmarked(request: str, document: dict | None) -> list[str]:
    """What a request that marks the notes in brackets finds undone in `document`, the run's result: each note in the
    paragraphs it names (all of them when it names none) without the marks it asks for, each reference among them
    marked when it asks for notes, each note marked in a paragraph it does not name. Empty for any other request
    (q8_hard appunti: the 9B marked the second paragraph's note and closed, the third left as it was, 5 runs in 6)."""
    clauses = _clauses(request)
    if not document or not any(_SELECTED.search(c) for c in clauses):
        return []
    said = " ".join(clauses)
    marks = [mark for verb, mark in _MARKS if verb in said.lower()]
    named = {_ORDINALS.index(word.lower()) + 1 for m in _PARAGRAPHS.finditer(said) for word in _ORDINAL.findall(m[0])}
    of_notes = bool(_OF_NOTES.search(said))
    paragraphs = [(p, b, block) for p, b, block in document_blocks(document) if block.get("type") in (None, "paragraph")]
    problems = []
    for n, (p, b, block) in enumerate(paragraphs, 1):
        text = str(block.get("text") or "")
        for note in dict.fromkeys(_NOTE.findall(printed_inline(text))):
            where = f"pagina {p} blocco {b}"
            if of_notes and (_DEFINITION.match(note) or len(words(note)) < 2 and not note[1:2].islower()):
                continue
            if of_notes and _REFERENCE.match(note):
                if _touched(note, text):
                    problems.append(f"togli i segni da «{note}» ({where}): è un riferimento, non un appunto")
            elif named and n not in named:
                if _touched(note, text):
                    problems.append(f"togli i segni da «{note}» ({where}): la richiesta non nomina quel paragrafo")
            elif marks and not any(form in text for form in _wrapped(note, marks)):
                problems.append(f"segna «{note}» ({where}) con replace_text, find «{note}» e replace "
                                f"«{_wrapped(note, marks)[0]}»")
    return problems


def instruction(request: str, features: frozenset[str]) -> str:
    """The marks for part of a line, for a request that formats a selection the local commands do not cover."""
    if not _SELECTED.search(request):
        return ""
    marks = "**grassetto**, *corsivo*, __sottolineato__" + (", ==evidenziato==" if INLINE_HIGHLIGHT in features else "")
    return (f"Per formattare solo una parte di una riga usa replace_text sul passo esatto con i segni {marks}; "
            "i segni si combinano, per esempio ==__(appunto)__==. Conserva le parentesi e il resto del blocco; "
            "non cambiare lo stile dell'intero blocco.")
