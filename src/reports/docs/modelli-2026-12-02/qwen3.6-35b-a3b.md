---
modello: Qwen3.6-35B-A3B
sviluppatore: Qwen (Alibaba)
rilascio: 2026-04-16
licenza: Apache-2.0
repo: Qwen/Qwen3.6-35B-A3B (FP8 ufficiale; nessuna base per il 3.6)
gguf_in_uso: unsloth/Qwen3.6-35B-A3B-GGUF UD-Q4_K_M (22,1 GB), solo nel vaglio del 27-11; non più su disco
architettura: MoE ibrido, 40 strati = 10 × (3 Gated DeltaNet + 1 attenzione con gate), MoE in ogni strato
parametri: 35B totali; 3B attivi; 256 esperti, 8 instradati + 1 condiviso
attenzione: 16 teste Q, 2 KV, dim 256, solo sui 10 strati di attenzione
contesto_nativo: 262144
precisione_nativa: BF16; FP8 ufficiale a blocchi di 128
ragionamento: acceso di default; enable_thinking false lo spegne; nessun livello; preserve_thinking spento di default
campionamento: con ragionamento 1.0/0.95/20, min_p 0, presence 1.5; codice 0.6, presence 0; senza ragionamento 0.7/0.8/20, presence 1.5
cache_kv: nessuna indicazione ufficiale; 20 KiB per token in f16
ruolo_daylex: scartato nel vaglio del 27-11
letto_il: 2026-12-02
---
# Qwen3.6-35B-A3B

Note complete: [ricerca/qwen3.6-35b-a3b.md](ricerca/qwen3.6-35b-a3b.md).

## Come è costruito
- MoE ibrido: 30 strati Gated DeltaNet e 10 di attenzione, ognuno con 256 esperti (8 instradati più 1 condiviso). Gli esperti
  instradati sono circa 32B dei 35B: la parte densa (circa 3B) sta sulla GPU e gli esperti possono andare in RAM.
- Cache KV solo sui 10 strati di attenzione: 20 KiB per token in f16, 1,25 GiB a 65536 token.
- Testa MTP con un intero strato MoE; GGUF con MTP in un repo Unsloth separato.

## Come va usato secondo Qwen
- Ragionamento acceso di default. Con il ragionamento, un contesto di almeno 128K "to preserve thinking capabilities".
- Campionamento per modo, come il 3.5. presence_penalty può causare "language mixing".
- preserve_thinking **spento** di default; llama-server invece lo accende di default (`--reasoning-preserve`): per seguire
  Qwen serve `--no-reasoning-preserve`.
- Per una GPU piccola Qwen indica KTransformers (calcolo misto CPU-GPU); llama.cpp non è nella scheda.
- Unsloth: non usare CUDA 13.2 ("gibberish outputs").

## Punti di forza e limiti dichiarati
- Forte su codice e agenti di codice (SWE-bench Verified 73,4, Terminal-Bench 51,5). Nessun benchmark di istruzioni, contesto
  lungo, lingue o scrittura nella scheda. Nella tabella di Liquid perde da LFM2.5-24B-A2B su IFEval (93,1) e IFBench (64,2).

## Daylex il 27-11 e uso ufficiale
| Punto | Vaglio del 27-11 | Ufficiale | Scarto |
|---|---|---|---|
| File | UD-Q4_K_M | BF16 o FP8 | 4 bit, ragionevole per un MoE |
| Esperti in RAM | `--n-cpu-moe 24 --threads 16` | KTransformers | da tarare |
| Cache KV | q4_0 | nessuna indicazione | non necessaria |
| Ragionamento | spento | acceso | sotto le prestazioni dichiarate |
| Campionamento | quello del server senza presence | 0,7/0,8/20 più presence 1,5 | manca presence |

I file del vaglio non sono più sull'host: il risultato non dice niente sul modello usato come previsto.

## Configurazione per il nostro hardware, se lo si riprova
- UD-Q4_K_XL (22,4 GB) con la parte densa sulla GPU e `--n-cpu-moe` tarato perché la GPU resti sotto i 15 GB; cache f16;
  ragionamento acceso con almeno 128K di contesto; `--no-reasoning-preserve`.
- Il suo punto forte è il codice, non il diritto: non è una priorità.
