# Modelli locali: architettura e uso ufficiale (2 dicembre 2026)

Un modello rende come dichiarato solo se è usato come lo sviluppatore lo ha costruito e documentato. Questa raccolta
registra, per ogni modello che Daylex usa o ha provato:
- com'è costruito;
- come lo sviluppatore dice di usarlo (precisione, ragionamento, campionamento, template, cache, fine-tuning);
- dove Daylex se ne discosta oggi;
- come adattarlo al nostro hardware senza perdere quella conformità.

Le misure vengono dopo, una variabile alla volta (in fondo).

## Metodo
- **Prima le fonti ufficiali**: scheda del modello, `config.json`, `generation_config.json`, template di chat, documentazione e
  cookbook dello sviluppatore, letti grezzi dove possibile. Ciò che dice solo un terzo (Unsloth, ggml-org, issue di llama.cpp,
  utenti) è segnato come tale; ciò che nessuna fonte dice è scritto "non trovato", mai dedotto.
- **I nostri file verificati**: architettura, tipi dei tensori e template incorporato sono letti dall'intestazione dei GGUF
  sull'host e confrontati con i file ufficiali.
- **Conti dichiarati**: le dimensioni della cache KV e dei pesi sono aritmetica sui valori della configurazione, con il calcolo
  scritto nella scheda.
- Ogni scheda ha un'intestazione YAML con gli stessi campi, così il confronto si può fare anche da un programma. Le note di
  ricerca complete, con tutte le fonti, sono in [ricerca/](ricerca/).

## Ruoli
- **Claude Opus orchestra e supervisiona.** Non legge i documenti. Riceve solo variabili e metadati (il livello 0 di
  rfc/050), mai un contenuto significativo o sensibile, né qualcosa da cui ricostruirlo. Deve però avere un contesto
  completo: gli intenti, lo stato della finestra di contesto, cosa chiede l'utente e cosa è già stato fatto, come se il
  lavoro lo avesse fatto lui stesso. Il modello locale più grande non è l'orchestratore.
- **Scrittore locale**: scrive in fretta e con precisione, sempre tutto sulla GPU.
- **Revisore locale**: più grande e accurato. Legge ciò che lo scrittore ha letto e attacca il lavoro come farebbe la
  controparte, mentre lo scrittore costruisce e difende. Conviene che i due siano di **famiglie diverse**, perché gli
  errori correlati non si trovano a vicenda: su src32 Inkling e Qwen sono pari (478 e 476 su 512) ma forti in famiglie di
  casi diverse, e insieme ne coprono 507.

## Hardware
| Componente | Valore | Cosa comporta |
|---|---|---|
| GPU | RTX 5060 Ti, 16 GB (Blackwell sm_120, tensor core FP4) | il formato NVFP4 è nativo per l'hardware |
| Collegamento GPU | PCIe gen 3 x8 (nvidia-smi: gen massima 3, larghezza attuale 8), circa 8 GB/s | spostare pesi verso la GPU durante il prefill costa |
| CPU | Ryzen 9 5900X, 12 core / 24 thread, AVX2, niente AVX-512 né BF16 nativo | thread di calcolo: 12, uno per core fisico |
| RAM | 121 GB DDR4-3200 a due canali, circa 51 GB/s teorici | ogni GB di pesi letto dalla RAM a ogni token costa circa 20 ms |
| Produzione | daylex-llm (Qwen3.5-9B) occupa 5,6 GB di GPU | le misure con la GPU intera richiedono di fermarlo |

Due conseguenze:
- **MoE e densi non sono uguali per questa macchina.** Un MoE con gli esperti in RAM legge per token solo gli esperti
  attivi: per Inkling 8 su 128, per Gemma 26B-A4B 8 su 128 più quello condiviso. Un denso che non entra nella GPU legge
  invece da RAM tutta la parte spostata, a ogni token.
- **Il prefill è il collo di bottiglia degli esperti in RAM.** Con Inkling e tutti gli esperti in RAM abbiamo misurato
  54 token/s di prompt. Con l'op offload la GPU calcola il prefill, ma i pesi passano dal PCIe e serve un buffer di circa 7
  GB.

