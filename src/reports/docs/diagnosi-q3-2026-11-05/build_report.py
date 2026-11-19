"""Produce the human audit from preserved measured artifacts, without credentials."""
import hashlib
import json
from pathlib import Path

R = Path(__file__).resolve().parent
def read(name):
    return json.loads((R / name).read_text(encoding='utf-8'))

causal = read('causal-summary.json')['summaries']
dev = read('audited-summary-v2.json')
holdout = read('blind-summary.json')
load = read('load-four-accepted.json')
final = read('final-verification.json')
assert final['passed'] and read('activation-decision.json')['technical_activation']
peak = max(int(x['values'].split(',')[0]) for x in load['gpu'])
text = '''DAYLEX — DIAGNOSI CAUSALE DEL Q3 E ATTIVAZIONE DELLA RICERCA GUIDATA
Data: 5 novembre 2026. RFC035 / ADR017.

ESITO E PERIMETRO
Ricerca guidata abilitata nella configurazione installata: LEGAL_QUERY_PLANNING=on.
La produzione NON è stata accesa: API e LLM restano inattivi sotto il blocco persistente richiesto dall’utente.
La funzione entrerà in uso al successivo avvio di produzione esplicitamente autorizzato.
SEMANTIC_AUDIT_MODE=off; nessuna qualificazione automatica del giudizio semantico o degli atti.
Solo Q3 originale; nessuna modifica dei pesi, LoRA, nuova quantizzazione o uso di altri modelli.
Tutte le inferenze e gli indici sono stati eseguiti sul dedicato SSH gpu; nessun dato riservato o servizio a pagamento.
Attivazione tecnica del recupero, non certificazione di accuratezza giuridica universale.

RISPOSTA ALLA DOMANDA: QUANTO DIPENDE DALLE EVIDENZE E QUANTO DAL Q3?
Non esiste ancora una percentuale attendibile riferita al traffico reale dello studio.
Le prove distinguono cause riprodotte; i loro denominatori diversi non vanno sommati o trasformati in prevalenza reale.
1. Corpus: 13 richieste su 96 non avevano il bersaglio nello snapshot corrente. Tutte recuperate aggiungendo fonti ufficiali,
   riproducendo gli stessi piani già generati: miglioramento dovuto ai dati, senza nuova inferenza o modifica del Q3.
2. Trasmissione delle evidenze: il revisore ignorava consultazioni successive all’ammissione e tagliava le fonti.
   Tre test riproducono prima il difetto. Ora legge il registro condiviso read_in_sources e conserva testo, origine e identità.
3. Fusione: una fonte pertinente era terza nella ricerca riscritta RRF, ma spariva nei venti risultati finali.
   Il consenso fra rami penalizzava precisamente le nuove evidenze cercate dalla riscrittura. Riproduzione prima/dopo conservata.
4. Interpretazione temporale: «alla data … quale fonte è disponibile per art.» non veniva letta come richiesta storica;
   «art.» non era riconosciuto come intento normativo quando il documento era aperto. Il Q3 riceveva la fonte corrente.
5. Verificatore deterministico: la data identificativa della legge era cercata nel corpo dell’articolo invece che nei metadati.
   La legge 8 marzo 2017, n. 24 veniva bloccata nonostante l’identità ufficiale corretta; corretto il proprietario del controllo.
6. Sistema Q3+prompt: con evidenze complete restano falsi assensi sui conflitti. Accorciare il contesto non li elimina.
   Questi errori non sono timeout. Senza un controllo a parità di pesi non quantizzati non si possono attribuire causalmente al Q3.
7. Misura: due quesiti scritti per la diagnosi erano difettosi; corretti sulla fonte ufficiale in una V2 distinta, non occultati.

PROVA CONTROLLATA DEL REVISORE: 576 INFERENZE
192 casi sintetici, quattro etichette per ciascuno dei 48 domini; tre condizioni con stesso modello, prompt e decodifica.
Una famiglia di fonti per dominio: gli esempi sono correlati e non costituiscono un gold professionale indipendente.
Condizione iniziale: fonti volutamente incomplete; il bersaglio di giudizio è quello consentito dalle fonti effettivamente mostrate.
Condizione consultata: tutte le fonti necessarie più contesto neutro. Condizione minima: stesse prove senza il contesto neutro.
'''
for name, label in [('initial', 'Iniziale incompleta'), ('consulted', 'Consultata completa'), ('minimal', 'Minima completa')]:
    s = causal[name]
    text += (f"{label}: {s['correct']}/{s['n']} corretti rispetto alle fonti fornite; "
             f"falsi assensi {s['false_clear']}; invalidi/errori {s['invalid_or_error']}; "
             f"p50 {s['seconds_p50']:.3f}s, p95 {s['seconds_p95']:.3f}s.\n")
