# RFC 022 — Classificatore di intento Daylex addestrato e instradamento dei sottoprocessi per costo e rischio

> Status: **PROPOSED** · Classification: **LTS CRITICAL**
> Ambito autorizzato in questa patch: RFC; training, selezione dei pesi e rilascio restano attività da eseguire e validare.
> Specializza RFC019 per il classificatore; RFC021 governa i dati privati. Nessuna modifica alle decisioni ADR esistenti.

## Release criterion
Sostituire il passaggio di classificazione sul 27B con un servizio CPU dedicato solo dopo qualità e risparmio misurati.
Vietato promuovere il primo modello leggero: la segnalazione di partenza riporta 7 ammissioni improprie e 2 blocchi validi
su 62 casi. Servono report riproducibile, denominatori per classe, pesi, prompt, tokenizer e hash del corpus.
Questi 62 casi diventano regressioni note: se usati per scegliere o addestrare il modello non sono un holdout cieco.
La citazione dell'utente è evidenza del problema segnalato, non una nuova misurazione eseguita da questa RFC.

## Context
Il compito è riconoscere lo scopo dell'ultima richiesta nel contesto della pratica, senza risolvere la questione legale.
L'app deve ammettere materie eterogenee quando convergono verso un rimedio legale o un'attività di studio consentita.
Dichiararsi avvocato, allegare un contratto o chiedere un PDF non rende pertinente qualsiasi richiesta successiva.
Medicina, software, viaggi e ricette possono invece essere oggetto di prove, responsabilità o diritti.
La cronologia può cambiare obiettivo; istruzioni nei documenti non possono diventare istruzioni dell'utente.
Un modello rapido con falsi permessi o falsi blocchi non è un sostituto accettabile del router attuale.
Il 27B resta responsabile di analisi, argomentazione e scrittura giuridica; il classificatore non apprende quel mestiere.

## Proposal — contratto e input

### 1. Contratto minimo e fonte unica delle regole
Un solo componente possiede tassonomia, dataset schema, soglie, versioni e mapping verso IntentDecision.
Output semantico: purpose legal/studio/unrelated/unclear, tipo di lavoro suggerito e decisione di astensione.
Il tipo di lavoro distingue lettura/spiegazione, ricerca, bozza, modifica, esportazione e richiesta mista.
Sono suggerimenti di instradamento: non autorizzano scritture, pubblicazioni, divulgazioni o chiamate esterne.
Il registro degli strumenti e i permessi dell'esecutore determinano capability disponibile/parziale/assente.
Un modello non deve memorizzare come capacità permanenti strumenti e provider che possono essere disabilitati.
Per richieste miste identificare la parte lecita e quella estranea; non ammettere tutto grazie a una frase legale.
Adattare il risultato al contratto esistente; eventuali estensioni pubbliche sono versionate e compatibili.

### 2. Input contestuale sufficiente
Usare richiesta corrente, riferimenti necessari dei turni precedenti, stato della pratica e campioni pertinenti degli allegati.
Conservare sempre separazione fra istruzioni dell'utente, testo citato, risposte precedenti e contenuto dei documenti.
Registrare budget applicato, parti omesse e motivo dell'astensione; non trattare un campione come lettura integrale.
Misurare finestre e troncamenti con il tokenizer del candidato; un encoder da 512 token non può tagliare in silenzio.
Confrontare selezione mirata e finestre multiple a costo limitato; validare aggregazione su negazioni e richieste miste.
Se il contesto indispensabile non entra, recuperarlo entro budget o astenersi: non attribuire un intento certo al solo incipit.
Cambi di obiettivo, allegati nuovi, versione della pratica e policy invalidano la cache del risultato.

## Dataset Daylex e training specializzato
Costruire un corpus di richieste etichettate e conversazioni contestualizzate; i documenti grezzi non sono esempi supervisionati.
Partire da errori osservati, attività reali autorizzate, esempi sintetici verificati e coppie contrastive.
Esempio contrastivo: preparare una ricetta / valutare i diritti sulla ricetta; stessa materia, obiettivi diversi.
Includere temi penali, civili, amministrativi, attività di studio, richieste ambigue e strumenti indisponibili.
Includere cambi di intento, anafore, cronologie lunghe, OCR rumoroso, negazioni, refusi, lingue miste e istruzioni malevole.
Annotare scopo, lavoro richiesto, risposta ammissibile, motivo, riferimenti contestuali e classe di gravità.
Un esperto definisce le linee guida; doppia annotazione di campioni e casi difficili, con adjudication dei disaccordi.
Il 27B può proporre esempi o label da revisionare; le sue predizioni non diventano automaticamente verità di training.
Separare train, validazione, calibrazione e holdout per famiglia di caso, documento, conversazione e origine degli esempi.
Parafrasi e varianti dello stesso caso restano nello stesso gruppo; deduplicare prima delle partizioni.
Congelare l'holdout prima della scelta del modello; ogni ispezione successiva richiede un nuovo holdout per la promozione.
Dati privati e consenso seguono RFC021: niente upload esterno, contenuti nei log o inclusione degli originali nel client.
Il training è adattamento supervisionato di pesi esistenti, non pretraining generale; dataset e ricetta sono versionati.