## I modelli
| Modello | Tipo | Totale / attivi | Precisione nativa | Nostro file | Ragionamento ufficiale | Campionamento ufficiale | Ruolo |
|---|---|---|---|---|---|---|---|
| [Qwen3.5-9B](qwen3.5-9b.md) | denso ibrido DeltaNet | 9B | BF16 | Q4_K_M | acceso di default | 1.0/0.95/20, presence 1.5 (0.7/0.8/20 senza) | produzione, scrittore |
| [Gemma 4 12B](gemma-4-12b-it.md) | denso, finestra + globali | 12B | BF16, QAT Q4_0 | Q4_K_M | spento di default; benchmark acceso | 1.0/0.95/64 | candidato scrittore |
| [Spark-X2.5-4B](spark-x2.5-4b.md) | denso, finestra + globali | 4,1B | BF16 | Q8_0 ufficiale | acceso di default | 1.0/0.95/-1 | candidato scrittore leggero |
| [Inkling 2 Mini](inkling-2-mini.md) | MoE ad anello | 26,4B / 5,4B effettivi | NVFP4 + MXFP8 + BF16 | UD-IQ3_XXS (scaricato Q8_K_XL) | sforzo 0-0.99, default 0.9 | 1.0, nessun troncamento | insegnante, candidato revisore |
| [Gemma 4 26B-A4B](gemma-4-26b-a4b-it.md) | MoE | 25,2B / 3,8B | BF16, QAT Q4_0 | nessuno (vaglio 27-11) | come Gemma 4 | 1.0/0.95/64 | candidato revisore |
| [Qwen3.8-27B](qwen3.8-27b.md) | denso ibrido DeltaNet | 27B | BF16, FP8 | UD-IQ3_XXS | acceso, xhigh di default | 1.0/0.95/20 (0.7/0.8/20 + presence 1.5 senza) | insegnante |
| [Gemma 4 E2B](gemma-4-e2b-it.md) | denso con PLE | 2,3B effettivi | BF16, QAT Q4_0 | Q4_K_M, CPU | spento di default | 1.0/0.95/64 | voce |
| [Gemma 3 270M](gemma-3-270m-it.md) | denso | 0,27B | BF16 | Q8_0, CPU | nessuno | nessuna indicazione | candidato filtro d'intento |
| [Qwen3.6-35B-A3B](qwen3.6-35b-a3b.md) | MoE ibrido DeltaNet | 35B / 3B | BF16, FP8 | nessuno (vaglio 27-11) | acceso di default | come Qwen3.5 | scartato |
| [gpt-oss-20b](gpt-oss-20b.md) | MoE | 20,9B / 3,6B | MXFP4 + BF16 | nessuno (vaglio 27-11) | low/medium/high, mai spento | 1.0/1.0 | scartato |
| [Nemotron 3.5 Bolt E4B](nemotron-3.5-bolt-e4b.md) | Gemma 4 E4B post-addestrato | 4B effettivi | BF16 | nessuno (vaglio 27-11) | acceso di default | 1.0/0.95 | scartato |
| [LFM2.5-24B-A2B](lfm2.5-24b-a2b.md) | MoE ibrido convoluzione | 24B / 2,45B | BF16 | nessuno (vaglio 27-11) | sempre acceso | 0.1, top_k 50, rep 1.05 | scartato |
| [Ornith-1.0-9B](ornith-1.0-9b.md) | Qwen3.5-9B con RL per il codice | 9B | BF16 | nessuno (vaglio 27-11) | acceso di default | 0.6/0.95/20 | scartato |

