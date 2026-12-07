---
modello: Gemma 4 E2B instruct
sviluppatore: Google DeepMind
rilascio: 2026-04-02
licenza: Apache-2.0
repo: google/gemma-4-E2B-it (base google/gemma-4-E2B)
gguf_in_uso: unsloth/gemma-4-E2B-it-GGUF@0314792d Q4_K_M (3,11 GB, non QAT), servizio voce su CPU
architettura: denso con embedding per strato (PLE) e cache KV condivisa; 35 strati (28 a finestra 512 + 7 globali); testo, immagini, audio
parametri: 2,3B effettivi; 5,1B con gli embedding
attenzione: 8 teste Q, 1 KV, dim 256 (globali 512, senza K=V); gli ultimi 20 strati riusano la KV dei precedenti
contesto_nativo: 131072
precisione_nativa: BF16; QAT ufficiale Q4_0 (2,9 GB) e formati mobili
ragionamento: <|think|> nel system / enable_thinking (default false); spento non emette il canale vuoto
campionamento: temperature 1.0, top_p 0.95, top_k 64, per ogni uso
cache_kv: nessuna indicazione ufficiale; piccola (circa 0,2 GB a 32K in f16)
ruolo_daylex: voce (rifiuti, interruzioni, errori: rfc/039), su CPU
letto_il: 2026-12-02
---
# Gemma 4 E2B

Note complete: [ricerca/gemma-4-e2b-it.md](ricerca/gemma-4-e2b-it.md); fatti comuni alla famiglia in
[ricerca/gemma-4-12b-it.md](ricerca/gemma-4-12b-it.md).

## Come è costruito
- Ogni strato ha una propria tabella di embedding per token (PLE): per questo "E2B" vuol dire 2,3B di parametri effettivi su
  5,1B. La tabella si consulta e non si moltiplica, quindi costa memoria ma poco calcolo.
- 35 strati, 4 a finestra e 1 globale; solo i primi 15 hanno una propria cache KV, gli altri 20 la riusano.
- Testo, immagini e audio (FLEURS italiano WER 0,041). Drafter MTP ufficiale da 76M.

## Come va usato secondo Google
- Campionamento, ragionamento, multi-turno e strumenti come il resto della famiglia. Differenza: con il ragionamento spento il
  template di E2B non aggiunge il canale di pensiero vuoto.
- Fine-tuning: le tabelle PLE restano congelate e non si salvano; bf16, non fp16 (l'encoder audio va in overflow); niente
  ottimizzatori a 8 bit di bitsandbytes su E2B; una perdita iniziale alta è normale.

## Punti di forza e limiti dichiarati
- In ragionamento: IFEval 94,6, ma IFBench 38,0, MMMLU 67,4, GPQA 43,4, Tau2 24,5; RULER 128K 70,4. È il più debole della
  famiglia su ragionamento, conoscenza e contesto lungo.
- Adatto a compiti brevi e ben delimitati (classificare, instradare, frasi brevi), non a scrivere o rivedere atti.

## Daylex oggi e uso ufficiale
| Punto | Daylex (daylex-voice) | Ufficiale | Scarto |
|---|---|---|---|
| File | Q4_K_M generico | QAT Q4_0, o Q8_0 per i modelli piccoli (Unsloth) | non QAT |
| Esecuzione | CPU, 4 thread, 8192 token su 2 slot, cache f16 | nessuna indicazione | cache conforme |
| Campionamento | temperatura 0, top_p 1 | 1.0 / 0.95 / 64 | fuori specifica |
| Ragionamento | spento | spento di default nel template | conforme |

## Configurazione per il nostro hardware (da misurare)
- Il ruolo resta piccolo: frasi brevi per rifiuti, interruzioni ed errori. QAT Q4_0 di Google (2,9 GB) o Q8_0 (5,05 GB), sempre
  su CPU, per lasciare la GPU allo scrittore e al revisore.
- Campionamento ufficiale da provare contro la temperatura 0, che oggi dà frasi ripetibili ma fuori specifica.

## Da verificare
- Qualità dell'italiano nelle frasi della voce con campionamento ufficiale; template del nostro file (Unsloth, aggiornato ad
  aprile) contro quello di luglio di Google.
