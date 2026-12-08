"""Bound a retry to one write the editor declared not applied and an unchanged editor snapshot; settle a write the
app never answered from the readback that follows it (rfc/073)."""

import re
from dataclasses import replace
from typing import Any

from ..tools import MUTATING
from .checks import Call, apply, without_ids

# Told for the calls of a message after a write the app did not answer: none of them reached the app.
NOT_SENT = ("Non inviata: l’app non ha risposto in tempo a una modifica precedente di questo messaggio, e il server "
            "rilegge il documento prima di ogni altra operazione.")
UNSETTLED_NOTE = ("L’app non ha confermato una modifica precedente e la rilettura non chiarisce se è stata applicata: "
                  "non inviare altre modifiche. Spiega all’utente che deve controllare il documento nell’editor.")


def unanswered() -> dict[str, Any]:
    """The result of a call the app did not answer within the tool timeout: it may have run, or run later."""
    return {"ok": False, "summary": "L’app non ha restituito il risultato in tempo: non è noto se l’operazione sia "
                                    "stata eseguita.", "data": {"effect": "unknown"}}


def unsettled(call: Call) -> bool:
    """A write whose effect on the document is not known: the app never answered it, and no readback settled it."""
    data = call.result.get("data")
    return call.name in MUTATING and not call.ok and isinstance(data, dict) and data.get("effect") == "unknown"


def settled(document: dict[str, Any] | None, calls: list[Call]) -> dict[str, Any] | None:
    """The result of the unanswered write before the readback that ends `calls`, as that readback shows it: applied
    when the document is as the write leaves it, not applied and retryable when it is as before the write; None,
    still unknown, when it is neither, when the write changes nothing the replay can see, or when the readback
    failed. Documents compare without ids, each through the same replay."""
    if len(calls) < 2:
        return None
    *earlier, write, observed = calls
    snapshot = observed.result.get("data")
    if (not unsettled(write) or observed.name != "read_document" or observed.result.get("ok") is not True
            or not isinstance(snapshot, dict)):
        return None
    before = without_ids(apply(document, earlier))
    after = without_ids(apply(document, [*earlier, replace(write, result={"ok": True})]))
    seen = without_ids(apply(snapshot, []))
    if before == after:
        return None
    if seen == after:
        return {"ok": True, "summary": "L’app non ha risposto in tempo, ma la rilettura del documento mostra la "
                                       "modifica applicata."}
    if seen == before:
        return {"ok": False, "summary": "L’app non ha risposto in tempo e la rilettura mostra il documento invariato: "
                                        "modifica non applicata.", "data": {"effect": "not_applied", "retryable": True}}
    return None


def transient_failure(call: Call) -> bool:
    """A write the editor did not apply and declared retryable."""
    if call.name not in MUTATING or call.result.get("ok") is not False:
        return False
    data = call.result.get("data")
    if isinstance(data, dict):
        return data.get("effect") == "not_applied" and data.get("retryable") is True
    # Older hosts only acknowledge a non-applied retryable operation in their summary.
    summary = str(call.result.get("summary", ""))
    return bool(re.match(r"errore (?:transitorio|temporaneo)\b", summary, re.IGNORECASE)
                and re.search(r"\b(?:modifica|operazione) non (?:applicata|eseguita)\b", summary, re.IGNORECASE)
                and re.search(r"[.;:]\s*riprova\b", summary, re.IGNORECASE))


def unread_retry(calls: list[Call], name: str) -> bool:
    """A write sent again right after the editor declared it retryable and did not apply it, with no readback between:
    the readback `retry_verified` holds the retry to is the server's own, as after a reminder (phase A 28-11,
    q8-train-hard *-recovery: Gemma 4 12B sent the same update_block three times, each refused for want of a
    read_document it never sent, and the run ended stuck)."""
    return bool(calls) and calls[-1].name == name and transient_failure(calls[-1])


# Told after the run itself read the document back, unchanged, behind a write the editor did not apply.
RETRY_NOTE = ("L’editor non ha applicato la modifica per un errore transitorio e la rilettura mostra il documento "
              "invariato: ripeti la stessa chiamata una sola volta. ")


def delivery_reminders(calls: list[Call], sent_back: bool = False) -> int:
    """How many times a run may remind the model of an edit it has not delivered: once, and once more when a write
    was not applied - the editor declared it retryable, or the server sent it back saying what to send instead (q8
    fix13 penale_impresa-review: the 9B, reminded once, rewrote the sentence asked word for word, was sent back with
    the words, and replied that it had corrected it)."""
    return 1 + (sent_back or any(transient_failure(c) for c in calls))


def retry_verified(document, calls, name, args):
    """The same write once more: it failed transiently, nothing else was written in this run, and the readback
    that followed shows the document exactly as the request sent it."""
    if name not in MUTATING or not document or len(calls) < 2:
        return False
    *earlier, failed, observed = calls
    return (failed.name == name and failed.args == args and transient_failure(failed)
            and observed.name == "read_document" and observed.result.get("ok") is True
            and observed.result.get("data") == document
            and not any(c.name in MUTATING and (c.ok or c.args == args) for c in earlier))
