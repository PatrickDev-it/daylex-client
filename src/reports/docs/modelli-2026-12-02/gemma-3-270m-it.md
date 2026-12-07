---
modello: Gemma 3 270M instruct
sviluppatore: Google DeepMind
rilascio: 2025-08-14
licenza: Gemma Terms of Use (repo con accesso su accettazione)
repo: google/gemma-3-270m-it (QAT google/gemma-3-270m-it-qat-q4_0-unquantized)
gguf_in_uso: gemma-3-270m-it-Q8_0 (292 MB), con ogni probabilità unsloth/gemma-3-270m-it-GGUF; candidato filtro d'intento su CPU
architettura: denso Gemma 3 solo testo, 18 strati (15 a finestra 512 + 3 globali)
parametri: 270M (170M di embedding, 100M nei blocchi)
attenzione: 4 teste Q, 1 KV, dim 256
contesto_nativo: 32768 (ingresso più uscita)
precisione_nativa: BF16; checkpoint QAT da quantizzare in Q4_0
ragionamento: nessuno; nessun ruolo system, nessuno strumento
campionamento: nessuna indicazione nella scheda Google; generation_config top_k 64, top_p 0.95; Unsloth aggiunge temperature 1.0
cache_kv: trascurabile (circa 0,1 GB a 32K in f16)
ruolo_daylex: candidato filtro d'intento (daylex-intent-candidate, INTENT_GATE_MODE)
letto_il: 2026-12-02
---
# Gemma 3 270M

Note complete: [ricerca/gemma-3-270m-it.md](ricerca/gemma-3-270m-it.md). È un Gemma 3 del 2025, non un Gemma 4.

## Come è costruito
- 270M parametri, di cui 170M nella tabella di embedding (vocabolario 262144) e 100M nei 18 blocchi.
- Nessun ruolo system: "Put system-level instructions in the first user prompt". Il template Unsloth lo fa da sé e richiede
  turni alternati utente/modello.

## Come va usato secondo Google
- "high-volume, well-defined tasks": sentiment, estrazione di entità, instradamento delle richieste, testo in struttura.
  "isn't designed for complex conversation".
- Il valore viene dal fine-tuning: "find a working configuration in hours rather than days".
- Campionamento: la scheda non ne parla. Il `generation_config` dà top_k 64 e top_p 0.95 senza temperatura; la frase
  "temperature = 1.0, top_k = 64, top_p = 0.95" è di Unsloth, che la attribuisce a Google senza una pagina di Google che la
  confermi.

## Punti di forza e limiti dichiarati
- IFEval 51,2, TriviaQA 15,4, BIG-Bench Hard 26,7. Nessun dato in italiano.
- Senza addestramento sui nostri dati non è un filtro affidabile; dopo l'addestramento, solo per compiti stretti e verificati.

## Daylex oggi e uso ufficiale
| Punto | Daylex (candidato) | Ufficiale | Scarto |
|---|---|---|---|
| Esecuzione | CPU, 2 thread, 32768 token su 4 slot, cache f16 | nessuna indicazione | conforme |
| Campionamento | temperatura 0 con schema JSON, 100 token | nessuna indicazione | scelta nostra, ragionevole per una classificazione |
| Uso | filtro d'intento senza fine-tuning | da addestrare sul compito | da addestrare prima dell'uso |

## Configurazione per il nostro hardware (da misurare)
- Q8_0 o F16 (543 MB) su CPU: la quantizzazione tocca soprattutto la tabella di embedding e non fa risparmiare nulla di utile.
- Fine-tuning sui nostri casi d'intento (sintetici) prima di qualsiasi uso in modalità enforce.

## Da verificare
- Il template originale di Google (repo con accesso) contro quello Unsloth del nostro file.
