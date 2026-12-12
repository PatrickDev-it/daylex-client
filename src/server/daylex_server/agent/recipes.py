"""What the 9B is told for one task Claude gives it (rfc/115): a recipe per kind of legal work, and the one skeleton
the task is written in.

Claude never writes the 9B's prompt. It picks a recipe and fills a few bounded fields (Brief); the server writes the
task in one skeleton (Brief.render), the same sections in the same order every time, so the same call gives the same
prompt and every recipe is tested once. A recipe is a lawyer's method for that work: the steps, the mistakes to avoid,
the form of what is handed over and what to check before. What a run does around the 9B's writing (verified law and
the norms card, the case analysis, the critique of the open document) comes from the recipe and from Claude's `norme`,
never from reading the words of the task.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from enum import StrEnum
from typing import Any

from ..legal.terms import DAYS_BETWEEN
from ..protocol import VARIABLE
from .variables import ATTACHMENT, DOCUMENT, resolved


class Task(StrEnum):
    """What a WORK tool lets the 9B do: read and answer, write a new document, or change the open one."""

    READ = "read"
    WRITE = "write"
    EDIT = "edit"


@dataclass(frozen=True)
class Recipe:
    key: str
    task: Task
    title: str
    when: str  # for Claude, in the tool's description: the work this recipe is for
    method: tuple[str, ...]
    avoid: tuple[str, ...]
    form: str
    checks: tuple[str, ...]
    norms: bool = False  # verified law in the task and the norms card after it, unless Claude says otherwise
    playbooks: tuple[str, ...] = ()  # the drafting guides (playbooks.PLAYBOOKS) of the document it writes
    analysis: bool = False  # the case analysis (casefile/analysis.py) answers, on attached material
    critique: bool = False  # the server splits the corrections into points and checks each landed (critique.py)


_WRITE_METHOD = (
    "Leggi il materiale indicato e prendi da lì parti, date, importi e numeri.",
    "Segui la struttura della GUIDA DI REDAZIONE, se c'è: dice che cosa va in ogni parte, e il testo di ogni parte "
    "lo scrivi tu con i dati del materiale.",
    "Metti nel documento ogni voce di DATI DELL'AVVOCATO.",
    "Fai i calcoli e scrivi i totali.",
    "Dove manca un dato, scrivi un segnaposto visibile tra quadre, come [data] o [importo].",
)
_WRITE_AVOID = (
    "Non inventare fatti, nomi, importi, date, norme o sentenze.",
    "Non scrivere il documento in chat: crealo con create_document, tutte le pagine in una sola chiamata.",
    "Non aggiungere parti che il compito non chiede.",
)
_WRITE_CHECKS = (
    "Ogni voce di DATI DELL'AVVOCATO è nel documento.",
    "Ogni totale torna con le sue voci.",
    "Destinatario, firmatario e data sono quelli giusti.",
)
# The 9B miscounts by heart, and a check that refuses the wrong figure cannot make it count right: 70 days before
# 15/04/2026 came out 17/01/2026, 27.600 − 24.000 came out 2.600 (task_bench analisi_citazione, confronto_versioni).
_NO_COUNTING = (f"Non contare a mente giorni e scadenze: usa i {DAYS_BETWEEN} del messaggio, se ci sono; altrimenti "
                "riporta il termine come lo scrive il materiale, con la data da cui si conta.")
_DIFFERENCE = "Non scrivere una differenza tra importi senza l'operazione: «importo − importo = differenza»."
_EDIT_AVOID = (
    "Non cambiare ciò che il compito non indica.",
    "Non togliere fatti, nomi, importi o date.",
    "Non riscrivere il documento in chat.",
)


def _writes(key: str, title: str, when: str, form: str, playbooks: tuple[str, ...] = (), norms: bool = False) -> Recipe:
    return Recipe(key, Task.WRITE, title, when, _WRITE_METHOD, _WRITE_AVOID, form, _WRITE_CHECKS, norms, playbooks)


RECIPES: tuple[Recipe, ...] = (
    Recipe("domanda", Task.READ, "Risposta puntuale",
           "una domanda precisa: un dato, una data, un importo, chi, che cosa dice un passo",
           ("Trova nel materiale il passo che risponde.",
            "Rispondi con il dato com'è scritto e indica dove si trova: documento e pagina."),
           ("Non riassumere il documento e non fare un'analisi generale.",
            "Non aggiungere norme, consigli o altre questioni.",
            "Non ricavare un dato che il materiale non contiene: scrivi che non c'è."),
           "Da 1 a 3 frasi.",
           ("Il dato è riportato esattamente: cifre, date e nomi come nel documento.",
            "Il passo indicato contiene davvero il dato.")),
    Recipe("riassunto", Task.READ, "Riassunto", "che cosa dice un documento, in breve",
           ("Indica che documento è: tipo, autore o autorità, parti, data.",
            "Esponi in ordine i contenuti essenziali: fatti, richieste o decisioni, importi, termini e scadenze.",
            "Chiudi con ciò che resta da fare o da decidere, se il documento lo dice."),
           ("Non dare valutazioni né consigli.",
            "Non tralasciare importi, date e scadenze."),
           "Una frase d'apertura e un elenco di 5-10 punti; al massimo 300 parole.",
           ("Ogni importo, data e nome è come nel documento.",)),
    Recipe("analisi_atto", Task.READ, "Analisi di un atto di parte",
           "esame di un ricorso, una citazione, una comparsa, una memoria, un appello",
           ("Identifica l'atto: tipo, giudice, parti e difensori, data, numero di ruolo se c'è.",
            "Ricostruisci i fatti come l'atto li espone, in ordine di tempo.",
            "Elenca le domande e i motivi uno per uno, con la pagina, e per ciascuno su che cosa si fonda: norme "
            "invocate, documenti, prove offerte.",
            "Controlla i requisiti formali dell'atto e i termini: segnala ciò che manca o non risulta.",
            "Valuta i punti di forza e i punti deboli di ciascun motivo.",
            "Chiudi con le conclusioni dell'atto, le scadenze e i passi da fare."),
           ("Non presentare come provato ciò che l'atto si limita ad affermare.",
            "Non ripetere la stessa osservazione in più sezioni.",
            _NO_COUNTING),
           "Sezioni con un titolo ### (Atto, Fatti, Domande e motivi, Requisiti e termini, Valutazione, Scadenze); "
           "elenchi puntati; 400-900 parole.",
           ("Ogni domanda e ogni motivo dell'atto compare nell'analisi.",
            "Pagine, date e importi citati sono nel materiale.")),
    Recipe("analisi_provvedimento", Task.READ, "Analisi di un provvedimento",
           "esame di una sentenza, un'ordinanza, un decreto",
           ("Identifica il provvedimento: giudice, data, numero, parti.",
            "Riporta che cosa chiedevano le parti, attribuendolo a loro.",
            "Riassumi la motivazione: le ragioni del giudice, con la pagina.",
            "Riporta il dispositivo punto per punto: ogni statuizione, condanna, importo e spese.",
            "Indica gli effetti pratici e i termini per impugnare o adempiere, se il materiale li determina."),
           ("Non attribuire al giudice ciò che sostenevano le parti.",
            "Non confondere la motivazione con il dispositivo.",
            "Non calcolare un termine senza la data da cui decorre: scrivi che manca."),
           "Sezioni con un titolo ### (Provvedimento, Domande, Motivazione, Dispositivo, Effetti e termini); "
           "300-700 parole.",
           ("Ogni statuizione del dispositivo è riportata.",)),
    Recipe("analisi_contratto", Task.READ, "Analisi di un contratto", "esame di un contratto o di un accordo",
           ("Identifica parti, oggetto, data e durata.",
            "Riporta prezzo, pagamenti, garanzie e penali.",
            "Riporta recesso, risoluzione, rinnovo, responsabilità, foro e legge applicabile.",
            "Segnala le clausole sbilanciate o ambigue e quelle che chiedono un'approvazione specifica per iscritto, "
            "solo se il testo lo mostra.",
            "Chiudi con i rischi principali per il cliente e che cosa verificare."),
           ("Non riscrivere il contratto.",
            "Non dare per esistente una clausola che il testo non contiene."),
           "Sezioni con un titolo ###; le clausole in un elenco, ciascuna con il suo articolo; 300-800 parole.",
           ("Ogni clausola citata ha il suo articolo o la sua pagina.",)),
    Recipe("verifica", Task.READ, "Verifica di un punto",
           "controllare se una cosa è vera, regolare o rispettata: un termine, una notifica, un requisito, "
           "un'affermazione",
           ("Scrivi in una frase il punto da verificare.",
            "Cerca nel materiale gli elementi a favore e quelli contrari, con la pagina.",
            "Concludi: sì, no, oppure non si può dire con il materiale disponibile, e perché."),
           ("Non concludere oltre ciò che il materiale mostra.",
            "Non allargare la verifica ad altri punti.",
            _NO_COUNTING),
           "L'esito in una riga, poi i riscontri in un elenco; al massimo 250 parole.",
           ("Ogni riscontro ha documento e pagina.",)),
    Recipe("estrazione", Task.READ, "Estrazione di dati",
           "elencare dati dai documenti: importi, fatture, date, parti, scadenze, beni",
           ("Scorri tutto il materiale indicato, pagina per pagina.",
            "Riporta ogni voce in una riga, con documento e pagina.",
            "Se ci sono importi, sommali e scrivi il totale."),
           ("Non saltare voci e non unirne due in una.",
            "Non arrotondare e non convertire i dati.",
            "Non aggiungere commenti."),
           "Una tabella Markdown con le colonne utili ai dati richiesti; sotto, il totale se ci sono importi.",
           ("Le righe sono tante quante le voci del materiale.",
            "Il totale torna con la somma delle righe.")),
    Recipe("confronto", Task.READ, "Confronto", "le differenze tra due documenti o tra due versioni",
           ("Allinea i documenti per punto: parti, importi, date, clausole o motivi.",
            "Per ogni punto indica che cosa dice ciascuno, con la pagina.",
            "Chiudi con le differenze che contano di più."),
           ("Non elencare uno per uno i punti identici: dillo in una riga.",
            "Non scegliere una versione senza un motivo che il materiale dà.",
            _DIFFERENCE),
           "Una tabella Punto | primo documento | secondo documento, poi 2-4 righe sulle differenze rilevanti.",
           ("Ogni differenza è attribuita al documento giusto.",)),
    Recipe("cronologia", Task.READ, "Cronologia dei fatti", "i fatti in ordine di data, da mostrare in chat",
           ("Raccogli dal materiale ogni fatto con la sua data.",
            "Mettili in ordine di data, dal più vecchio.",
            "Per ciascuno indica la fonte: documento e pagina."),
           ("Non inventare date: un fatto senza data va in fondo, con «data non indicata».",),
           "Una tabella Data | Fatto | Fonte, date gg/mm/aaaa.",
           ("Le date sono in ordine.",)),
    Recipe("quesito", Task.READ, "Quesito giuridico",
           "una domanda di diritto che non riguarda il contenuto dei documenti: termini, requisiti, effetti",
           ("Individua la regola che risponde.",
            "Indica condizioni, eccezioni e termini.",
            "Chiudi con la conseguenza pratica per il caso descritto."),
           ("Non dare la risposta per certa quando dipende da fatti non noti: dillo.",),
           "200-400 parole.",
           ("La norma che fonda la risposta è citata nel testo, con articolo e codice o legge.",
            "Ogni norma citata è tra le FONTI VERIFICATE."),
           norms=True),
    Recipe("revisione", Task.READ, "Revisione critica del documento aperto",
           "trovare errori, lacune e incoerenze del documento aperto, senza correggerlo",
           ("Leggi il documento aperto per intero.",
            "Elenca gli errori: dati sbagliati, contraddizioni, parti mancanti, frasi poco chiare, riferimenti "
            "incoerenti.",
            "Per ciascuno indica dove (pagina e paragrafo) e come correggerlo."),
           ("Non modificare il documento.",
            "Non segnalare questioni di gusto come errori."),
           "Un elenco numerato, dal più grave; al massimo 12 punti.",
           ("Ogni punto indica pagina e paragrafo.",)),
    Recipe("strategia", Task.READ, "Punti deboli e strategia",
           "la posizione del cliente nel caso: punti di forza, punti deboli, strategia, rischi",
           ("Individua le questioni decisive del caso.",
            "Per ciascuna: gli elementi a favore e contro, con la fonte.",
            "Proponi la strategia e i passi successivi, con i rischi."),
           ("Non presentare una tesi come certa.",),
           "Sezioni con un titolo ###; 400-900 parole.",
           ("Ogni elemento ha la sua fonte.",),
           analysis=True),
    _writes("diffida", "Diffida e messa in mora", "chiedere a un debitore di pagare o di adempiere",
            "Una lettera di una pagina.", ("diffida",), norms=True),
    _writes("ricorso_ingiuntivo", "Ricorso per decreto ingiuntivo", "chiedere al giudice un decreto ingiuntivo",
            "Da 2 a 4 pagine.", ("ricorso",), norms=True),
    _writes("parere", "Parere legale", "un parere scritto su una questione", "Da 2 a 3 pagine.", ("parere",),
            norms=True),
    _writes("nota_cliente", "Nota per il cliente", "spiegare al cliente in parole semplici", "Una pagina.",
            ("nota",)),
    _writes("lettera", "Lettera", "una lettera o una comunicazione al cliente, alla controparte o a un terzo",
            "Una pagina."),
    _writes("comparsa", "Comparsa di costituzione e risposta", "difendere il convenuto che si costituisce",
            "Da 3 a 6 pagine.", ("comparsa", "atto"), norms=True),
    _writes("memoria", "Memoria o note di replica", "una memoria, note autorizzate o di replica",
            "Da 2 a 5 pagine.", ("replica", "atto"), norms=True),
    _writes("opposizione", "Atto di opposizione a decreto ingiuntivo", "opporsi a un decreto ingiuntivo",
            "Da 3 a 6 pagine.", ("opposizione", "atto"), norms=True),
    _writes("ricorso_lavoro", "Ricorso al giudice del lavoro", "una causa di lavoro, un licenziamento",
            "Da 3 a 6 pagine.", ("lavoro", "atto"), norms=True),
    _writes("cautelare", "Ricorso cautelare", "un provvedimento urgente o cautelare", "Da 2 a 5 pagine.",
            ("cautelare", "atto"), norms=True),
    _writes("sfratto", "Intimazione di sfratto", "uno sfratto e la citazione per la convalida", "Da 2 a 4 pagine.",
            ("sfratto", "atto"), norms=True),
    _writes("atto", "Atto giudiziario", "una citazione, un appello o un altro atto per il giudice",
            "Da 3 a 6 pagine.", ("atto",), norms=True),
    _writes("incarico", "Lettera d'incarico o preventivo", "l'incarico professionale e il compenso",
            "Da 1 a 2 pagine.", ("incarico",), norms=True),
    _writes("contratto", "Contratto", "un contratto o un accordo", "Da 2 a 5 pagine."),
    _writes("tabella_cronologica", "Cronologia dei fatti", "una tabella dei fatti in ordine di data, come documento",
            "Una tabella su una o due pagine.", ("cronologia",)),
    _writes("scadenzario", "Scadenzario", "una tabella di udienze e scadenze", "Una tabella su una pagina.",
            ("scadenze",)),
    _writes("piano_strategico", "Piano strategico riservato", "un documento interno sulla strategia della causa",
            "Da 2 a 4 pagine.", ("strategia",)),
    _writes("bozza_provvedimento", "Bozza di provvedimento", "simulare la decisione del giudice", "Da 2 a 4 pagine.",
            ("decisione",)),
    _writes("documento", "Documento", "ogni altro documento", "La lunghezza che il contenuto richiede."),
    Recipe("correzione", Task.EDIT, "Correzione", "correggere errori, o i punti aperti di una {VERIFICA_n}",
           ("Applica ogni correzione indicata, nel punto indicato.",
            "Usa lo strumento più piccolo che basta: replace_text per una parola o una cifra, update_block per un "
            "paragrafo."),
           _EDIT_AVOID, "", ("Ogni correzione indicata è applicata.",), critique=True),
    Recipe("modifica", Task.EDIT, "Modifica", "aggiungere, togliere, riscrivere o spostare parti del documento",
           ("Individua il punto del documento da cambiare: pagina e paragrafo.",
            "Fai la modifica con lo strumento più piccolo che basta.",
            "Aggiungi il nuovo accanto al vecchio e aggiorna i totali che cambiano."),
           _EDIT_AVOID, "", ("Ogni modifica indicata è applicata.",)),
    Recipe("formattazione", Task.EDIT, "Formattazione", "titoli, elenchi, tabelle, grassetti, impaginazione",
           ("Cambia solo la forma: titoli, elenchi, tabelle, enfasi, impaginazione.",),
           ("Non cambiare le parole del testo.", *_EDIT_AVOID[1:]), "", ("Il testo è identico a prima.",)),
)
BY_KEY = {recipe.key: recipe for recipe in RECIPES}

MAX_ITEMS = 8  # steps, rules, material
MAX_FACTS = 12
ITEM_CHARS = 300
GOAL_CHARS = (10, 400)
FORM_CHARS = 300
# The material a call names: an attachment or the open document, which the 9B reads; any other name is a value
# already found (an answer, a check, a value Claude asked for), given to it whole.
_REFERENCE = re.compile(rf"\{{(?:{ATTACHMENT}_(\d+)|{DOCUMENT})\}}")
# Said by what to write alone: «mai con una chiave [S…, p. N]» showed the 9B the key, and with no document in the
# request it cited the law as «[S1, p. 103]», which the server takes out: the answer named no article (task_bench
# quesito_opposizione, rfc/115).
NORMS_ON = ("Fonda il lavoro sulle FONTI VERIFICATE del messaggio e cita nel testo ogni norma che usi tra parentesi, con "
            "il solo articolo e il codice o la legge, come «(art. 1453 c.c.)».")
NORMS_OFF = "Non aggiungere norme né sentenze di tua iniziativa: riporta solo quelle citate nel materiale."
# Under the form of a task that reads: a form that lists its parts («per punti: domande, motivi, punti deboli») was
# answered as a JSON object with those keys, and once with a single key holding the 9B's own plan of the work, which
# the lawyer read as the analysis (task_bench analisi_citazione, analisi_e_riassunto, rfc/115).
PROSE = ("La risposta finale è testo Markdown che l'avvocato legge così com'è: non un oggetto JSON, non i tuoi appunti "
         "di lavoro.")


def recipes(task: Task) -> tuple[Recipe, ...]:
    return tuple(recipe for recipe in RECIPES if recipe.task is task)


def _items(value: Any, limit: int) -> tuple[str, ...] | None:
    if value is None:
        return ()
    if not isinstance(value, list) or len(value) > limit or not all(isinstance(v, str) for v in value):
        return None
    items = tuple(v.strip() for v in value if v.strip())
    return items if all(len(v) <= ITEM_CHARS for v in items) else None


@dataclass(frozen=True)
class Brief:
    """One WORK call as Claude made it: the recipe and its own fields, variable names and all."""

    recipe: Recipe
    goal: str
    material: tuple[str, ...] = ()
    facts: tuple[str, ...] = ()
    steps: tuple[str, ...] = ()
    rules: tuple[str, ...] = ()
    form: str = ""
    norms: bool = False

    @classmethod
    def of(cls, task: Task, args: dict[str, Any]) -> Brief | str:
        """The call as a Brief, or why it is not one, in words Claude reads."""
        recipe = BY_KEY.get(str(args.get("ricetta") or ""))
        if recipe is None or recipe.task is not task:
            return "`ricetta` vuole una di queste: " + ", ".join(r.key for r in recipes(task)) + "."
        goal = str(args.get("obiettivo") or "").strip()
        if not GOAL_CHARS[0] <= len(goal) <= GOAL_CHARS[1]:
            return f"`obiettivo` vuole una frase di {GOAL_CHARS[0]}-{GOAL_CHARS[1]} caratteri."
        fields = {"materiale": MAX_ITEMS, "dati": MAX_FACTS, "istruzioni": MAX_ITEMS, "vincoli": MAX_ITEMS}
        lists = {name: _items(args.get(name), limit) for name, limit in fields.items()}
        if bad := [name for name, items in lists.items() if items is None]:
            return ", ".join(f"`{n}`" for n in bad) + f" vuole un elenco di frasi brevi (al massimo {ITEM_CHARS} "\
                "caratteri ciascuna)."
        material = lists["materiale"] or ()
        if loose := [m for m in material if not VARIABLE.fullmatch(m)]:
            return "`materiale` vuole solo variabili, come {DOC_1} o {RISPOSTA_1}: " + ", ".join(loose) + "."
        form = str(args.get("forma") or "").strip()
        if len(form) > FORM_CHARS:
            return f"`forma` vuole al massimo {FORM_CHARS} caratteri."
        norms = args.get("norme")
        if norms is not None and not isinstance(norms, bool):
            return "`norme` vuole true o false."
        return cls(recipe, goal, material, lists["dati"] or (), lists["istruzioni"] or (), lists["vincoli"] or (),
                   form, recipe.norms if norms is None else norms)

    def words(self) -> str:
        """What Claude wrote for this call in its own words, the recipe's left out: what a copy of the lawyer's
        message is looked for in."""
        return "\n".join((self.goal, *self.facts, *self.steps, *self.rules, self.form)).strip()

    def topic(self, values: dict[str, str]) -> str:
        """What the server's choices read of this call (the case file's search, the guides, the law, the critique):
        Claude's words with each name replaced, then the results it hands on whole."""
        handed = [values[m[1:-1]] for m in self.material if not _REFERENCE.fullmatch(m) and m[1:-1] in values]
        return "\n\n".join((resolved(self.words(), values), *handed))

    def request(self, values: dict[str, str]) -> dict[str, Any]:
        """What this call sets of the request of its run (runs.RunManager.prepare): the task as the 9B reads it, its
        kind, the call itself, and the words the server's choices read."""
        return {"prompt": self.render(values), "_task": self.recipe.task, "_brief": self, "_topic": self.topic(values)}

    def documents(self) -> frozenset[int]:
        """The attachments the call names as its material, by number; none when it names none."""
        return frozenset(int(m[1]) for item in self.material if (m := _REFERENCE.fullmatch(item)) and m[1])

    def render(self, values: dict[str, str]) -> str:
        """The task as the 9B reads it, each name replaced by what `values` gives it: one skeleton for every call,
        a section left out when it has nothing to say."""
        def fill(text: str) -> str:
            return resolved(text, values)

        recipe = self.recipe
        sections = [f"COMPITO: {recipe.title}\nOBIETTIVO: {fill(self.goal)}"]
        references = [fill(m) for m in self.material if _REFERENCE.fullmatch(m)]
        if references:
            sections.append("MATERIALE: " + "; ".join(references))
        if self.facts:
            sections.append("DATI DELL'AVVOCATO (usali tutti, come sono):\n" + _bullets(map(fill, self.facts)))
        for name in (m[1:-1] for m in self.material if not _REFERENCE.fullmatch(m)):
            if name in values:
                sections.append(f"RISULTATO GIÀ OTTENUTO DA USARE ({name}):\n{values[name]}")
        method = [*recipe.method, NORMS_ON] if self.norms else list(recipe.method)
        sections.append("COME PROCEDI:\n" + "\n".join(f"{n}. {step}" for n, step in enumerate(method, 1)))
        if self.steps:
            sections.append("IN PARTICOLARE:\n" + _bullets(map(fill, self.steps)))
        if self.rules:
            sections.append("REGOLE DI QUESTO COMPITO:\n" + _bullets(map(fill, self.rules)))
        avoid = recipe.avoid if self.norms or recipe.task is Task.EDIT else (*recipe.avoid, NORMS_OFF)
        sections.append("ERRORI DA EVITARE:\n" + _bullets(avoid))
        if form := fill(self.form) or recipe.form:
            sections.append(f"FORMA: {form}" + (f"\n{PROSE}" if recipe.task is Task.READ else ""))
        sections.append("PRIMA DI CONSEGNARE CONTROLLA:\n" + _bullets(recipe.checks))
        return "\n\n".join(sections)


def _bullets(items: Any) -> str:
    return "\n".join(f"- {item}" for item in items)
