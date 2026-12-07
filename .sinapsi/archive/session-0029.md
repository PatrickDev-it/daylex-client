# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (152 lines, ~4276 tokens) to archive/session-0028.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0028.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-02T11:44 -->
## 2026-12-02T11:44 — Insegnanti per architettura: Inkling è un MoE ad anello misurato a 2-3 bit con cache KV q4_0 e senza ragionamento; scaricato UD-Q8_K_XL, esperti in RAM troppo lenti nel prefill senza la GPU intera; serve l'OK a fermare daylex-llm

Obiettivo: rispondere all'utente, che chiede se ogni modello è stato usato al massimo secondo la sua architettura (Inkling è
un transformer ad anello con pochi parametri attivi, il Qwen 27B è denso).
Fatti letti dai GGUF (gguf-py di llama-new):
- Inkling 2 Mini, arch inkling2_loop:
  - 24 blocchi; i blocchi 6-17 sono ripetuti 3 volte (loop.count 3, varying false);
  - MoE con 128 esperti, 8 attivi (128x1.8B); 26 miliardi di parametri, di cui gli esperti 10,3 GB su 11,65;
  - finestra scorrevole di 1024 su 20 strati, attenzione globale su 4.
  - Nel file UD-IQ3_XXS misurato, il gate_up degli esperti è IQ2_XXS/IQ2_S/IQ2_XS/IQ3_XXS (2-3 bit), anche negli
    strati ad anello che si applicano 3 volte.
- Qwen3.8-27B, arch qwen35: denso, ibrido (DeltaNet, attenzione piena 1 strato su 4), testa MTP, IQ3_XXS 10,9 GB.
- llm.sh serve ogni modello con KV q4_0 (l'impostazione di produzione del 9B), --n-gpu-layers 999, 4 thread.
- Hardware: RTX 5060 Ti 16 GB, 121 GB di RAM, 24 core.
Fatto in questa patch:
- Scaricato Inkling-2-Mini-UD-Q8_K_XL.gguf (stessa revisione 8078d149, sha 2da51788 verificato) in models/candidates.
  Restano 95 GB liberi.
- speed_inkling.sh (in $V): misura VRAM e velocità con la cache f16. Con tutti gli esperti in RAM e senza op offload:
  5,2 GB di VRAM, generazione 14,6 tok/s, prompt solo 54 tok/s, troppo lento per i prompt lunghi del bench. Con
  l'op offload serve un buffer di 6,8 GB: OOM accanto al 9B di produzione.
- La prova con la GPU intera fermava daylex-llm: è stata bloccata dal classificatore dei permessi, serve l'OK
  dell'utente.
- queue_lib.sh (df154844): bench accetta LLM_CACHE (default q4_0, invariato).
- daylex-llm è tornato sulla GPU alle 06:39 (5,6 GB): ogni nuova coda, comprese la 19, la 20 e la 17, va in OOM
  finché è attivo.
Proposta all'utente (queue24, su src32, McNemar contro la corsa src32 dello stesso modello):
- Inkling con cache KV f16;
- Inkling a precisione più alta, con gli esperti degli strati ad anello sulla GPU e gli altri in RAM;
- Qwen con cache KV q8_0;
- il 9B di produzione con cache q8_0 sui casi di chat lunga (ipotesi per la critica 3);
- il ragionamento acceso per gli insegnanti solo dopo una RFC sui budget di token.
La scelta dell'insegnante va rimandata a queste misure.

<!-- sinapsi:entry 2026-12-02T12:33 -->
## 2026-12-02T12:33 — Dossier dei modelli secondo la documentazione ufficiale (src/reports/docs/modelli-2026-12-02): 13 schede, note di ricerca, scarti trasversali di Daylex, ruoli dell'utente in rfc/050 e queue24 rivista

Obiettivo (utente, 02-12): un dataset documentale dell'architettura di ogni modello e di come lo sviluppatore dice di
usarlo, perché un modello rende come dichiarato solo se usato così; poi adattare l'hardware; ruoli: Claude Opus
orchestratore su soli metadati, in locale uno scrittore veloce e un revisore più grande (attacco e difesa).
Fatto (worktree vert, non committato):
- src/reports/docs/modelli-2026-12-02/: README (metodo, ruoli, hardware, tabella, 8 scarti trasversali, regole, coppie,
  queue24 rivista) e 13 schede italiane con intestazione YAML uguale per tutte: Inkling 2 Mini, Gemma 4 12B/26B-A4B/E2B,
  Gemma 3 270M, Qwen3.5-9B, Qwen3.8-27B, Qwen3.6-35B-A3B, Spark-X2.5-4B, gpt-oss-20b, Nemotron Bolt E4B, LFM2.5-24B-A2B,
  Ornith-1.0-9B. ricerca/: le 13 note inglesi con fonti (prima ufficiali, terzi marcati, "NOT FOUND" mai dedotto),
  ripulite dai percorsi locali.
- rfc/050: addendum 02-12 con i ruoli dell'utente; addendum 20-11 compresso (rfc resta 4773 token, sopra il target
  4000 come già prima: 4484). lessons: due righe (misure con la configurazione del 9B; scelta dei ruoli).
