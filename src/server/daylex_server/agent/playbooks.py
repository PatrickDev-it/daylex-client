"""Law-firm drafting guides, added to a request only when it needs them.

The system prompt is shared by every user and cached as a prefix, so it stays short and
generic. What a 14B model does not reliably know by heart - how an Italian ricorso per
decreto ingiuntivo is built, what a lettera d'incarico must contain - lives here and goes
into the per-request user message, matched on the words of the request. A new document type
is one entry in PLAYBOOKS and costs nothing to requests that do not mention it.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Any

from ..kit.amounts import amount_after, amounts_in, has_amount, show_amount
from ..kit.constants import CPA_RATE, IVA_RATE, OPPOSIZIONE_DI_GIORNI, SPESE_GENERALI_RATE, pct, percent
from ..kit.rules import COURT_SPEAKS, refusal, system_note
from ..kit.textmatch import collapse, paragraphs
from ..legal.topics import norms
from ..protocol import MAX_PAGE_WORDS
from ..tools import EDITS_OPEN, WRITES_CONTENT
from .checks import text_of
from .intents import ANONYMISE_WORDS, ASKS_FOR_WORK

_RICORSO_DI = f"""Ricorso per decreto ingiuntivo (artt. 633 ss. c.p.c.), in quest'ordine:
- Intestazione: "TRIBUNALE DI [città]" (o il giudice indicato dall'utente) e "RICORSO PER DECRETO INGIUNTIVO" \
(con "PROVVISORIAMENTE ESECUTIVO" se richiesto).
- Ricorrente: il cliente, "rappresentato e difeso dall'Avv. [nome] giusta procura in calce al presente atto"; \
nei confronti di: il debitore (resistente).
- FATTO: punti "premesso che" numerati: il contratto, le forniture o prestazioni, le fatture in una tabella \
con numero, data, scadenza e importo e una riga TOTALE (una data di fattura o di scadenza non data \
dall'utente è "[data]", mai una data inventata), la diffida e il suo esito.
- DIRITTO: credito certo, liquido ed esigibile provato per iscritto (art. 633, n. 1, e art. 634 c.p.c.: \
fatture ed estratto autentico delle scritture contabili); interessi moratori ex D.Lgs. 231/2002 se indicati; \
provvisoria esecuzione ex art. 642 c.p.c. se richiesta (pericolo di grave pregiudizio nel ritardo).
- CONCLUSIONI: "Tutto ciò premesso, il ricorrente, come sopra rappresentato e difeso, CHIEDE che \
l'Ill.mo Tribunale voglia ingiungere a [debitore] di pagare, entro {OPPOSIZIONE_DI_GIORNI} giorni dalla notifica (art. 641 c.p.c.), \
la somma complessiva di [TOTALE] €, oltre interessi e spese della procedura", e "dichiarare il decreto \
provvisoriamente esecutivo ex art. 642 c.p.c." se richiesto.
- Documenti prodotti (elenco numerato), dichiarazione di valore ai fini del contributo unificato, luogo, data, \
firma dell'avvocato: "Avv." con il nome dato dall'utente, altrimenti "Avv. [nome]"."""

_DIFFIDA = """Diffida ad adempiere / messa in mora, in quest'ordine:
- Intestazione dello studio, poi il destinatario: "Spett.le" con il nome del debitore, indirizzo e PEC se \
dati, altrimenti "[indirizzo]", "[PEC]". È indirizzata al debitore, mai al cliente.
- Riga "Oggetto:" con le fatture o il contratto.
- Apertura: "Scrivo in nome e per conto del mio assistito", con il nome del cliente, "che mi ha conferito \
apposito mandato".
- I fatti e il titolo del credito (contratto, fatture in una tabella con il totale), il TOTALE dovuto scritto \
per esteso, il termine "entro e non oltre" con i giorni indicati "dal ricevimento della presente", le \
coordinate di pagamento se date.
- Gli interessi se indicati (cita esattamente "D.Lgs. 231/2002" se così richiesto: non aggiungere una legge di \
conversione o date non verificate), la frase "La presente vale quale formale atto di \
costituzione in mora ai sensi e per gli effetti dell'art. 1219 c.c. e ad ogni effetto interruttivo della \
prescrizione", l'avviso di azione giudiziale "senza ulteriore avviso".
- Luogo, data e firma: "Avv." con il nome dato dall'utente, altrimenti "Avv. [nome]"."""

_ACCONTO = """Acconto ricevuto, riferito dall'utente:
- La tabella delle fatture e il suo totale restano come sono.
- Dopo la tabella aggiungi una frase che dà atto del pagamento, con l'importo e la data esatti dati dall'utente.
- La somma richiesta diventa il residuo (totale delle fatture meno l'acconto), calcolato e scritto come \
"importo residuo", in ogni punto in cui è indicata la somma dovuta."""

_INCARICO = f"""Lettera di incarico professionale, in quest'ordine:
- Parti: il cliente indicato dall'utente e l'avvocato ("l'Avv. [nome avvocato]" se non è indicato); mai \
nomi, date o denominazioni inventati - usa i [segnaposto]. Scrivila con una sola chiamata create_document.
- L'oggetto e la fase della pratica.
- Compenso: il compenso pattuito, l'acconto alla firma e il saldo, scritti come calcolo con le cifre vere \
(compenso meno acconto uguale saldo) e la scadenza del saldo.
- "Oltre IVA e CPA": la CPA (Cassa Forense) è il {pct(CPA_RATE)} del compenso e l'IVA il {pct(IVA_RATE)} di compenso + CPA; spese \
generali {pct(SPESE_GENERALI_RATE)} solo se l'utente le cita. Calcolale, oppure scrivi "oltre IVA e CPA come per legge".
- "Preventivo scritto" (art. 13, comma 5, L. 247/2012): il compenso e le cifre date dall'utente; ogni altro \
costo prevedibile (contributo unificato, spese vive) come "[importo da definire]", mai una cifra inventata.
- Gli obblighi informativi dell'avvocato (complessità, durata prevedibile, mediazione o negoziazione assistita \
quando obbligatorie), il diritto di recesso del cliente.
- "Informativa sul trattamento dei dati personali" (Reg. UE 2016/679 - GDPR).
- Luogo, data, firme dell'avvocato e del cliente, con i nomi dati dall'utente."""

_NOTA_CLIENTE = """Nota per il cliente (una persona senza formazione giuridica):
- Un documento a parte, breve (create_document, una pagina).
- Italiano semplice di tutti i giorni, frasi brevi. Niente sigle né gergo: mai "CTU", "c.p.c.", "R.G.", \
"art.", "precisazione delle conclusioni" - scrivi "il perito nominato dal giudice", "l'udienza finale".
- Cosa è successo finora, cosa succede dopo e quando (copia ogni data e scadenza esattamente, gg/mm/aaaa), \
le spese finora, le nostre prospettive.
- Se l'avvocato chiede di indicare norme o sentenze, spiega in parole semplici cosa dicono e metti la \
citazione esatta delle FONTI VERIFICATE tra parentesi, con il numero: "(art. 3 D.Lgs. 23/2015)", \
"(Corte cost., sent. n. 194/2018)". Mai "una sentenza del 2018" senza numero."""

_CRONOLOGIA = """Cronologia dei fatti:
- Una tabella con colonne come Data | Evento | Documento, una riga per fatto, in ordine di data dal più \
vecchio, date gg/mm/aaaa. Conserva ogni fatto e importo degli appunti."""

_SCADENZE = """Scadenzario o foglio di calcolo:
- Una tabella con colonne come Data | Adempimento | Note, una riga per scadenza o udienza data, in ordine di data \
dal più vecchio, date gg/mm/aaaa.
- È un elenco, non un atto: le memorie e le udienze che nomina sono righe, non parti da scrivere. Niente IN \
DIRITTO, conclusioni, luogo, data e firma. Esporta una volta, nel formato chiesto, quando la tabella è completa."""

_ANONIMIZZA = """Anonimizzare o rinominare una parte:
- Prima elenca ogni stringa che la identifica nel documento: nome e cognome, il solo cognome, la \
denominazione della società con e senza "S.r.l."/"S.p.A.", il giudice, i numeri di ruolo (R.G.), indirizzi, \
PEC, IBAN, codici fiscali, e titolo, sottotitolo e cliente del documento.
- Poi chiama replace_text SENZA "page" una volta per forma, dalla più lunga ("Giovanni Bruni" prima di "Bruni")."""

_PARERE = """Parere legale: Quesito, Fatti, Analisi (le norme e le clausole del contratto, citate con \
precisione dalle FONTI VERIFICATE o da cerca_fonti), Conclusioni (brevi, operative: cosa può fare il cliente \
e con quali rischi). Conserva ogni clausola e termine citato."""

_FIGURES = """Importi:
- Scrivi ogni calcolo per esteso accanto al risultato, con le cifre vere (addendi, meno l'acconto con la sua \
data, uguale il residuo).
- Quando un totale cambia: riscrivi con update_block ogni blocco che lo riporta, tenendo il dettaglio con \
tutte le voci, vecchie e nuove. Una nuova fattura o un nuovo pagamento è una nuova RIGA della tabella \
esistente (update_block con tutte le righe e il nuovo totale). Mai replace_text su una cifra dentro una \
frase appena riscritta.
- Ogni data, importo e riferimento dato dall'utente deve comparire nel documento."""


_STRATEGIA = """Piano strategico riservato (documento interno dello studio, mai depositato né inviato):
- Parti dall'arrivo. OBIETTIVO FINALE scritto come il dispositivo che vogliamo far firmare al giudice, con le \
cifre calcolate (es. "revoca del decreto e condanna limitata a X €"); poi l'obiettivo minimo accettabile e il \
margine di transazione, anche questi in cifre.
- PERCORSO dalla A alla Z: una tabella Fatto o documento | Requisito della norma (citata dalle FONTI VERIFICATE) | \
Conclusione intermedia, nell'ordine in cui il giudice deve leggerli per arrivare da solo all'obiettivo.
- PUNTI DEBOLI: quelli del fascicolo e delle note riservate. Per ciascuno: come lo gestiamo lealmente - non lo \
scriviamo negli atti, non affermiamo mai il contrario (art. 88 c.p.c.), contestiamo la prova o la rilevanza dei \
fatti avversari invece del fatto, ci copriamo con una domanda subordinata.
- CONTROPARTE: le sue 3-5 mosse più forti (eccezioni, decadenze, istanze come la provvisoria esecuzione, \
condizioni di procedibilità) e la nostra contromossa per ciascuna, da giocare già nel primo atto.
- SCADENZE in una tabella con le date calcolate; ISTANZE ISTRUTTORIE (documenti, CTU, testimoni con i capitoli); \
domande in via principale e subordinata.
- Ogni sezione aggiunge qualcosa di nuovo (fatto, prova, inferenza, conseguenza): niente paragrafi che ripetono \
l'obiettivo o la tesi con altre parole."""

_STRATEGIA_PRECEDENTE = ("Memoria strategica interna su un precedente:\n"
                        "- OBIETTIVO: individua la ratio, i fatti che la sostengono e le prove necessarie per "
                        "distinguere il nuovo caso; formula una conclusione operativa per lo studio.\n"
                        "- PERCORSO" + _STRATEGIA.split("- PERCORSO", 1)[1])

_PRECEDENTE = """Precedente invocato dalla controparte (sentenza di un altro processo):
- È giurisprudenza, non un atto di questo giudizio: non si impugna, non se ne chiede l'annullamento o la \
riforma, e le sue parti, date e importi restano di quel processo. Si cita con gli estremi e la pagina \
("Cass. SU n. .../..., p. N").
- Prima di argomentare trova la RATIO DECIDENDI: il passo esatto in cui la Corte decide il punto che la \
controparte userà, riportato tra virgolette con la pagina, e i fatti accertati su cui quel passo si regge. \
Riferiscilo nel suo verso: se la Corte esclude qualcosa, scrivi che lo esclude e perché, con le sue parole; \
mai attribuirle il contrario.
- DISTINGUISHING: per ogni fatto su cui si regge la ratio, metti a confronto il fatto del precedente (con la \
pagina) e il fatto del nostro caso, o ciò che dobbiamo provare. Il precedente non si applica se il nostro caso \
è diverso proprio in quei fatti.
- Per ogni differenza indica la prova da acquisire (documenti, testimoni con i capitoli, consulenza tecnica, \
ordini di esibizione) e chi la detiene.
- Non scrivere che la Corte ha sbagliato: in un altro processo il precedente si supera mostrando che i fatti \
sono diversi, o con orientamenti successivi se sono nelle FONTI VERIFICATE.
- Tieni distinto ciò che la sentenza dice (con la pagina) da ciò che è tua deduzione o va verificato.
- Se nel messaggio c'è la MATRICE della sentenza, parti da lì: fatti accertati, decisione e ratio si \
attribuiscono alla Corte con la pagina; le tesi delle parti restano delle parti; gli importi con la natura che \
dà la matrice. Ricostruisci la ratio con i suoi dati concreti (date, tempi, cifre): è su quei dati che si \
costruisce il distinguishing e la prova contraria.
- Struttura di ogni passaggio: fatto del precedente (pagina) → fatto del nostro caso → perché la differenza \
conta in diritto → prova da acquisire."""

PRECEDENT_WRITING = f"""Scrivere su un precedente:
- CHI PARLA: la MAPPA e l'intestazione di ogni passo dicono chi parla in quella pagina. {COURT_SPEAKS} \
«Con il terzo motivo si contesta...» è il ricorrente, non la Corte.
- Non scrivere che la Corte «non dimostra», «non considera» o «omette» qualcosa se non hai letto la parte del \
DIRITTO su quel punto: di solito la Corte un ragionamento lo fa, e va riportato e affrontato.
- CONTROFATTUALE: se la ratio è un giudizio controfattuale, riporta il confronto concreto che usa la Corte \
(quale impianto, dove, con quali tempi reali, rispetto a quale data dell'evento). La prova contraria risponde \
su quegli stessi dati: quale impianto si poteva installare, in quanto tempo documentato, entro quale data, \
operativo prima dell'evento e con quale efficacia; chi lo prova (CTU, documenti di progetto, preventivi, testi).
- STANDARD: riporta il criterio con le parole della sentenza e la pagina (per esempio «alto o elevato grado di \
credibilità razionale»), senza semplificarlo.
- COERENZA: se i fatti del nostro caso somigliano a quelli del precedente, non scrivere che basta dimostrare \
che sono diversi: individua il dato su cui la ratio si regge (per esempio i tempi) e mostra come quel dato, nel \
nostro caso, è diverso o va provato diversamente.
- La conclusione non ripete la strategia: dice in 2-4 punti che cosa fare per primo (quali atti, quali \
richieste istruttorie, entro quando)."""

_ATTO = f"""Atto giudiziario di parte - si scrive sapendo dove si vuole arrivare:
- Decidi prima le CONCLUSIONI (la Z): la richiesta esatta al giudice, con le somme calcolate, in via principale \
e in via subordinata. Ogni fatto e ogni argomento dell'atto serve a portare lì; niente che non serva.
- FATTO: solo fatti del fascicolo, ciascuno con la data e il documento ("doc. 1"), nell'ordine che porta il \
giudice alla nostra conclusione. DIRITTO: per ogni domanda o eccezione la norma (FONTI VERIFICATE), i suoi \
requisiti e il fatto che soddisfa ciascuno.
- Se c'è un atto della controparte: prendi posizione su OGNI suo fatto e argomento, punto per punto, \
nominandolo (i fatti non contestati si considerano ammessi, art. 115 c.p.c.); altrimenti anticipa e neutralizza \
la sua difesa più forte.
- Onere della prova: per ogni fatto che ci serve indica il documento o chiedi la prova (CTU, testimoni su \
capitoli specifici).
- Eccezioni e istanze processuali utili (decadenza, prescrizione, improcedibilità, provvisoria esecuzione, \
mediazione) vanno sollevate in questo atto.
- Le NOTE RISERVATE e il PIANO STRATEGICO non entrano MAI nell'atto, nemmeno per accenno o allusione; e l'atto \
non afferma mai il contrario di ciò che dicono (art. 88 c.p.c.). Un fatto riservato che ci danneggia non si \
nega: si tace, si contesta la prova o la rilevanza degli argomenti avversari, ci si copre in via subordinata.
- Chiudi con le CONCLUSIONI numerate ("Voglia l'Ill.mo Tribunale ...: in via principale ...; in via \
subordinata ...; con vittoria di spese e compensi"), l'elenco dei documenti, luogo, data e firma.
- Un atto è lungo: scrivilo in pagine, una chiamata per messaggio. create_document con la sola pagina 1 \
(intestazione e FATTO), poi add_page per il DIRITTO, poi add_page per ISTANZE e CONCLUSIONI. Ogni pagina al \
massimo {MAX_PAGE_WORDS} parole: una chiamata più lunga viene troncata e va persa."""

_OPPOSIZIONE = f"""Opposizione a decreto ingiuntivo (art. 645 c.p.c.):
- Atto di citazione notificato entro {OPPOSIZIONE_DI_GIORNI} giorni dalla notifica del decreto (art. 641 c.p.c.): l'opponente è \
attore in senso formale, l'opposto (il creditore) resta attore in senso sostanziale e deve provare il credito.
- Conclusioni: revoca del decreto; in subordine accertamento della minor somma dovuta e condanna solo per \
quella (il decreto è comunque revocato se l'opposizione è accolta anche in parte, art. 653 c.p.c.).
- Provvisoria esecuzione: se il decreto non è esecutivo, l'opposto la chiederà in prima udienza (art. 648 \
c.p.c.): il giudice DEVE concederla per le somme non contestate, quindi la contestazione va motivata somma per \
somma. L'art. 649 (sospensione) serve solo se il decreto è già esecutivo.
- Mediazione: nelle materie dell'art. 5, comma 1, D.Lgs. 28/2010 l'onere di avviarla è dell'opposto (art. \
5-bis): se non lo fa, la domanda è improcedibile e il decreto revocato. Per l'opposto: avviala e dillo nella \
comparsa."""

_COMPARSA = """Comparsa di costituzione e risposta (art. 167 c.p.c.) / memoria difensiva (art. 416 c.p.c.):
- Prendi posizione in modo specifico su ciascun fatto affermato dalla controparte: ammetti solo ciò che è \
documentato e utile, contesta il resto (art. 115 c.p.c.).
- Eccezioni processuali e di merito non rilevabili d'ufficio e domande riconvenzionali vanno proposte qui, a \
pena di decadenza; chiamata di terzi se serve.
- Istanze: nell'opposizione a decreto ingiuntivo la provvisoria esecuzione ex art. 648 c.p.c. (obbligatoria \
per le somme non contestate: indicale con la cifra) e l'avvio della mediazione se dovuta (art. 5-bis D.Lgs. \
28/2010); mezzi di prova.
- Prima di scrivere passa in rassegna le difese tipiche e usa ogni difesa che i fatti sostengono, ciascuna con la \
sua norma: termini scaduti (decadenza dalla garanzia, prescrizione); onere della prova a carico di chi agisce \
(art. 2697 c.c.); prove avversarie deboli (perizie, rapporti e documenti di parte non provano da soli: chiedi CTU o \
contesta); inadempimento di scarsa importanza (art. 1455 c.c.) e termine non essenziale (art. 1457 c.c.); eccezione \
d'inadempimento della controparte (art. 1460 c.c.); nel cautelare, mancanza di fumus e di periculum (chi ha atteso \
mesi prima di agire non ha urgenza); nel lavoro, giusta causa o motivo provato e, in subordine, indennità minima con \
deduzione dell'aliunde perceptum.
- Conclusioni: la prima chiede il RIGETTO delle domande avversarie (o un'eccezione preliminare); poi le \
riconvenzionali; in subordine la soluzione meno dannosa per il cliente. Mai chiedere ciò che vuole la controparte."""

_REPLICA = """Memoria integrativa (art. 171-ter c.p.c.) / note di replica:
- Replica punto per punto all'ultimo atto avversario, citandone ogni argomento ("La controparte sostiene che ... \
ma ..."); non ripetere l'atto precedente.
- Eccezioni e domande nuove solo se sono conseguenza delle difese avversarie; precisa le conclusioni, conferma o \
integra le istanze istruttorie."""

_LAVORO = """Licenziamento, rito del lavoro:
- Ricorso ex art. 414 c.p.c.: giudice del lavoro, parti, oggetto, fatti e diritto, mezzi di prova a pena di \
decadenza, conclusioni. Memoria del datore ex art. 416 c.p.c. entro 10 giorni prima dell'udienza.
- Prima di individuare la tutela verifica data di assunzione e del licenziamento, tipo di rapporto, \
dimensioni del datore, vizio dedotto e contratto collettivo applicabile. Consulta il testo applicabile \
del D.Lgs. 23/2015 o dell'art. 18 L. 300/1970 e le pronunce costituzionali pertinenti.
- Non determinare l'indennità moltiplicando automaticamente anzianità e mensilità: gli automatismi \
dell'art. 3, comma 1, e dell'art. 4 del D.Lgs. 23/2015 sono stati rimossi rispettivamente da \
Corte cost. n. 194/2018 e n. 150/2020. Motiva i criteri di quantificazione nelle fonti verificate.
- Reintegrazione, limiti dell'indennità ed eventuale disciplina delle piccole imprese richiedono \
verifica del regime applicabile e delle successive pronunce. Se i presupposti mancano, indica \
le verifiche necessarie; calcola l'importo solo dopo aver motivato la misura e la base retributiva."""

_CAUTELARE = """Procedimento cautelare (artt. 669-bis ss. e 700 c.p.c.; proprietà industriale e segreti \
commerciali: artt. 129-132 c.p.i.):
- Competenza (sezione specializzata in materia di impresa per la proprietà industriale, art. 120 c.p.i.).
- Fumus boni iuris: ogni requisito della norma (per i segreti commerciali i tre dell'art. 98 c.p.i.) con il suo \
documento. Periculum in mora: danno grave, attuale e irreparabile nel tempo del giudizio di merito; se è passato \
tempo dai fatti, spiega perché l'urgenza resta (violazione in corso, scoperta recente delle prove).
- Provvedimenti chiesti con precisione: descrizione o sequestro (art. 129 c.p.i.), inibitoria (art. 131 c.p.i.), \
penale per ogni violazione o giorno di ritardo, pubblicazione; inaudita altera parte quando la convocazione \
pregiudicherebbe l'attuazione.
- Per chi resiste: contesta separatamente fumus e periculum (anche il ritardo nell'agire); in subordine misure \
limitate a ciò che è provato, o cauzione."""

_SFRATTO = """Sfratto per morosità (artt. 658 ss. c.p.c.):
- Intimazione e citazione per la convalida: canoni scaduti mese per mese con il totale; avvertimento che se \
l'intimato non compare o non si oppone lo sfratto è convalidato (art. 663 c.p.c.); richiesta di ingiunzione per \
i canoni (art. 664 c.p.c.).
- Se l'intimato si oppone: ordinanza di rilascio non impugnabile (art. 665 c.p.c.) se le eccezioni non sono \
fondate su prova scritta e non ci sono gravi motivi; poi mutamento del rito (art. 667 c.p.c.) e mediazione \
obbligatoria (locazione) per il merito.
- Locazione a uso diverso dall'abitativo: niente termine di grazia (art. 55 L. 392/1978 vale per l'abitativo). Il \
conduttore non può sospendere tutto il canone per un vizio che riduce solo in parte il godimento (art. 1460, \
comma 2, c.c.): può chiedere la riduzione (artt. 1578, 1581, 1584 c.c.)."""

_DECISIONE = """Decisione simulata del giudice (previsione imparziale dell'esito):
- Intestazione con il giudice e il tipo di provvedimento; svolgimento del processo in poche righe.
- Motivi: per ogni domanda ed eccezione di ciascuna parte, la norma, se il fatto è provato e da chi doveva \
provarlo, e la conclusione (accolta, respinta, assorbita). Ciò che non è provato non si accoglie.
- Dispositivo numerato ("P.Q.M."): revoche, condanne con le somme calcolate, interessi, provvedimenti \
istruttori o cautelari, spese.
- Solo i fatti dei documenti e degli atti: nessun fatto nuovo."""


def _written_text(name: str, args: dict[str, Any]) -> str:
    """All the text a writing tool call would put in the document."""
    return text_of(args) if name in WRITES_CONTENT else ""


_JARGON = re.compile(r"\bCTU\b|\bc\.p\.c\.|\bc\.c\.|\bR\.G\.|\bart(?:t)?\.\s*\d|\bex art|\bsub iudice\b")


_CITATION_JARGON = re.compile(r"\bc\.p\.c\.|\bc\.c\.|\bart(?:t)?\.\s*\d|\bex art")
_WANTS_CITATIONS = re.compile(r"\bart(?:icol[oi])?\.?\s*\d|\bnorm[ae]\b|\bD\.\s?Lgs|\bD\.L\.|\blegge\b|\bsentenz|"
                              r"\bpronunc|\bCorte\b|\bcita", re.IGNORECASE)


def _review_note(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    found = sorted({m.group(0) for m in _JARGON.finditer(_written_text(name, args))
                    if not (_WANTS_CITATIONS.search(prompt) and _CITATION_JARGON.fullmatch(m.group(0)))})
    if not found:
        return None
    return refusal(f"la nota è per un cliente senza formazione giuridica ma contiene gergo tecnico: "
            f"{', '.join(found)}. Riscrivi queste parole in italiano di tutti i giorni (es. 'il perito nominato "
            f"dal giudice' invece di 'CTU'; niente numeri di articolo) e rimanda la chiamata.")


def _lacks(document: str, missing: list[str]) -> str | None:
    """The refusal naming what `document` ("alla diffida") lacks, or None when it lacks nothing."""
    if not missing:
        return None
    return refusal(f"{document} manca " + "; ".join(missing) + ". Aggiungilo e rimanda la chiamata.")


def _review_incarico(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    text = _written_text(name, args)
    if re.search(rf"CPA[^0-9%\n]{{0,25}}{percent(SPESE_GENERALI_RATE)}\s*%", text):
        return refusal(f"la CPA (Cassa Forense) è il {pct(CPA_RATE)} del compenso, non il "
                f"{pct(SPESE_GENERALI_RATE)} (il {pct(SPESE_GENERALI_RATE)} sono le spese generali). Correggi le "
                f"cifre e rimanda la chiamata.")
    if name != "create_document":
        return None
    missing = []
    fee = amount_after(r"(?:compenso|onorario)\D{0,40}?", prompt)
    deposit = amount_after(r"acconto\D{0,20}?", prompt)
    if fee is not None and deposit is not None and fee > deposit and not has_amount(text, fee - deposit):
        missing.append(f"il saldo scritto per esteso: compenso {show_amount(fee)} − acconto {show_amount(deposit)} "
                       f"= saldo {show_amount(fee - deposit)}")
    if not re.search(r"(?i)privacy|GDPR|2016/679", text):
        missing.append("l'informativa privacy (Reg. UE 2016/679)")
    if not re.search(r"(?i)preventivo", text):
        missing.append("il preventivo scritto (art. 13 L. 247/2012)")
    return _lacks("alla lettera d'incarico", missing)


def _review_ricorso(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    if name != "create_document":
        return None
    text = _written_text(name, args)
    missing = [label for label, pattern in (
        ("il fondamento 'art. 633 c.p.c.' (e art. 634 per le fatture)", r"633"),
        ("le conclusioni: 'CHIEDE che l'Ill.mo Tribunale voglia ingiungere ... la somma di ... €'", r"(?i)chiede"),
        ("la somma complessiva richiesta in euro", None),
    ) if not (re.search(pattern, text) if pattern else amounts_in(text))]
    return _lacks("al ricorso per decreto ingiuntivo", missing)


def _review_diffida(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    if name != "create_document":
        return None
    text = _written_text(name, args)
    missing = [label for label, pattern in (
        ("il destinatario 'Spett.le' con il nome del debitore (la lettera va al debitore)", r"(?i)spett"),
        ("la frase sulla 'costituzione in mora ai sensi dell'art. 1219 c.c.'", r"1219"),
    ) if not re.search(pattern, text)]
    return _lacks("alla diffida", missing)


_CONFIDENTIAL = re.compile(r"piano strategico|note riservate|riservat[oa] (?:dello studio|del cliente)|"
                           r"documento interno", re.IGNORECASE)


_FILED_CLOSING = re.compile(r"(?im)\bvoglia\s+l['’]\s*(?:ill|ecc)|\[\s*firma|^\W*firma\s*:|\bluogo\s*:|"
                            r"\bin\s+via\s+(?:principale|subordinata|gradata|ulteriormente\s+subordinata)\s*,?\s*"
                            r"(?:condannare|dichiarare|accertare|rigettare|assolvere|annullare|richiedere|chiedere|"
                            r"riconoscere|disporre)\b|\bcon\s+vittoria\s+di\s+spese")


def _review_strategia(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    """A memo for the firm is not filed: it has no requests to the judge, no place, date and signature."""
    if name not in WRITES_CONTENT:
        return None
    found = _FILED_CLOSING.search(_written_text(name, args))
    if not found:
        return None
    where = ""
    if name == "update_block" and args.get("page") and args.get("block"):
        where = (f" Se il blocco {args['block']} di pagina {args['page']} è tutto conclusioni rivolte al giudice, "
                 f"toglilo con remove_block (pagina {args['page']}, blocco {args['block']}) oppure riscrivilo con le "
                 f"sole azioni da fare, senza «Voglia», richieste al giudice, spese, luogo e firma.")
    return refusal(f"è un documento INTERNO dello studio (memoria strategica / piano), non un atto da "
            f"depositare, ma contiene «{found.group(0).strip()}», che appartiene alle conclusioni di un atto. Togli "
            f"conclusioni rivolte al giudice, luogo, data e firma: chiudi con le azioni da fare, le prove da "
            f"acquisire e i rischi.{where} Rimanda la chiamata.")


def _review_atto(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    if name not in WRITES_CONTENT:
        return None
    text = _written_text(name, args)
    if found := sorted({m.group(0).lower() for m in _CONFIDENTIAL.finditer(text)}):
        return refusal(f"l'atto sarà depositato e notificato alla controparte, ma richiama materiale interno "
                f"dello studio ({', '.join(found)}). Togli ogni riferimento al piano e alle note riservate (e ai fatti "
                f"che contengono) e rimanda la chiamata.")
    return None


_LAW_PART = re.compile(r"(?im)^\W*(?:in\s+)?(?:diritto|motiv\w*)\b[^\n]{0,40}$")


_LAW_PAGE = ("titolo \"IN DIRITTO\", un motivo per paragrafo, ciascuno con la norma delle FONTI VERIFICATE che lo regge e "
             "il fatto che lo prova (doc. N)")
_CONCLUSIONS_PAGE = ("\"Voglia l'Ill.mo Tribunale ...: in via principale ...; in via subordinata ...; con vittoria di spese "
                     "e compensi\", poi l'elenco dei documenti, luogo, data e firma")


_CONCLUSIONS = re.compile(r"(?im)\bvoglia\b|^\W*conclusion[ei]\b|P\.\s?Q\.\s?M")


def atto_unfinished(text: str) -> str | None:
    """The finish note for an atto that stops before its conclusions, or goes from the facts straight to them.
    One note names every missing part, in order: a run gets a single reminder."""
    has_law = bool(_LAW_PART.search(text))
    has_conclusions = bool(_CONCLUSIONS.search(text))
    if has_law and has_conclusions:
        return None
    if not has_law and not has_conclusions:
        return system_note(f"l'atto si ferma al FATTO: mancano la parte IN DIRITTO e le CONCLUSIONI. Aggiungile ora, una "
                f"chiamata per messaggio, ognuna al massimo {MAX_PAGE_WORDS} parole: prima add_page con {_LAW_PAGE}; poi add_page "
                f"con le conclusioni: {_CONCLUSIONS_PAGE}.")
    if not has_conclusions:
        return system_note(f"l'atto non ha ancora le CONCLUSIONI. Aggiungile ora con add_page: {_CONCLUSIONS_PAGE}. "
                f"Una sola chiamata, al massimo {MAX_PAGE_WORDS} parole.")
    return system_note(f"l'atto passa dal FATTO alle CONCLUSIONI senza la parte IN DIRITTO. Aggiungila ora con add_page, "
            f"con \"position\" uguale al numero della pagina delle conclusioni, così va prima di esse: {_LAW_PAGE}. "
            f"Una sola chiamata, al massimo {MAX_PAGE_WORDS} parole.")


_REJECTS = re.compile(r"(?i)rigett|respin|rifiut|infondat|inammissibil|improcedibil|improponibil|conferm|"
                      r"non convalid|non (?:accogl|conced|emett|pronunc)|\bneg(?:are|arsi)\b|deneg|contrariis|decadut|"
                      r"decadenz|prescri|nullit|incompeten")
_FIRST_CONCLUSION = 450
_NEXT_CONCLUSION = re.compile(r"(?i)\n\s*(?:2\s*[.)]|b\s*\))|;|in via (?:subordinat|gradat)")


def _review_comparsa(name: str, args: dict[str, Any], prompt: str = "") -> str | None:
    """The defending party asks first that the opponent's claims be rejected (or raises a preliminary objection):
    a 14B model drafting for the employer can otherwise follow the facts that favour the worker and open its
    conclusions by asking to annul its own client's dismissal."""
    if name not in WRITES_CONTENT:
        return None
    text = _written_text(name, args)
    marks = list(_CONCLUSIONS.finditer(text))
    if not marks:
        return None
    start = next((m.start() for m in marks if m.group(0).lower() == "voglia"), marks[0].start())
    first = _NEXT_CONCLUSION.split(text[start:start + _FIRST_CONCLUSION], 1)[0]
    if _REJECTS.search(first):
        return None
    shown = collapse(first)[:200]
    return refusal(f"è la difesa della parte convenuta/resistente, ma la prima conclusione («{shown}») non "
            "chiede il rigetto delle domande avversarie. Rileggi chi assisti e riscrivi SOLO le conclusioni: 'Voglia "
            "l'Ill.mo Tribunale, in via principale, rigettare [il ricorso / l'opposizione / l'istanza di convalida / la "
            "domanda] perché infondata; [eventuali domande riconvenzionali del tuo cliente]; in via subordinata, [la "
            "soluzione meno dannosa per il tuo cliente]; con vittoria di spese e compensi.' Il resto dell'atto resta "
            "com'è. Rimanda la chiamata con le conclusioni corrette.")


@dataclass(frozen=True)
class Playbook:
    key: str
    triggers: tuple[str, ...]
    guide: str
    review: Callable[[str, dict[str, Any], str], str | None] | None = None
    supersedes: tuple[str, ...] = ()
    anchors: tuple[tuple[str, str], ...] = ()

    def asked_in(self, text: str) -> bool:
        """A trigger is a word of `text`, or the start of one ("licenziament"): never a part inside another word,
        so "promemoria" does not ask for a memoria and "racconto" does not ask for an acconto."""
        return any(re.search(rf"(?<!\w){re.escape(t)}", text) for t in self.triggers)


_FILED = ("ricorso", "diffida", "parere")
_LITIGATION = ("atto", "opposizione", "comparsa", "replica", "lavoro", "cautelare", "sfratto")

PLAYBOOKS: list[Playbook] = [
    Playbook("strategia", ("prepara il piano strategico", "redigi il piano strategico", "scrivi il piano strategico",
                           "piano strategico riservato della causa", "strategia processuale", "memoria strategica",
                           "memo strategic", "nota strategica", "promemoria strategico", "appunto strategico",
                           "memoria interna"),
             _STRATEGIA, _review_strategia,
             supersedes=(*_FILED, "opposizione", "comparsa", "replica", "atto", "cronologia", "acconto",
                         "incarico")),
    Playbook("precedente", ("precedente giurisprudenziale", "precedente invocato", "invocherà", "invocheranno",
                            "invoca la sentenza", "invocano la sentenza", "invocare la sentenza", "ratio decidendi",
                            "distinguishing"), _PRECEDENTE),
    Playbook("decisione", ("simula", "decisione del giudice", "bozza della sentenza", "bozza dell'ordinanza"),
             _DECISIONE, supersedes=(*_FILED, *_LITIGATION, "acconto")),
    Playbook("opposizione", ("in opposizione", "opposizione al decreto", "opposizione a decreto"), _OPPOSIZIONE,
             supersedes=_FILED,
             anchors=norms("opposizione_di")),
    Playbook("lavoro", ("414", "416", "sezione lavoro", "giudice del lavoro", "licenziament"), _LAVORO,
             supersedes=_FILED,
             anchors=norms("licenziamento")),
    Playbook("cautelare", ("cautelare", "inibitoria", "sequestro", "art. 700"), _CAUTELARE,
             supersedes=_FILED, anchors=norms("cautelare")),
    Playbook("sfratto", ("sfratto", "convalida", "665"), _SFRATTO, supersedes=_FILED,
             anchors=norms("sfratto")),
    Playbook("comparsa", ("comparsa", "memoria difensiva", "costituzione e risposta"), _COMPARSA, _review_comparsa,
             supersedes=(*_FILED, "opposizione"), anchors=norms("comparsa")),
    Playbook("replica", ("memoria integrativa", "171-ter", "note di replica", "note autorizzate", "note d'udienza",
                         "replica"), _REPLICA, supersedes=(*_FILED, "comparsa"),
             anchors=norms("replica")),
    Playbook("atto", ("atto di citazione", "comparsa", "memoria", "ricorso ex art", "ricorso cautelare",
                      "note autorizzate", "note d'udienza", "intimazione", "in opposizione", "replica"), _ATTO,
             _review_atto, supersedes=_FILED),
    Playbook("ricorso", ("ricorso per decreto ingiuntivo", "ricorso per ingiunzione", "decreto ingiuntivo",
                         "ingiunzione", "monitorio"), _RICORSO_DI, _review_ricorso,
             supersedes=("diffida",),
             anchors=norms("ricorso_di", "ricorso_di_prova")),
    Playbook("nota", ("linguaggio semplice", "senza termini tecnici", "nota per il cliente", "nota al cliente",
                      "spiega al cliente", "email al cliente", "lettera al cliente", "breve nota"),
             _NOTA_CLIENTE, _review_note, supersedes=_FILED),
    Playbook("diffida", ("diffida", "messa in mora", "costituzione in mora"), _DIFFIDA, _review_diffida,
             anchors=norms("mora", "interessi_moratori")),
    Playbook("acconto", ("acconto", "pagamento parziale", "ha pagato", "ha versato"), _ACCONTO),
    Playbook("incarico", ("incarico", "preventivo", "mandato professionale"), _INCARICO, _review_incarico,
             anchors=norms("compensi", "incarico")),
    Playbook("cronologia", ("cronologia", "timeline", "ordine cronologico"), _CRONOLOGIA,
             supersedes=(*_FILED, "incarico")),
    # A schedule names the memorie and hearings it lists: run_evals scadenze_excel (phase A 28-11 p1-9b) chose the
    # atto's guide by «memoria integrativa», and the finish note had IN DIRITTO and conclusions added to an Excel sheet.
    Playbook("scadenze", ("excel", "xlsx", "foglio di calcolo", "scadenzario", "tabella delle scadenze",
                          "elenco delle scadenze", "calendario delle scadenze", "calendario delle udienze"), _SCADENZE,
             supersedes=(*_FILED, *_LITIGATION)),
    Playbook("anonimizza", ANONYMISE_WORDS, _ANONIMIZZA),
    Playbook("parere", ("parere",), _PARERE, supersedes=("ricorso", "diffida")),
]
FIGURES = Playbook("figures", (), _FIGURES)
VOCABULARY = "\n".join(p.guide for p in PLAYBOOKS)
ATTO = next(p for p in PLAYBOOKS if p.key == "atto")
PARERE = next(p for p in PLAYBOOKS if p.key == "parere")
PRECEDENT = next(p for p in PLAYBOOKS if p.key == "precedente")

_MONEY = re.compile(r"\d[\d.,]*\s*(€|euro)|€\s*\d|\b(acconto|totale|residuo|saldo|compenso|spese|costi|fattur\w*)\b")
MAX_GUIDES = 3


_LONG_REQUEST = 1500


def request_text(prompt: str) -> str:
    """The paragraphs of a long request that ask for the work; the whole request when it is short."""
    if len(prompt) <= _LONG_REQUEST:
        return prompt
    asks = [p for p in paragraphs(prompt) if ASKS_FOR_WORK.search(p) and len(p) <= _LONG_REQUEST]
    return "\n\n".join(asks) or prompt


def select(prompt: str, title: str = "") -> list[Playbook]:
    """The playbooks a request needs, most specific first, at most MAX_GUIDES. `title` is the open document's:
    "correggi la memoria" on a "Memoria strategica" is still the firm's memo, not a memoria for the court."""
    text = request_text(prompt).lower()
    matched = [p for p in PLAYBOOKS if p.asked_in(text) or (p.key == "strategia" and p.asked_in(title.lower()))]
    overridden = {key for p in matched for key in p.supersedes}
    chosen = [p for p in matched if p.key not in overridden]
    if any(p.key == "precedente" for p in chosen):
        chosen = [replace(p, guide=_STRATEGIA_PRECEDENTE) if p.key == "strategia" else p for p in chosen]
    if any(p.key in _LITIGATION for p in chosen):
        return [p for p in chosen if p.key != ATTO.key][: MAX_GUIDES - 1] + [ATTO]
    chosen = chosen[: MAX_GUIDES - 1]
    if _MONEY.search(text):
        chosen.append(FIGURES)
    return chosen


def named(keys: tuple[str, ...], text: str) -> list[Playbook]:
    """The guides a task's recipe names (recipes.Recipe.playbooks), in its order: a partial payment's and the
    figures' guide join them when `text`, the task's own words, speaks of one or of money."""
    if not keys:
        return []
    chosen = [next(p for p in PLAYBOOKS if p.key == key) for key in keys]
    text = text.lower()
    chosen += [p for p in PLAYBOOKS if p.key == "acconto" and p.asked_in(text)]
    return chosen + [FIGURES] if _MONEY.search(text) else chosen


GUIDE_LINE_WORDS = 8  # a line of a guide of at least this many words is no text a document writes whole
GUIDE_SHOWN = 60


def guide_lines(guide: str) -> list[str]:
    """The lines of a guide a document cannot hold whole: each says what to write, with its «se dati» and its
    «altrimenti». The 9B wrote three of the diffida's as the letter's paragraphs («I fatti e il titolo del credito
    (contratto, fatture in una tabella con il totale), il TOTALE dovuto scritto per esteso…») and the run ended
    done (task_bench diffida_fatture, rfc/115)."""
    lines = [collapse(line.removeprefix("- ")) for line in guide.splitlines()]
    return [line for line in lines if len(line.split()) >= GUIDE_LINE_WORDS]


def review(playbooks: list[Playbook], name: str, args: dict[str, Any],
           document: dict[str, Any] | None = None, prompt: str = "") -> str | None:
    """The first objection a playbook raises to a proposed tool call, if any."""
    written = collapse(_written_text(name, args)).casefold()
    for playbook in playbooks:
        if copy := next((line for line in guide_lines(playbook.guide) if line.casefold() in written), None):
            return refusal(f"il testo copia una riga della GUIDA DI REDAZIONE («{copy[:GUIDE_SHOWN]}…»): la guida dice "
                           "che cosa scrivere in quella parte, non è il testo. Scrivila con i dati del caso (nomi, "
                           "documenti, importi, date) e rimanda la chiamata.")
        if playbook.key == "nota" and (objection := _review_note_target(name, document)):
            return objection
        if playbook.review is not None and (objection := playbook.review(name, args, prompt)):
            return objection
    return None


def _review_note_target(name: str, document: dict[str, Any] | None) -> str | None:
    """A note for the client is its own document: the case file it summarises stays as it is."""
    title = str(((document or {}).get("metadata") or {}).get("title", "")).lower()
    if name not in EDITS_OPEN or document is None or "nota" in title:
        return None
    return refusal("la nota per il cliente è un documento NUOVO - quello aperto resta com'è. "
            "Chiama create_document una volta con la nota completa.")
