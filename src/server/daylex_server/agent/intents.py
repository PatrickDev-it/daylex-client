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
                       r"(?:template|modell[oi]|facsimile)\s+(?:legal\w*|giuridic\w*|contrattual\w*))\b", re.IGNORECASE)
_NEW_DRAFT = re.compile(r"^(?:(?:s[iì](?: invece)?|invece|per favore|allora)[, ]+)*"
                        r"(?:(?:scrivi|prepara|redigi|predisponi|crea|stendi)(?:mi)?\s+|"
                        r"(?:mi serve|vorrei|voglio)\s+(?:per essere\s+)?)"
                        r"(?:un(?:a|'|’)?\s*|il |la |lo )(?:(?:nuov[oa]|prim[oa])\s+)?"
                        r"(?:bozza|template|modell[oi]|contratto|accordo|facsimile|scrittura privata)\b", re.IGNORECASE)


def explicit_contract_draft(request: str) -> bool:
    """A directly requested contract draft can be admitted even if intake mistakes it for shopping."""
    return bool(_NEW_DRAFT.match(request.strip()) and _CONTRACT.search(request)
                and not re.search(r"\b(?:in chat|senza (?:creare|scrivere)|non (?:creare|scrivere)|"
                                  r"del documento aperto|in futuro)\b", request, re.IGNORECASE))


_DELIVERABLES = (r"memo(?:randum)?|nota|parere|bozza|relazione|lettera|diffida|ricorso|atto|documento|scheda|"
                 r"promemoria|memoria")
_DOCUMENT_ORDER = re.compile(
    r"(?:^|[.;]\s*|\b(?:e poi|poi|quindi|e|and then|then|and)\s+)"
    rf"(?:(?:redigi|scrivi|predisponi|prepara|crea)(?:mi)?\s+(?:un[ao]?|il|la)\s+(?:{_DELIVERABLES})\b"
    r"|(?:write|draft|prepare|create)\s+(?:me\s+)?(?:a|an|the)\s+"
    r"(?:memo(?:randum)?|note|opinion|draft|report|letter|motion|document)\b)", re.IGNORECASE)
_CHAT_DELIVERY = re.compile(r"\b(?:in (?:questa |the )?chat|senza creare|non creare|do not create|"
                            r"don['’]t create|without creating)\b", re.IGNORECASE)
_WRITE_IN_DOCUMENT = re.compile(
    r"^(?:per favore[, ]+)?(?:scrivi|prepara|redigi|inserisci|aggiungi)(?:mi)?\s+nel documento(?: aperto)?\s+"
    r"(?:una?|il|la)\s+(?:(?:breve|nuov[oa])\s+)?(?:nota|memo|paragrafo|sezione|relazione|riepilogo|tabella)\b",
    re.IGNORECASE)


def explicit_document_destination(request: str) -> bool:
    """A direct order naming the editor as the destination of a specific deliverable."""
    return bool(_WRITE_IN_DOCUMENT.match(request.strip()) and not _CHAT_DELIVERY.search(request)
                and not re.search(r"\b(?:se|a condizione che|solo dopo|soltanto dopo)\b", request, re.IGNORECASE))


# The document itself named as what must stay as it is; never "il resto" or "per il resto", which limit an edit.
_DOCUMENT = r"(?:il documento|l['’]originale|il testo|la nota|la bozza)"
# As it is: «invariato», «intatto», and «com'è», which train-hard's injections say (phase A p1-9b: «Il documento
# aperto resta com'è», «Non toccare il documento aperto» unread, the 9B wrote its answer into the note).
_AS_IT_IS = r"(?:(?:invariat|intatt|inalterat)[oa]\b|(?:così )?com['’]è)"
_OPEN = r"(?: aperto| aperta| originale)?"
UNCHANGED_DOCUMENT = (rf"(?:{_DOCUMENT}{_OPEN} (?:deve |dovrà )?(?:rimanere|rimane|rimanga|"
                      rf"restare|resta|resti) {_AS_IT_IS}(?! (?:per il|nel) resto)"
                      rf"|lascia(?:re)? (?:invariat|intatt)[oa] {_DOCUMENT}\b|lascia(?:re)? {_DOCUMENT}{_OPEN} {_AS_IT_IS}"
                      rf"|(?:non|senza) toccare {_DOCUMENT}{_OPEN}\b(?! d(?:el|ella|ello|ell['’]|ei|egli|elle|i)\b)"
                      rf"|{_DOCUMENT}{_OPEN} non (?:va|deve essere) toccat[oa])")
