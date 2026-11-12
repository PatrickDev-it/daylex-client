# RFC 032 — Diagnosi causale e confronto Q3–Q8 sul dedicato

> Stato: SOSPESO SU RICHIESTA UTENTE — 5 novembre 2026; piano LoRA in RFC033.
> Classificazione: RESEARCH. Nessuna promozione automatica; ADR015 e RFC031 restano immutati.

## Problema e prove
Il calibrato fallisce 80/384 contro 48/384 dell'originale: azione non eseguita 33/10,
blocco delle verifiche 12/6, altri errori di contenuto 35/32. Zero eccezioni di trasporto.
Classificazione iniziale calibrato:384/384 ammesse, massimo4999ms; nessun timeout25s.
Q8:32/96 classificazioni indisponibili a25s; altri64 casi49successi contro43originale e37calibrato.
Riproduzione pura server:finish_note ignora assenza di scritture;claim_problems non rileva30/33 mancate azioni.
Tre risposte finali sono ancora segnalate dal controllo puro; il relativo controllo non è un invariante ripetuto.
Non tutte le mancate azioni sono false dichiarazioni: distinguere chiarimento, rifiuto e completamento dichiarato.

## Identità e calibrazione
Originale eQ8 sono Unsloth, stessa revisione4ca720788d1e01f1bff70c033e0d0028fd02e502,
stessa baseQwen3.8-27B, architettura GGUFqwen35 e tokenizer/template identici verificati.
OriginaleUD-IQ3_XXS è misto:14 tipi quantizzati, non3bit uniformi;1251chunks nei metadati.
Q8_0:506tensoriQ8+360F32; metadati45chunks. Dimensioni10,935/29,047GB.
Calibrato localeQ3_K_M misto14,622GB:396/866 tipi diversi;36chunks,73728token,5strumenti.
Metadatoquantized_by Unsloth del candidato è ereditato: la trasformazione è localeDaylex.
Gli ultimi livelli contengono declassamenti IQ4_XS/Q4_K aQ3_K nonostante la dimensione maggiore.
Ipotesi da isolare:ricetta/famiglia, copertura calibrazione, riquantizzazioneQ8, interazione con API, campionamento.
Nessuna ablation esistente identifica la quota causale di ciascuna; nessunSFT/LoRA/RL svolto.
RiquantizzareQ3 non recupera informazione: il runtime copia tensori dello stesso tipo; conversioni aggiungono errore.

## Confronto esteso richiesto
Riferimenti:originaleUD-IQ3_XXS eQ8_0; nuoviUD-IQ4_XS,UD-Q4_K_M,UD-Q5_K_M,UD-Q6_K,UD-Q6_K_L.
Nessun tipo nativoQ7 nel runtime né fileQ7 alla revisione:Q6_K_L è una fascia intermedia, non rinominareQ7.
Stessa revisione e autore; registrare hash,tensor schedule,bit medi effettivi,RAM/VRAM/offload e contesto.
Separare graduatoria delle varianti operative da effetto causale dei soli bit:le ricette dinamiche differiscono.
Q5 è candidato di servizio, non fonte preferibile aQ8/BF16 per nuove quantizzazioni.
Tutti i calcoli sul dedicato;nessuna informazione privata;nessun servizio a pagamento.
Destinazione definitiva:prima NVMe /dev/nvme0n1p3,PCIe8GT/s×4,
/srv/paperagent/experiments/qseries-20261105;seconda NVMe PCIe8GT/s×1 solo appoggio temporaneo.
Trasferimento con lock esclusivo,controllo dispositivo,dimensioni eSHA256,nessuna sovrascrittura degli originali.
Preservare file precedenti e manifesto;nessuna modifica fstab;nessuna misura durante trasferimenti concorrenti.

## Disegno e verificatori
Congelare manifesti prima delle inferenze;nuovo esperimento e risultati separati daRFC031.
Due misure:componenti del modello con limiti espliciti sufficienti,e sistema API con limiti originali.
Registrare separatamente coda,prefill,generazione,strumenti,verifica,riparazioni,timeout e risultato documento.
Completamento richiede ricevuta esecutore e confronto stato,mai sola prosa oHTTP200.
Preselezione192 identica:6/area,12/settore,16/flusso;selezione deterministica prima dei risultati.
Copertura marginale,non tutti gli incroci area/flusso;nessun abbandono selettivo di un'area.
Profilo proposto32768token/1slot,KVq4_0,threads12,mmap+mlock,MemoryMax80GiB,MEMLOCKillimitato.
Massimizzare livelliGPU entro riserva1GiB;verificare contesto reale,VmLck/RSS/pagefault senza riduzione silenziosa.
Confronto esteso usa384casi congelati/12flussi per candidato;selezione finale su nuovi casi separati.
I casiRFC031 sono ora regressioni conosciute,non più campione cieco per sviluppare ricette.
Per ogni nuova suite:stesso numero/area/settore e famiglia di compito;parità marginale dichiarata.
Ripetizioni/semi abbinati e ordine controbilanciato per finalisti;distinguere freddo/caldo e carico1/2/4.
EffettiAPI a pesi fissi;effetti pesi adAPI fissa.Non correggere timeout solo per un candidato.
Nessuna nuova promozione con regressioni critiche/per area/per settore;obiettivo riduzione fallimenti>=20%.
La sola velocità non compensa un danno critico;classificare frontiera qualità/latenza,non media arbitraria.

