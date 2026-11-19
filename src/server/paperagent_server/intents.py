"""What a request asks for, read the same way by the guides that answer it and the checks that judge the answer:
a paragraph that asks for work, a request to anonymise. Two readings of one request would give a guide the
checks then refuse, or let through what the guide forbids."""

from __future__ import annotations

import re

# The verbs that ask for a new text ("redigi l'atto", "scrivi la diffida"), and those that ask for any work: "aggiungi
# una riga", "correggi le cifre".
DRAFT_VERBS = ("redigi", "prepara", "scrivi", "crea", "predisponi", "stendi", "elabora", "riscrivi")
WORK_VERBS = (*DRAFT_VERBS, "simula", "aggiorna", "aggiungi", "modifica", "correggi", "rivedi")
_VERBS = "|".join(WORK_VERBS)
# Anywhere in a paragraph: "Ti chiedo di redigere ..." is a request for work.
ASKS_FOR_WORK = re.compile(rf"\b(?:{_VERBS})\w*", re.IGNORECASE)
# As the paragraph's first word: the request resumes after a block of notes.
OPENS_WITH_WORK = re.compile(rf"^\W*(?:{_VERBS})\b", re.IGNORECASE)

# The work asked for in writing, in the lawyer's words too: "scrivimela", "fammi l'atto", "ok procedi", "mettilo in un
# documento". Imperatives only ("l'elaborato peritale" asks for nothing), and never a question: "mi scrivi l'atto?" is
# left to the model.
_IN_WRITING = re.compile(rf"\b(?:(?:{'|'.join(DRAFT_VERBS)})(?:mel[aoie]|l[aoie]|mi)?|fa(?:mmi|mmel[aoie])|procedi|"
                         r"mett[ei](?:l[aoie]|mel[aoie]))\b", re.IGNORECASE)


def asks_in_writing(request: str) -> bool:
    """Whether the lawyer's words ask for the work as a document, not for an answer in the chat."""
    return not request.rstrip().endswith("?") and bool(_IN_WRITING.search(request))


# A bare order to go ahead ("ok procedi con quello che ti ho detto") after a line discussed in the chat: the work goes in
# the document. The model sits on this boundary and batch numerics move it, so the code decides (rfc/045).
_GO_AHEAD = re.compile(r"\b(?:procedi|vai(?:\s+avanti)?|fallo|fai\s+pure|(?:scrivi|prepara|redigi)(?:l[aoie]|mel[aoie])|"
                       r"mett[ei]l[aoie]\s+per\s+iscritto)\b", re.IGNORECASE)
# Courtesies and pointers back carry no new content: "ok", "grazie", "con quello che ti ho detto", "su quella linea".
_NO_CONTENT = re.compile(r"\b(?:ok(?:ay)?|va\s+bene|perfetto|grazie|bene|d'accordo|sì|si|dai|allora|pure|"
                         r"(?:con|su|secondo)\s+(?:quello|quanto|quella\s+linea|questa\s+linea|la\s+linea)"
                         r"(?:\s+che\s+ti\s+ho\s+detto|\s+detto|\s+discusso)?|come\s+(?:ti\s+ho\s+)?detto)\b",
                         re.IGNORECASE)
_STAYS_IN_CHAT = re.compile(r"\b(?:spieg\w*|dimmi|cosa\s+ne\s+pensi|prima|in\s+chat|non\s+(?:modificare|scrivere|"
                            r"ancora))\b", re.IGNORECASE)
# The line it points to: a hypothesis or a thesis in the lawyer's last turns, or a plan or draft the reply offered.
_A_LINE = re.compile(r"\b(?:e\s+se|potremmo|sosten\w*|basassimo|la\s+linea|la\s+tesi|ipotesi|strategia)\b",
                     re.IGNORECASE)
_OFFERED = re.compile(r"\b(?:posso\s+(?:redigere|preparare|scrivere)|vuoi\s+che\s+(?:prepari|rediga|scriva)|bozza|"
                      r"schema\s+dell'atto)\b", re.IGNORECASE)
GO_AHEAD_WORDS = 12
LINE_TURNS = 3


def proceeds(request: str, history: list[dict]) -> bool:
    """Whether the request is a bare order to go ahead on a line the chat already holds: then it is written work."""
    if "?" in request or _STAYS_IN_CHAT.search(request) or not _GO_AHEAD.search(request):
        return False
    if len(_NO_CONTENT.sub(" ", request).split()) > GO_AHEAD_WORDS:
        return False
    said = [(t.get("role"), str(t.get("text") or t.get("content") or "")) for t in history if isinstance(t, dict)]
    lawyer = [text for role, text in said if role == "user"][-LINE_TURNS:]
    reply = next((text for role, text in reversed(said) if role == "assistant"), "")
    return any(_A_LINE.search(text) for text in lawyer) or bool(_OFFERED.search(reply))


# Anonymising a document, or turning it into a model: the guide's triggers, as words of the lowercased request.
ANONYMISE_WORDS = ("anonimizz", "oscura", "pseudonim", "come modello")
ANONYMISE = re.compile("|".join(re.escape(w) for w in ANONYMISE_WORDS), re.IGNORECASE)
