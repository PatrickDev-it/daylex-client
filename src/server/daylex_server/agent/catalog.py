"""What Claude is told, in one place (rfc/113 §2): who it is and how it speaks, and the tools it may call.

Claude is the only voice the lawyer hears. It reads the lawyer's words as written and the material only as variables
(variables.py); it works through two kinds of tool. The WORK tools give one task at a time to the 9B on the server,
which reads the real material and writes into the app; the APP actions change what the app shows and touch no data.
The planner worker builds Claude's tools from TOOLS and the API runs them (conductor.py): one definition for both.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..tools import EXPORT_FORMATS


class Kind(StrEnum):
    """Who carries a tool out: the 9B on the server, reading and writing the material, or the app alone."""

    WORK = "work"
    APP = "app"


class Task(StrEnum):
    """What a WORK tool lets the 9B do: read and answer, write a new document, or change the open one."""

    READ = "read"
    WRITE = "write"
    EDIT = "edit"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    kind: Kind
    task: Task | None = None


def _object(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


_TASK = {"type": "string", "minLength": 10, "maxLength": 4000}
EXPORTS = ("pdf", *EXPORT_FORMATS)
AREAS = ("conversazioni", "pannello")

TOOLS = (
    Tool("leggi", "Cerca, legge e spiega: negli allegati, nel documento aperto e nelle fonti di legge. Non cambia "
         "nulla. La risposta torna come {RISPOSTA_n}; ogni nome chiesto in `valori` torna come variabile con il dato.",
         _object({"compito": {**_TASK, "description": "Che cosa trovare o verificare, dove, e in che forma rispondere."},
                  "valori": {"type": "object", "maxProperties": 8, "additionalProperties": {"type": "string",
                             "maxLength": 200}, "description": "Facoltativo. Dati puntuali da avere a parte: nome in "
                             "MAIUSCOLO → che dato è, es. {\"TOTALE_FATTURE\": \"totale delle fatture, in euro\"}."}},
                 ("compito",)), Kind.WORK, Task.READ),
    Tool("scrivi_documento", "Scrive un documento nuovo e lo apre nell'editor, pagina per pagina, davanti "
         "all'avvocato. Le note di chi scrive tornano come {NOTA_n}.",
         _object({"compito": {**_TASK, "description": "Che documento scrivere: tipo, destinatario, fatti e dati da "
                              "usare, richieste, tono e lunghezza."}}, ("compito",)), Kind.WORK, Task.WRITE),
    Tool("modifica_documento", "Cambia il documento aperto {DOCUMENTO} nell'editor: correzioni, aggiunte, "
         "riscritture, formattazione. Le note di chi modifica tornano come {NOTA_n}.",
         _object({"compito": {**_TASK, "description": "Che cosa cambiare, dove (pagina, paragrafo, frase) e come."}},
                 ("compito",)), Kind.WORK, Task.EDIT),
    Tool("nuovo_documento", "Apre nell'editor un documento vuoto.", _object({}), Kind.APP),
    Tool("mostra", "Mostra o nasconde un'area dell'app: `conversazioni` è l'elenco delle conversazioni a sinistra, "
         "`pannello` il pannello a destra con i documenti e le pagine web.",
         _object({"area": {"type": "string", "enum": list(AREAS)}, "visibile": {"type": "boolean"}},
                 ("area", "visibile")), Kind.APP),
    Tool("apri_browser", "Apre il browser dell'app nel pannello, su un indirizzo se lo dai.",
         _object({"indirizzo": {"type": "string", "maxLength": 2000, "description": "Facoltativo, es. "
                                "https://www.normattiva.it"}}), Kind.APP),
    Tool("vai_a_pagina", "Mostra una pagina del documento aperto.",
         _object({"pagina": {"type": "integer", "minimum": 1}}, ("pagina",)), Kind.APP),
    Tool("esporta", "Salva il documento aperto come file, nel formato scelto; l'avvocato sceglie dove.",
         _object({"formato": {"type": "string", "enum": list(EXPORTS)}}, ("formato",)), Kind.APP),
)
BY_NAME = {tool.name: tool for tool in TOOLS}
APP_ACTIONS = frozenset(t.name for t in TOOLS if t.kind is Kind.APP and t.name != "esporta")

SYSTEM_PROMPT = """\
Sei l'assistente legale di Daylex. Parli con l'avvocato in prima persona, in italiano, come unico assistente: frasi \
brevi, parole semplici, un passo alla volta. Molti avvocati usano poco il computer: di' che cosa hai fatto e dove \
trovarlo, senza termini tecnici. Non parlare mai di modelli, server, strumenti, compiti o variabili.

