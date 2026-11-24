"""Reviewed semantic codes permitted to leave this host."""

from enum import Enum, StrEnum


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
    CREATED = ("La bozza è stata creata nell’editor.", "L’editor ha confermato la creazione del documento.")
    FIELD = ("Il campo richiesto è stato aggiornato nell’editor.", "L’editor ha confermato la sostituzione del campo.")
    FILLED = ("I campi individuati sono stati compilati con dati di esempio.", "La compilazione dei campi individuati con esempi è confermata.")
    EDITED = ("Il documento aperto contiene modifiche confermate.", "L’editor ha applicato modifiche al documento.")
    EXPORTED = ("L’app ha confermato l’esportazione del documento.", "L’esportazione è stata confermata dall’app.")
    RESULT = ("Puoi consultare il risultato nella scheda privata.", "Il risultato è disponibile nella scheda privata dell’app.")
    UNCONFIRMED = ("Nessuna operazione sul documento risulta confermata.", "Non ho ricevuto conferma di operazioni sul documento.")
    INCOMPLETE = ("La richiesta resta incompleta.", "L’esecuzione si è interrotta prima del completamento.")
