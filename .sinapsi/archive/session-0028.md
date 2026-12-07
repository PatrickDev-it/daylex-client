# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (155 lines, ~4627 tokens) to archive/session-0027.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0027.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-01T12:00 -->
## 2026-12-01T12:00 — Inkling 2 Mini candidato insegnante al posto del Qwen 27B: scaricato e verificato (ragionamento a 0, chiamate agli strumenti lette); coda 21 misura gli scrittori verticalizzati sul dev e poi i due insegnanti a confronto

Obiettivo: l'utente chiede Inkling 2 Mini (27B) come insegnante al posto del Qwen 27B (bench di mercato migliori; un insegnante Qwen favorisce il 9B Qwen). Scelta dell'utente: misurare poi decidere; spazio liberato con il suo OK.
Fatto:
- Code 19/20/17 fermate al confine (queue19.stop) prima della lettura delle revisioni da parte del Qwen 27B. Il 9B scrittore ha finito: 424 passi, 0 OOM, val_loss 0,6063 → 0,1972 (lora-9b/adapter.gguf). Gemma scrittore era già pronto (val_loss 1,0765 → 0,2269).
- Cancellati con OK esplicito: i tre Qwen3.8-27B di experiments/qseries-20261105 (IQ4_XS, Q4_K_M, Q5_K_M, riscaricabili da src/reports/docs/diagnosi-calibrato-2026-11-05/download-manifest.json) e models/Qwen3-1.7B-Q8_0, Qwen3-8B-Q4_K_M, Qwen3.5-4B-Q8_0. Nessun processo né script li usava. Spazio libero: 71 → 128 GB, 117 dopo Inkling.
- Inkling-2-Mini-UD-IQ3_XXS.gguf (unsloth rev 8078d149, sha256 fd9cceda… verificato) in models/candidates.
- smoke_inkling.sh, solo CPU (--device none --no-op-offload), con --chat-template-kwargs {"reasoning_effort":"none"}: il template scrive "Thinking effort level: 0"; una chiamata a strumento torna come tool_calls (74 token); italiano pulito. A livello 0 ragiona ancora brevemente (130-566 caratteri). Contesto completo solo su 4 dei 24 layer, finestra di 1024 sugli altri: la cache a 65536 token sta sotto 1 GB.
- queue_lib.sh bench: LLM_CTX e LLM_PAR, default 131072/4. queue21.sh (07ea6409), unità daylex-vert-queue21 avviata alle 11:50 UTC:
  1. misure dev v-gemma-lean, v-9b-lean, v-9b-full, con le stesse righe di queue19 (che le salterà);
  2. ti-lean-train: Inkling insegnante su trainhard-train alle condizioni di t27-lean-train (snello, cloud, 65536/2, --sft), campionamento dei produttori temperature=1.0,top_p=1.0,top_k=50;
  3. teachers/compare.txt: pairs.py contro t27-lean-train (483/512) più mine.py su un solo passaggio di ciascuno.
- Il cron orario è ora c8e841d7 (al posto di 8b7ce7ac) e segue anche la coda 21.
Verifica: sha256sum -c OK; output della prova di fumo sopra; queue21 attiva, v-gemma-lean a 23/256 dopo 9 min.
Aperto: decidere l'insegnante sui numeri di compare.txt; se vince Inkling, rigenerare i dati dello scrittore e le letture del revisore e riaddestrare.

<!-- sinapsi:entry 2026-12-01T16:09 -->
## 2026-12-01T16:09 — Insegnante Inkling misurabile: patch al parser Inkling di llama.cpp (con ragionamento spento nessun blocco di pensiero e chiamate solo a strumenti offerti), run.sh registra sempre la fine misura; dev: 9B vert. 247/256, Gemma vert. 231

Obiettivo: misurare Inkling 2 Mini come insegnante alla pari del Qwen 27B, sugli stessi 512 casi.

Risultati dev (256 casi, scrittori addestrati sui dati di Qwen):
- v-9b-lean 247: contro r30-9b-lean 211, 41 a 5, p<0,0001; contro r30-9b (server completo) 243, 13 a 9, p=0,52; contro v-gemma-lean 24 a 8, p=0,007.
- v-9b-full 248.
- v-gemma-lean 231: contro r30-9b-lean 35 a 15, p=0,007; contro r30-9b 11 a 23, p=0,058.
- Famiglie su 32 casi (9B base snello, completo, Gemma vert., 9B vert.):
  - appunti 23, 22, 31, 28;
  - appunto_nuovo 15, 31, 19, 32;
  - composta 28, 32, 28, 32;
  - articolo 19, 31, 29, 30.
  Le famiglie non hanno storia di chat, quindi la parte "chat lunga" della critica 3 non è misurata.

