---
modello: Spark-X2.5-4B
sviluppatore: SparkLLM Team (organizzazione XHToken)
rilascio: 2026-09-01
licenza: Apache-2.0
repo: XHToken/Spark-X2.5-4B (base XHToken/Spark-X2.5-4B-Base; GGUF ufficiali XHToken/Spark-X2.5-4B-GGUF)
gguf_in_uso: Spark-X2.5-4B-Q8_0 (4,38 GB), copia locale verificata in models/vert2
architettura: denso, 36 strati (27 a finestra 512 + 9 globali, uno ogni 4), gate sigmoide per testa sull'uscita dell'attenzione
parametri: 4,11B
attenzione: 16 teste Q, 4 KV, dim 256; RoPE parziale sulle globali, piena sulla finestra
contesto_nativo: 1048576 dichiarato (il tokenizer dice 131072)
precisione_nativa: BF16; quantizzazioni ufficiali FP8 e INT8; GGUF ufficiali BF16, Q8_0, Q4_K_M
ragionamento: acceso di default; enable_thinking false lo spegne; nessun livello (X2.6 ha none/low/high)
campionamento: temperature 1.0, top_p 0.95, top_k -1, per entrambi i modi
cache_kv: nessuna indicazione ufficiale
ruolo_daylex: candidato scrittore e revisore leggero (code 17-20)
letto_il: 2026-12-02
---
# Spark-X2.5-4B

Note complete: [ricerca/spark-x2.5-4b.md](ricerca/spark-x2.5-4b.md). Non ha legami con Thinking Machines: "dspark" nel drafter di
Inkling è il nome di un metodo pubblicato di decodifica speculativa, non di questo modello.

## Come è costruito
- Denso, 4,11B, 36 strati: tre a finestra scorrevole di 512 e uno globale, ripetuti 9 volte. Ogni testa di attenzione ha un gate
  sigmoide sull'uscita.
- Cache KV che cresce col contesto solo sui 9 strati globali: 36 KiB per token in BF16, cioè 1,1 GiB a 32768 token. La parte a
  finestra è fissa, circa 108 MiB.
- Addestrato su cluster Huawei Ascend, circa 20T token, poi SFT e RL con insegnanti specializzati fusi in un solo modello.
- Il system del template inizia sempre con "you are a helpful assistant." e il system del chiamante viene **aggiunto dopo**, non
  al suo posto.

## Come va usato secondo lo sviluppatore
- **Ragionamento** acceso di default nel template; `enable_thinking: false` lo spegne. Tutti i benchmark sono in ragionamento.
- **Campionamento** (testuale): "temperature=1.0, top_p=0.95, and top_k=-1", lo stesso per i due modi.
- **Lunghezze**: gli esempi usano `max_tokens` 131072; nessun limite di ragionamento indicato.
- **Multi-turno**: il template rimette il ragionamento di ogni turno che lo porta; nessuna indicazione su cosa conservare.
- **Strumenti**: `<tool_call>NOME<arg_key>K</arg_key><arg_value>V</arg_value></tool_call>`; in SGLang parser `spark25`.
- **Esecuzione**: llama.cpp dalla b10828, senza altre opzioni consigliate; SGLang e vLLM (con plugin) negli esempi.
- **Fine-tuning**: LlamaFactory nel fork XHToken; nessuna indicazione su target, rango o dati di ragionamento.

## Punti di forza e limiti dichiarati
- In ragionamento: IFEval 93,0, IFBench 75,0 (il migliore della sua tabella, sopra Gemma 4 12B con 73,5 e Qwen3.5-9B con 64,5),
  tau2 75,1, AA-LCR 56,3 (Qwen3.5-9B 63,0), GPQA 67,4 (Qwen3.5-9B 77,2).
- "Più di 200 lingue", ma l'italiano non è tra le lingue curate in modo specifico. La scheda non ha una sezione di limiti.
- Di terzi: un ciclo semantico con un Q4 in ragionamento, e un token orfano che in greco può uscire a metà parola con la
  decodifica greedy. La scheda stessa, su una build Q4_K_XL di terzi, ha visto una risposta aperta fermarsi al limite di 768
  token senza risposta finale.

## Daylex oggi e uso ufficiale
| Punto | Daylex (code 17-20) | Ufficiale | Scarto |
|---|---|---|---|
| File | Q8_0 ufficiale | BF16, FP8, INT8, GGUF Q8_0 | conforme |
| Campionamento del modello | 1.0 / 0.95 / top_k 0 (in llama.cpp 0 = disattivato) | 1.0 / 0.95 / -1 | conforme |
| Chiamate strutturate, revisione | 0,3 e temperatura 0 | 1.0 / 0.95 | fuori specifica; con il greedy il token orfano è noto |
| Ragionamento | sempre spento | acceso; benchmark con ragionamento | sotto le prestazioni dichiarate |
| Cache KV | q4_0 | nessuna indicazione; f16 costa 1,1 GiB a 32K | quantizzata senza bisogno |
| Template | ufficiale | ufficiale | conforme; il nostro system segue quello predefinito |

## Configurazione per il nostro hardware (da misurare)
- Entra tutto sulla GPU anche in BF16 (8,2 GB). Q8_0 resta la scelta sensata accanto a un revisore più grande.
- **Cache KV f16**, campionamento ufficiale su tutte le chiamate, ragionamento misurato acceso e spento.
- **Successore**: Spark-X2.6-4B (21-10) ha la stessa architettura e un post-training migliore, con gli stessi GGUF ufficiali.
  Ha tre livelli di ragionamento (none, low, high): da high a low perde 1,7 punti medi e riduce l'output del 22%. Ha anche un
  drafter DSpark ufficiale. Prima di verticalizzare ancora un 4B, conviene misurare X2.6.

## Da verificare
- Qualità in italiano giuridico, con e senza ragionamento.
- Lettura delle chiamate agli strumenti in llama.cpp con `--jinja` per il formato `arg_key`/`arg_value`: non documentata dallo
  sviluppatore.