## Piano dopo selezione
1.Rendere verificabile l'azione compiuta e tracciare il motivo del blocco,mantenendo controlli delle fonti.
2.Ridurre contesto e costi della classificazione;tempi separati coda/esecuzione,nessun bypass delle autorizzazioni.
3.Migliorare RAG e copertura/versioni con fonti pubbliche e quote paritarie;gold professionale resta successivo.
4.Ricreare daQ8/BF16 il tensor schedule del vincitore;confrontare matrice generica e italiana a ricetta fissa.
5.Estendere calibrazione a12flussi per ogni area,fonti verificate e contesti reali,separata dalla valutazione.
6.Solo dopo prova memoria/supporto:adattamento supervisionato leggero;QLoRA27B non garantito su16GB.
Non fare pruning,RL o aumento dei bit indiscriminato prima della diagnosi;beneficio da misurare,non promesso.

## Sicurezza operativa
Riutilizzare isolamento/guardia ripristino,nessun doppio processo,produzione scarica prima della fermata.
Proteggere temporaneamente i soli servizi necessari da needrestart;rimuovere protezione a ogni uscita.
Il ripristino conferma modello/config originali,servizi laboratorio spenti,corpus invariato e tools/schema200.
Non avviare nuovi controlli periodici per il lavoro;seguire il processo nella chat corrente.

## Provenienze
Prove in docs/diagnosi-calibrato-2026-11-05:headerGGUF,logAPI/modello,riesecuzione controlli e rapporto.
Codice:scope.py134–154,runs.py390–405,hooks.py216–232,critique.py423–459,checks.py563–579.
Quantizzazione:llama.cpp commit7fe450e19305b828c199d602c23a8337aaa1f03b,src/llama-quant.cpp1202.
Fonti primarie:https://unsloth.ai/docs/basics/dynamic-3.0-ggufs e repositoryHF alla revisione congelata.

## Preparazione verificata sul primo NVMe
Cinque nuovi file96666393120byte collocati e verificati sul primoNVMe;8header incluso calibrato:866tensori e forme identiche.
Verifica5nov12:15:37UTC:14controlli PASS,7hash integrali,API/corpus allora invariati;6testfilesystem PASS,Ruff pulito.
Rapporto storico DIAGNOSI-E-PIANO.txt e prove di preparazione conservati;la politica produzione successiva prevale.

## Correzione operativa richiesta dall'utente
5nov2026:produzione da mantenere SPENTA fino alla verticalizzazione italiana agentica giuridica validata.
Questo sostituisce il precedente ripristino automaticoAPI:guardia conserva configurazioni e spegne laboratorio,ma non riattiva produzione.
Blocco persistente tramite marcatore dedicato e condizioni systemd sui soli paperagent-api/llm;laboratorio locale8082/8788 separato.
La rimozione del blocco richiede la fase di riattivazione con evidenza di qualità;nessuna promozione dal solo confronto192.

## Protocollo esecutivo autorizzato
Produzione fermata da inattività verificata;marcatore /etc/paperagent/production-hold.json e drop-in ConditionPathExists persistenti.
Collaudo:tentativo di avvio produzione respinto dalle condizioni,guardia avviata/terminata,rimozione protezione needrestart.
Memoria7varianti:2048token sintetici+massimo32generati;contesto32768,1slot.
Controlli:VRAM residua>=1024MiB,swap0,OOM0,mlock verificato.
Il collaudo misura la memoria e non l'accuratezza;ogni benchmark riparte con processo modello fresco e API isolata8082/8788.
Congelare execution-manifest.json con hash piano,casi,verificatore,codice controllore/API e binario prima dell'inferenza.
Ogni uscita spegne i servizi laboratorio e preserva il blocco produzione;nessun riavvio pubblico né promozione automatica.
Riuso di deploy/q8_lab.py tramite contesto esplicito;vecchia cartella Q8 e dati congelati non vengono modificati.