Tre guasti trovati e corretti:
1. Inkling ragiona anche a reasoning_effort 0. Il parser upstream (common/parsers/inkling.cpp, dd53f70d0 = master) ignora enable_thinking. Le risposte strutturate da 256 token finivano senza JSON (ti-lean-train.effort0: 8 superati su ~155). `--reasoning-budget 0` non basta: ciclo di blocchi vuoti e chiamate perse.
2. inkling_no_thinking.py, 7 modifiche su llama-new. Con enable_thinking false:
   - nessun blocco di pensiero;
   - grammatica completa dal primo token;
   - una chiamata nomina solo strumenti offerti.
   Prima il nome libero si prendeva un intero blocco di pensiero: ti-lean-train.grammar1 a 1/6, ogni risposta finale a 4096 token vuota.
   Copia originale in inkling.cpp.upstream-dd53f70d0. Con il ragionamento acceso la grammatica è identica a upstream.
3. run.sh non scriveva "elapsed" quando bench.py usciva con 1 (un caso o un eval fallito), quindi queue21 ha rimisurato v-gemma-lean per 4 minuti.
   - results.jsonl e run_evals.log sono intatti;
   - undo_rerun.py ha spostato le righe aggiunte in v-gemma-lean/rerun-0112.removed/ e scritto l'elapsed delle tre misure;
   - run.sh (d3f189ae) ora scrive sempre "elapsed Ns status RC" ed esce con lo stato di bench.py.

Verifiche:
- smoke_inkling.sh: 3/3 chiamate giuste, 3/3 JSON in ~35 token, testo pulito, 0 caratteri di ragionamento.
- probe_reply.sh: risposta dopo uno strumento con none e auto in ~30 token.
- ti-lean-train rilanciato alle 16:10 UTC: 20/23 contro Qwen 21/23, nessuna risposta tagliata.

Aperto: fine di ti-lean-train (~20:00 UTC), poi teachers/compare.txt e la decisione sull'insegnante.

<!-- sinapsi:entry 2026-12-01T17:40 -->
## 2026-12-01T17:40 — Controllo delle fonti: una frase che non cita norme fuori dalle virgolette non attribuisce loro nessuna norma (Inkling rifiutato 58 volte con documenti giusti); coda 22 rimisura i due insegnanti su src31

Obiettivo: capire perché Inkling 2 Mini, come insegnante, perde contro il Qwen 27B sugli appunti (critica 1).

Lettura dei dati, ti-lean-train a 298/512:
- Inkling 268, Qwen 283 sugli stessi casi; casi vinti solo da uno dei due 6 contro 21 (p≈0,006).
- Appunti esistenti 16 contro 26 su 37; appunti nuovi 30 contro 37; estrazione 37 contro 35; le altre famiglie pari.
- In un caso bloccato il documento finale era giusto: appunti evidenziati e sottolineati, «(art. 1218 c.c.)» senza segni.
- La risposta in chat citava il riferimento del documento, «(art. 1218 c.c.)», o il blocco com'è ora. validate_claims la
  classificava LEGAL_AUTHORITY e confrontava la citazione con il testo dell'art. 1218 ("citazione testuale non trovata
  nella norma indicata"). Il modello riprovava finché la corsa restava bloccata.
- Rifiuti di questo tipo: Inkling 58, Qwen 3, scrittori sul dev 0.

Correzione in casefile/provenance.py (worktree vert, non committata):
- nuova `_cites_norm`: le citazioni della libreria; senza libreria, le parole della legge;
- nel ramo LEGAL_AUTHORITY, se la frase non cita norme fuori dalle virgolette, le parti citate che il documento aperto
  contiene sono parole del documento;
- una frase come "L'art. 13 stabilisce «…»" resta verificata.

Verifiche:
- test_the_open_documents_words_quoted_by_a_sentence_citing_no_norm_are_not_a_quote_of_it: provato sull'host con
  provenance_ab.sh (cartella /tmp sua, rimossa). Sul file di HEAD/src30 fallisce come nella corsa; con la correzione il
  file passa 18/18.
- `python check.py --host trainer`: exit 0, server 1764 passati e 1 saltato, moduli, ruff, gen_dart e tripwire puliti.

Code:
- queue_lib.sh: hold_source QUEUE [SOURCE], di default src30.
- queue22 attiva: aspetta la fine di queue21, costruisce src31 (src30 più provenance.py, sha256 ebcb9d7f… verificato),
  misura ti-lean-train31 e t27-lean-train31 nelle stesse condizioni e scrive teachers/compare31.txt.
- Cron di sessione 6809ad8a (sostituisce c8e841d7): controlla anche la coda 22.

Aperto: compare31; commit della correzione quando l'utente lo chiede; un caso non coperto (vedi handoff).

<!-- sinapsi:entry 2026-12-01T21:36 -->
## 2026-12-01T21:36 — Controllo delle fonti, seconda correzione: riferimenti del documento nominati o citati, citazione del documento come la run l'ha lasciato, citazione che è solo un riferimento; coda 23 rimisura i due insegnanti su src32

