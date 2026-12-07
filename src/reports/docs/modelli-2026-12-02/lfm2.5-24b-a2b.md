---
modello: LFM2.5-24B-A2B
sviluppatore: Liquid AI
rilascio: 2026-10 (data da fonte di terzi)
licenza: lfm1.0 (termini da leggere prima di un uso commerciale)
repo: LiquidAI/LFM2.5-24B-A2B (base LiquidAI/LFM2.5-24B-A2B-Base; GGUF ufficiale LiquidAI/LFM2.5-24B-A2B-GGUF)
gguf_in_uso: unsloth/LFM2.5-24B-A2B-GGUF UD-Q4_K_XL (14,9 GB), solo nel vaglio del 27-11
architettura: ibrido convoluzione corta + attenzione GQA, MoE; 40 strati (30 convoluzione + 10 attenzione)
parametri: 24B totali; circa 2,45B attivi; 64 esperti, 4 attivi; primi 2 strati densi
attenzione: 32 teste Q, 8 KV, dim 64; nessuna finestra
contesto_nativo: 131072
precisione_nativa: BF16; FP8, GGUF, MLX e ONNX ufficiali
ragionamento: sempre acceso, non si spegne; preserve_thinking spento di default
campionamento: temperature 0.1, top_k 50, repetition_penalty 1.05
cache_kv: nessuna indicazione ufficiale; 20 KiB per token in f16
ruolo_daylex: scartato nel vaglio del 27-11
letto_il: 2026-12-02
---
# LFM2.5-24B-A2B

Note complete: [ricerca/lfm2.5-24b-a2b.md](ricerca/lfm2.5-24b-a2b.md).

## Come è costruito e come va usato
- 30 strati di convoluzione corta con stato fisso e 10 di attenzione; MoE con 64 esperti, 4 attivi.
- "a pure reasoning model that always thinks before it answers": il template apre sempre `<think>` e non ha
  `enable_thinking`. "Leave room for the reasoning in your token limit."
- Campionamento dello sviluppatore, l'unico della serie a bassa temperatura: 0.1, top_k 50, repetition_penalty 1.05.
- Chiamate agli strumenti in stile Python tra `<|tool_call_start|>` e `<|tool_call_end|>`; JSON su richiesta nel system.
- Fine-tuning dalla base pubblicata; con un modello che ragiona sempre, i dati SFT devono contenere il ragionamento.

## Punti di forza e limiti dichiarati
- Istruzioni: IFEval 96,75 e IFBench 74,69, sopra Qwen3.6-35B-A3B. L'italiano è tra le 16 lingue.
- Limite scritto dallo sviluppatore: "It is not recommended for knowledge-heavy tasks on its own"; va affiancato da ricerca o
  recupero. GPQA 74,4 contro 83,7 del Qwen 3.6.

## Daylex il 27-11 e uso ufficiale
| Punto | Vaglio del 27-11 | Ufficiale | Scarto |
|---|---|---|---|
| Campionamento | quello del server (0,7 / 0,8 / 20) | 0.1 / top_k 50 / rep 1.05 | molto lontano: temperatura 7 volte più alta |
| Ragionamento | il server mandava enable_thinking false, che il template ignora; budget di token pensati per un modello che non ragiona | sempre acceso | budget insufficienti |
| Esperti in RAM | `--n-cpu-moe 10 --threads 16` | nessuna indicazione | da tarare |
| Cache KV | q4_0 | nessuna indicazione | non necessaria |

I file del vaglio non sono più sull'host. È il modello misurato più lontano dal suo uso ufficiale.

## Configurazione per il nostro hardware, se lo si riprova
- UD-Q4_K_XL o il Q4_K_M ufficiale, parte densa sulla GPU e `--n-cpu-moe` tarato; cache f16; campionamento ufficiale; budget di
  token che lascino spazio al ragionamento. Utile come scrittore che segue le istruzioni, sempre con le fonti fornite.
