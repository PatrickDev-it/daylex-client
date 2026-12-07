---
modello: Inkling 2 Mini
sviluppatore: Thinking Machines Lab
rilascio: 2026-11-20
licenza: Apache-2.0
repo: thinkingmachines/Inkling-2-Mini
gguf_in_uso: unsloth/Inkling-2-Mini-GGUF@8078d149 UD-IQ3_XXS (11,66 GB); scaricato UD-Q8_K_XL (22,87 GB)
architettura: MoE ad anello (inkling2_loop), 24 strati, strati 6-17 eseguiti 3 volte (48 applicazioni per token)
parametri: 26,4B totali; 3,4B attivi per passata; 5,4B attivi effettivi per token
attenzione: 20 strati a finestra 1024 + 4 globali (5, 11, 17, 23); 24 teste Q, 8 KV, dim 128; nessuna RoPE, bias relativo appreso
contesto_nativo: 1048576
precisione_nativa: esperti strati 0-19 NVFP4 (anche le attivazioni), esperti 20-23 MXFP8, resto BF16
ragionamento: kwarg reasoning_effort, 0.0-0.99 (none 0, minimal 0.1, low 0.2, medium 0.7, high 0.9 default, xhigh/max 0.99); non si spegne del tutto
campionamento: temperature 1.0; nessun troncamento (top_p 1.0, top_k 0, min_p 0)
cache_kv: nessuna indicazione ufficiale; una voce per passata (48 slot)
ruolo_daylex: insegnante; candidato revisore
letto_il: 2026-12-02
---
# Inkling 2 Mini

Note di ricerca complete, con ogni fonte: [ricerca/inkling-2-mini.md](ricerca/inkling-2-mini.md). Qui la sintesi e ciò che ne
segue per Daylex. "Ufficiale" = scheda, configurazione, template e cookbook di Thinking Machines; il resto è di terzi.

## Come è costruito
- Trasformatore ad anello: 4 blocchi da 6 strati. I due blocchi centrali (strati 6-17) girano 3 volte con gli stessi pesi; il
  numero di passate è **fisso** sul Mini ("only supports a fixed number of looping passes"). Solo il modello di ricerca
  TML-d24-varloop-research accetta 1-5 passate. Le passate 2 e 3 leggono il "messaggio" della passata precedente attraverso un
  gate appreso.
- MoE: 128 esperti, 8 per token, nessun esperto condiviso. Addestrato con 384 esperti e potato a 128 a metà addestramento.
- Attenzione ibrida: finestra scorrevole di 1024 su 20 strati, globale sugli strati 5, 11, 17, 23. Nessuna RoPE: bias relativo
  appreso, convoluzioni corte su K e V, attention sink, scala logaritmica, softcap dei logit a 30.
- Contesto nativo 1M token, senza estensioni tipo YaRN. Vocabolario 201.024.
- **Precisione nativa** (hf_quant_config.json, letto grezzo): esperti degli strati 0-19 in NVFP4, addestrati e serviti così
  dal pre-addestramento all'RL, con attivazioni anch'esse quantizzate a FP4; esperti degli strati 20-23 in MXFP8; tutto il resto
  in BF16. Lo sviluppatore: "deployed in the same numeric precision they were trained on ... no conversion loss".
- Drafter proprio: 3 strati (mtp.safetensors, 636 MB), metodo DSpark. In GGUF è `dspark-Inkling-2-Mini-Q8_0` (0,5 GB).
- Verificato sul nostro GGUF: arch, anello 6-18 ×3, 128/8 esperti, finestra 1024 sugli stessi 20 strati, rope 0, contesto 1M.

## Come va usato secondo lo sviluppatore
- **Ragionamento**: è un livello, non un interruttore. Il template scrive nel system "Thinking effort level: N". 0.99 per le
  prestazioni massime, 0.0 per compiti che non richiedono ragionamento, i valori intermedi vanno provati sul proprio compito
  ("Sweep effort on your own task before committing to a value"). Il minimo non spegne del tutto il ragionamento. Non va
  scritto a mano un secondo messaggio di sforzo.
- **Campionamento**: temperatura 1.0, sempre. "Lowering it is not a substitute for lowering effort". Unsloth e il nostro
  GGUF aggiungono top_p 1.0, top_k 0, min_p 0: nessun troncamento.
