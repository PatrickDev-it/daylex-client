---
modello: Qwen3.5-9B
sviluppatore: Qwen (Alibaba)
licenza: Apache-2.0
repo: Qwen/Qwen3.5-9B (base Qwen/Qwen3.5-9B-Base)
gguf_in_uso: unsloth/Qwen3.5-9B-GGUF@3885219b Q4_K_M (5,68 GB), produzione e scrittore verticalizzato
architettura: denso ibrido, 32 strati = 8 × (3 Gated DeltaNet + 1 attenzione con gate); multimodale
parametri: 9B
attenzione: 16 teste Q, 4 KV, dim 256, solo sugli 8 strati di attenzione; stato DeltaNet fisso
contesto_nativo: 262144 (YaRN statico ×4 solo se serve)
precisione_nativa: BF16; il checkpoint originale ha una testa MTP, assente nel GGUF Unsloth
ragionamento: acceso di default; enable_thinking false lo spegne; nessun livello di sforzo
campionamento: con ragionamento 1.0/0.95/20, min_p 0, presence 1.5; senza ragionamento 0.7/0.8/20, min_p 0, presence 1.5
cache_kv: nessuna indicazione ufficiale; -ctk/-ctv toccano solo gli 8 strati di attenzione
ruolo_daylex: produzione; scrittore verticalizzato (247/256 sul dev)
letto_il: 2026-12-02
---
# Qwen3.5-9B

Note complete: [ricerca/qwen3.5-9b.md](ricerca/qwen3.5-9b.md).

## Come è costruito
- Ibrido: in ogni gruppo di 4 strati, 3 sono Gated DeltaNet (attenzione lineare, stato fisso) e 1 è attenzione piena con gate.
  Solo 8 strati su 32 hanno una cache KV: 32 KiB per token in f16, cioè 1 GiB a 32768 token. Lo stato DeltaNet è fisso, circa
  48 MiB in f32.
- Contesto nativo 262144. Testa MTP nel checkpoint originale (`mtp_num_hidden_layers 1`).
- Verificato sul nostro GGUF: 32 blocchi, intervallo di attenzione 4, teste 16/4, dim 256, nessun tensore nextn, template con
  il solo `enable_thinking`.

## Come va usato secondo Qwen
- **Ragionamento acceso di default** per 4B, 9B, 27B e 35B; spento solo per 0.8B e 2B. Si spegne con
  `chat_template_kwargs {"enable_thinking": false}`. Non ci sono i comandi /think e /nothink.
- **Campionamento** (testuale, dalla scheda):
  - con ragionamento, uso generale: T=1.0, top_p 0.95, top_k 20, min_p 0, presence_penalty 1.5;
  - con ragionamento, codice preciso: T=0.6, presence 0;
  - senza ragionamento, uso generale: T=0.7, top_p 0.8, top_k 20, min_p 0, presence_penalty 1.5.
  La stessa scheda avverte che presence_penalty "may cause language mixing".
- **Lunghezze**: output fino a 32768 token (81920 per i problemi difficili). Con il ragionamento, contesto di almeno 128K
  "to preserve thinking capabilities".
- **Multi-turno**: togliere il ragionamento dalla cronologia; il template ufficiale lo fa da sé.
- **Strumenti**: XML `<tool_call><function=..><parameter=..>`, parser qwen3_coder / qwen3.
- **Fine-tuning**: base pubblicata. Unsloth (terzi): niente QLoRA, LoRA bf16 circa 22 GB, almeno il 75% di esempi con
  ragionamento per conservarlo.

## Punti di forza e limiti dichiarati
- In ragionamento: IFEval 91,5, IFBench 64,5, MultiChallenge 54,5, AA-LCR 63,0, LongBench v2 55,2, MMLU-ProX 76,3,
  WMT24++ 72,6, BFCL-V4 66,1.
- "201 lingue", ma l'italiano non è nominato; nessun benchmark di scrittura o di diritto.

## Daylex oggi e uso ufficiale
| Punto | Daylex (produzione e banco) | Ufficiale | Scarto |
|---|---|---|---|
| Template | Unsloth: ragionamento spento salvo `enable_thinking=true` | acceso salvo `enable_thinking=false` | default invertito; oggi senza effetto, perché mandiamo sempre false |
| Ragionamento | sempre spento | acceso di default | si usa il modo instruct: ammesso, ma non quello di default |
| Campionamento generale | 0,7 / 0,8 / 20 / min_p 0 | 0,7 / 0,8 / 20 / min_p 0 / **presence 1,5** | manca presence 1,5 (il server la usa solo nel rifacimento) |
| Chiamate strutturate | 0,3 / 0,8 / 20 | nessuna indicazione per questo caso | scelta nostra |
| Revisione, voce, intake | temperatura 0 | nessuna indicazione; per il ragionamento Qwen sconsiglia il greedy | scelta nostra |
| Cache KV | q4_0 a 32768 su 1 slot | nessuna indicazione | risparmia circa 0,7 GB su 1 GB: quasi niente |
| Contesto | 32768 | 262144; 128K se ragiona | adeguato senza ragionamento |
| MTP | assente nel file | testa MTP nel checkpoint | velocità non sfruttata |

## Configurazione per il nostro hardware (da misurare)
- Il modello entra tutto sulla GPU anche a Q8_0. Un Q6_K o Q8_0 al posto di Q4_K_M è da misurare: il vaglio del 27-11 lo ha
  fatto con cache q4_0 e senza ragionamento.
- **Cache KV f16** (o bf16): a 32768 token costa 1 GiB. A 128K, la soglia che Qwen chiede per ragionare, costa 4 GiB.
- **presence_penalty 1,5** sulle chiamate libere, misurando il mescolamento di lingue sull'italiano.
- **MTP**: `unsloth/Qwen3.5-9B-MTP-GGUF` con `--spec-type draft-mtp --spec-draft-n-max 2`, circa 2 GB in più. È velocità di
  scrittura a parità di risultato.
- Se il ragionamento resta spento, il template di Unsloth va bene; se lo si accende, usare quello ufficiale o
  `--reasoning on`.

## Misure (queue24, src32, verticalizzato, 256 casi di sviluppo e 30 run_evals)
- Cache f16 contro q4_0: 243 contro 244 sui casi (+9 −10, p=1,0), 27 contro 24 sulle run_evals (+4 −1, p=0,38), 25 contro
  24 secondi al p50. Nessuna differenza misurabile: la cache q4_0 di produzione non costa qualità al 9B.

## Da verificare
- presence 1,5 in italiano; MTP con la LoRA verticalizzata (non si sa se la testa MTP resta utile dopo la LoRA).