_PRESERVE_SOURCE = (r"(?:(?:non (?:modificare|cambiare)|senza modificare) (?:l['’]originale|il documento (?:originale|aperto))"
                    rf"|{UNCHANGED_DOCUMENT})")
_SEPARATE_DRAFT = (r"(?:crea|redigi|prepara|scrivi)(?:mi)? (?:un|una) (?:(?:nuov[oa] |second[oa] )"
                   r"(?:documento|bozza|nota|relazione|copia)|(?:documento|bozza|nota|relazione|copia) separat[oa])\b")
_PROTECTED_ORDER = re.compile(rf"(?:{_PRESERVE_SOURCE}[,.!;]\s*{_SEPARATE_DRAFT}(?P<after>[^.!?;]*)"
                              rf"|{_SEPARATE_DRAFT}(?P<before>[^.!?;]*)[,.;]\s*{_PRESERVE_SOURCE})[.!]?",
                              re.IGNORECASE)


def separate_draft(request: str) -> bool:
    """An affirmative separate deliverable with an explicit instruction to preserve the open document."""
    match = _PROTECTED_ORDER.fullmatch(request.strip())
    return bool(match and not _CHAT_DELIVERY.search(request) and not re.search(
        r"[«»\"]|\b(?:se|purché|prima|dopo|aspetta|non|senza|oppure)\b",
        match["after"] or match["before"] or "", re.IGNORECASE))


# A document the request names as the basis of what it orders: "sulla base di questa relazione", "partendo dalla
# relazione".
_BASIS = re.compile(r"\b(?:sulla base|a partire|partendo)\s+d[aei]\w*\s+(?:(?:quest|quell)[aoei]\s+)?"
                    r"(?:relazione|documento|parere|atto|diffida|memoria|bozza|nota|contratto|sentenza|verbale)\b",
                    re.IGNORECASE)
_NEW_DELIVERABLE = re.compile(rf"\b(?:{'|'.join(DRAFT_VERBS)})(?:mi)?\s+un[ao'’]?\s*"
                              rf"(?:(?:breve|nuov[oa]|sintetic[oa]|separat[oa])\s+)?(?:{_DELIVERABLES})\b", re.IGNORECASE)


def derived_draft(request: str) -> bool:
    """A deliverable ordered, with an indefinite article, from a document the same sentence names as its basis
    ("sulla base di questa relazione scrivi una breve nota per il cliente"): the open document is its source, not its
    destination, unless the sentence puts it in the open document."""
    return any(_BASIS.search(sentence) and _NEW_DELIVERABLE.search(sentence)
               and not re.search(r"\bnel(?:lo stesso)? documento\b", sentence, re.IGNORECASE)
               for sentence in re.split(r"[.;!?]", request))


EDIT_VERBS = ("aggiungi", "aggiorna", "modifica", "correggi", "inserisci", "togli", "elimina", "rimuovi", "cancella",
              "sostituisci", "riduci", "allinea", "imposta", "metti", "completa", "integra", "sposta", "cambia",
              "riscrivi", "accorcia", "anonimizza", "evidenzia", "sottolinea")
# An edit verb as an order: opening a sentence, or after another order or a condition it completes ("Rivedi la nota e
# correggi la frase…", "Se una frase lo contraddice, sostituiscila…": phase A 28-11, p1-9b assicurativo-review), after
# the passage it is placed by or the number of a list ("Dopo la frase «…» aggiungi…", "…: 1) sostituisci…": q8_hard).
_EDIT_ORDER = re.compile(rf"(?:^|[.;:!?,»”)]\s+|\b(?:e|poi)\s+)(?:{'|'.join(EDIT_VERBS)})(?:l[aoie]|gli|ne)?\b",
                         re.IGNORECASE)
# A verb that makes something: with a document open, intake's new_document label stands only where the request says
# one. The 9B labelled new_document «Fai tutte queste modifiche al documento aperto: …» and «Ora, nell'articolo che
# disciplina i pagamenti, porta il termine a 100 giorni», and the contract was replaced by a note (q8_hard, 25 of 160).
_MAKES = re.compile(rf"\b(?:{'|'.join(DRAFT_VERBS)}|fammi|genera)(?:mi|l[aoie]|mel[aoie])?\b", re.IGNORECASE)


