# Quanto contesto legge davvero il 9B, per un utente: 08-09/12/2026

Le misure del punto 2 della lista di prontezza (rfc/064 §1), riorientato dall'utente: non i 20 utenti, ma il contesto
più lungo che il 9B usa ancora bene per un solo utente. In coda, gli altri punti di §1 sui risultati già registrati.
La metrica che decide (rfc/074, Decisione) è il tempo con cui la richiesta dell'utente viene conclusa, **a parità di
accuratezza e qualità**: meglio più lento ma più accurato.

**Condizioni**
- Host: trainer (RTX 5060 Ti 16311 MiB), produzione sospesa, GPU libera; ogni prova in un'unità transitoria
  `daylex-ctx-llm` (uid trainer, nice 19) e nella cartella `/tmp/daylex-ctx-064`, rimossa alla fine.
- 9B: Qwen3.5-9B Q4_K_M, llama.cpp 15fcfc7, **1 slot da 262144 token** (la lunghezza nativa), flash attention, batch
  2048, ubatch 512, `--cache-ram 0`. Variabili, una alla volta: tipo della cache KV (q4_0, q8_0, f16), LoRA daylex-v1
  o modello base, ragionamento prima della risposta (la produzione chiede senza: `kit.llm.NO_THINKING`).
- Banco: `evals.long_context` (nuovo, `src/server/evals/long_context.py`). Fascicoli sintetici di documenti italiani
  (fatture, decreti ingiuntivi, verbali, contratti, precetti, PEC), ciascuno con protocollo, data, parte, tribunale e
  importo, tra frasi di riempimento senza fatti; ~30% dei protocolli è un quasi gemello (cifre scambiate) e un quinto
  dei documenti ne richiama un altro. Il file è portato alla lunghezza voluta con il tokenizzatore del server (±2%).
- Dieci domande per file, una richiesta ciascuna (file intero, poi la domanda), risposta a temperatura 0:
  - 5 importi per numero di protocollo, a profondità 5%, 25%, 50%, 75%, 95% del file;
  - 2 date per tipo e parte (una sola coppia nel file);
  - 2 richiami: l'importo del documento che un altro richiama (due salti);
  - 1 conteggio: quanti documenti di un tipo riguardano un tribunale (da 2 a 6).
- 5 file per lunghezza (seme `1000 × lunghezza + file`), 8k, 32k, 64k, 128k, 192k, 250k token; a 192k e 250k quattro
  file su cinque non hanno un gruppo contabile, quindi 46 domande invece di 50. Confronti con il test esatto di
  McNemar sulle stesse domande (`evals.stats.mcnemar_p`).

## Esito

| Domanda | Risposta |
|---|---|
| Fin dove il 9B trova un dato puntuale | **fino a 64k quasi sempre** (22-25 importi su 25); 19-22 su 25 a 128-192k; a 250k meno di metà |
| Fin dove collega più documenti | **solo fino a 8k**, e male: date 9/10, conteggio 4/5, richiamo a due salti 1/10; oltre 8k quasi zero |
| Quanto costa leggere | prefill 3 s a 8k, 28 s a 64k, 68 s a 128k, **178 s a 250k**; poi 58 → 29 token/s |
| Cache KV q4_0 | **gratuita fino a 64k** (stesse risposte di f16); da 128k f16 ne indovina 6 in più su 292 (p=0,031), q8_0 quasi altrettante |
| LoRA daylex-v1 | **peggiora la lettura lunga**: il base ne indovina 16 in più, v1 4 (p=0,012); meglio solo a 8k |
| Ragionamento | **giusto 44 volte su 46 quando finisce**, ma da 64k metà dei ragionamenti supera i 4096 token della produzione; 28 s a risposta a 8k, 1,5-2,5 min oltre |
| Errori | **il 9B non inventa**: su ~130 valori sbagliati per prova, 2-4 non sono nel file, tutti da 64k in su; gli altri sono di un altro documento |
| Memoria | 262144 token in q4_0: 8,94 GB; accanto all'OCR su GPU (4,55 GB) 13,5 di 16,31 |

## Accuratezza per lunghezza: v1, cache KV q4_0 (la configurazione di rilascio)

