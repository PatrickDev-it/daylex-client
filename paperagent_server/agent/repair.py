"""A correction remains subordinate to the immutable current user task."""
from __future__ import annotations

import json
from typing import Any

from ..casefile.references import citation_map
from ..kit.rules import system_note
from ..kit.textmatch import sentence_spans
from .runstate import Plan

_MARKER = "Controllo interno sul candidato precedente, non un nuovo incarico. "


def replace_candidate(messages: list[dict[str, Any]], plan: Plan, candidate: str, issue: str,
                      shown: str = "") -> None:
    """Keep one rejected draft, without removing intervening tool calls or their receipts. `shown` is what the
    lawyer already reads of it (rfc/040): the repair goes on from there."""
    if (len(messages) >= 2 and messages[-1].get("role") == "user"
            and str(messages[-1].get("content", "")).startswith(_MARKER)
            and messages[-2].get("role") == "assistant" and not messages[-2].get("tool_calls")):
        del messages[-2:]
    messages.extend([{"role": "assistant", "content": candidate},
                     {"role": "user", "content": repair_message(plan, issue, shown)}])


# Enough of the end of the shown text for the model to find the point it goes on from.
SHOWN_TAIL_CHARS = 200


def shown_note(shown: str) -> str:
    """The reply the lawyer already reads (rfc/040), told to a step that goes on from it."""
    tail = " ".join(shown.split())[-SHOWN_TAIL_CHARS:]
    return (f"L'avvocato legge già la tua risposta fino a «…{tail}»: quella parte è verificata e resta. Non ripeterla "
            "e non riassumerla: scrivi solo il seguito da quel punto. ")


# A targeted repair (rfc/046 C3): the room for each sentence written again, and the most of the reply it may touch -
# past it, the whole reply is written again as before.
AMEND_SENTENCE_CHARS = 600
AMEND_SENTENCE_TOKENS = 200
AMEND_MAX_SHARE = 0.5


def reply_sentences(text: str) -> list[tuple[int, int]]:
    """Where each sentence of a reply is: a mark ends one only before a space or the end, never inside a file name
    or a citation ("[atto.pdf, p. 2]")."""
    spans: list[tuple[int, int]] = []
    for start, end in sentence_spans(text):
        if spans and spans[-1][1] < len(text) and not text[spans[-1][1]].isspace():
            start = spans.pop()[0]
        spans.append((start, end))
    return spans


def contested_spans(text: str, failing: list[bool]) -> list[tuple[int, int]] | None:
    """Where the sentences of `text` that fail on their own are (`failing`, one per reply_sentences), when a
    targeted repair is worth it: some sentence fails, and they are at most AMEND_MAX_SHARE of the text. Else None."""
    spans = [span for span, bad in zip(reply_sentences(text), failing, strict=True) if bad]
    if not spans or sum(end - start for start, end in spans) > AMEND_MAX_SHARE * len(text):
        return None
    return spans


def amend_message(plan: Plan, contested: list[tuple[str, str]]) -> str:
    """The request of a targeted repair: only the contested sentences, each with what the check found in it."""
    listed = "\n".join(f"{n}. «{sentence}» - {issue}" for n, (sentence, issue) in enumerate(contested, 1))
    return system_note("nella risposta che hai appena scritto queste frasi non superano il controllo della "
                       "provenienza:", listed,
                       "Riscrivi solo queste frasi, nello stesso ordine: ognuna prende il posto della sua nella "
                       "risposta, che per il resto resta com'è e la circonda. Correggi solo il punto segnalato: "
                       "attribuisci l'affermazione alla fonte giusta tra quelle qui sopra, oppure togli ciò che nessuna "
                       "fonte regge. Una frase che non si può correggere diventa vuota. Per ogni citazione ripeti "
                       "[S1, p. N] con la chiave della fonte corretta.", citation_map(plan.doc_names))


def amend_schema(count: int) -> dict[str, Any]:
    return {"type": "object", "properties": {"frasi": {
        "type": "array", "minItems": count, "maxItems": count,
        "items": {"type": "string", "maxLength": AMEND_SENTENCE_CHARS}}}, "required": ["frasi"]}


def splice(text: str, spans: list[tuple[int, int]], rewrites: list[str]) -> str:
    """`text` with each span replaced by its rewrite; a sentence written as nothing leaves with its space."""
    out, last = [], 0
    for (start, end), new in zip(spans, rewrites, strict=True):
        out += [text[last:start], new.strip()]
        last = end if new.strip() else end + len(text[end:]) - len(text[end:].lstrip(" "))
    return "".join([*out, text[last:]])


def repair_message(plan: Plan, issue: str, shown: str = "") -> str:
    context = {"richiesta_corrente": plan.request or plan.prompt,
               "riferimenti_disponibili": list(plan.doc_names.values()), "problemi": issue}
    task = ("Rispondi integralmente alla richiesta corrente qui sotto, correggendo solo i problemi segnalati. "
            if not shown.strip() else
            shown_note(shown) + "Correggi nel seguito i problemi segnalati. Ciò che il controllo ha fermato non è mai "
            "stato mostrato all'avvocato: non nominarlo, non scusartene e non dire che hai corretto qualcosa. ")
    return (
        _MARKER + task +
        "Non sostituire la risposta con il resoconto del controllo o con scuse. "
        "Una correzione della chat non richiede modifiche all'atto. "
        "Per ogni citazione ripeti [S1, p. N] con la chiave della fonte corretta; mai la sola pagina.\n"
        + citation_map(plan.doc_names) + "\n"
        + json.dumps(context, ensure_ascii=False)
    )
