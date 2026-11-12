"""What a request asks for, read the same way by the guides that answer it and the checks that judge the answer:
a paragraph that asks for work, a request to anonymise. Two readings of one request would give a guide the
checks then refuse, or let through what the guide forbids."""

from __future__ import annotations

import re

# The verbs a lawyer opens a request for work with: "redigi l'atto", "aggiungi una riga", "correggi le cifre".
WORK_VERBS = ("redigi", "prepara", "scrivi", "crea", "predisponi", "stendi", "elabora", "simula", "aggiorna",
              "aggiungi", "modifica", "correggi", "riscrivi", "rivedi")
_VERBS = "|".join(WORK_VERBS)
# Anywhere in a paragraph: "Ti chiedo di redigere ..." is a request for work.
ASKS_FOR_WORK = re.compile(rf"\b(?:{_VERBS})\w*", re.IGNORECASE)
# As the paragraph's first word: the request resumes after a block of notes.
OPENS_WITH_WORK = re.compile(rf"^\W*(?:{_VERBS})\b", re.IGNORECASE)

# Anonymising a document, or turning it into a model: the guide's triggers, as words of the lowercased request.
ANONYMISE_WORDS = ("anonimizz", "oscura", "pseudonim", "come modello")
ANONYMISE = re.compile("|".join(re.escape(w) for w in ANONYMISE_WORDS), re.IGNORECASE)