text += '''Rispetto alla conclusione ottenibile dal fascicolo completo, la condizione iniziale coincide soltanto in 49/192 casi.
Fornire le prove mancanti recupera 140 classificazioni senza regressioni in questa ablation costruita appositamente.
NON significa che il 97,9% dei guasti reali sia colpa del recupero: le omissioni sono state introdotte per costruzione.
Fonti complete: tre falsi assensi su 48 conflitti, 6,25% di quella classe; zero errori di trasporto o citazioni invalide.
I falsi assensi non riguardano esattamente gli stessi casi nelle due condizioni complete: sensibilità al contesto residua.
Restano i precedenti esiti RFC034: 115/130 nei casi complessi e 377/384 paritari con sei falsi assensi.
Quei casi fornivano già le fonti complete; la correzione del campionatore non può spiegare retroattivamente quegli errori.
Conclusione: revisore osservativo, mai un’approvazione automatica; criteri semantici invariati e non superati.

CORPUS: INTERVENTO ISOLATO DAL MODELLO
Il primo insieme di 96 quesiti aveva 83 bersagli presenti e tredici assenti; guided 80/96, dense 78/96.
Gli assenti dipendevano da cinque atti presenti solo come osservazioni storiche, non come snapshot corrente completo.
Acquisizione integrale ufficiale tramite la pipeline Normattiva, con ricevute, originali, hash e generazione separata:
- DPR600/1973: 107 articoli; L203/1982: 66; L218/1995: 80; L24/2017: 18; L287/1990: 53.
Totale aggiunto: cinque atti e 324 articoli. Corpus finale: 127 atti, 21.388 articoli, 5.099 pronunce.
Le 211 osservazioni storiche rimangono invariate: questo intervento non amplia artificialmente gli intervalli di vigenza.
Tutti gli atti, articoli, pronunce, lacune e record storici precedenti sono conservati, verificati per contenuto.
Il replay dei piani congelati sul nuovo corpus passa da 80 a 93/96; recupera tutti e soli i tredici assenti.
Sulle 132 regressioni, il solo corpus nuovo conserva 130/132. Nessun nuovo modello è necessario per questo guadagno.

STRUMENTO DI MISURA E FUSIONE DEI RISULTATI
Due domande V1 non consentivano di attribuire con rigore il mancato bersaglio al Q3:
- Trasporti: domanda sui bagagli abbinata all’art.400 cod.nav., che tratta impedimenti del passeggero.
- Energia: domanda generica AIA abbinata specificamente ai criteri BAT dell’art.29bis.
V1 conservata integralmente; V2 corregge solo queste domande, mantiene i bersagli e tutte le soglie.
V2 resta sviluppo revisionato dall’agente: non viene spacciata per prova cieca o revisione professionale.
Per l’art.1571 c.c. il Q3 proponeva indizi sbagliati ma riscritture pertinenti; il risultato utile veniva perso nella fusione.
Confrontati piani congelati con rami densi, RRF e BM25; le sole sostituzioni del motore non risolvevano la perdita.
Regola finale: massimo sei indizi canonici, otto risultati originali, primi tre per riscrittura RRF, completamento per fusione.
Massimo venti candidati, deduplicazione, stesso scope e data richiesta; nessun articolo o dominio codificato nella regola.
Gli indizi del modello non diventano fonti: il testo proviene sempre dal corpus, con identità e versione verificabili.

RISULTATI DI RECUPERO: INSIEMI TENUTI SEPARATI
- 96 quesiti V2 bilanciati: dense 92/96, guided 96/96, intestazione del bersaglio effettivamente mostrata 96/96.
- 96 nuovi localizzatori da estratti ufficiali: dense e guided 96/96; zero regressioni, errori e rami degradati.
- 132 regressioni precedentemente viste: candidato finale 128/132=96,97%; precedente guided 130/132=98,48%.
Le due nuove mancanze riguardano cc565 e tue6; cpp335 e cpc414 restano mancanti. Non sono nascoste né escluse.
La nuova fusione migliora il gruppo paritario ma non domina la precedente su ogni caso; entrambe superano il 95% aggregato.
Il controllo da estratti usa articoli diversi dal gruppo V2, ma stessi atti e alcuni bersagli già presenti nelle regressioni storiche.
È indipendente dalla scelta della correzione di fusione, non una dimostrazione di capacità su quesiti legali aperti.
Due casi per dominio non autorizzano una garanzia statistica del 90/95% sulla popolazione di ciascuna materia.
La metrica “mostrato” prova presenza della fonte, non sufficienza delle eccezioni o correttezza della risposta.
Nel replay del vecchio gruppo, soltanto 36/96 bersagli sono mostrati integralmente; negli altri casi compaiono finestre.
Occorre consultare l’intero articolo quando il frammento non contiene condizioni, eccezioni e rinvii necessari.
Non viene dichiarata una percentuale di pertinenza semantica qualificata.

PARITÀ: CORRETTI/MOSTRATI V2 E CONTROLLO SEPARATO
'''
for key, value in dev['domains'].items():
    second = holdout['domains'][key]
    text += f"{key}: V2 {value['shown']}/{value['n']}; controllo {second['shown']}/{second['n']}.\n"