Obiettivo: togliere i falsi rifiuti del controllo delle fonti che restavano dopo src31, prima di scegliere l'insegnante.
Durante il controllo orario delle 21 UTC, il rifiuto più frequente era "doc. N non presente tra gli allegati producibili".
Colpiva le risposte che nominano i riferimenti del documento aperto ("i riferimenti (art. 1218 c.c., doc. 4) restano
senza segni"): Inkling 90 volte su src31, il Qwen 19, il 9B scrittore 9 sul dev.
Modifiche (worktree vert, non committate):
- provenance.py:
  - `_NAMES_REFERENCES` e `kept_docs`: un doc. N che il documento aperto scrive non è citato come allegato quando la
    frase lo nomina come riferimento o lo mette tra virgolette.
  - `names` vale anche per il ramo LEGAL_AUTHORITY.
  - `_only_cites`: una citazione tra virgolette che è solo un riferimento, «(art. 1218 c.c.)», nomina la norma e non ne
    riporta le parole.
  - nuovo parametro `left`: le citazioni non attribuite si cercano anche nel documento come la run l'ha lasciato.
- source_review.py passa `left` = text_of(checks.apply(plan.document, state.calls)), la stessa ricostruzione che
  usano hooks e pair.
- 4 test nuovi in test_provenance.py.
Verifica:
- A/B sull'host in /tmp propria: i test nuovi falliscono sulla versione precedente (2 failed, 19 passed) e passano con
  la correzione (21 passed).
- Replay dei 196 rifiuti reali:
  - con la regola dei riferimenti nominati 158 diventano accettati; li ho letti tutti, sono menzioni o citazioni del
    documento;
  - `_only_cites` cambia esattamente 1 caso (privacy-appunti-1);
  - `left` non si può rigiocare senza le chiamate: è coperto dal test sul caso reale bancario-articolo-2.
- I 37 rifiuti rimasti sono quasi tutti cascate (risposte di riparazione che parlano del primo falso rifiuto) oppure
  rifiuti legittimi: un fatto del documento riaffermato con (doc. 4), una data calcolata.
- `python check.py --host trainer`: exit 0, 1767 passed, 1 skipped, nessuna cartella lasciata.
Code:
- fix32/ (provenance ba2784fd…, source_review d8dab4c7…) e queue23.sh (9165e459…) installati con mv atomico.
- Unità daylex-vert-queue23 avviata: aspetta la fine di queue22, poi costruisce src32 controllando gli sha.
- Il cron orario è ora 7452b70f e include la coda 23.
Aperto: compare31 (~00:45 UTC) e poi compare32, che è il confronto su cui scegliere l'insegnante.
Nota: la riga aggiunta a lessons supera la larghezza di riga (avviso, non rifiuto); lasciata com'è perché il file si
aggiunge e non si riscrive.

<!-- sinapsi:entry 2026-12-02T06:47 -->
## 2026-12-02T06:47 — Insegnanti alla pari su src32: Inkling 478, Qwen 476 su 512 (+31 −29, p=0,90); complementari sulle famiglie, insieme coprono 507 casi; scelta e test incrociati all'utente

Obiettivo: chiudere il confronto tra gli insegnanti su un server senza i falsi rifiuti del controllo delle fonti.
Coda 22 (src31, prima correzione), finita alle 00:31 UTC:
- Qwen 475, Inkling 463, +40 −28, p=0,18. Su src30 il distacco era 26 casi (p=0,0013), qui scende a 12.
- Rifiuti "doc. N non presente" nei prompt: Inkling 170, Qwen 25.
Coda 23 (src32 = src31 + fix32, cioè provenance.py ba2784fd e source_review.py d8dab4c7), dalle 00:31 alle 06:31 UTC:
- Inkling 478/512, Qwen 476/512, +31 −29, p=0,8974: pareggio.
- Rifiuti doc. N: 5 per ciascuno. Restano tre affermazioni: due legittime, che riaffermano un fatto citando (doc. 4),
  e un falso rifiuto isolato ("l'art. 1218 c.c. e il doc. 4 restano senza formattazione").
- Famiglie su 64 (Inkling / Qwen): appunti 57/48, appunto_nuovo 54/62, articolo 62/64, chat_lunga 64/64.
- Casi non completati di Inkling: da 20 (src31) a 2.
- Durata p50: Inkling 47 s, Qwen 68 s.
- mine.py: Inkling 2294 esempi (416 casi puliti), Qwen 1585 (364).
- Almeno un insegnante passa 507 casi su 512.
Verifica: righe di queue23.out, teachers/compare32.txt, famiglie da results.jsonl con lo script families.py dello
scratchpad.
Dopo la coda: nessun processo nostro rimasto (l'unico llama-server è quello di produzione in /opt/daylex),
src32 è tornato al suo posto, 116 GB liberi.
Aperto: la scelta dell'insegnante (proposta: dati di entrambi, per caso) e l'OK dell'utente sui test incrociati,
che sbloccano le code 19, 20 e 17.
