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


# Anonymising a document, or turning it into a model: the guide's triggers, as words of the lowercased request.
ANONYMISE_WORDS = ("anonimizz", "oscura", "pseudonim", "come modello")
ANONYMISE = re.compile("|".join(re.escape(w) for w in ANONYMISE_WORDS), re.IGNORECASE)