text += f'''
TEMPI E CAPACITÀ MISURATI
Pianificazione V2: p50 {dev['summary']['planning_seconds']['p50']:.3f}s, p95 {dev['summary']['planning_seconds']['p95']:.3f}s.
Recupero CPU V2: p50 {dev['summary']['guided_retrieval_seconds']['p50']:.3f}s, p95 {dev['summary']['guided_retrieval_seconds']['p95']:.3f}s.
Controllo separato: pianificazione p50 {holdout['summary']['planning_seconds']['p50']:.3f}s, p95 {holdout['summary']['planning_seconds']['p95']:.3f}s.
Quattro slot da32.768 token, KVq4, FlashAttention, modello Q3 invariato, dodici thread nel laboratorio.
Picco GPU del collaudo concorrente finale: {peak} MiB su16.311 MiB. Nessun esaurimento memoria o timeout.
Quattro utenti indipendenti; documento sintetico di60.000 caratteri da norme pubbliche, nessun fascicolo cliente.
Il documento passa attraverso l’ammissione e i suoi limiti: non sono quattro prompt integralmente da60.000 caratteri.
I contatori promptTokens sommano le chiamate del flusso, non misurano il massimo contesto simultaneo.
'''
for row in load['runs']:
    text += f"Flusso {row['i']}: HTTP{row['status_code']}, errori {len(row['errors'])}, durata {row['seconds']}s, primo evento {row['first_event']}s.\n"
