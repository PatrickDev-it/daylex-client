"""The moments no agent step writes about - a refusal, an interruption, a failure - that the voice tells (rfc/039).

Each is a `Say`: a `Situation` and its facts. `SITUATIONS` tells the model what happened and what the
lawyer can do; voice.py has a model write the sentence from that, so no text here is ever shown.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum


class Situation(StrEnum):
    OUT_OF_SCOPE = "out_of_scope"
    MISSING_OPERATION = "missing_operation"
    CONTEXT_FULL = "context_full"
    LAST_EDIT_FAILED = "last_edit_failed"
    LENGTH_LIMIT = "length_limit"
    STUCK = "stuck"
    STEP_LIMIT = "step_limit"
    EDITS_APPLIED = "edits_applied"
    MODEL_ERROR = "model_error"
    UNVERIFIED_REFERENCES = "unverified_references"
    SERVICE_UNAVAILABLE = "service_unavailable"
    TOO_LARGE = "too_large"
    BUSY = "busy"
    ANALYSIS = "analysis"


# What happened, already, and what the lawyer can do: the event the model tells, never a sentence to show.
SITUATIONS: dict[Situation, str] = {
    Situation.OUT_OF_SCOPE: (
        "La richiesta non è stata svolta perché è estranea al lavoro di uno studio legale. L'avvocato può chiedere "
        "atti, documenti o ricerche giuridiche, anche collegati a ciò che ha chiesto se c'è una questione legale."),
    Situation.MISSING_OPERATION: (
        "La richiesta non è stata svolta perché chiede un'operazione che l'app non sa eseguire (i fatti dicono quale, "
        "se nota). L'avvocato può chiederti di preparare il documento o l'analisi giuridica che servono."),
    Situation.CONTEXT_FULL: (
        "Il lavoro sulla richiesta si è interrotto prima della fine perché il materiale da tenere presente è "
        "diventato troppo ampio. Nel documento restano le modifiche indicate in FATTI. L'avvocato può indicare il "
        "prossimo punto da trattare."),
    Situation.LAST_EDIT_FAILED: (
        "L'ultima modifica al documento non è riuscita; nel documento restano le modifiche indicate in FATTI. "
        "L'avvocato può chiedere di completarlo."),
    Situation.LENGTH_LIMIT: (
        "La risposta appena data si è interrotta per il limite di lunghezza ed è incompleta. L'avvocato può "
        "chiedere di proseguire."),
    Situation.STUCK: (
        "Il lavoro sulla richiesta si è fermato perché ripeteva gli stessi tentativi senza progressi. L'avvocato può "
        "indicare il singolo punto da affrontare per primo."),
    Situation.STEP_LIMIT: (
        "Il lavoro sulla richiesta si è fermato al numero massimo di passaggi ed è incompleto. Di' quali modifiche "
        "restano nel documento, come indicate in FATTI. L'avvocato può indicare il prossimo punto da trattare."),
    Situation.EDITS_APPLIED: (
        "Ciò che l'avvocato ha chiesto è stato fatto: le modifiche indicate in FATTI sono applicate al documento. "
        "Non gli resta nulla da fare per questa richiesta."),
    Situation.MODEL_ERROR: (
        "La richiesta non è stata completata per un problema temporaneo del servizio. Nel documento restano le "
        "modifiche indicate in FATTI, se ce ne sono. L'avvocato può riprovare tra poco."),
    Situation.UNVERIFIED_REFERENCES: (
        "Una risposta era pronta ma non viene mostrata perché, dopo più tentativi, alcuni suoi riferimenti a norme, "
        "sentenze o citazioni non sono risultati verificabili nelle fonti: non che siano errati, né che siano quelli "
        "chiesti dall'avvocato. L'avvocato può indicare il passaggio da approfondire."),
    Situation.SERVICE_UNAVAILABLE: (
        "La richiesta non è stata svolta perché il servizio si sta avviando o è temporaneamente non disponibile. "
        "L'avvocato può riprovare tra poco."),
    Situation.TOO_LARGE: (
        "La richiesta non è stata svolta perché, con i documenti che porta, è troppo ampia per una volta sola. "
        "L'avvocato può indicare il punto prioritario e selezionare i documenti necessari."),
    Situation.BUSY: (
        "La richiesta non è stata avviata perché altre richieste dello stesso avvocato sono ancora in corso. "
        "L'avvocato può inviarla di nuovo tra pochi secondi."),
    Situation.ANALYSIS: (
        "L'analisi del materiale del caso è finita e la scheda con i collegamenti verificati compare sotto il "
        "messaggio. Riporta i numeri e le parti dei fatti e invita ad aprire la scheda; se i collegamenti sono zero "
        "l'avvocato può allegare gli atti mancanti o dire su cosa concentrarsi."),
}


@dataclass(frozen=True)
class Say:
    situation: Situation
    facts: str = ""


def preflight(status: int) -> Say:
    """What a refused preflight (admission.PreflightError) tells the lawyer: the model is down, or it is too much."""
    return Say(Situation.TOO_LARGE if status == 413 else Situation.SERVICE_UNAVAILABLE)
