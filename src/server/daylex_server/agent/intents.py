"""What a request asks for, read the same way by the guides that answer it and the checks that judge the answer:
a paragraph that asks for work, a request to anonymise. Two readings of one request would give a guide the
checks then refuse, or let through what the guide forbids."""

from __future__ import annotations

import re

DRAFT_VERBS = ("redigi", "prepara", "scrivi", "crea", "predisponi", "stendi", "elabora", "riscrivi")
WORK_VERBS = (*DRAFT_VERBS, "simula", "aggiorna", "aggiungi", "modifica", "correggi", "rivedi")
_VERBS = "|".join(WORK_VERBS)
ASKS_FOR_WORK = re.compile(rf"\b(?:{_VERBS})\w*", re.IGNORECASE)
OPENS_WITH_WORK = re.compile(rf"^\W*(?:{_VERBS})\b", re.IGNORECASE)

_IN_WRITING = re.compile(rf"\b(?:(?:{'|'.join(DRAFT_VERBS)})(?:mel[aoie]|l[aoie]|mi)?|fa(?:mmi|mmel[aoie])|procedi|"
                         r"mett[ei](?:l[aoie]|mel[aoie]))\b", re.IGNORECASE)


def asks_in_writing(request: str) -> bool:
    """Whether the user's words ask for the work as a document, not for an answer in the chat."""
    return not request.rstrip().endswith("?") and bool(_IN_WRITING.search(request))


_CONTRACT = re.compile(r"\b(?:contratt\w*|compravendit\w*|locazion\w*|accord[oi]|scrittur[ae] privat[ae]|"
                       r"(?:template|modell[oi]|facsimile)\s+(?:legal\w*|giuridic\w*|contrattual\w*))\b", re.I)
_NEW_DRAFT = re.compile(r"^(?:(?:s[iì](?: invece)?|invece|per favore|allora)[, ]+)*"
                        r"(?:(?:scrivi|prepara|redigi|predisponi|crea|stendi)(?:mi)?\s+|"
                        r"(?:mi serve|vorrei|voglio)\s+(?:per essere\s+)?)"
                        r"(?:un(?:a|'|’)?\s*|il |la |lo )(?:(?:nuov[oa]|prim[oa])\s+)?"
                        r"(?:bozza|template|modell[oi]|contratto|accordo|facsimile|scrittura privata)\b", re.I)


def explicit_contract_draft(request: str) -> bool:
    """A directly requested contract draft can be admitted even if intake mistakes it for shopping."""
    return bool(_NEW_DRAFT.match(request.strip()) and _CONTRACT.search(request)
                and not re.search(r"\b(?:in chat|senza (?:creare|scrivere)|non (?:creare|scrivere)|"
                                  r"del documento aperto|in futuro)\b", request, re.I))


_GO_AHEAD = re.compile(r"\b(?:procedi|vai(?:\s+avanti)?|fallo|fai\s+pure|(?:scrivi|prepara|redigi)(?:l[aoie]|mel[aoie])|"
                       r"mett[ei]l[aoie]\s+per\s+iscritto)\b", re.IGNORECASE)
_NO_CONTENT = re.compile(r"\b(?:ok(?:ay)?|va\s+bene|perfetto|grazie|bene|d'accordo|sì|si|dai|allora|pure|"
                         r"(?:con|su|secondo)\s+(?:quello|quanto|quella\s+linea|questa\s+linea|la\s+linea)"
                         r"(?:\s+che\s+ti\s+ho\s+detto|\s+detto|\s+discusso)?|come\s+(?:ti\s+ho\s+)?detto)\b",
                         re.IGNORECASE)
_STAYS_IN_CHAT = re.compile(r"\b(?:spieg\w*|dimmi|cosa\s+ne\s+pensi|prima|in\s+chat|non\s+(?:modificare|scrivere|"
                            r"ancora))\b", re.IGNORECASE)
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


ANONYMISE_WORDS = ("anonimizz", "oscura", "pseudonim", "come modello")
ANONYMISE = re.compile("|".join(re.escape(w) for w in ANONYMISE_WORDS), re.IGNORECASE)
