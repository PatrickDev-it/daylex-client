"""Bound a retry to one write the editor declared not applied and an unchanged editor snapshot."""

import re

from ..tools import MUTATING
from .checks import Call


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
