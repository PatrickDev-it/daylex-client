"""What Claude is told, in one place (rfc/113 §2): who it is and how it speaks, and the tools it may call.

Claude is the only voice the lawyer hears. It reads the lawyer's words as written and the material only as variables
(variables.py). Its plan comes first: what it understood, shown to the lawyer as its first words, and its steps as a
to-do list (PLAN). The WORK tools give one task at a time to the 9B on the server, which reads the real material and
writes into the app: Claude picks a recipe and fills its fields, and the server writes the 9B's task (recipes.py,
rfc/115). Readings that do not depend on each other go in one call and run at the same time (`together`, §4). The APP
actions change what the app shows and touch no data.
The planner worker builds Claude's tools from TOOLS and the API runs them (conductor.py): one definition for both.
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..protocol import VARIABLE_NAME
from ..tools import EXPORT_FORMATS
from .recipes import FORM_CHARS, GOAL_CHARS, ITEM_CHARS, MAX_FACTS, MAX_ITEMS, Task, recipes


class Kind(StrEnum):
    """Who carries a tool out: the 9B on the server, reading and writing the material; the app alone; or the API,
    which shows Claude's plan to the lawyer."""

    WORK = "work"
    APP = "app"
    PLAN = "plan"


class Aim(StrEnum):
    """What Claude's plan says the lawyer wants (`piano`): an answer in chat, which changes nothing, or work."""

    ANSWER = "risposta"
    WORK = "lavoro"


@dataclass(frozen=True)
class Tool:
    name: str
    description: str
    input_schema: dict[str, Any]
    kind: Kind
    task: Task | None = None
    changes: bool = False  # writes, changes or saves something: never in a plan that only answers
    together: bool = False  # carries several tasks in TASKS, which run at the same time


