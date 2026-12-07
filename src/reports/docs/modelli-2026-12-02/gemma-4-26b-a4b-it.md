---
modello: Gemma 4 26B-A4B instruct
sviluppatore: Google DeepMind
rilascio: 2026-04-02
licenza: Apache-2.0
repo: google/gemma-4-26B-A4B-it
gguf_in_uso: unsloth/gemma-4-26B-A4B-it-GGUF UD-IQ4_XS (13,6 GB), solo nel vaglio del 27-11; non più su disco
architettura: MoE, 30 strati (25 a finestra 1024 + 5 globali), 128 esperti instradati, 8 attivi + 1 condiviso
parametri: 25,2B totali; 3,8B attivi
attenzione: finestra 8 teste KV dim 256; globali 2 teste KV dim 512 con K=V
contesto_nativo: 262144
precisione_nativa: BF16; QAT ufficiale Q4_0 (GGUF 14,4 GB)
ragionamento: come la famiglia, <|think|> / enable_thinking; può emettere il canale di pensiero anche spento
campionamento: temperature 1.0, top_p 0.95, top_k 64
cache_kv: nessuna indicazione ufficiale; misurato da terzi come il modello più sensibile alla quantizzazione della cache
ruolo_daylex: candidato revisore
letto_il: 2026-12-02
---
# Gemma 4 26B-A4B

Note complete: [ricerca/gemma-4-26b-a4b-it.md](ricerca/gemma-4-26b-a4b-it.md); fatti comuni alla famiglia in
[ricerca/gemma-4-12b-it.md](ricerca/gemma-4-12b-it.md).

## Come è costruito
- MoE: in ogni strato 128 esperti instradati (8 per token) più un esperto condiviso sempre attivo. 25,2B totali, 3,8B attivi.
- Gli esperti instradati sono 22,8B dei 25,2B: circa 0,43 GB per strato a 4,5 bit. È ciò che si sposta in RAM con
  `--n-cpu-moe`.
- 30 strati: 25 a finestra 1024 e 5 globali (uno ogni 6), con 2 teste KV da 512 e K=V. La cache f16 che cresce col contesto è
  di 20 KiB per token (2,7 GB a 128K); la finestra resta fissa intorno a 0,2 GB.
- Testo e immagini, niente audio. Drafter MTP ufficiale da 430M.

## Come va usato secondo Google
- Campionamento, ragionamento, multi-turno, system e strumenti come il 12B (stesso template, identico byte per byte).
- Avvertenza specifica: "Larger models (gemma-4-26B-A4B-it ...) may produce a thought channel even when thinking is off". Il
  template aggiunge il canale vuoto che lo stabilizza; un client che scavalca il template deve aggiungerlo da sé.
- "All 26 billion parameters must be loaded into memory": il modello va tenuto tutto in memoria, VRAM e RAM insieme.
- **MTP**: secondo Google i guadagni sono minori su un MoE, e "may not yield speedups" con un solo utente.
- **Fine-tuning**:
  - non applicare LoRA al router;
  - preferire LoRA a 16 bit, perché "4-bit quantization can shift top-8 routing";
  - esperti tramite target_parameters;
  - circa 56 GB in bf16.
  - Il percorso bnb-nf4 che usiamo per il 12B non è quello di Google per questo modello: bitsandbytes salta i tensori fusi
    degli esperti.

## Punti di forza e limiti dichiarati
- In ragionamento: GPQA 82,3, MMLU Pro 82,6, AIME 2026 88,3, BBEH 64,8, MMMLU 86,3, IFEval 98,5, IFBench 72,0, Tau2 68,2,
  MRCR 128K 44,1 (contro 66,4 del 31B).
- Rispetto al 12B è più forte su conoscenza e ragionamento (+3,5 GPQA, +5,4 MMLU Pro, +11,8 BBEH) e alla pari o sotto nel
  seguire le istruzioni.
- Di terzi: un utente segnala cicli "Actually, I'll..." nel ragionamento anche dopo le correzioni del template.

## Daylex oggi e uso ufficiale
| Punto | Daylex (vaglio 27-11) | Ufficiale | Scarto |
|---|---|---|---|
| File | UD-IQ4_XS non QAT | QAT Q4_0 | non QAT |
| Cache KV | q4_0 | nessuna indicazione | misura di terzi: q4_0 dà KL 1,088 e top-1 al 68% rispetto a f16; è l'impostazione peggiore |
| Ragionamento | spento | benchmark con ragionamento | sotto le prestazioni dichiarate |
| Campionamento | quello del server (0,7 / 0,8 / 20) | 1.0 / 0.95 / 64 | non conforme |
| Esperti in RAM | `--n-cpu-moe 8 --threads 16` | Google non indica nulla | da tarare |

Il vaglio del 27-11 non dice quindi nulla sul modello usato come previsto: va rifatto.

## Configurazione per il nostro hardware (misurata il 03-12, probe25)
- **File**: QAT Q4_0 di Google, revisione d1c082be, sha256 3eca3b8f (13,43 GiB, di cui esperti 0,399 GiB per strato).
- **Misure** (prompt da 7826 token, 65536 su 2 slot, cache f16, campionamento 1.0 / 0.95 / 64, ragionamento spento, limite
  14900 MiB al picco della scheda):

| Disposizione | Scheda al picco | Prompt | Generazione |
|---|---|---|---|
| da solo, esperti degli ultimi 8 strati in RAM | 12,99 GB | 1246 tok/s | 73,1 tok/s |
| **da solo, ultimi 4 strati in RAM (scelta)** | **14,63 GB** | **2011 tok/s** | **89,1 tok/s** |
| da solo, ultimi 3 strati in RAM | 15,03 GB | oltre il limite | - |
| accanto al 9B con LoRA, ultimi 24 strati in RAM | 13,87 GB | 578 tok/s | 41,8 tok/s |
| **accanto al 9B, ultimi 22 strati in RAM (scelta)** | **14,68 GB** | **609 tok/s** | **43,6 tok/s** |

## Misure di qualità (queue25, src32, McNemar esatto)
- **Da solo sui 512 casi di addestramento** (g26-f16-train32): 405, contro Inkling con cache f16 490 (+15 −100) e il Qwen 27B
  con cache q8_0 478 (+21 −94), p<0,0001 su entrambi. Più veloce (40 s al p50) ma molto più debole: estrazione 33 su 64,
  articolo 39, appunti 47. Le modifiche avvengono, ma il testo chiesto non c'è; in 12 casi annuncia il piano e si ferma.
- **Revisore del 9B verticalizzato sui 256 casi di sviluppo** (v-9b-g26-32), sui 244 casi validi: 228 contro 232 del 9B da
  solo (+8 −12, p=0,50). Segnala 118 osservazioni su 219 revisioni e il 9B ne accetta 108: su uno scrittore che sbaglia il
  5% dei casi sono quasi tutte false. Il 9B peggiora su appunti (6 contro 3 casi falliti) e articolo (5 contro 2). Costa
  10 secondi al p50 (35 contro 25).
- Gli altri 12 casi e le 30 run_evals della corsa, e l'intero controllo 9B + 9B (v-9b-99-32), non sono misure: dalle 06:56
  UTC il resoconto finale composto dall'orchestratore cloud è fallito a ogni chiamata (outcome model_error,
  reportDelivered 0). Il worker sperimentale scarta l'errore senza registrarlo; la causa più probabile è il limite d'uso
  del login.

## Da verificare
- Revisore con ragionamento acceso e limite di token: qui girava spento.
- Qualità in italiano giuridico.