## Dove Daylex si discosta da tutti
Gli stessi otto scarti ricorrono in quasi ogni scheda, perché vengono da impostazioni di produzione del 9B applicate a tutti.
1. **Cache KV q4_0 per tutti.** Nessuno sviluppatore la raccomanda. Sui modelli ibridi e a finestra la cache che cresce col
   contesto è piccola (da 16 a 64 KiB per token in f16), quindi il risparmio è minimo. Su Gemma 4 26B-A4B, l'unico della
   famiglia misurato da terzi, è l'impostazione peggiore: KL 1,088 e token più probabile uguale solo nel 68% dei casi.
2. **Ragionamento sempre spento** (`enable_thinking: false` su ogni chiamata, sforzo `none` per Inkling). Il default dello
   sviluppatore è acceso per Qwen 3.x, Spark, Nemotron e LFM (che non lo spegne mai); per Inkling è 0.9. I benchmark
   ufficiali di Gemma 4 e Spark sono tutti con il ragionamento.
3. **Campionamento sovrascritto dal server.** Il server impone 0,3/0,8/20 alle chiamate strutturate e temperatura 0 a
   revisione, voce, intake, audit e piano di ricerca, qualunque sia il modello. Quasi tutti gli sviluppatori indicano
   temperatura 1.0; Inkling lo dice in modo esplicito: "Lowering it is not a substitute for lowering effort".
4. **Template di terzi.** Quelli Unsloth differiscono dagli ufficiali sul Qwen 9B (default del ragionamento invertito) e sul
   Qwen 27B (66 righe). Il template ufficiale del 27B ha anche i marcatori `{% generation %}` per l'addestramento.
5. **Precisione sotto quella nativa senza necessità.** Inkling a 2-3 bit negli esperti che si applicano tre volte; Gemma non
   QAT, quando Google pubblica il QAT.
6. **Cronologia del ragionamento**, che conterà quando il ragionamento si accende. llama-server conserva di default il
   ragionamento dei turni precedenti (`--reasoning-preserve`) nei template che lo prevedono. È il default di Qwen 3.8, ma
   non di Qwen 3.6, dove serve `--no-reasoning-preserve`. Qwen 3.5 e Gemma 4 chiedono di toglierlo dalla cronologia, e i loro
   template lo fanno da sé.
7. **Fine-tuning su una base diversa da quella d'uso.** La LoRA di Gemma è addestrata su nf4 e applicata a Q4_K_M; Google
   chiede una base a 16 bit (o la QAT non quantizzata).
8. **Parametri inventati.** top_k 50 per Inkling non è di nessuno sviluppatore.

### Regole che ne seguono
- **Campionamento**: ogni modello riceve il suo campionamento ufficiale su ogni chiamata. Una chiamata può cambiarlo solo dove
  lo sviluppatore prevede un altro modo, per esempio Qwen per il codice preciso. Serve una modifica del server, da proporre
  con una RFC: oggi la richiesta vince sul modello.
- **Cache KV**: f16 di default. Si quantizza solo quando il conto dice che non entra, prima q8_0 e mai q4_0 su Gemma 4.
- **Pesi**: precisione nativa, oppure la quantizzazione ufficiale (QAT, FP8, NVFP4) dove entra. In un MoE gli esperti restano
  alla loro precisione e si spostano in RAM invece di quantizzarli. Un denso troppo grande non si comprime fino a farlo
  entrare: si sceglie un modello della forma giusta.
- **Ragionamento**: si misura prima nel modo predefinito dello sviluppatore, con i suoi livelli e budget di token adeguati. Si
  spegne solo dove la misura lo giustifica o il ruolo richiede velocità.
- **Template**: quello ufficiale, o uno verificato identico. `--reasoning-preserve` va allineato al default dello sviluppatore,
  modello per modello.
- **Fine-tuning**: la LoRA si addestra sulla base a 16 bit (o QAT non quantizzata), con lo stesso template e lo stesso modo
  e livello di ragionamento dell'uso, e con la quota di esempi con ragionamento indicata dallo sviluppatore.
- **Un solo posto**: queste impostazioni sono già nell'intestazione YAML di ogni scheda. Il passo naturale è che llm.sh e il
  server leggano un solo profilo per modello invece di valori sparsi in tre file.

