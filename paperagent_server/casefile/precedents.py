"""Attachments that are case law of another trial, not acts of this case.

"Sono parte civile in un nuovo processo; la difesa invocherà Cass. SU 38343/2014", with that judgment attached:
its parties, dates and amounts belong to the other trial. Read as the case file, the model asked the court to annul
the judgment and claimed the confisca ordered there as our client's damages. A precedent is cited with its page
and distinguished on the facts; it is never challenged, and nothing of its trial becomes ours.
"""

from __future__ import annotations

import re
from typing import Any

from ..kit.amounts import amounts_in, has_amount, show_amount
from ..kit.rules import refusal
from ..kit.textmatch import collapse, fold, sentences
from ..legal.citations import ANY_RULING

_DECISION_KINDS = frozenset({"sentenza", "ordinanza"})
_DECISION_HEAD = 4000  # characters of an attachment searched for the marks of a judgment
_QUOTED_CHARS = 220  # of a refused sentence, as it is quoted back to the model
_DECISION_TEXT = re.compile(r"(?i)in\s+nome\s+del\s+popolo\s+italiano|corte\s+(?:suprema\s+)?di\s+cassazione|"
                            r"sezioni\s+unite|\bP\.\s?Q\.\s?M\b|ha\s+pronunciato\s+la\s+seguente")
# The request treats the judgment as case law ...
_INVOKED = re.compile(
    r"(?i)\binvoc\w*|\bprecedent[ei]\b(?!\s+(?:rispost|messagg|version|turn|chat|bozz|document|pagin|paragraf|"
    r"blocc|critic|richiest|modific|domand|punt))|giurisprudenz\w*|orientament\w*|ratio\s+decidendi|"
    r"distinguish\w*|principio\s+di\s+diritto|\b(?:nuovo|altro|diverso)\s+(?:processo|giudizio|procedimento)|"
    r"(?:processo|giudizio|procedimento)\s+(?:diverso|distinto)")
# ... or as the decision this case challenges.
_CHALLENGED = re.compile(r"(?i)\bimpugn\w*|\bappell\w*|\bgravame|\breclam\w*|ricorso\s+per\s+cassazione|"
                         r"avverso\s+(?:la|il|l['’])\s*(?:sentenza|ordinanza|provvedimento|decisione)")
# A sentence that speaks of the precedent rather than of our case.
ATTRIBUTED = re.compile(r"(?i)sentenz|pronunc|\bCort[ei]\b|Cassazion|Sezioni\s+Unite|precedent|"
                         r"quel(?:lo|la)?\s+(?:processo|giudizio|caso|procedimento)|ivi\b")
# "Voglia ... annullare la sentenza", "si chiede l'annullamento della sentenza (Cass. ...)".
_ASKS = re.compile(r"(?i)\bvoglia\b|\bchied\w*|\binsta\w*|\bdichiar\w*|\bdispor\w*|\bpronunc\w*|\bconclud\w*")
_UNDOES = re.compile(r"(?i)\bannull\w*|\briform\w*|\brevoc\w*|\bcassa(?:re|zione\s+con\s+rinvio)\b|"
                     r"\bcaducazion\w*|\bdisapplic\w*|\brinvio\s+al\s+giudice")
# "Le Sezioni Unite hanno annullato con rinvio la sentenza d'appello": what the precedent did, told as such.
_NARRATED = re.compile(r"(?i)\bha(?:nno)?\s+(?:\w+\s+){0,2}(?:annullat|riformat|revocat|cassat|dispost|dichiarat|"
                       r"pronunciat|confermat|condannat|liquidat)\w*")
# "La presente memoria impugna la sentenza (Cass. ...)"; "la sentenza impugnata" is what happened in that trial.
_IMPUGNS = re.compile(r"(?i)(?<!\bnon\s)\bimpugn(?:a|ano|iamo|are|endo|erà|eremo)\b")
# "La Corte ha erroneamente escluso": the guide distinguishes a precedent, it does not call it wrong.
_FAULTS_COURT = re.compile(r"(?i)\berroneament\w*|\bha(?:nno)?\s+sbagliat\w*|\berror\w*\s+(?:della|delle|di)\s+"
                           r"(?:Corte|Cassazione|Sezioni|sentenza)|\b(?:errat|illegittim)\w*\s+(?:la\s+)?"
                           r"(?:sentenza|decisione|pronuncia)")
# "condannare gli imputati al risarcimento di 500.000 euro, che in quel processo erano una confisca": a request.
_CLAIMS = re.compile(r"(?i)\bcondann\w*|\bliquid\w*|\bprovvisional\w*|a\s+titolo\s+di\s+risarc\w*|"
                     r"risarcimento\s+(?:dei|del)\s+dann\w*")


def _count(pattern: re.Pattern[str], text: str) -> int:
    return len(pattern.findall(text))


def _quoted(sentence: str) -> str:
    return collapse(sentence)[:_QUOTED_CHARS]