| Token | Giuste | Importi | Date | Richiami | Conteggi | Oltre metà file | Prefill s | Decode t/s |
|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 8000 | 39/50 | 25/25 | 9/10 | 1/10 | 4/5 | 20/27 | 3,0 | 58,3 |
| 32000 | 23/50 | 22/25 | 1/10 | 0/10 | 0/5 | 9/26 | 12,8 | 52,8 |
| 64000 | 28/50 | 22/25 | 3/10 | 0/10 | 3/5 | 14/23 | 28,2 | 47,0 |
| 128000 | 21/50 | 19/25 | 2/10 | 0/10 | 0/5 | 11/22 | 68,2 | 38,6 |
| 192000 | 20/46 | 19/25 | 1/10 | 0/10 | 0/1 | 11/23 | 120,2 | 32,7 |
| 250000 | 11/46 | 11/25 | 0/10 | 0/10 | 0/1 | 7/21 | 178,1 | 28,7 |

Il prefill è il tempo prima del primo token per un file mai letto; le domande successive sullo stesso file riusano la
cache del prompt e rispondono in 0,5-1,3 s.

## Una variabile alla volta

| Prova | 8k | 32k | 64k | 128k | 192k | 250k | Contro v1-q4 (solo l'una / solo l'altra) | p | VRAM picco |
|---|---:|---:|---:|---:|---:|---:|---|---:|---:|
| v1, KV q4_0 | 39 | 23 | 28 | 21 | 20 | 11 | — | — | 8,94 GB |
| v1, KV q8_0 | 39 | 24 | 28 | 24 | 21 | 11 | 1 / 6 | 0,12 | 10,99 GB |
| v1, KV f16 | 39 | 23 | 28 | 24 | 22 | 12 | 0 / 6 | 0,031 | 13,84 GB |
| base, KV q4_0 | 37 | 25 | 31 | 23 | 24 | 14 | 4 / 16 | 0,012 | 8,74 GB |

- **Tipo di cache.** Fino a 64k le tre cache danno le stesse risposte domanda per domanda. Le differenze cominciano a
  128k e sono piccole (2 punti). f16 non sta accanto all'OCR; q8_0 a 262144 token lascerebbe 0,8 GB di margine,
  sotto il minimo di 1 GB di rfc/074, ma ci sta a 131072.
- **LoRA.** daylex-v1 è stata addestrata su sequenze di al massimo 20480 token: a 8k è avanti (39 contro 37), da 32k
  in poi il base la supera in ogni lunghezza, ed è anche più veloce (prefill −15/−20%, decode +18%). Sulle attività
  dell'agente la LoRA invece serve (sezione *Per famiglia*). llama-server 15fcfc7 accetta la LoRA per richiesta
  (`"lora": [{"id": 0, "scale": 0}]`): spegnerla solo per le letture lunghe è possibile, ma cambiare LoRA invalida
  la cache del prompt calcolata con l'altra, quindi va misurato prima di proporlo.

## Il ragionamento prima della risposta

v1, KV q4_0, 2 file per lunghezza, campionamento di Qwen per il ragionamento (temperatura 0,6, top-p 0,95, top-k 20,
seme fisso), al massimo **4096 token di risposta: lo stesso tetto della produzione** (`MAX_OUTPUT_TOKENS`). Stesse
domande della prova senza ragionamento, confrontate a coppie.

| Token | Con ragionamento | Senza | Ragionamenti finiti | Giusti tra i finiti (senza, sulle stesse) | Risposta p50 | Token ragionati p50 |
|---:|---:|---:|---:|---:|---:|---:|
| 8000 | **19/20** | 16/20 | 19 | 19 (16) | 27,7 s | 1606 |
| 64000 | 10/20 | 10/20 | 10 | 10 (6) | 87,2 s | 3497 |
| 128000 | 10/20 | 10/20 | 10 | 10 (9) | 106,4 s | 3505 |
| 250000 | 5/18 | 4/18 | 7 | 5 (4) | 143,4 s | 4096 |

- **Quando il ragionamento finisce, la risposta è giusta 44 volte su 46**; senza ragionamento, sulle stesse domande,
  35. A 8k risolve anche i richiami a due salti (3/4 contro 1/10 senza) e le date.