- **Lunghezza**: sforzo e max_tokens sono indipendenti; con sforzo alto servono anche 16k+ token, altrimenti la risposta si
  tronca a metà ragionamento. Lo sviluppatore raccomanda limiti su token e turni: a volte il modello entra in cicli di
  ricontrollo.
- **Multi-turno**: il renderer non toglie nulla dalla cronologia; nessuna indicazione su cosa conservare. Limite dichiarato:
  "degraded performance in long multi-turn conversations".
- **Strumenti**: `<|content_invoke_tool_json|>{"name":..,"args":{..}}`, argomenti come oggetto. In llama.cpp può chiamare
  uno strumento non dichiarato (issue #32966): l'harness deve restituire un errore e lasciarlo correggere.
- **Fine-tuning**: un solo adattatore LoRA per strato, condiviso dalle 3 passate. I dati vanno resi con **un solo** livello di
  sforzo, lo stesso dell'uso, preferibilmente 0.9 o 0.99. Il learning rate non va copiato da un altro modello.
- **Hardware indicato**: 32 GB di VRAM o più. Supporto nei runtime locali "nuovo, velocità variabile".

## Punti di forza e limiti dichiarati
Tabella ufficiale (stessa riga, Inkling 2 Mini contro Qwen3.8-27B, l'unico Qwen con cui si confronta):

| Area | Inkling | Qwen3.8-27B |
|---|---|---|
| Indice Artificial Analysis v5 | 20,1 | 20,1 |
| LongBench v2 | 66,9 | 52,3 |
| GraphWalks BFS 256K | 69,7 | 50,4 |
| MRCR v2 256K-512K | 46,4 | 38,0 |
| GDPVal-AA (lavoro di conoscenza) | 1319 | 1427 |
| AA-Briefcase | 1263 | 1391 |
| Risposte senza allucinazioni (AA-Omniscience) | 63,4% | 71,4% |
| ComplexConstraints v1.1 | 33,4% | 30,1% |

- Pari sull'indice generale. Più forte su contesto lungo, ricerca e agenti; più debole sul lavoro di conoscenza e sulle
  allucinazioni. Il testo dell'annuncio dice che è dietro al Qwen su MultiChallenge e ComplexConstraints, mentre la tabella
  dà ComplexConstraints a favore di Inkling: incoerenza dello sviluppatore.
- Limiti scritti dallo sviluppatore: richiamo fattuale debole e affermazioni errate con sicurezza; qualità più bassa fuori
  dall'inglese; meno affidabile nel seguire istruzioni dettagliate; sconsigliato in ambito legale "without additional
  fine-tuning, domain-specific validation and human oversight".
- Nessun dato ufficiale o indipendente su italiano, scrittura o diritto. Il nostro confronto (src32: 478 contro 476 su 512,
  complementari per famiglia) è coerente con la tabella: pari nel complesso, forti in punti diversi.

## Daylex oggi e uso ufficiale
| Punto | Daylex (queue22-23) | Ufficiale | Scarto |
|---|---|---|---|
| File | UD-IQ3_XXS: gate_up degli esperti a 2-3 bit | NVFP4 / MXFP8 | sotto la precisione addestrata, anche negli strati ad anello |
| Ragionamento | reasoning_effort none (0.0) | da provare; 0.9-0.99 per il massimo | modello misurato al minimo |
| Campionamento | 1.0 / top_p 1.0 / **top_k 50** | 1.0, nessun troncamento | top_k 50 non è ufficiale |
| Chiamate strutturate | temperatura 0,3 imposta dal server | 1.0 | fuori specifica |
| Revisione nella coppia | temperatura 0 | 1.0 | fuori specifica |
| Cache KV | q4_0 | nessuna indicazione | quantizzata senza bisogno |
| Contesto | 65536 su 2 slot | 1M nativo | adeguato al compito |

## Configurazione per il nostro hardware (misurata il 02-12)
- **File**: UD-Q8_K_XL, già sul trainer (sha 2da51788). È la precisione nativa esatta: NVFP4 negli strati 0-19, MXFP8 portato
  in BF16 senza perdita negli strati 20-23, BF16 nel resto. Alternativa più piccola: ggml-org NVFP4 (17,6 GB; esperti nativi,
  il resto in Q8_0, KLD 0,0029 contro BF16).
- **Pesi letti dal file**: esperti 0,53 GiB per strato negli strati 0-19 (NVFP4), 1,9 GiB negli strati 20-23 (BF16); il
  resto 3 GiB.
- **Disposizione scelta**: gli esperti degli strati ad anello 6-17 restano sulla GPU. Sono usati 3 volte per token, e
  spostarli in RAM dà risultati errati (issue #32710, segnalata proprio su una RTX 5060 Ti 16 GB). Gli esperti degli strati
  0-5 e 18-23 vanno in RAM (11,8 GiB, usati una volta per token: 10 applicazioni su 48):
  `-ot "blk\.([0-5]|1[89]|2[0-3])\.ffn_.*_exps.*=CPU" -b 2048 -ub 2048 --threads 12 --load-mode none`.
- **Offload delle operazioni**: con tutti gli esperti in RAM chiedeva circa 7 GB di buffer (issue #32910). Con gli strati ad
  anello sulla GPU costa solo 1,3 GB, e con ubatch 2048 porta la lettura del prompt da 189 a 597 token/s, perché gli esperti
  in RAM passano dal PCIe una volta per ubatch. Con ubatch 4096 il pool CUDA cresce durante la richiesta ed esaurisce la
  memoria.
- **Cache KV f16**: 8 flussi globali (gli strati 5 e 23 una volta, 11 e 17 tre volte), 4 KiB per token ciascuno, 32 KiB in
  tutto: 2 GiB a 65536 token, più circa 0,25 GiB per slot di finestra.
- **Misure** (prompt da 7526 token, 65536 token su 2 slot, cache f16, daylex-llm fermo):

| Disposizione | VRAM al picco | Prompt | Generazione |
|---|---|---|---|
| Q8, anello sulla GPU, senza offload, ub 512 | 11,8 GB | 189 tok/s | 24,7 tok/s |
| **Q8, anello sulla GPU, offload, ub 2048** | **14,46 GB** | **597 tok/s** | **24,6 tok/s** |
| Q8, strati 0-17 sulla GPU, senza offload | 15,13 GB | 330 tok/s | 29,1 tok/s |
| Q8, strati 4-17 sulla GPU, offload, ub 2048 | 15,55 GB | 631 tok/s | 25,6 tok/s |
| Q8, tutti gli esperti in RAM, senza offload | - | 54 tok/s | 14,6 tok/s |
| IQ3_XXS tutto sulla GPU, cache f16 | 13,9 GB | 1396 tok/s | 59,8 tok/s |

  La disposizione in grassetto lascia 1,85 GB liberi e legge i prompt lunghi ben dentro i 300 s del server.
- **Ragionamento**: misurare almeno 0.0, 0.2, 0.7 e 0.9 sullo stesso src, con budget di token adeguati (vedi l'indice).
- **Drafter DSpark**: a temperatura 1.0 il guadagno misurato da Unsloth è dell'1-13%. Non è una priorità.
- **Build**: la nostra llama-new 1.1.0 (15fcfc7) contiene il parser Inkling e le correzioni dei passaggi 2-3. Le issue
  #32710, #32910 e #32836 restano aperte.

## Misure di qualità (queue24, src32, 512 casi di addestramento, McNemar esatto)
| Corsa | Superati | Contro | p | Durata p50 |
|---|---|---|---|---|
| IQ3_XXS, cache q4_0 (ti-lean-train32) | 478 | - | - | 47 s |
| IQ3_XXS, cache f16 (ti-f16-train32) | **490** | q4_0: +29 −17 | 0,10 | 55 s |
| Q8_K_XL nativo, cache f16 (ti8-f16-train32) | 484 | f16 a 3 bit: +14 −20 | 0,39 | 131 s |

- La cache f16 è la variabile che conta (appunti 57→63, estrazione 58→60), anche se sotto la soglia di 0,05.
- La precisione nativa non migliora nulla misurabile e costa 2,4 volte il tempo: per l'insegnante resta il file a 3 bit con
  cache f16.

## Da verificare
- Effetto della cache q8_0 rispetto a f16: non esiste nessuna misura pubblica per questo modello.
- Qualità in italiano giuridico a ciascun livello di sforzo.