def find(conversation: str, cards: list[dict[str, Any]], texts: dict[int, str]) -> dict[int, str]:
    """{document number: how to cite it} for the attached decisions the lawyer treats as precedents.

    `conversation` is what the lawyer wrote (this request and the earlier ones), `texts` the full text of the
    attachments by number. Only when the conversation speaks of case law more than of a challenge: "la difesa
    invocherà la sentenza" is a precedent, "appello contro la sentenza" the decision of this case."""
    invoked = _count(_INVOKED, conversation)
    if not invoked or invoked <= _count(_CHALLENGED, conversation):
        return {}
    decisions = [c["index"] for c in cards
                 if c.get("kind") in _DECISION_KINDS or "cassazione" in (c.get("court") or "").lower()
                 or _DECISION_TEXT.search(texts.get(c["index"], "")[:_DECISION_HEAD])]
    if not decisions:
        return {}
    citations = [(collapse(m.group(0)), m.group(1), m.group(2)) for m in ANY_RULING.finditer(conversation)]
    found: dict[int, str] = {}
    for index in decisions:
        text = texts.get(index, "")
        named = next((label for label, number, _ in citations
                      if re.search(rf"(?<![\d/]){number}(?![\d])", text)), None)
        if named:
            found[index] = named
    if found:
        return found
    # A single attached decision and a conversation about case law: that one, cited as the lawyer wrote it.
    if len(decisions) == 1:
        return {decisions[0]: citations[0][0] if citations else "sentenza allegata"}
    return {}


def card_note(label: str) -> str:
    return (f" · PRECEDENTE di un altro processo ({label}): giurisprudenza invocata, NON un atto di questo caso - "
            f"parti, date, importi e fatti sono di quel processo; citalo come «{label}, p. N», mai come (doc. N); "
            f"non se ne chiede l'annullamento né la riforma")


def ours(conversation: str) -> str:
    """What the lawyer wrote about our case: without the sentences on the precedent. "I 500.000 euro non sono un
    risarcimento: sono la confisca confermata in quel processo" does not make 500.000 euro ours."""
    return " ".join(s for s in sentences(conversation) if not ATTRIBUTED.search(s))


def plain(text: str) -> str:
    """The words without the citations in brackets, as `textmatch.fold` compares them: "(doc. 1)" in the
    document is "(Cass. ...)" once rewritten."""
    return fold(re.sub(r"\([^)]*(?:\)|$)|^[^(]*\)", " ", text))


def misuse(text: str, precedents: dict[int, str], precedent_text: str, own_text: str,
           existing: str = "") -> str | None:
    """The refusal for a draft that challenges a precedent or makes its trial's amounts ours, else None.
    A sentence the document already has (`existing`) is not refused: an edit that fixes one thing and leaves it
    as it was does not make it worse, and refusing it would block the fix (the critique check names it)."""
    if not precedents:
        return None
    labels = ", ".join(dict.fromkeys(precedents.values()))
    before = plain(existing)
    fresh = [s for s in sentences(text) if not (before and plain(s) and plain(s) in before)]
    text = " ".join(fresh)
    for sentence in fresh:
        if _NARRATED.search(sentence):
            continue
        if _ASKS.search(sentence) and (undo := _UNDOES.search(sentence)) and ATTRIBUTED.search(sentence[undo.start():]):
            shown = _quoted(sentence)
            return refusal(f"«{shown}» chiede di annullare o riformare {labels}, che è un PRECEDENTE di un "
                    f"altro processo invocato dalla controparte, non un provvedimento di questo giudizio: nessun "
                    f"giudice di questo processo può annullarlo. Il precedente si neutralizza mostrando che i fatti su "
                    f"cui si regge la sua decisione sono diversi da quelli del nostro caso (distinguishing), con le "
                    f"prove che lo dimostrano. Riscrivi queste frasi e le conclusioni su questa base.")
    for sentence in sentences(text):
        if (found := _IMPUGNS.search(sentence)) and ATTRIBUTED.search(sentence[found.start():]):
            shown = _quoted(sentence)
            return refusal(f"«{shown}» tratta {labels} come la decisione da impugnare, ma è un PRECEDENTE di "
                    f"un altro processo invocato dalla controparte: non si impugna. Scrivi che la difesa lo invocherà "
                    f"e che va distinto sui fatti, con la pagina del passo che conta.")
        # The court is the subject: "la difesa sostiene erroneamente ..." is about the other side.
        if (found := _FAULTS_COURT.search(sentence)) and (ATTRIBUTED.search(sentence[:found.start()])
                                                       or ATTRIBUTED.match(found.group(0).split()[-1])):
            shown = _quoted(sentence)
            return refusal(f"«{shown}» dice che {labels} ha sbagliato («{found.group(0)}»). Un precedente "
                    f"invocato dalla controparte non si contesta come errato: riporta la sua ratio come la scrive la "
                    f"sentenza, nella sua vera direzione e con la pagina, e mostra in quali fatti il nostro caso è "
                    f"diverso.")
    alien = []
    for sentence in sentences(text):
        if ATTRIBUTED.search(sentence) and not (_CLAIMS.search(sentence) and not _NARRATED.search(sentence)):
            continue  # "la Corte ha confermato la confisca di 800.000 €": the precedent's own figure, as such
        for amount in sorted(amounts_in(sentence)):
            if has_amount(precedent_text, amount) and not has_amount(own_text, amount):
                alien.append(show_amount(amount))
    if alien:
        return refusal(f"{', '.join(dict.fromkeys(alien))} compare solo in {labels}, cioè nel processo del "
                f"precedente: non è un importo del nostro caso. Se serve citarlo, scrivi che è di quel processo e con "
                f"la qualificazione che gli dà la sentenza (es. confisca, risarcimento, provvisionale), con la pagina; "
                f"altrimenti toglilo. Per gli importi del nostro caso usa [importo da verificare].")
    return None