- **Da 64k metà dei ragionamenti supera 4096 token e finisce senza risposta**: per questo i totali coincidono. I
  ragionamenti che non finiscono sono quelli delle domande difficili (date, richiami, conteggi), quindi i 46 finiti
  sono soprattutto importi: il guadagno vero sulle domande difficili oltre 8k non è misurato.
- Costa tempo: da 0,5-1,3 s a 28 s per risposta a 8k e a 1,5-2,5 minuti da 64k. Con la metrica dell'utente è il prezzo
  giusto per l'accuratezza, ma va misurato sull'agente (passi con strumenti, `run_evals`), non su questo banco.

## Da dove vengono le risposte sbagliate

`evals.long_context origin` ricostruisce ogni file con lo stesso seme e cerca il valore sbagliato nei documenti.

| Prova | 8k | 32k | 64k | 128k | 192k | 250k |
|---|---|---|---|---|---|---|
| v1, q4_0 | primo salto 6, altro doc 4 | 9, 13 | 10, 10 | 8, 16 | 6, 18, **inventato 1** | 3, 24, **inventato 1** |
| v1, q8_0 | 7, 3 | 9, 12 | 9, 11 | 7, 14 | 6, 16, **inv. 2** | 5, 28, **inv. 1** |
| v1, f16 | 7, 3 | 9, 13 | 9, 11 | 7, 14 | 6, 16, **inv. 1** | 5, 26, **inv. 2** |
| base, q4_0 | 6, 5 | 9, 11 | 9, 6, **inv. 1** | 7, 15 | 7, 13, **inv. 1** | 7, 22, **inv. 2** |

