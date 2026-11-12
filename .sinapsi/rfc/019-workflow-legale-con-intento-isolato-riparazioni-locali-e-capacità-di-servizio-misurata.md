# RFC 019 — Workflow legale con intento isolato, riparazioni locali e servizio misurato

## Status
PARTIALLY IMPLEMENTED. Implementazione e rilascio autorizzati successivamente dall'utente; correzioni distribuite il 2 novembre
2026. Classificatore isolato e qualità semantica non ancora qualificati.
Integra RFC016, non la sostituisce. RFC018 grammatica rimane soltanto proposta.

## Evidenza misurata
Due fascicoli Ciarlo individuati;13 run del2novembre16:38–17:01Europe/Paris, prima del rilascio intento17:35.
Sette run con reply_provenance, cinque con claims; durata7,13–106s,mediana22,69s; una run12step/126521prompttoken cumulati.
claim_problems rileva falsamente una modifica in «Non ho modificato nulla» e nella correzione della sola citazione chat.
«È già presente tra gli allegati» viene trattato come affermazione di correttezza dell'atto.
Le note automatiche sono aggiunte come ultimo messaggio user; la risposta può spostarsi dalla domanda al controllo.
Entrambi iDOCX/paginaestratta1 sono disponibili con nome esatto; «Istanza...» fallisce risoluzione e provenienza.
Filtro intento su27B principale; CAPABILITY_LLM_URL/MODEL vuoti; anche configurarli non cambierebbe IntentGate attuale.
Sistema2958token,schemastrumenti2877token misurati separatamente; fascicoli coinvolti533caratteri ciascuno.
Sintetico due seed: risposta iniziale inventa dettagli; riparazione delimitata risponde correttamente2/2; non validazione generale.

## Confini proposti
Separare obiettivo corrente immutabile, stato della pratica, evidenze versionate, candidato e stato delle azioni.
Rami principali: spiegazione/lettura; ricerca; bozza; modifica; esportazione. L'analisi non concede automaticamente scrittura.
Intento: classificatore dedicato leggero, risorse/coda/deadline proprie; valutazione italiana e fuori distribuzione.
Soglie calibrate su esempi indipendenti, astensione esplicita; non una confidence inventata dal LLM.
Capability: registro di esecutori e permessi controllato deterministicamente, separato dal router semantico.
Nessun fallback silenzioso sul27B in caso di saturazione/guasto del classificatore; definire modalità degradata e budget.
Non riusare un intento precedente se cambia la richiesta: cache per tenant/input/stato/versione e invalidazione esplicita.
Contesto: caricamento mirato per percorso; richiesta corrente e fonte sufficiente prima delle istruzioni accessorie.
Storia completa recuperabile nell'archivio locale; contesto inviato è una proiezione, non la memoria autorevole.
Riferimenti: ID documento/versione/pagina o blocco; titoli abbreviati sono solo etichette, mai chiavi di ricerca.
Distinguere pagina estratta DOCX da pagina fisica renderizzata; non inventare equivalenza.
Controlli: tipi/citazioni/valori verificabili con codice; giudizio semantico mirato solo dopo calibrazione indipendente.
Riparazione: problemi strutturati con span/riferimento; modificare solo il candidato interessato e preservare la richiesta.
Controllo delle azioni basato su registro di operazioni applicate, non parole come «corretto» isolate dal significato.
Revalidare ogni candidato; massimo budget di correzione senza saltare invarianti; fallimento non diventa successo.
Per scritture: preparazione/validazione/applicazione con versione attesa, idempotency key e ricevuta dell'esecutore.

## Infrastruttura e osservabilità
Gateway e quote per tenant; code finite, priorità interattive, deadline/cancellazione, niente retry storm.
Separare test/staging da capacità produttiva: stessoGPU significa contesa anche conAPI e porte diverse.
Misurare upload, intento, queue, prefill, decode, tool, validator, repair, pubblicazione finale separatamente.
I token/tempi intento non sono oggi inclusi inRunMetrics principale: correggere telemetria prima di attribuire costi.
Tracce diagnostiche opzionali locali/cifrate e redatte,ID/versioni/hash di default; non archiviare segreti per fare debugging.
SLO per percorso a1/2/3utenti con cold/warmcache, distribuzione lunghezze e percentili;8slot non equivale a8utenti veloci.
UnaRTX5060Ti16GB con27B IQ3_XXS eKVq4 non giustifica copiare un cluster multiGPU senza capacityplan.
Ray/vLLM/Dynamo sono opzioni per scala futura; migrare solo con confronto sul modello/hardware e costo totale.