Fatti chiave: Inkling ha esperti NVFP4/MXFP8 nativi (UD-Q8_K_XL = precisione nativa esatta) ed è pari al Qwen 27B
nella tabella dello sviluppatore (indice 20,1), migliore sul contesto lungo, peggiore su conoscenza e allucinazioni;
sui 16 GB solo Inkling ha la forma giusta (MoE), il 27B denso entra solo a ~3 bit. Scarti: KV q4_0 per tutti,
ragionamento spento, campionamento imposto dal server (0,3 strutturate, 0 revisione/voce/intake/audit/piano),
template Unsloth, file non QAT, LoRA su nf4, top_k 50 di Inkling inventato.
Verifica: intestazioni GGUF lette sull'host; nvidia-smi (PCIe gen max 3, larghezza 8) e dmidecode (4 × DDR4-3200);
script locale sui link del dossier: "links ok", nessun CR; queue23.sh e models-screen-*.txt per le configurazioni usate.
Aperto: i file del vaglio 27-11 non sono più sull'host (punteggi non ripresi); queue24 da scrivere e avviare con
daylex-llm fermo (OK dell'utente dato per le misure); RFC per campionamento ufficiale e ragionamento con budget.

<!-- sinapsi:entry 2026-12-02T12:52 -->
## 2026-12-02T12:52 — Inkling nativo misurato sulla GPU intera: esperti ad anello sulla GPU, op offload a ub 2048, 14,46 GB al picco, 597 tok/s di prompt e 24,6 di generazione; queue24 partita su src32

Obiettivo: queue24 passo 1 (velocità e memoria con la GPU intera, daylex-llm fermo con l'OK dell'utente) e avvio dei passi 2-5.
Sonde (probe24, 24b, 24c in $V, ciascuna ferma daylex-llm e lo riavvia con un trap; tutte finite con daylex-llm active):
- Pesi letti dal GGUF Q8_K_XL: esperti 0,53 GiB per strato su 0-19 (NVFP4), 1,9 GiB su 20-23 (BF16), resto 3,0 GiB.
- Q8, esperti 6-17 sulla GPU, 0-5 e 18-23 in RAM: senza op offload 11,8 GB, 189 tok/s prompt, 24,7 gen; ub 2048 senza
  offload 184 (nessun guadagno); con op offload ub 512 13,2 GB, 234; con op offload ub 2048 14,46 GB al picco, 597 e 24,6.
- ub 4096 con op offload: CUDA out of memory a metà richiesta (il pool cresce copiando gli esperti in RAM).
- Strati 0-17 sulla GPU senza offload: 15,13 GB, 330 e 29,1. Strati 4-17 con offload ub 2048: 15,55 GB, 631 e 25,6.
- IQ3_XXS tutto sulla GPU con cache f16: 13,9 GB, 1396 e 59,8. Testo coerente in ogni disposizione (niente NaN).
Scelta: anello sulla GPU, op offload, ub 2048 (1,85 GB liberi al picco, prompt lunghi ben sotto i 300 s di STREAM_READ_TIMEOUT_S).
Cambi sul trainer (tutti .new + mv):
- speed_inkling.sh: campionamento ufficiale (top_k 0, min_p 0), commento KV corretto, picco VRAM campionato durante la richiesta.
- queue_lib.sh (f69d6191): hold_gpu ferma daylex-llm e aspetta gpu_free; restore lo riavvia se GPU_HELD.
- queue24.sh: ti-f16-train32, ti8-f16-train32, t27-q8kv-train32, v-9b-lean32, v-9b-f16-32, poi teachers/compare24.txt.
  Avviata 12:50:06 UTC come daylex-vert-queue24 su src32; primo passo in corso (13,9 GB).
Il presence 1,5 dei Qwen non è una chiave di kit/config.SAMPLING_RANGES: spostato al punto 8 (RFC sul campionamento).
Dossier aggiornato: scheda di Inkling con tabella delle misure e disposizione scelta; README punti 1-5 e coppie.
Verificato che trainhard-dev ha 32 casi chat_lunga (critica 3 coperta dal passo del 9B).
Cron orario sostituito: da7589da (code 24, 21, 19, 20, 17; segue timeout e OOM delle corse).
Aperto: esito di queue24 (diverse ore); Qwen 27B Q4 diviso non misurato (serve pulizia); Gemma QAT da scaricare.

<!-- sinapsi:entry 2026-12-02T23:56 -->
## 2026-12-02T23:56 — Inkling: cache f16 490/512 (+29 −17 su q4_0, p=0,10), precisione nativa 484 (p=0,39, 2,4× più lenta); Gemma 4 26B-A4B QAT scaricato e queue25 in attesa dietro queue24 (Gemma da solo e coppia 9B + Gemma)

Obiettivo: seguire queue24 e, su OK dell'utente (02-12 notte), occupare la GPU fino alle 20 italiane del 03-12.
Risultati queue24 su trainhard-train (512, src32):
- ti-f16-train32 (Inkling 3 bit, KV f16): 490 contro 478 di q4_0, +29 −17, p=0,10; appunti 63/57, articolo 64/62,
  chat_lunga 64/64; nessuna corsa bloccata, nessun OOM; p50 55 s contro 47.
- ti8-f16-train32 (UD-Q8_K_XL nativo, anello sulla GPU, op offload ub 2048): 484, contro f16 a 3 bit +14 −20 p=0,39;
  meglio su appunto_nuovo (59/55), peggio su estrazione (56/60) e distrattori (55/59); p50 131 s; 7,2 h; 2 bloccate.
- Verificato che le liste di bias del 3 bit e dell'8 bit sono identiche (stessi banned/english/kept): una sola variabile.
- In corso t27-q8kv-train32 (dalle 23:01 UTC), poi v-9b-lean32 e v-9b-f16-32 sul dev, poi compare24.
Nuovo sul trainer (tutti .new + mv):
- fetch_gemma26.sh: google/gemma-4-26B-A4B-it-qat-q4_0-gguf@d1c082be, sha256 3eca3b8f verificato, 13,44 GiB
  (esperti 0,399 GiB per strato su 30, resto 1,47 GiB); candidates/gemma-4-26B-A4B-it-qat-q4_0.gguf; 81 GB liberi.
- speed.sh generico (GGUF ALIAS LABEL; CTX, PAR, CACHE, SAMPLING, PORT dall'ambiente; riga con il picco della scheda);
  speed_inkling.sh ora lo chiama. Provato sulla CPU con gemma-3-270m (--device none), queue24 intatta.
- probe25.sh: il minimo di strati di esperti di Gemma in RAM con il picco della scheda sotto 14 900 MiB, da solo e
  accanto al 9B con adapter (65536/2, f16) → layout25.solo, layout25.pair.
- queue25.sh (daylex-vert-queue25, attiva e in attesa di "queue24 ended"): probe25, g26-f16-train32 (Gemma da solo sui
  512, --sft), v-9b-g26-32 (9B scrive, Gemma rivede) e v-9b-99-32 (controllo) sul dev a 65536/2 f16, compare25.
Verifica: bash -n su tutti; speed.sh eseguito; queue25 active, nessun file di stop o layout vecchio.
Il cron orario è stato rifatto senza notifiche push (l'utente non le aveva chieste): 5ce55273, muore con la sessione.
Aperto: risultati di queue24 e queue25; RFC sul campionamento ufficiale e sul ragionamento con budget.

<!-- sinapsi:entry 2026-12-03T18:43 -->
## 2026-12-03T18:43 — queue24 e queue25 lette: Gemma 26B-A4B 405/512 da solo e nessun aiuto come revisore del 9B (228 contro 232, p=0,50); dalle 06:56 UTC l'orchestratore cloud non compone più il resoconto e invalida il controllo 9B + 9B

Obiettivo: leggere lo stato di queue24 e queue25 al ritorno dell'utente (03-12) e registrare i risultati nel dossier.
Entrambe le code sono finite (queue24 alle 03:52 UTC, queue25 alle 07:39). daylex-llm e daylex-api sono attivi, nessuna
unità daylex-vert-* resta, 81 GB liberi.
queue24 su src32:
- Qwen 27B con KV q8_0: 478 contro 476 (+27 −25, p=0,89).
- 9B verticalizzato con KV f16 sul dev: 243 contro 244 (p=1,0); run_evals 27 contro 24 (p=0,38).
- Inkling (già noto): cache f16 490, precisione nativa 484.
queue25, sonde di disposizione:
- Gemma da solo con gli ultimi 4 strati di esperti in RAM: 14,63 GB, prompt 2011 tok/s, generazione 89 tok/s.
- Accanto al 9B, con 22 strati in RAM: 14,68 GB, 609 e 43,6 tok/s.
queue25, qualità:
- Gemma da solo: 405/512, contro Inkling +15 −100 e contro il Qwen +21 −94. Molto più debole su estrazione (33/64),
  articolo (39) e appunti (47): le modifiche avvengono ma il testo chiesto manca; in 12 casi annuncia il piano e si
  ferma.
- La coppia 9B + Gemma revisore: sui 244 casi validi 228 contro 232 del 9B da solo (+8 −12, p=0,50). Gemma segnala 118
  osservazioni su 219 revisioni e il 9B ne accetta 108, quasi tutte false.
Diagnosi del controllo v-9b-99-32 a 0/256 e delle run_evals 0/30 della coppia:
- Dalle 06:56:28 UTC ogni run termina model_error al resoconto finale (receipts.py PlanningError, reportDelivered 0).
- worker.py trasforma ogni eccezione in "{}"; la causa più probabile è il limite d'uso del login Claude del
  proprietario. Il modello e la coppia non c'entrano: i 43 errori della coppia sono tutti dopo quell'ora.
- La sonda con una chiamata al login è stata negata dal classificatore della modalità automatica: non verificata.
Aggiornati nel worktree vert (non committati): il README del dossier (tabella delle coppie, piano 2-7) e le schede di
Inkling, Qwen 9B, Qwen 27B e Gemma 26B-A4B (misure di velocità e qualità). Una lezione aggiunta; cron orario
5ce55273 rimosso, perché le code sono finite.
Verifica: lettura di queue24.out, queue25.out e compare24/25, conteggi di results e runs.jsonl (outcome e
reportDelivered con orari), McNemar ricalcolato sui 244 casi validi.
Aperto: verificare il login dell'orchestratore; decidere se rifare il controllo; rendere visibili i fallimenti del
resoconto nel bench e nel worker.