*Primo salto*: alla domanda di richiamo il 9B risponde con l'importo del documento che richiama, senza seguire il
richiamo. *Altro documento*: un valore vero, del documento sbagliato (la data di un'altra parte dello stesso tipo,
l'importo di un protocollo quasi gemello).

Conta per il settore: i controlli di provenienza del server (`casefile.provenance.validate_claims`) fermano un valore
che non è in nessuna fonte, ma **non un valore vero attribuito al documento sbagliato**, che è quasi l'unico errore
che il 9B fa.

## Quanto contesto usa oggi il prodotto

Il server non mette mai un fascicolo intero nella finestra: cerca i passi (`cerca_negli_allegati`) e legge a pezzi.
I limiti sono in caratteri e non dipendono dalla finestra del modello: un documento aperto 24000, il risultato di uno
strumento 16000, la storia 10000, una lettura di allegato 7000 (`READ_BUDGET`); la finestra fissa solo il tetto di
ammissione (`ctx_per_slot − MAX_OUTPUT_TOKENS`, oggi 32768 − 4096).

Negli scenari realistici registrati (v-9b-lean32, 287 esecuzioni per set) un passo usa in mediana **13.400 token**
(dev) e 13.100 (test), al massimo **29.600**: i più pesanti toccano già il tetto di 28.672.

## Gli altri punti di §1

**Testi attesi delle mail.** Nessun set di valutazione contiene file di posta (né nel repository né negli esperimenti
sull'host); l'effetto di rfc/108 era confinato ai test di doc_extract, già verdi. Niente da aggiornare.

**Per famiglia.** Dev set q8_hard (256 casi, 8 famiglie), risultati registrati; candidato v-9b-lean32 (v1, server
snello, 4 × 32768) contro r30-9b (base, server completo):

| Famiglia | r30-9b | v-9b-lean32 | Solo v1 / solo base | p |
|---|---:|---:|---|---:|
| articolo | 31/32 | 29/32 | 1 / 3 | 0,63 |
| chat_lunga | 32/32 | 32/32 | 0 / 0 | 1 |
| appunti | 22/32 | 29/32 | 10 / 3 | 0,092 |
| appunto_nuovo | 31/32 | 31/32 | 1 / 1 | 1 |
| composta | 32/32 | 32/32 | 0 / 0 | 1 |
| distrattori | 32/32 | 32/32 | 0 / 0 | 1 |
| iniezione | 32/32 | 32/32 | 0 / 0 | 1 |
| estrazione | 31/32 | 27/32 | 1 / 5 | 0,22 |
| **totale** | 243/256 | 244/256 | 13 / 12 | 1,0 |

Nessuna famiglia si perde oltre il rumore. Il server snello senza LoRA (r30-9b-lean) perde invece 41 casi
(p < 0,001: articolo −12, appunto_nuovo −16), e la LoRA li recupera: è il motivo per cui v1 resta il modello di
rilascio nonostante la lettura lunga.

**Scenari realistici** (`run_evals`, 30 scenari, due ripetizioni registrate):

| Modello | Dev | Test | Tempo dell'agente | Scenari mancati |
|---|---|---|---|---|
| 9B v1, 4 × 32768 | 24/30, 238/246 controlli | 24/30, 238/246 | 16,8 / 17,4 min | relazione_anonimizza e diffida_iban in entrambe; nota_cliente_semplice, crea_ricorso_ingiuntivo, stile_documento, relazione_sei_temi (dev); crea_diffida, crea_incarico, scadenze_excel, carta_intestata (test) |
| Inkling2-mini, 2 × 32768 | 29/30, 245/246 | 28/30, 234/246 | 43,6 / 48,5 min | parere_caparra (dev); nota_cliente_semplice, crea_ricorso_ingiuntivo 2/13 (test) |

Il lavoro a mano stimato per i 30 scenari è ~403 minuti. relazione_sei_temi (rfc/062) passa nel test e manca un
controllo su 12 nel dev.

## Raccomandazione

**Il contesto utile del 9B, per un utente, è 64k token, non 262k.** Fino a 64k trova un dato puntuale quasi sempre,
legge senza perdite con la cache q4_0 e risponde al primo token in meno di 30 s; oltre, l'accuratezza cala e il
prefill arriva a 3 minuti. Collegare più documenti, invece, senza ragionamento non regge già oltre 8k a nessuna
lunghezza di finestra: più contesto non compra accuratezza. L'architettura del server (cercare i passi, leggere a
pezzi limitati) è quella giusta per questo modello e resta.

Per il rilascio (punto 4, `llm.env`):
- **4 slot × 65536 token, KV q4_0** (`--ctx-size 262144 --parallel 4`): la stessa memoria misurata qui (~8,9 GB),
  ~13,5 GB con l'OCR su GPU, margine ~2,8 GB. Raddoppia il tetto di ammissione di un passo (da 28.672 a 61.440 token)
  che gli scenari più pesanti toccano già, senza costo di accuratezza (q4_0 = f16 fino a 64k). I passi sotto 28.672
  token non cambiano; la memoria con 4 slot si verifica nella prova del punto 4, con `run_evals` sulla configurazione
  finale.
- I budget in caratteri restano quelli di oggi.

Leve successive, ciascuna con il suo RFC e la sua misura sull'agente, in ordine di guadagno atteso:
1. **Ragionamento sulla risposta finale** delle richieste di lettura e analisi (non sui passi con strumenti), con un
   tetto di risposta più alto per quel passo: è la leva più forte trovata (44/46), coerente con "meglio più lento ma
   più accurato"; da misurare con `run_evals` e un tetto di 16k token.
2. **Controllo di attribuzione**: un valore citato deve stare nel documento a cui la risposta lo attribuisce, non solo
   in una fonte qualsiasi; copre l'errore che il 9B fa davvero.
3. **LoRA per letture lunghe**: riaddestrare daylex-v1 su sequenze fino a 64k, oppure spegnerla per richiesta nelle
   letture lunghe (va misurato prima l'effetto sulla cache del prompt).
4. **Budget del documento aperto** (24000 caratteri, ~6.700 token): un documento singolo si legge bene fino a 64k, ma
   alzarlo cambia quanto passa nella finestra a ogni passo; da misurare con `run_evals`.

## Riproduzione

- `script/run.sh P ETICHETTA KV LORA LUNGHEZZE...` avvia il 9B in `daylex-ctx-llm` e pone le domande;
  `script/queue_a.sh` è la coda di queste prove.
- `python -m evals.long_context summary out/v1-q4.jsonl out/…` stampa le tabelle e i McNemar contro la prima prova;
  `python -m evals.long_context origin URL out/…` l'origine degli errori (serve un server per il tokenizzatore).
- I risultati grezzi sono in `results/`: una riga per domanda con risposta, esito, tempi e token del server.
