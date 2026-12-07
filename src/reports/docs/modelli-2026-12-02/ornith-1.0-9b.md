---
modello: Ornith-1.0-9B
sviluppatore: DeepReinforce
rilascio: 2026-06-25 (data da fonte di terzi)
licenza: MIT
repo: deepreinforce-ai/Ornith-1.0-9B (GGUF ufficiale annunciato, non trovato)
gguf_in_uso: unsloth/Ornith-1.0-9B-GGUF Q4_K_M (5,7 GB), solo nel vaglio del 27-11
architettura: Qwen3.5-9B (configurazione identica campo per campo), post-addestrato con RL per agenti di codice
parametri: 9B
attenzione: come Qwen3.5-9B
contesto_nativo: 262144
precisione_nativa: BF16
ragionamento: acceso di default; spegnibile nel template ma non documentato
campionamento: temperature 0.6, top_p 0.95, top_k 20 (1.0 riproduce i benchmark)
cache_kv: nessuna indicazione ufficiale
ruolo_daylex: scartato nel vaglio del 27-11
letto_il: 2026-12-02
---
# Ornith-1.0-9B

Note complete: [ricerca/ornith-1.0-9b.md](ricerca/ornith-1.0-9b.md).

## Come è costruito e come va usato
- È un Qwen3.5-9B post-addestrato con RL per "terminal-based coding agents": la configurazione coincide con quella del 9B.
- Template Qwen modificato dallo sviluppatore: il ragionamento di tutti i turni resta nella cronologia (Qwen chiede il
  contrario).
- Campionamento: "temperature=0.6, top_p=0.95, top_k=20".

## Punti di forza e limiti dichiarati
- Solo benchmark di codice (SWE-bench Verified 69,4 contro 53,2 del Qwen3.5-9B). Nessun dato su istruzioni, scrittura, lingue
  o diritto.

## Daylex il 27-11 e uso ufficiale
| Punto | Vaglio del 27-11 | Ufficiale | Scarto |
|---|---|---|---|
| Ragionamento | spento | acceso di default | modo non documentato |
| Campionamento | quello del server | 0.6 / 0.95 / 20 | non conforme |
| Cache KV | q4_0 | nessuna indicazione | non necessaria |

I file del vaglio non sono più sull'host. Il suo addestramento punta al codice, non alla scrittura giuridica: non è una
priorità. Per il nostro compito la base giusta resta il Qwen3.5-9B verticalizzato.
