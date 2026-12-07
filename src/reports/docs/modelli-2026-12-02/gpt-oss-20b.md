---
modello: gpt-oss-20b
sviluppatore: OpenAI
rilascio: 2025-08
licenza: Apache-2.0
repo: openai/gpt-oss-20b (nessuna base pubblicata)
gguf_in_uso: unsloth/gpt-oss-20b-GGUF Q4_K_M (11,6 GB; esperti rimasti MXFP4, verificato sull'intestazione), solo nel vaglio del 27-11
architettura: MoE, 24 strati alternati a finestra 128 e globali; 32 esperti, 4 attivi
parametri: 20,9B totali; 3,6B attivi
attenzione: 64 teste Q, 8 KV, dim 64; sink appreso per testa
contesto_nativo: 131072 (YaRN già nella configurazione)
precisione_nativa: esperti MXFP4 (post-addestrati così), il resto BF16
ragionamento: formato harmony; livelli low / medium (default) / high; non si spegne
campionamento: temperature 1.0, top_p 1.0
cache_kv: nessuna indicazione ufficiale; 24 KiB per token in f16
ruolo_daylex: scartato nel vaglio del 27-11
letto_il: 2026-12-02
---
# gpt-oss-20b

Note complete: [ricerca/gpt-oss-20b.md](ricerca/gpt-oss-20b.md).

## Come è costruito
- MoE con 32 esperti e 4 attivi per token. Gli esperti sono MXFP4 nativi, "post-trained with MXFP4 quantization", e sono oltre
  il 90% dei parametri; il resto è BF16. Un Q4_K_M non riquantizza gli esperti: è la precisione nativa.
- Strati alternati a finestra di 128 e globali; ogni testa ha un sink appreso.

## Come va usato secondo OpenAI
- Solo nel formato harmony: "will not work correctly otherwise". Canali analysis, commentary e final; le istruzioni vanno nel
  messaggio developer.
- Ragionamento: "Reasoning: low|medium|high" nel system, default medium; nessun modo spento.
- Campionamento: "temperature=1.0 and top_p=1.0".
- Multi-turno: togliere il ragionamento dei turni precedenti, tranne nelle catene di chiamate a strumenti.
- Output strutturato: lo schema nel messaggio developer "only influences"; serve una grammatica.

## Punti di forza e limiti dichiarati
- "mostly English", focus su STEM e codice. MMMLU italiano: 73,6 (low), 79,0 (medium), 80,5 (high).
- Conoscenza fattuale debole: SimpleQA 0,067 con tasso di allucinazione 0,914. Per citare norme deve ricevere le fonti.

## Daylex il 27-11 e uso ufficiale
| Punto | Vaglio del 27-11 | Ufficiale | Scarto |
|---|---|---|---|
| File | Q4_K_M con esperti MXFP4 | MXFP4 + BF16 | quasi conforme |
| Cache KV | q8_0 | nessuna indicazione | non necessaria |
| Ragionamento | il template va a medium; enable_thinking false non ha effetto su harmony | low / medium / high | da verificare cosa ha ricevuto |
| Campionamento | quello del server (0,7 / 0,8 / 20) | 1.0 / 1.0 | non conforme |

I file del vaglio non sono più sull'host.

## Configurazione per il nostro hardware, se lo si riprova
- Il GGUF MXFP4 di ggml-org (12,1 GB) tutto sulla GPU, cache f16, sforzo misurato a low e medium. Resta debole su conoscenza e
  italiano: non è una priorità.