## Prova necessaria prima del rilascio
Riprodurre conversazioni complete e richieste ripetute, senza effetti di modifica durante diagnosi.
Ablation una variabile alla volta: note riparazione,claims,provenienza,contesto,intento,bias,ragionamento.
Holdout italiano valutato da esperto: risposta utile, supporto, dialettica,azioni e citazioni navigabili insieme.
La prova a due seed non autorizza produzione; conservare fallimenti e distinguere test funzioni da qualità end-to-end.
Canary graduale per tenant, metriche falsi blocchi e modifiche non richieste, rollback separato per componente.

## Fonti primarie e distinzione delle prove
Anthropic Managed Agents(2026): separazione sessione/harness/esecutori e contesto recuperabile.
https://www.anthropic.com/research/managed-agents
Anthropic workflows/context/evals: complessità giustificata, contesto selettivo e valutazione multi-turno.
https://www.anthropic.com/research/building-effective-agents
https://www.anthropic.com/research/effective-context-engineering-for-ai-agents
https://www.anthropic.com/research/demystifying-evals-for-ai-agents
Google DialogflowCX: soglia intent/no-match; modello di astensione, non prova di trasferibilità al diritto.
https://docs.cloud.google.com/dialogflow/cx/docs/concept/intent
RayServe: code finite/backpressure; vLLM: metrichequeue/prefill/decode ecacheprefix.
https://docs.ray.io/en/latest/serve/production-guide/best-practices.html
https://docs.vllm.ai/en/latest/usage/metrics/
NVIDIA Dynamo: routingcache+carico e disaggregazione condizionata alcarico/hardware.
https://docs.nvidia.com/dynamo/latest/knowledge-base/concepts/system-architecture/disaggregated-serving
UberGenAI Gateway: uso produttivo descritto nel2024, autenticazione/quote/osservabilità centralizzate.
https://www.uber.com/us/en/blog/genai-gateway/
Documentazione e case study non costituiscono approvazione indipendente di un'architettura Daylex.

## Implementazione autorizzata il 2 novembre 2026
L'utente autorizza applicazione, prove realistiche e rilascio verificato.
CAPABILITY_LLM_URL/MODEL alimentano anche IntentGate tramite scheduler iniettato, senza fallback nascosto se configurato.
Richieste totali/per titolare limitate prima del preflight; stato pubblico immediato durante ammissione contestuale.
Opt-in X-Source-Links-Version: 1 (campo API sourceLinksVersion opzionale ancora accettato): link daylex-source con SHA256 e
pagina. Il client usa l'header affinché una vecchia API accetti la richiesta in rollback.
I client precedenti continuano a ricevere la sintassi già supportata; nessuna migrazione distruttiva dello storage.
ID e nome sono separati: lookup sha256 nella sessione autenticata, etichetta leggibile; nessuna risoluzione fuzzy.
La verifica locale non certifica verità semantica e i casi forniti restano regressioni note, non holdout cieco.

## Esito del rilascio e limiti
API 3fd9c34728d3 e Windows firmato 0.1.0+7; 10/10 controlli produzione, 58 file identici.
502 test Python e 303 Flutter passati (uno skip già previsto); analyzer/Ruff senza rilievi.
Riparazione ancorata alla domanda, negazioni corrette, invarianti ripetute, lettura con cinque strumenti, metadato draft escluso
dalle evidenze.
Ricevute client per turno e rifiuto di scritture obsolete; non exactly-once dopo crash o registro distribuito persistente.
Warm-up limitato a un prefisso e contabilizzato nello scheduler: eliminato avvio concorrente diretto su otto slot.
Smoke pubblico dopo riavvio API 6,98 s, upload/risoluzione SHA/link/cleanup riusciti; non test di modello a freddo.
Ciarlo sette turni conclusi ma con errori semantici; confronto due turni prima/dopo circa82s entrambi: nessun guadagno di latenza
dimostrato.
Tre fascicoli concorrenti:6/21 timeout a240s, zero modifiche non richieste,3/3 note richieste create.
9B CPU:25 casi nuovi senza falso accesso/blocco, ma17/25 etichette esatte;6/6 timeout a25s con tre contesti reali concorrenti.
Non distribuito il classificatore9B: produzione resta27B, intentIsolated=false. RFC022 governa il candidato addestrato futuro.
RFC018 grammatica e RFC016 giudice semantico restano inattivi. Nessun training avviato.
Rapporto completo: docs/RAPPORTO-WORKFLOW-DATASET-2026-11-02.txt; fallimenti grezzi nel corpus privato, non training gold.
Backup precedente al pacchetto: /opt/paperagent/api-backups/paperagent_server.20261102T190510Z e api.env.20261102T190510Z.
