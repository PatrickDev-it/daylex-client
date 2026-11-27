"""Local selection and tool arguments for inline notes in the open editor."""
from __future__ import annotations

import re

from ..tools import INLINE_HIGHLIGHT
from .checks import text_of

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


def instruction(request: str, features: frozenset[str]) -> str:
    """The marks for part of a line, for a request that formats a selection the local commands do not cover."""
    if not _SELECTED.search(request):
        return ""
    marks = "**grassetto**, *corsivo*, __sottolineato__" + (", ==evidenziato==" if INLINE_HIGHLIGHT in features else "")
    return (f"Per formattare solo una parte di una riga usa replace_text sul passo esatto con i segni {marks}; "
            "i segni si combinano, per esempio ==__(appunto)__==. Conserva le parentesi e il resto del blocco; "
            "non cambiare lo stile dell'intero blocco.")
