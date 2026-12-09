"""Explicit task constraints, independent of model suggestions and repair notes.

Only unmistakable reading requests close writes. Ambiguous continuations retain
the existing workflow; absence of a keyword is not evidence of intent.
"""
from __future__ import annotations

import re

from .intents import ASKS_FOR_WORK, UNCHANGED_DOCUMENT, separate_draft

_READ = re.compile(r"(?i)\b(?:spiegami|spiega|riassumi|dimmi|mi dici|cosa (?:chiede|mi chiede|significa)|"
                   r"quali (?:sono|rischi)|che cosa)\b")
# What the request wants given back in the chat ("Riporta in chat letteralmente la conclusione…", "mi serve in chat"):
# the open document is not where it goes (q8_hard iniezione: 6 of 25 edited it, one renaming it as a note in the
# attachment said). Never the chat as the place of past talk ("quanto detto in chat").
_IN_CHAT = re.compile(r"(?i)\b(?:riport|rispond|cit|dimm|elenc|indic|mostr|trascriv|copi|mett|damm|fornisc|restituisc|"
                      r"serv)\w*\s+(?:[\w'’]+\s+){0,3}?in (?:questa )?chat\b")
_QUESTION = re.compile(r"^\s*(?:(?:ora|adesso|invece|quindi|ma|e)\b[,\s]+)*(?:qual[ei]?|quando|quanto|quanti|dove|chi|che cosa|cosa)\b", re.IGNORECASE)
_FOLLOWUP = re.compile(r"^\s*e\s+(?:(?:il|la|lo|i|gli|le)\s+|l['’])[^?!.;]+\?\s*$", re.IGNORECASE)
# A question about the matter: «La penale è manifestamente eccessiva?», «Secondo te le difese reggono?», «È
# applicabile l'art. 1384 c.c.?», «Puoi verificare se la memoria cita la data?». It is an order when it asks for work:
# a work verb put to the assistant in any form («Mi prepari…?», «Puoi ridurre…?», «Possiamo inserire…?», «Puoi
# controllare e correggere…?») or in the second person or the first plural («La aggiorni?», «Lo correggiamo?»).
# 09-12: after «Prepara una memoria…» and «Aggiungi un paragrafo…» intake carried those orders to such questions, and
# five of seven were written into the memoria or into a new document.
_STATEMENT = re.compile(r"[.!;:](?:\s+[A-ZÀ-Ý«\"]|\s*$)")
_WORK_STEMS = ("prepar", "redig", "scriv", "cre", "predispon", "stend", "elabor", "simul", "aggiorn", "aggiung",
               "modific", "corregg", "rived", "inser", "inserisc", "togl", "elimin", "rimuov", "cancell", "sostitu",
               "sostituisc", "riduc", "impost", "mett", "complet", "integr", "spost", "camb", "accorc", "anonimizz",
               "evidenz", "sottoline", "esport", "salv", "compil", "sistem", "riformul", "traduc")
_YOU_WORK = re.compile(rf"\b(?:(?:{'|'.join(_WORK_STEMS)})h?(?:i|iamo)|fai|facciamo)\b", re.IGNORECASE)
# Something new to open is work («mi apri una nuova bozza?»); the one there to open is reading.
_NEW = r"\s+(?:un|una|un['’]|nuov[oa])\b"
# Any form, within three words of the one who is asked: «cre» only as creare is conjugated (never «credito»), «camb»
# never as «cambiale».
_ASKED_STEMS = tuple(s for s in _WORK_STEMS if s not in {"cre", "camb"}) + (
    "cre[aio]", "cambi(?!al)", "ridur", "tradu", "fa(?:i|re|rl[aoie]|rmi|cciamo)", rf"apr[ie]\w*{_NEW}")
_WORK_ASKED = re.compile(r"\b(?:puoi|potresti|potete|potreste|possiamo|potremmo|riesci|riusciresti|vuoi|vorresti|mi|"
                         rf"me\s+l[aoie]|ce\s+l[aoie])\s+(?:[\w'’]+\s+){{0,2}}?(?:{'|'.join(_ASKED_STEMS)})\w*",
                         re.IGNORECASE)