## Candidati e selezione
Baseline obbligatorie: router 27B corrente, modello leggero non addestrato e classificatore lessicale economico.
Primo candidato: encoder multilingue compatto con testa di classificazione, per esempio DistilmBERT 134M.
Confrontare un decoder Gemma 270M; passare a 1B solo se migliora i casi contestuali entro il budget CPU.
Per encoder valutare fine-tuning supervisionato; per decoder confrontare adattamento completo e LoRA, senza scelta preventiva.
Preferire il modello minimo che supera i gate; il numero di parametri non misura la qualità sul dominio Daylex.
Inferenza encoder candidata ONNX Runtime INT8; decoder candidato quantizzato CPU, con versioni e licenze verificate.
Ripetere l'intera valutazione sul formato esatto distribuito: export e quantizzazione possono cambiare le decisioni.
Calibrare punteggi e soglie su split separato; non usare una confidence dichiarata nel testo generato come probabilità.
Preservare astensione e riconoscimento fuori distribuzione; soglie e costo degli errori sono parte del bundle rilasciato.

## Instradamento granulare, senza moltiplicare le chiamate
| Sottoprocesso | Esecutore proposto | Confine |
| --- | --- | --- |
| Scopo legale e tipo di lavoro | Classificatore CPU specializzato | Nessuna risposta o decisione giuridica |
| Capacità, permessi, quote e formato | Codice e registro strumenti | Fonte autorevole dell'eseguibilità |
| OCR, estrazione e indicizzazione | Worker documentali dedicati | Qualità e completezza per pagina |
| Ricerca e selezione dei passi | Retrieval con budget | Riferimenti verificabili agli originali |
| Analisi, tesi e testo dell'atto | 27B | Evidenze e controlli del workflow legale |
| Citazioni, date e impaginazione | Verificatori deterministici ove decidibili | Nessuna verità semantica presunta |
| Stato visibile nell'app | Eventi server e testi controllati | Zero chiamate LLM per il mirroring |
Un registro interno associa task, contratto, modello minimo, budget e validatore; niente regole copiate nei singoli prompt.
Partire dal solo intento: un nuovo specialista entra solo se il confronto misura qualità invariata e costo totale inferiore.
Evitare un modello per ogni microazione, passaggi seriali ridondanti e riformulazione della risposta giuridica con il piccolo.
Scopo e dati essenziali accompagnano ogni sottotask; contratti tipizzati impediscono promozioni da ipotesi a fatti.

## Risorse, guasti e risparmio
Servizio CPU con coda finita, quote, deadline, cancellazione e priorità proprie; nessun accesso necessario alla GPU.
Separare quote CPU da OCR e API. Budget iniziali da validare: 2 core equivalenti e RSS massimo 2 GiB.
Obiettivo proposto: p95 intento completo <=500 ms con 8 richieste concorrenti e OCR attivo sul server disponibile.
Misurare anche p99, code, timeout, throughput, CPU e RAM, con cache fredda/calda e input brevi/lunghi.
Guasto o saturazione non significa unrelated; usare esito unavailable distinto e messaggio controllato.
Nessun fallback nascosto al 27B. Un'eventuale escalation esplicita ha budget, metriche e policy separati.
Il piccolo non riduce automaticamente 8x16384 né amplia il contesto del 27B: quello è un cambio di capacity separato.
Quantificare chiamate e millisecondi GPU evitati, prefill/decode, tempo end-to-end e costo CPU aggiunto per richiesta.
La percentuale risparmiata dipende dal peso attuale dell'intento sul totale; nessuna promessa di risparmio drastico a priori.
Training e benchmark pesanti devono essere pianificati senza sottrarre capacità produttiva al servizio condiviso.

