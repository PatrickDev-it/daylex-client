"""Reviewed semantic codes permitted to leave this host, and the reasons the planner worker sends back instead."""

from enum import Enum, StrEnum


class WorkerReason(StrEnum):
    """Why the planner worker answered `{"error": reason}`, when the reason is not one `bounded_planner` gave (a
    `Cause`, or a provider's `Failure`)."""

    PROFILE = "profile"  # no usable planning profile for this holder on this host
    REQUEST = "request"  # the request line is not one the worker accepts
    SILENT = "worker"  # no reply, or one that is neither an answer nor a reason


class Goal(StrEnum):
    ANSWER = "answer"
    CLARIFY = "clarify"
    SUMMARIZE = "summarize"
    COMPARE = "compare"
    CALCULATE = "calculate"
    DRAFT = "draft"
    REVISE = "revise"
    ORGANIZE = "organize"
    EXPORT = "export"
    RESEARCH = "research"


class Action(StrEnum):
    EXTRACT = "extract_constraints"
    COMPARE = "compare_material"
    CALCULATE = "check_calculations"
    OUTLINE = "outline_deliverables"
    SEARCH = "search_local_library"
    MATRIX = "compare_reference_documents"
    CHECKLIST = "review_document_checklist"
    DELIVER = "deliver"


class Receipt(Enum):
    QUESTION = ("Per proseguire mi serve una precisazione. Trovi la domanda nella scheda privata.",
                "Ho lasciato una domanda nella scheda privata. La tua risposta mi permetterà di proseguire.")
    SOURCE_MATCHED = ("Ho ritrovato nella bozza i valori controllati sul documento di origine.",
                      "I valori confrontati con il documento di origine compaiono nella bozza.")
    SOURCE_PENDING = ("La corrispondenza dei dati richiesti con il documento di origine resta da verificare.",
                      "Ho ancora da verificare i dati della bozza rispetto al documento di origine.")
    CREATED = ("La bozza è stata creata nell’editor.", "L’editor ha confermato la creazione del documento.",
               "Puoi aprire la bozza nell’editor.", "La bozza è nell’editor, pronta per la tua lettura.")
    FIELD = ("L’editor ha confermato la sostituzione richiesta.", "Puoi rileggere il testo sostituito nel documento.",
             "Ho ricevuto conferma della sostituzione nel documento aperto.")
    FILLED = ("I campi individuati sono stati compilati con dati di esempio.", "La compilazione dei campi individuati con esempi è confermata.",
              "Puoi rivedere nell’editor i valori di esempio inseriti nei campi individuati.")
    EDITED = ("Il documento aperto contiene modifiche confermate.", "L’editor ha applicato modifiche al documento.",
              "Trovi le modifiche nell’editor.")
    EXPORTED = ("L’app ha confermato l’esportazione del documento.", "L’esportazione è stata confermata dall’app.",
                "L’esportazione è riuscita.")
    RESULT = ("Puoi consultare il risultato nella scheda privata.", "Il risultato è disponibile nella scheda privata dell’app.",
              "Apri la scheda privata per leggere il risultato.")
    UNCONFIRMED = ("Nessuna operazione sul documento risulta confermata.", "Non ho ricevuto conferma di operazioni sul documento.",
                   "Manca la conferma dell’editor. Puoi controllare il documento.")
    INCOMPLETE = ("La richiesta resta incompleta.", "L’esecuzione si è interrotta prima del completamento.",
                  "Non sono riuscito a completare la richiesta.")
    MISSING_OPERATION = ("Nell’app manca lo strumento per eseguire questa operazione.",
                         "Non ho potuto eseguire l’operazione perché lo strumento richiesto non è disponibile.")
    OUT_OF_SCOPE = ("Non ho individuato il lavoro da svolgere sul fascicolo. Quale risultato vuoi ottenere?",
                    "Mi aiuti a collegare la richiesta al tuo lavoro? Puoi indicarmi il risultato che ti serve.")
    WEB_UNVERIFIED = ("Non ho un riscontro della ricerca web che consenta di presentarti il risultato.",
                      "Non sono riuscito a verificare il risultato della consultazione web richiesta.")
    STEP_LIMIT = ("Ho raggiunto il limite di passaggi prima di finire.", "Il limite di passaggi ha interrotto il lavoro.")
    CONTEXT_FULL = ("Il materiale supera lo spazio disponibile per questo passaggio.",
                    "Non sono riuscito a far entrare tutto il materiale nel contesto di lavoro.")
    PARTIAL_RESULT = ("Puoi leggere nella scheda privata quanto è emerso finora.",
                      "Nella scheda privata trovi i riscontri disponibili fin qui.")
