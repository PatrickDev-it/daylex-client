# P1: attribuzione e verifica selettiva, 2 novembre 2026

## Intervento

La provenienza di atti e risposte passa per `source_review.review_claims`; il
controllo blocca solo riferimenti o dati oggettivamente errati. I documenti con
OCR incerto producono `UNKNOWN` sul dato discrepante. Conflitti espliciti tra
due allegati sono segnalati con entrambi i numeri di documento. Citazioni al
motore interno di retrieval sono corrette; la chat richiama file e pagina,
gli atti `(doc. N)`, le norme la fonte primaria. Le richieste di lettura
documentale non innescano automaticamente una ricerca normativa. Il giudice
dell'intera frase è disponibile solo in modalità `shadow`, disattivata per
impostazione predefinita: i suoi verdetti non intervengono sul contenuto.

## Verifica locale

`python -m pytest -q`: 405 test superati. `python -m ruff check
paperagent_server tests evals/p1_e2e.py evals/p1_stage.py
evals/staged_ab.py evals/live_p1_smoke.py`: superato.
Tra i test nuovi: scaglione legale con valore variabile, OCR, negazione e
importi conflittuali in due file reali, esclusione del precedente, citazione
"RAG" come fonte, doppio canale chat/atto, osservazione senza testo nei log,
pagina finale vuota e instradamento della lettura documentale.

## Confronto GPU P0/P1

Due API isolate, stesso Qwen3.8-27B, quattro scenari identici in sequenza
senza ripetizioni: P0 `7c34e9abb76b`, candidato P1 `242746807885` con
audit `shadow`. Dati grezzi: `out/p1-agent-ab.json`; atti e risposte:
`out/20261102-023806/` e `out/20261102-024200/`.

| Misura | P0 | P1 con shadow |
|---|---:|---:|
| Controlli automatici | 31/31 | 31/31 |
| Tempo complessivo | 233 s | 298 s |
| Token prompt | 101.849 | 104.763 |
| Token output | 6.655 | 6.879 |
| Token prompt da cache | 90.329 | 89.504 |
| Passaggi complessivi | 12 | 12 |

L'audit ha aggiunto 18,4 s misurati nei quattro run; i 46,6 s residui
comprendono variabilità del modello, cache e una seconda creazione della
nota nel P1. Il campione non stima la latenza di produzione e non isola il
contributo di ciascuna patch. La nota P1 ha una sola pagina utile; la sua
risposta mostra però un'autocorrezione visibile. Il parere P1 continua ad
assumere compravendita e inadempimento accertato benché la richiesta non
fornisca tali premesse; il 9/9 automatico non prova fedeltà semantica.

L'audit ha campionato 11 frasi: 4 `entailed`, 6 `insufficient`, una riga
mancante, nessuna citazione inventata. Nei primi run il prompt del giudice
non includeva i fatti della richiesta: quei verdetti non sono interpretabili
come qualità del testo. Il pacchetto finale include la richiesta, il
documento aperto, gli allegati e le fonti giuridiche in sezioni distinte;
la correzione richiede una prova separata ed è lasciata fuori dai blocchi.

## Pacchetto finale e rilascio

Il candidato finale `849a0dae8234` include, dopo il confronto, il contesto
completo del giudice, la segnalazione prudente dei conflitti OCR, una regola
di attribuzione condizionale dei presupposti mancanti, la selezione delle
richieste di sola lettura e lo stop server-side sul token spurio `</think>`.
Non è quindi la stessa revisione del confronto quantitativo precedente.

Il canary finale carica quietanza ed estratto che affermano il contrario sul
saldo della stessa fattura: HTTP 200 in 22,86 s, `sourceConflicts=1`, entrambe
le pagine citate e nessuna prevalenza arbitraria, nessuna duplicazione o
tag nella risposta. Uno dei PDF brevi viene anche letto via OCR sul server:
escludere tutto l'OCR aveva nascosto il contrasto al rilevatore; ora è un
avviso da verificare, senza blocco. L'audit `shadow` ha campionato tre frasi,
con due `entailed`, un `conflict`, una citazione di supporto non letterale e
5,30 s aggiuntivi. Il difetto del giudice resta misurato, non soppresso.

Una ripetizione finale del parere passa ancora 9/9 ma richiede 175 s con
shadow e due correzioni di provenienza. Mantiene "compravendita" e
"inadempiente" come fatti accertati: la nuova istruzione sulle premesse
non ha eliminato questo errore. Il report è `out/p1-final-parere.md`.
Non c'è evidenza di affidabilità semantica sufficiente per un blocco rigido.

Installato tramite `deploy/rollout-api.sh`; API e LLM attivi e health locale
con sorgente `849a0dae8234`. Lo smoke attraverso `https://api.daylex.it`
passa 5/5 controlli in 11,7 s, senza modificare il documento. Il percorso
pubblico `/health` restituisce 404 per configurazione Caddy; la salute con
modello/build/sorgente è esposta solo su loopback. Il giudice semantico è
`off` in produzione e disponibile come `SEMANTIC_AUDIT_MODE=shadow`.

Bundle SHA256:
`cb3ebcac67cf5f4b88d1ef6c33c2a3a9a32d96f13fd4f417d7a3d1ccf492aea5`.
Bundle conservato in `out/p1-final-api.tar.gz`; telemetria dei canary in
`out/p1-final-runs.jsonl`. Le API di staging 8791/8792/8793 sono chiuse.
Backup del pacchetto precedente:
`/opt/paperagent/api-backups/paperagent_server.20261102T020908Z`.
Per rollback: fermare `paperagent-api`, conservare la directory corrente,
riportare il backup in `/opt/paperagent/api/paperagent_server`, riavviare
`paperagent-api`. Nessuna migrazione dati è richiesta.

## Limiti decisionali

Il conflitto individuato deterministicamente riguarda solo proposizioni
quasi identiche con polarità, data o importo discordante. Le parafrasi e il
contenuto OCR restano fuori dalla garanzia. Il controllo dopo lo streaming
può aggiungere una rettifica alla risposta già visibile; la prevenzione
assoluta di una citazione errata nel primo token richiederebbe buffering della
risposta. Il giudice semantico rimane osservazionale: il pilota precedente
mostrava dipendenza dall'ordine delle fonti e citazioni non letterali.
