---
modello: NVIDIA Nemotron 3.5 Bolt E4B
sviluppatore: NVIDIA (post-addestramento di Google Gemma 4 E4B)
rilascio: 2026-10-23
licenza: OpenMDW-1.1
repo: nvidia/NVIDIA-Nemotron-3.5-Bolt-E4B-BF16 (GGUF ufficiale -4GB in Q4_K_M; drafter DFlash)
gguf_in_uso: unsloth/NVIDIA-Nemotron-3.5-Bolt-E4B-GGUF UD-Q6_K_XL (7,26 GB), solo nel vaglio del 27-11
architettura: Gemma 4 E4B denso con PLE e KV condivisa; 42 strati (35 a finestra 512 + 7 globali)
parametri: 4B effettivi; 8B con gli embedding
attenzione: 8 teste Q, 2 KV, dim 256 (globali 512); gli ultimi 18 strati riusano la KV
contesto_nativo: 65536
precisione_nativa: BF16; GGUF ufficiale Q4_K_M con imatrix
ragionamento: acceso di default; enable_thinking; conversational_mode per risposte brevi
campionamento: temperature 1.0, top_p 0.95 in entrambi i modi
cache_kv: nessuna indicazione ufficiale
ruolo_daylex: scartato nel vaglio del 27-11
letto_il: 2026-12-02
---
# Nemotron 3.5 Bolt E4B

Note complete: [ricerca/nemotron-3.5-bolt-e4b.md](ricerca/nemotron-3.5-bolt-e4b.md).

## Come è costruito e come va usato
- È Gemma 4 E4B post-addestrato da NVIDIA, non un modello Nemotron ibrido. Contesto documentato 64K (la base ne ha 128K).
- Ragionamento acceso di default; NVIDIA indica `--reasoning on --reasoning-budget N` in llama.cpp e avverte che un budget
  stretto tronca il ragionamento. Campionamento "Temperature 1.0, top_p 0.95 in both thinking modes".
- Il template non accetta risposte di strumenti isolate.
- Destinato ad assistenti vocali e di dispositivo, "primarily for customization and post-training rather than direct production
  inference".

## Punti di forza e limiti dichiarati
- L'italiano è tra le lingue supportate. IFBench 63,8, MultiChallenge 53,1, LongBench v2 50,5 (sotto Qwen 3.5 4B su contesto
  lungo e strumenti). Nessun dato di conoscenza o di diritto.

## Daylex il 27-11 e uso ufficiale
| Punto | Vaglio del 27-11 | Ufficiale | Scarto |
|---|---|---|---|
| File | UD-Q6_K_XL di Unsloth | BF16 o Q4_K_M di NVIDIA | accettabile |
| Ragionamento | spento | acceso di default | sotto le prestazioni dichiarate |
| Campionamento | quello del server | 1.0 / 0.95 | non conforme |
| Cache KV | q4_0 | nessuna indicazione; la famiglia Gemma 4 è sensibile | sconsigliata |

I file del vaglio non sono più sull'host. Il ruolo dichiarato (assistente vocale) non è il nostro: non è una priorità.