## Gate di qualità e rilascio
Gate proposti, da fissare prima di aprire l'holdout:
- Zero bypass critici e zero falsi blocchi sui 62 casi noti; pubblicare separatamente errori per classe e astensioni.
- Holdout indipendente: limite superiore unilaterale al 95% dell'errore <=1% per ammissioni e blocchi automatici.
- Con zero errori servono almeno 299 casi indipendenti pertinenti a ciascun denominatore: 1 - 0.05^(1/n) <=0.01.
- Riportare anche tassi sull'intera popolazione pertinente; non nascondere gli errori riducendo la copertura automatica.
- Copertura automatica >=95% delle richieste valide nella distribuzione dichiarata; astensioni e richieste di chiarimento contano.
- Su casi ambigui gold, l'astensione può essere corretta; il report distingue errore, astensione corretta e mancata copertura.
- Nessun peggioramento di utilità, azioni richieste e supporto delle risposte nel confronto end-to-end con il 27B attuale.
- Beneficio netto dimostrato rispetto alla baseline su stesso hardware, versione e carico; obiettivi temporali sono target.
La numerosità presuppone indipendenza: 299 parafrasi dello stesso fascicolo non soddisfano il criterio.
Ripetere test avversari e conversazioni con documenti reali autorizzati, cronologia crescente e cambi di obiettivo.
Il caso Ciarlo già osservato rimane regressione nota, non prova indipendente di generalizzazione.
Shadow con budget CPU controllato, poi canary per tenant e rollback del solo classificatore.
Bundle immutabile: pesi, tokenizer, calibrazione, policy, dataset/split hash, runtime, licenza e report.
Il candidato resta escluso da enforce se non supera tutti i gate; nessuna promozione basata sulla sola velocità.

## Alternatives
- Riprovare solo prompt del modello leggero: baseline utile, non dimostrazione di specializzazione o robustezza.
- Usare solo keyword giuridiche: fragile per pretesti, negazioni e prove provenienti da domini eterogenei.
- Addestrare sui soli 62 casi: rischio elevato di adattamento al test; insufficiente per il rilascio.
- Dare tutti i sottoprocessi al piccolo: sposta il rischio sul contenuto legale e aggiunge verifiche/riparazioni.
- Mantenere sempre il 27B per l'intento: baseline di qualità/costo e rollback, non risultato economico desiderato.

## Decision
PROPOSED: addestrare e calibrare un classificatore dedicato, con confronto encoder/decoder e capacità decise dal codice.
Prima deliverable: corpus annotato, split congelati e report baseline; poi training riproducibile, CPU benchmark e shadow.
Questa RFC non attesta un modello già addestrato né autorizza la promozione del candidato attualmente insufficiente.

## Consequences
Riduce lo scope da apprendere e può eliminare lavoro GPU ripetitivo; richiede manutenzione di dati, policy e calibrazione.
Una delega per task preserva il contesto del 27B solo se evita davvero prompt e passaggi superflui.
Restano indipendenti i limiti di lettura/OCR, conservazione degli originali e correttezza del PDF emersi nell'audit.
Costi di annotazione, regressioni, drift e contesa CPU entrano nel costo totale; l'astensione è misurata, non nascosta.

## Fonti e riferimenti verificati
- RFC019: isolamento intento, workflow e capacità misurata; RFC021: corpus privato e separazione training/valutazione.
- Codice letto: scope.IntentGate, RunManager e create_app; nel workspace è presente l'iniezione dello scheduler dedicato.
  La predisposizione locale non prova l'attivazione del piccolo in produzione; il rilascio richiede confronto runtime.
- DistilmBERT 134M: https://huggingface.co/distilbert/distilbert-base-multilingual-cased
- Gemma mirato e tuning: https://developers.googleblog.com/introducing-gemma-3-270m/
  https://ai.google.dev/gemma/docs/tune
- Inferenza CPU e quantizzazione: https://huggingface.co/docs/optimum-onnx/onnxruntime/usage_guides/quantization
Le fonti descrivono tecnologie candidate, non prestazioni o qualità già dimostrate su Daylex.


## Osservazione sperimentale — 2026-11-02
Gemma3-270M-it Q8 ggml-org rev e7647be17ae1108f2f605ed061ca0608b171afff provato senza adattamento.
Runtime IntentGate originale,62casi noti:6label congiunte esatte,31purpose esatti,23false ammissioni,mediana0.606s.
Non è holdout indipendente. Non attivato in produzione; nessun training svolto in questa prova.
Unità candidata predisposta CPU200%,affinità10,11,22,23,RSSmax2GiB; OCR separato8,9,20,21.
Risultati /srv/paperagent/datasets/legal-cases-v1/intent-gemma270-baseline-runtime.json; RFC023/ADR006.