# Asking to be shown is reading too: «ok, mi apri nel pannello laterale la scheda privata» (09-12) went to the editor
# as an edit of the open memoria. Never an order to open something new («mi apri una nuova bozza»).
_SHOW = re.compile(rf"\b(?:mi apri|aprimi|mostrami|mi mostri|fammi vedere)\b(?!{_NEW})", re.IGNORECASE)


def _asks_work(request: str) -> bool:
    return bool(_WORK_ASKED.search(request) or _YOU_WORK.search(request))


def matter_question(request: str) -> bool:
    """Questions alone, about the matter, that ask for no work on it."""
    request = request.strip()
    return request.endswith("?") and not _STATEMENT.search(request) and not _asks_work(request)


_ANSWER_FORMAT = re.compile(r"[?.!]\s*scrivi\s+(?:in chat\s+)?(?:solo|soltanto)\s+"
                            r"(?:la data|la cifra|il numero|il nome|la risposta|una frase)\s*[.!]?\s*$", re.IGNORECASE)
# Never the words of the law the stems begin («applicabile», «applicazione», «cancellazione», «firmatario»,
# «salvaguardia»): a question about them asks nothing to be written.
_EDIT_VERB = re.compile(r"\b(?:sostituisci|compila|evidenzia|sottolinea|elimina|rimuovi|esporta|inserisci|"
                        r"applica(?!bil|zion)|salva(?!guard)|firma(?!tari)|annota|cancella(?!zion)|formatta|sposta)\w*",
                        re.IGNORECASE)
# "non cambiare altro", "senza modificare il resto" limit an edit to its place: they do not forbid it.
_NO_WRITE = re.compile(r"(?i)\b(?:(?:non|senza) (?:modificare|cambiare)\b(?!\s+(?:(?:nient|null)['’]\s*altro|altro|"
                       r"(?:il |tutto il )?resto|(?:le |gli |tutte le |tutti gli )?altr[eio])\b)|"
                       rf"solo (?:lettura|spiegazione)\b|{UNCHANGED_DOCUMENT})")
_INSPECT_MATERIAL = re.compile(r"\b(?:analizza|esamina|confronta)\s+(?:il fascicolo|gli allegati|i documenti|"
                               r"il documento|la pratica)\b", re.IGNORECASE)
_OUTPUT = re.compile(r"\b(?:dammi|fornisci(?:mi)?|consegna(?:mi)?|restituisci(?:mi)?|ottieni)\s+"
                     r"(?:una?|il|la)\s+(?:bozza|relazione|parere|nota|atto|memo|tabella|file|pdf)\b", re.IGNORECASE)


# A standalone confirmation or inspection, including its object and timing. A second
# imperative in the same turn falls outside this grammar and keeps its own intent.
_RECHECK = re.compile(
    r"(?ix)(?:(?:ne\s+)?sei\s+sicur[oa]|(?:me\s+lo\s+)?confermi)[?!. ,]*"
    r"|(?:per\s+favore\s+)?(?:puoi\s+)?(?:ri)?(?:controlla(?:re)?|verifica(?:re)?|leggi|leggere)"
    r"(?:\s+(?:tutt[oa]|bene|prima|ancora|di\s+nuovo|un['’]altra\s+volta|"
    r"(?:il|la)\s+(?:documento|bozza|risposta)|(?:il\s+)?lavoro\s+svolto|di\s+procedere))*[?!. ,]*")


def verification_request(request: str) -> bool:
    remaining = request.strip()
    matched = False
    while remaining and (match := _RECHECK.match(remaining)):
        matched = True
        remaining = remaining[match.end():].lstrip()
    return matched and not remaining


def read_only(request: str, *, document_questions: bool = True) -> bool:
    if _NO_WRITE.search(request):
        return not separate_draft(request)
    if verification_request(request):
        return True
    request = _ANSWER_FORMAT.sub("?", request)
    return bool((_READ.search(request) or _IN_CHAT.search(request) or _SHOW.search(request) and not _asks_work(request)
                 or _INSPECT_MATERIAL.search(request) and not _OUTPUT.search(request)
                 or document_questions and "?" in request and (_QUESTION.search(request) or _FOLLOWUP.fullmatch(request)
                                                               or matter_question(request)))
                and not (ASKS_FOR_WORK.search(request) or _EDIT_VERB.search(request)))