## Coppie candidate
I due modelli locali devono stare insieme nei 16 GB, o alternarsi sulla GPU.

| Scrittore | Revisore | GPU stimata | Note |
|---|---|---|---|
| Qwen3.5-9B verticalizzato (circa 7,5 GB con KV f16 a 32K) | Gemma 4 26B-A4B QAT: parte densa, cache e gli esperti dei primi 8 strati sulla GPU, gli altri 22 in RAM | 14,68 GB al picco (misurato) | famiglie diverse; misurata il 03-12: 228 contro 232 del 9B da solo su 244 casi (p=0,50), non aiuta |
| Qwen3.5-9B verticalizzato | Inkling 2 Mini alla precisione nativa (14,46 GB al picco da solo, misurato) | non entrano insieme | revisore solo a GPU alternata; prima va misurato da solo |
| Spark-X2.6-4B (circa 5,5 GB) | Inkling NVFP4 di ggml-org (esperti ad anello e cache, circa 10,5 GB) | circa 16 GB, senza margine | lo scrittore piccolo va prima verticalizzato e misurato come scrittore |
| Gemma 4 12B QAT | Gemma 4 26B-A4B QAT | circa 15 GB | stessa famiglia: errori più correlati |

Inkling contro Qwen 27B: la tabella di Thinking Machines li dà pari nel complesso (indice 20,1 e 20,1). Inkling è più forte sul
contesto lungo (LongBench v2 66,9 contro 52,3), il Qwen sul lavoro di conoscenza e sulle allucinazioni (71,4% contro 63,4%).
Su questa macchina però solo Inkling ha la forma giusta: un MoE con 5,4B effettivi per token entra alla precisione nativa,
mentre il 27B denso entra solo a circa 3 bit. Per il revisore, che legge fascicoli lunghi, Inkling è il candidato più
promettente. Il suo punto debole, le allucinazioni, è coperto in parte dai controlli deterministici delle fonti e dalla
validazione delle osservazioni del revisore.

## Piano di misura (queue24 rivista)
Le misure si fanno su src32, una variabile alla volta, ciascuna contro la corsa src32 dello stesso modello (McNemar esatto,
p<0,05). daylex-llm si ferma per tutta la durata e si riavvia alla fine; l'utente ha dato l'OK per questo.
1. **Velocità e memoria**, con la GPU intera (fatto il 02-12, tabella nella [scheda di Inkling](inkling-2-mini.md)).
   Inkling Q8_K_XL con gli esperti degli strati 6-17 sulla GPU, gli altri in RAM, op offload e ub 2048: 14,46 GB al picco,
   597 token/s di prompt, 24,6 di generazione. Il Qwen 27B UD-Q4_K_XL diviso tra GPU e RAM resta da misurare: serve prima
   la pulizia.
2. **Inkling, cache KV f16** al posto di q4_0, con lo stesso file IQ3_XXS.
3. **Inkling alla precisione nativa** (Q8_K_XL), con la disposizione del punto 1 e la cache f16, contro il punto 2.
4. **9B verticalizzato da solo, cache f16** contro q4_0 sul dev, che contiene la famiglia chat lunga (critica 3). Il
   presence 1,5 passa al punto 8: il server non legge quella chiave di campionamento.
5. **Qwen 27B, cache q8_0** (come insegnante).

I punti 2-5 sono queue24 (02-12 12:50 – 03-12 03:52 UTC, teachers/compare24.txt):
- 2: Inkling con cache f16 490 contro 478 (+29 −17, p=0,10);
- 3: precisione nativa 484 contro 490 (+14 −20, p=0,39), 2,4 volte più lenta: non serve;
- 4: 9B con cache f16 243 contro 244 sul dev (p=1,0), run_evals 27 contro 24 (p=0,38): nessuna differenza;
- 5: Qwen 27B con cache q8_0 478 contro 476 (p=0,89).