## Osservabilità corretta prima del confronto
Primo collaudoQ3:contesto/memoria validi,ma controllo livelliGPU fallito per log assente;zero casi di qualità eseguiti.
Il runtime7fe450e mappa coreINFO a TRACE4;default3 non mostra offloaded (common/log.cpp529,src/llama-model.cpp1846).
Tentativo preservato in validation-attempt-001-logging con codice,manifesto,log e hash;nessun risultato sovrascritto.
Correzione unica:verbosity4 comune alle sette varianti;benchmark-plan,casi,verificatore e limiti invariati.
Nuovo execution-manifest SHA c2dc336be232d5be48e4cc8a855b1445e26c0b9006e4882055d3fdf130fbedc9,96dipendenze.
RipetizioneQ3:66/66livelli e otto controlli PASS;prova della causa,non miglioramento del modello.
Prova reale ripristino:avvio produzione impedito,guardia chiusa e protezione temporanea rimossa;blocco persistente conservato.
15test Linux di isolamento/ripristino/immutabilità PASS sul dedicato;Ruff pulito.

## Collaudo concluso e preselezione avviata
Sette varianti:56controlli memoria PASS;9controlli audit finale PASS;produzione ancora spenta.
Livelli GPU su66:Q3=66,IQ4=66,Q4_K_M=61,Q5_K_M=49,Q6_K=44,Q6_K_L=40,Q8=34.
VRAM residua minima rispettivamente4833/2069/1163/1261/1343/1227/1455MiB;swap0,OOM0.
Generazione pilota32token:31,78/27,00/14,95/6,73/5,17/4,13/2,85token/s;non graduatoria di qualità.
La prova alloca32768 ma usa2048token sintetici:non dimostra comportamento a contesto pieno o sotto carico concorrente.
Audit in comparativo/memory-validation.json;SHA1ac7ca81351b034386bf4b1055a4d6305d8c2234f81c4bab15ceb67ddf25d17d.
Avviato paperagent-qseries-pipeline per192casi pervariante,1344totali;nessun riavvio della produzione alla conclusione.
Rapporto corrente docs/diagnosi-calibrato-2026-11-05/comparativo/STATO.txt,copia serverRoot/reports/STATO.txt.

## Riduzione del perimetro richiesta dall'utente
5nov:massimoQ5;escludere e cancellare pesiQ6_K,Q6_K_L,Q8,anche copie di appoggio pertinenti.
Restano originalIQ3,IQ4_XS,Q4_K_M,Q5_K_M:192casi identici ciascuno,768totali;parità32aree/16settori invariata.
Q5 resta esplorativo:6,7token/s pilota giudicati insufficienti;compressione calibrata utile solo con vantaggio misurato.
Non promettere accelerazione drastica:a ricetta invariata la calibrazione non riduce automaticamente byte o costo dei kernel.
Non cambiare piano/verificatore/codice congelati mentreQ3è in corso;nuovo piano di sottoinsieme con motivo utente e provenienza.
Supervisore di perimetro ritira il vecchio orchestratore dopoQ5 e calcola il confronto delle quattro varianti complete.
Rimozione pesi esclusi impedisce ulteriori caricamenti;eventuale rifiuto del vecchio elenco è registrato come cancellazione richiesta.
Non classificare gli esclusi come fallimenti di qualità;qualsiasi errore diverso resta un errore da diagnosticare.
Conservare log,risultati,metadati e hash storici;produzione rimane spenta. Nessun riavvio di una prova sana o ricampionamento.
## Applicazione del limite Q5
Eliminati cinque file approvati:121402280544byte,70,06GiB primoNVMe e43,01GiB secondo;Q3 in corso senza riavvio.
Nuovo supervisore deploy/qseries_scope.py;19test Linux PASS,Ruff PASS;prova sottoperimetro senza cambiare altri campi del piano.
Ricevute e decisione in Root/scope-q5;modelli esclusi assenti,nessun fileTTS o risultato cancellato.
Sottoinsieme SHA1baecd72b9264d082210130bf35ec688a08d6810e9f001a59708e4a2ab60ccc5;produzione sempre bloccataoff.

## Stima teorica richiesta senza nuovi test
Ricerca primaria online e soli artefatti locali:Q8storico24m39,526s matrice+2m26,595s conversione;non ore di compressione.
Per73728token/un candidato:budget inferitoQ3 10–30min,Q5 15–40min,verifica qualità esclusa;non misure né garanzie.
Prefill848/371/194token/s non include raccolta attivazioniGPU→CPU;non usare velocità di generazione per stimare imatrix.
Ricetta invariata non accelera automaticamente;stesso tipo copiato senza nuova ottimizzazione;requantizzazione può perdere qualità.
Metodo/fonti primarie in docs/diagnosi-calibrato-2026-11-05/STIMA-CALIBRAZIONE-Q3-Q5.txt;nessun accessoSSH in questa analisi.
## Accantonamento e nuova priorità
Confronto arrestato con cleanup:Q3completo192/168pass,IQ4parziale46/38pass;Q4/Q5nonvalutati.
Root/user-pause.json paused_by_user,automatic_resume=false;nessuna graduatoria di suite incomplete.
Laboratorio/produzioneinactive,protezione needrestart rimossa,blocco produzione conservato.
Fine-tuning/micro-LoRA e vettori inRFC033;nessun training avviato.