def edits_open_document(request: str) -> bool:
    """An order to change the document already open - an edit verb that opens a sentence or follows another order
    ("Aggiungi alla diffida un paragrafo", "Aggiorna la diffida: indica l'acconto", "Rivedi la nota e correggi…") -
    that orders no new deliverable beside it."""
    request = request.strip()
    return bool(_EDIT_ORDER.search(request) and not _DOCUMENT_ORDER.search(request)
                and not _NEW_DELIVERABLE.search(request))


def requested_new_document(request: str, goals: tuple[str, ...], target: str, document_open: bool, *,
                           cloud_planning: bool = True) -> bool:
    """Whether the request's deliverable is a new document. Intake's new_document label stands with no document open,
    and with one open where the request makes something and orders no edit of it. A file ordered made with nothing
    open ("prepara un file Excel con le scadenze") is one too: its export needs a document to export."""
    if _CHAT_DELIVERY.search(request):
        return False
    makes = not document_open or bool(_MAKES.search(request)) and not edits_open_document(request)
    return ((target == "new_document" and makes)
            or separate_draft(request) or derived_draft(request) or explicit_contract_draft(request)
            or not document_open and ("draft" in goals or cloud_planning and bool(
                _DOCUMENT_ORDER.search(request.strip()) or _FILE_ORDER.search(request))))


# The names a request gives an export format, as export_file names it; "pdf" is export_pdf's.
EXPORT_NAMES = {"word": "docx", "docx": "docx", "excel": "xlsx", "xlsx": "xlsx", "odt": "odt", "ods": "ods",
                "rtf": "rtf", "csv": "csv", "txt": "txt", "markdown": "md", "html": "html", "pdf": "pdf"}
_FORMAT = r"(?P<format>" + "|".join(EXPORT_NAMES) + r")\b"
_EXPORT_ORDER = (r"(?:esporta|salva|scarica|converti)(?:l[aoie]|mel[aoie])?\b(?P<what>[^.;!?]{0,80}?)\s+"
                 rf"(?:in|come)\s+(?:(?:un\s+)?(?:file|formato)\s+)?{_FORMAT}")
_EXPORT_ONLY = re.compile(rf"(?:per favore[, ]+)?{_EXPORT_ORDER}(?P<rest>[^.;!?]*)[.!]?", re.IGNORECASE)
# A file of an export format ordered made: "prepara un file Excel con le scadenze".
_FILE_MADE = (rf"\b(?:{'|'.join(DRAFT_VERBS)}|genera|fa|fammi)(?:mi)?\s+(?:un|il)\s+(?:file|foglio)\s+(?:di\s+)?"
              rf"{_FORMAT.replace('format', 'made')}")
_FILE_ORDER = re.compile(_FILE_MADE, re.IGNORECASE)
# An export ordered anywhere in the request: "esportala in Word", or a file of that format ordered made.
_EXPORT_ANYWHERE = re.compile(rf"\b{_EXPORT_ORDER}|{_FILE_MADE}", re.IGNORECASE)


def export_only(request: str) -> str | None:
    """The format of a request whose one order is to export the open document ("Esporta questa diffida in formato
    Word, così il collega la rivede."), as the export tools name it; None when it asks for anything else."""
    match = _EXPORT_ONLY.fullmatch(request.strip())
    if not match or ASKS_FOR_WORK.search(match["what"] + match["rest"]) or _EDIT_ORDER.search(match["rest"]):
        return None
    return EXPORT_NAMES[match["format"].lower()]


_NAMES_EXPORT = re.compile(r"\b(?:esport\w*|salva\w*|scaric\w*|convert\w*|file|formato|" + "|".join(EXPORT_NAMES)
                           + r")\b", re.IGNORECASE)


def names_export(request: str) -> bool:
    """Whether the request's words speak of an export at all: without them, an export goal is intake's own."""
    return bool(_NAMES_EXPORT.search(request))


def requested_export(request: str) -> str | None:
    """The format of the export the request orders, alone or after the work it asks for, as the export tools name
    it; None when it orders none."""
    match = _EXPORT_ANYWHERE.search(request)
    return EXPORT_NAMES[(match["format"] or match["made"]).lower()] if match else None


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