6. **Gemma 4 12B QAT** (6,98 GB da scaricare) come scrittore, con cache f16 e campionamento proprio.
7. **Gemma 4 26B-A4B QAT** come revisore: queue25 (03-12 03:53 – 07:39 UTC, teachers/compare25.txt; numeri nella
   [scheda](gemma-4-26b-a4b-it.md)). Da solo 405 su 512, molto sotto Inkling e il Qwen. Come revisore del 9B non aiuta:
   228 contro 232 sui 244 casi validi (p=0,50). Il controllo 9B + 9B e 12 casi più le run_evals della coppia non sono
   validi, perché dalle 06:56 UTC l'orchestratore cloud non ha più composto il resoconto finale.
8. Dopo una RFC:
   - campionamento ufficiale su tutte le chiamate (modifica del server), compreso il presence 1,5 dei Qwen senza
     ragionamento;
   - ragionamento acceso con i livelli di sforzo e i budget di token: per Inkling 0.2, 0.7 e 0.9, per il Qwen 27B medium e
     xhigh.

Spazio: restano 95 GB contro una soglia di circa 69. I due Gemma QAT entrano (circa 21 GB); il Qwen 27B Q4 ne richiede altri
18, quindi prima la pulizia già proposta (src5, src7, src23-29).

## Il confronto con la produzione (queue26 e queue27, 03-05 dicembre)
Ogni configurazione è misurata due volte: sui 256 casi di sviluppo e sui 256 casi di test, che nessuna configurazione,
correzione o esempio di addestramento aveva visto. Ogni volta si aggiungono i 30 scenari run_evals. Il resoconto cloud è
presente in tutte le run (teachers/compare26.txt e compare27.txt).

La produzione è misurata così com'è: il codice 5d72f152bf6e copiato da /opt/daylex/api, il 9B base, il llama di
produzione. A giudicare sono le eval di src32 (bench.py --grader), così cambia soltanto l'agente.

| Configurazione | Sviluppo | Test | run_evals (sviluppo + test) | p50 |
|---|---|---|---|---|
| Produzione (5d72f152bf6e, 9B base) | 52 | 60 | 12 + 12 | 30 s |
| 9B + lora-9b, server snello (v-9b-lean32) | 244 | **251** | 24 + 24 | 24 s |
| 9B + lora-u32 (entrambi gli insegnanti, 1 epoca) | 234 | 240 | 24 + 22 | 21 s |
| Inkling scrittore (KV f16) | 247 | 219 | **29 + 28** | 52 s |
| Qwen 27B scrittore (KV q8_0) | 252 | 236 | 25 + 27 | 61 s |

**Contro la produzione, sul test.** Il 9B verticalizzato fa +206 −3 su casi e scenari insieme (p<0,0001). Nella
produzione falliscono:
- 31 chat lunghe su 32: l'articolo perso;
- 101 run incomplete o in errore;
- 113 casi di formato, tra appunti, nuovi appunti, articolo e richieste composte.

Il 9B verticalizzato fallisce 5 casi in tutto.

**Tra le configurazioni nuove, sul test**, contro il 9B verticalizzato:
- **Inkling** è peggiore: +3 −35 sui casi. 27 errori su 32 sono nella famiglia appunto_nuovo, dove scrive l'appunto in
  un paragrafo nuovo invece che in linea come gli altri.
- **Il Qwen 27B** è peggiore: +4 −19, p=0,003.
- **lora-u32** è peggiore: +7 −20 su casi e scenari, p=0,02. Sono cambiati insieme i dati (dei due insegnanti) e le
  epoche (una invece di due), quindi la causa resta da separare.

**Sui run_evals** il risultato si inverte, ma è solo un indizio. Sommando le due corse, Inkling fa 57 su 60 contro 48
(+12 −3, p=0,035) e il 27B 52 contro 48 (p=0,34). Le due corse ripetono gli stessi 30 scenari, quindi il p è ottimistico.
I casi q8 vengono dallo stesso generatore su cui il 9B è stato addestrato. I run_evals sono più vicini all'uso reale,
quindi servono altri scenari di questo tipo prima di dire che il 9B regge anche fuori dalla sua distribuzione.
