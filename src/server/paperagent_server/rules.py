"""The two ways the server speaks to the model inside a run, and the rules several prompts state. The model learns
the wrappers from the system prompt: a tool result that starts "Non applicato:" was refused and must be sent again
fixed; a message in "(Sistema: ...)" comes from the server, not from the lawyer. One spelling, here."""

from __future__ import annotations

REFUSED = "Non applicato: "


def refusal(reason: str) -> str:
    """The error of a tool call the server did not apply: why, and what to send instead."""
    return REFUSED + reason


def system_note(*lines: str) -> str:
    """A message from the server to the model, one or more lines, in the wrapper the system prompt explains."""
    return "(Sistema: " + "\n".join(lines) + ")"


# Who speaks in a judgment: the map of a precedent and the guide for writing on one state it alike.
COURT_SPEAKS = ("Nel FATTO la sentenza racconta il processo: imputazioni, sentenze di merito, motivi delle parti; "
                "ciò che vi si legge si attribuisce a chi lo sostiene, mai alla Corte. La Corte decide e motiva nel "
                "DIRITTO e nel P.Q.M.; ma anche lì riferisce i giudici di merito e le parti, spesso per criticarli: "
                "decide il SOGGETTO della frase («la Corte torinese ipotizza», «la sentenza impugnata ritiene», «il "
                "ricorrente deduce» non sono la Corte), e l'intestazione del passo lo segnala con «riferisce anche».")