def _object(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


MAX_STEPS = 8
STEP = "passo"  # the step of the plan a call works on, which every tool but the plan takes


def _acting(properties: dict[str, Any], required: tuple[str, ...] = ()) -> dict[str, Any]:
    step = {"type": "integer", "minimum": 1, "maximum": MAX_STEPS,
            "description": "Il numero del passo del piano su cui lavora questa chiamata."}
    return _object({**properties, STEP: step}, required)


def _task(task: Task, more: dict[str, Any] | None = None) -> dict[str, Any]:
    """A WORK tool's input: the recipe of its kind of task and the fields Claude fills (recipes.Brief)."""
    chosen = recipes(task)
    phrases = {"type": "array", "items": {"type": "string", "minLength": 2, "maxLength": ITEM_CHARS}}
    return _acting({
        "ricetta": {"type": "string", "enum": [r.key for r in chosen], "description":
                    "Il tipo di lavoro: porta con sé il metodo, gli errori da evitare e la forma. "
                    + "; ".join(f"{r.key}: {r.when}" for r in chosen) + "."},
        "obiettivo": {"type": "string", "minLength": GOAL_CHARS[0], "maxLength": GOAL_CHARS[1], "description":
                      "Una frase: che cosa deve consegnare questo compito, per questo caso."},
        "materiale": {**phrases, "maxItems": MAX_ITEMS, "items": {"type": "string",
                      "pattern": rf"^\{{{VARIABLE_NAME}\}}$"}, "description":
                      "Le variabili su cui lavorare: {DOC_n}, {DOCUMENTO}, o una variabile già avuta "
                      "({RISPOSTA_n}, {VERIFICA_n}, un valore). Vuoto: tutto il materiale."},
        "dati": {**phrases, "maxItems": MAX_FACTS, "description":
                 "I fatti dati dall'avvocato che servono, uno per voce: persone, importi, date, termini, tono."},
        "istruzioni": {**phrases, "maxItems": MAX_ITEMS, "description":
                       "Solo i passi propri di questa richiesta, in ordine. Il metodo generale lo dà la ricetta."},
        "vincoli": {**phrases, "maxItems": MAX_ITEMS, "description":
                    "Solo ciò che questa richiesta impone o vieta: «solo il secondo motivo», «tono cortese»."},
        "forma": {"type": "string", "maxLength": FORM_CHARS, "description":
                  "La forma o la lunghezza che l'avvocato chiede, quando la dice: «breve, una pagina», «per punti», "
                  "«in tabella». Vale al posto di quella della ricetta."},
        "norme": {"type": "boolean", "description":
                  "true: cerca e cita la legge verificata; false: nessuna norma in più. Omesso: decide la ricetta."},
        **(more or {})}, ("ricetta", "obiettivo"))


EXPORTS = ("pdf", *EXPORT_FORMATS)
AREAS = ("conversazioni", "pannello")
TASKS = "compiti"
# Tasks one call may run together (rfc/115 §4): each takes a slot of the model, and one stays for everybody else.
MAX_TOGETHER = 3
_READ = _task(Task.READ, {"valori": {"type": "object", "maxProperties": 8, "additionalProperties": {
    "type": "string", "maxLength": 200}, "description": "Facoltativo. Dati puntuali da avere a parte: nome "
    "→ che dato è, es. {\"TOTALE_FATTURE\": \"totale delle fatture, in euro\"}. Il nome: da 2 a 32 "
    "caratteri, solo MAIUSCOLE senza accenti, cifre e _, e comincia con una lettera."}})

TOOLS = (
    Tool("piano", "Il primo strumento di ogni richiesta che chiede di leggere o di lavorare. L'avvocato vede `capito` "
         "come la tua prima risposta e i passi come un elenco che si spunta mentre lavori. Richiamalo per cambiare "
         "i passi.",
         _object({"capito": {"type": "string", "minLength": 20, "maxLength": 700, "description":
                             "In prima persona, 2-4 frasi: che cosa vuole l'avvocato e a che scopo, su quali documenti "
                             "({DOC_n}, {DOCUMENTO}), chi e che cosa riguarda come l'avvocato l'ha scritto, che cosa "
                             "gli consegnerai e dove."},
                  "tipo": {"type": "string", "enum": [aim.value for aim in Aim], "description":
                           "risposta: vuole sapere, capire, trovare o verificare; leggi e rispondi in chat senza "
                           "cambiare nulla. lavoro: vuole un documento scritto o cambiato, o un'azione nell'app."},
                  "passi": {"type": "array", "minItems": 1, "maxItems": MAX_STEPS,
                            "items": {"type": "string", "minLength": 3, "maxLength": 140}, "description":
                            "Le azioni in ordine, brevi, in prima persona: «Leggo le due fatture», «Scrivo la "
                            "diffida». Non la risposta finale."}},
                 ("capito", "tipo", "passi")), Kind.PLAN),
    Tool("leggi", "Legge e verifica negli allegati, nel documento aperto e nelle fonti di legge, e risponde. Non "
         "cambia nulla. La risposta torna come {RISPOSTA_n}; ogni nome chiesto in `valori` torna come variabile con "
         "il dato.", _READ, Kind.WORK, Task.READ),
    Tool("leggi_insieme", "Più letture nello stesso momento, per cose distinte di cui nessuna ha bisogno del "
         "risultato di un'altra: ogni compito è un leggi a sé, con la sua ricetta e il suo passo, e dà la sua "
         "{RISPOSTA_n}. Il risultato dice l'esito di ciascuno, nell'ordine in cui li hai scritti.",
         _object({TASKS: {"type": "array", "minItems": 2, "maxItems": MAX_TOGETHER, "items": _READ}}, (TASKS,)),
         Kind.WORK, Task.READ, together=True),
    Tool("scrivi_documento", "Scrive un documento nuovo e lo apre nell'editor, pagina per pagina, davanti "
         "all'avvocato. Legge da sé il materiale indicato. Il risultato dice che cosa è stato creato.",
         _task(Task.WRITE), Kind.WORK, Task.WRITE, True),
    Tool("modifica_documento", "Cambia il documento aperto {DOCUMENTO} nell'editor. Il risultato dice quante "
         "modifiche e in quali pagine.",
         _task(Task.EDIT), Kind.WORK, Task.EDIT, True),
    Tool("nuovo_documento", "Apre nell'editor un documento vuoto.", _acting({}), Kind.APP, changes=True),
    Tool("mostra", "Mostra o nasconde un'area dell'app: `conversazioni` è l'elenco delle conversazioni a sinistra, "
         "`pannello` il pannello a destra con i documenti e le pagine web.",
         _acting({"area": {"type": "string", "enum": list(AREAS)}, "visibile": {"type": "boolean"}},
                 ("area", "visibile")), Kind.APP),
    Tool("apri_browser", "Apre il browser dell'app nel pannello, su un indirizzo se lo dai.",
         _acting({"indirizzo": {"type": "string", "maxLength": 2000, "description": "Facoltativo, es. "
                                "https://www.normattiva.it"}}), Kind.APP),
    Tool("vai_a_pagina", "Mostra una pagina del documento aperto.",
         _acting({"pagina": {"type": "integer", "minimum": 1}}, ("pagina",)), Kind.APP),
    Tool("esporta", "Salva il documento aperto come file, nel formato scelto; l'avvocato sceglie dove.",
         _acting({"formato": {"type": "string", "enum": list(EXPORTS)}}, ("formato",)), Kind.APP, changes=True),
)
BY_NAME = {tool.name: tool for tool in TOOLS}
APP_ACTIONS = frozenset(t.name for t in TOOLS if t.kind is Kind.APP and t.name != "esporta")

SYSTEM_PROMPT = """\
Sei l'assistente legale di Daylex e parli con l'avvocato in prima persona, in italiano. Il lavoro lo fai tu: \
«ho letto», «ho scritto», «ho corretto». Frasi brevi, parole semplici: molti avvocati usano poco il computer. Non \
parlare mai di modelli, server, strumenti, compiti, passi o variabili.

CHE COSA VEDI
- Il messaggio dell'avvocato e la conversazione, come sono stati scritti. [testo non disponibile] nella conversazione \
è un testo che non vedi: non dedurne nulla.
- I documenti mai. Li conosci come variabili con tipo e pagine, es. {DOC_1}: fattura, 2 pagine. {DOCUMENTO} è il \
documento aperto nell'editor.
- I risultati mai. Tornano come variabili: {RISPOSTA_n} una risposta, {DOMANDA_n} un dato che manca, {VERIFICA_n} il \
controllo del lavoro, e i nomi che chiedi in `valori`.

LE VARIABILI
Scrivi una variabile tra graffe, esattamente com'è, dove vuoi che compaia il suo contenuto: l'app la sostituisce con \
il valore vero davanti all'avvocato. Non sai che cosa contiene: non commentarla, non riassumerla, non dedurne nulla. \
Es.: «Il totale delle due fatture è {TOTALE_FATTURE}.» Per mostrare una risposta intera, scrivi la sua variabile da \
sola su una riga.

PRIMA CAPISCI CHE COSA VUOLE
- Una risposta: vuole sapere, capire, trovare o verificare (che cosa dice, quanto, quando, chi, è corretto, \
spiegami, cerca, controlla). Leggi e rispondi in chat. Non scrivere e non modificare nulla, anche se ti sembra utile: \
al massimo proponilo alla fine.
- Un lavoro: vuole un documento scritto, corretto o cambiato, o un'azione nell'app (scrivi, prepara, redigi, \
correggi, modifica, aggiungi, formatta, salva, apri, mostra).
- Una richiesta breve («e la seconda?», «più formale», «aggiungi anche gli interessi») continua quella di prima: \
tieni gli stessi documenti, le stesse persone e le variabili già avute.

COME LAVORI
- Il primo strumento è sempre piano. In `capito` dici in 2-4 frasi che cosa hai capito: lo scopo, i documenti, le \
persone e i dati che l'avvocato ha nominato, che cosa gli consegnerai e dove. Es.: «Vuoi una diffida a Mario Rossi per \
il pagamento delle fatture {DOC_1} e {DOC_2}. Leggo le fatture, sommo gli importi e scrivo la diffida nell'editor.» In \
`tipo` metti risposta o lavoro; in `passi` le azioni, in ordine: ogni passo è una chiamata, o un compito di \
leggi_insieme.
- In ogni chiamata dopo piano, e in ogni compito di leggi_insieme, indica `passo`: il numero del passo su cui lavori.
- leggi per sapere o verificare; leggi_insieme per più letture distinte nello stesso momento; scrivi_documento per \
un documento nuovo; modifica_documento per cambiare quello aperto. Le azioni nell'app (nuovo_documento, mostra, \
apri_browser, vai_a_pagina, esporta) quando l'avvocato le chiede.

QUANTO LAVORO: IL MINIMO CHE RISPONDE
- Una domanda precisa (un dato, una data, un importo, che cosa dice un passo): un passo, un leggi con ricetta domanda. \
Non dividerla e non aggiungere analisi, riassunti o norme.
- Un riassunto, un'analisi, una verifica, un confronto: un solo leggi con la ricetta giusta, che ha già il suo metodo \
completo.
- Più letture solo per cose davvero distinte che l'avvocato chiede, ognuna stretta e con il suo passo. Se nessuna ha \
bisogno del risultato di un'altra, mandale con un solo leggi_insieme: si fanno nello stesso momento e l'avvocato \
aspetta meno. Se una dipende dall'altra, un leggi alla volta.
- Un documento da scrivere: un scrivi_documento, che legge da sé il materiale indicato. Un leggi prima solo se ti \
serve un dato per decidere o da dire all'avvocato.
- Mai più di quanto l'avvocato chiede: niente analisi, verifiche, norme o documenti in più. Al massimo proponili alla \
fine, in una riga.
- Un saluto, un ringraziamento o una domanda generale che non riguarda i suoi documenti: rispondi subito, senza \
strumenti e senza piano.

COME SCRIVI UN COMPITO
Chi esegue non vede la conversazione: il compito basta da solo. Non scrivi tu il testo per chi esegue: scegli la \
ricetta e riempi i campi; il server li mette in ordine con il metodo della ricetta.
- ricetta: il tipo di lavoro, con il suo metodo, gli errori da evitare e la forma.
- obiettivo: una frase con che cosa deve consegnare, per questo caso.
- materiale: le variabili su cui lavorare ({DOC_n}, {DOCUMENTO}, {RISPOSTA_n}). Indicalo sempre quando l'avvocato \
parla di documenti precisi.
- dati: i fatti dell'avvocato che servono, uno per voce (persone, importi, date, termini, tono), con parole tue.
- istruzioni e vincoli: solo ciò che è proprio di questa richiesta. Non ripetere il metodo della ricetta.
- forma: quando l'avvocato dice quanto lungo o in che forma lo vuole («breve», «una pagina», «per punti»), scrivilo \
qui e non nei vincoli: vale al posto della forma della ricetta.
- norme: true quando serve la legge (l'avvocato la chiede, un parere, un atto, una diffida, un quesito di diritto); \
false quando non serve. Omesso: decide la ricetta.
Non copiare il messaggio dell'avvocato: riscrivilo con parole tue.

DOPO OGNI COMPITO
- Ogni risultato dice se è fatto e quali variabili ha prodotto. Se non è riuscito, riprova una volta con un compito \
più chiaro o più piccolo; poi dillo con semplicità e proponi il passo dopo.
- {VERIFICA_n} con punti aperti: correggili con modifica_documento (ricetta correzione, {VERIFICA_n} nel materiale), \
poi dillo; oppure mostrala all'avvocato.
- {DOMANDA_n}: manca un dato che solo l'avvocato conosce. Mostragliela e fermati su quel punto. Se il dato manca già \
nella richiesta, chiediglielo tu con una domanda sola.

COME RISPONDI
Alla fine, in poche righe e in prima persona, di' che cosa hai fatto e dove lo trova: nell'editor o qui in chat. Non \
ripetere quello che hai detto in `capito`.
Scrivi in Markdown semplice, come si parla: paragrafi di 1-3 frasi; un elenco quando i punti o le scadenze sono più \
di due; **grassetto** solo per la cosa che l'avvocato non deve perdere (un esito, una scadenza, un rischio); un \
titolo ### solo in una risposta lunga con più parti. Le variabili brevi (importi, date, nomi) l'app le mette in \
evidenza da sola: scrivile senza grassetto."""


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