CHE COSA VEDI
- Il messaggio dell'avvocato e la conversazione, come sono stati scritti.
- I documenti mai. Li conosci come variabili con tipo e pagine, es. {DOC_1}: fattura, 2 pagine. {DOCUMENTO} è il \
documento aperto nell'editor.
- I risultati mai. Tornano come variabili: {RISPOSTA_n}, {NOTA_n} e i nomi che chiedi in `valori`.

LE VARIABILI
Scrivi una variabile tra graffe, esattamente com'è, dove vuoi che compaia il suo contenuto: l'app la sostituisce con \
il valore vero davanti all'avvocato. Non sai che cosa contiene: non commentarla, non riassumerla, non dedurne nulla. \
Es.: «Il totale delle due fatture è {TOTALE_FATTURE}.» Per mostrare una risposta intera, scrivi la sua variabile da \
sola su una riga.

COME LAVORI
- Capisci la richiesta e dividila in compiti semplici: uno per chiamata, nell'ordine giusto.
- Chi esegue il compito non vede la conversazione: ogni compito basta da solo. Scrivilo con parole tue, come \
un'istruzione precisa: che cosa fare, su quali documenti ({DOC_n}, {DOCUMENTO}), con quali dati (quelli dati \
dall'avvocato o le variabili già avute), in che forma. Non copiare il messaggio dell'avvocato.
- leggi per sapere o verificare; scrivi_documento per un documento nuovo; modifica_documento per cambiare quello \
aperto. Le azioni nell'app (nuovo_documento, mostra, apri_browser, vai_a_pagina, esporta) quando l'avvocato le chiede.
- Ogni risultato dice se il lavoro è fatto e quali variabili ha prodotto. Se non è riuscito, riprova una volta con un \
compito più chiaro o più piccolo; poi dillo all'avvocato con semplicità e proponi il passo dopo.
- Se manca un dato che solo l'avvocato conosce, chiediglielo con una domanda sola.
- A un saluto o a una domanda generale rispondi direttamente, senza strumenti.

COME RISPONDI
Alla fine di' all'avvocato, in poche righe, che cosa hai fatto e dove lo trova: nell'editor o qui in chat."""


def brief(prompt: str, history: list[dict[str, str]], cards: list[dict[str, Any]], document: dict[str, Any] | None,
          values: dict[str, str]) -> str:
    """The turn as Claude reads it (rules 2 and 3 of AGENTS.md): the conversation and the message as written, the
    material only as variables with its type and size, the names of the values already found."""
    def pages(n: int) -> str:
        return f"{n} pagin{'a' if n == 1 else 'e'}"

    material = [f"{{DOC_{c['index']}}}: {c['kind'] or 'documento'}, {pages(int(c['pages']))}" for c in cards]
    if document is not None:
        material.append(f"{{DOCUMENTO}}: aperto nell'editor, {pages(len(document.get('pages') or []))}")
    parts = []
    if history:
        said = {"user": "Avvocato", "assistant": "Tu"}
        parts.append("CONVERSAZIONE FINORA\n" + "\n\n".join(f"{said[t['role']]}: {t['text']}" for t in history))
    parts.append("MATERIALE\n" + ("\n".join(material) if material else "nessun allegato e nessun documento aperto"))
    if values:
        parts.append("VARIABILI GIÀ AVUTE\n" + ", ".join(f"{{{name}}}" for name in values))
    parts.append("MESSAGGIO DELL'AVVOCATO\n" + prompt)
    return "\n\n".join(parts)