text += '''Il collaudo prova quattro flussi funzionali, non un p95 generale o un limite di servizio sotto carico prolungato.
La prima prova con quattro richieste dello stesso titolare ha prodotto un429 previsto: limite applicativo tre per titolare.
Il limite non è stato rimosso per far passare la prova; il carico corretto usa quattro identità temporanee, poi revocate.
Prima delle correzioni: il quesito storico si bloccava sia con ricerca accesa sia spenta; non era un timeout né prova contro Q3.
La traccia mostra fonte corrente al2026, poi citazione di pagina inesistente nel tentativo di correzione del modello.
Una ripetizione seriale passava persino con formulazione storica ambigua: passare il controllo non equivale a risposta giusta.
Corretto il marcatore storico e l’intento abbreviato, la fonte mostrata è quella del2020 e la risposta la cita esplicitamente.
Successivamente isolato il falso blocco sulla data della legge; corretto con confronto dei soli metadati citati contro l’URN.
Il controllo resta severo su scadenze operative e citazioni: la data dell’atto non rende ammissibile una scadenza dello stesso giorno.
Tutti i tentativi precedenti restano archiviati; i casi, il limite di riparazioni e i tempi massimi non sono stati allentati.

CAMPIONATORE SEMANTICO
Fonte unica: read_in_sources, senza inventare un secondo registro delle consultazioni.
Frasi complete, massimo tre; fonti intere entro48.000 caratteri e successivo controllo del vero budget token dello scheduler.
Oltre budget o scope incoerente: nessun giudizio, metrica di evidenza incompleta; niente taglio silenzioso delle eccezioni.
Identità corte separate da descrizione, origine e testo; copie identiche deduplicate, fonti discordanti distinte.
Prova API: pacchetto completo da27.076 caratteri, prima escluso dal limite24.000, effettivamente giudicato dopo la correzione.
Audit su tre frasi: 17,124 secondi nel caso sanitario, 15,834 secondi nel caso storico; non è trascurabile per la latenza.
Il registro riusato non è un censimento di ogni pagina non letta o precedente escluso all’ammissione.
“evidenceComplete” indica integrità del pacchetto ammesso al revisore, non completezza del fascicolo o copertura del diritto.
La funzione resta spenta: i falsi assensi residui impediscono l’uso come certificatore, anche con pacchetto completo.

CODICE E VERIFICHE
Sette moduli runtime installati: semantic_audit; legal/catalog; legal/query_plan; legal/temporal; legal/router;
legal/library; provenance. Le regole restano nei rispettivi proprietari condivisi.
Nuovi valutatori separano evidenze, corpus, piani congelati e risultati per dominio; nessuna norma generata dal modello è indicizzata.
749 test Windows passati,19 saltati;149 test mirati Linux passati;Ruff sui file toccati passato.
Escluso in Windows il test di collocazione che richiede fcntl/Linux; warning preesistente Starlette conservato.
Riproduzioni prima/dopo: tre fonti omesse/troncate, fusione, tre casi di instradamento temporale/intento, due date identificative.
Il primo collaudo ha rilevato un errore del nuovo CLI: corretto riusando il parser comune, senza cambiare il test guardiano.
La prima invocazione Linux mancava dei pacchetti dell’ambiente API: corretta la composizione dell’ambiente isolato, niente installazioni in produzione.
Preparazione rilascio inizialmente rifiutata perché i flag erano assenti, quindi off per default; gestita l’assenza verificata.
Installazione → ripristino → installazione eseguiti, con verifica della generazione CPU e del corpus a ogni passaggio.
44 controlli finali passati: codice, hash, corpus, storico, modello, indici, configurazione, chiavi temporanee e servizi.
Il blocco produzione è intatto; protezione temporanea needrestart rimossa; nessuna unità laboratorio residua.
Il ripristino della guardia ha config_drift=[] prima dell’attivazione intenzionale del solo flag di ricerca.
Il servizio CPU di recupero è sano; non si dichiara sana o disponibile un’API pubblica mantenuta intenzionalmente spenta.

IDENTITÀ INSTALLATE E RIPRISTINO
Modello: /srv/paperagent/models/Qwen3.8-27B-UD-IQ3_XXS.gguf
SHA256 Q3: c0b7c3038681ed2e3040456c1dd45f9858b6c2290bed172c70388a94874f3eee
Corpus: /opt/paperagent/legal/legal.sqlite
SHA256 corpus: a9cf51e6403d630996497c3e16f66777162a7729f7165a83e633e28c4407df28
Generazione: 2942c80dea2f6233deff5f3e1984535f8ba9d0969e949682ae28ee2338f53f3d
Indice: 42.972 passaggi, /opt/paperagent/retrieval/generations/<generazione>.
Root: /srv/paperagent/experiments/diagnosis-20261105; sorgente definitivo source-release; backup release-backup.
Ripristino controllato: sudo /opt/paperagent/api/venv/bin/python <root>/release.py rollback.
Lo script rifiuta modifiche esterne a codice, corpus o configurazione; non avvia API/LLM e conserva il blocco persistente.
Nessuna attività di addestramento o compressione è stata riavviata.

LIMITI E LAVORO SUCCESSIVO
1. Nuovo insieme professionale, o indipendente e poi revisionato, di384 casi:12 per area e24 per settore con doppia etichetta.
   Separare localizzazione, passaggio sufficiente, supporto dell’affermazione e risposta completa; mantenere tutte le insufficienze.
2. Migliorare il riconoscimento dei conflitti su fonti complete prima di qualsiasi promozione del revisore semantico.
   Un adattamento Q3 va valutato su questi residui, non addestrato a ignorare i controlli o a memorizzare le leggi.
3. Estendere date e giurisprudenza su lacune reali, non dedurre copertura ventennale dai5.099 provvedimenti attuali.
4. Misurare latenza e code su carico prolungato; ridurre generazioni ridondanti senza tagliare prove necessarie o eccezioni.
5. Recuperare le quattro regressioni residue con una nuova prova indipendente; non usare il medesimo insieme per scegliere e certificare.
6. Riaccensione della produzione solo con nuova istruzione esplicita dell’utente. Il flag di ricerca è già predisposto.

ARTEFATTI
causal-inputs/rows/summary; guided-inputs/rows/summary V1; audited-inputs/rows/summary V2; blind-inputs/rows/summary.
replay-balanced/replay-regression; ranking-ablation; reserved-regression; generation/generation-integrity.
operational; load-four; load-four-off; load-four-final; load-four-accepted; invariant-decisions; trace-case.
activation-decision; release-events; final-verification; restored; archivi source-before/final/verified/release.
manifest-evidenze.json collega i file locali con SHA256. Originali ufficiali e ricevute restano nella directory acquisition sul server.
Le cartelle e i risultati RFC034 e dei confronti Q8 precedenti non sono stati riscritti.
'''
(R / 'STATO.txt').write_text(text, encoding='utf-8')
manifest = {p.name: {'sha256': hashlib.sha256(p.read_bytes()).hexdigest(), 'bytes': p.stat().st_size}
            for p in sorted(R.iterdir()) if p.is_file() and p.name != 'manifest-evidenze.json'}
(R / 'manifest-evidenze.json').write_text(json.dumps(manifest, indent=2), encoding='utf-8')
print(json.dumps({'report_lines': len(text.splitlines()), 'artifacts': len(manifest),
                  'sha256': manifest['STATO.txt']['sha256']}))
