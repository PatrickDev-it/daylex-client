# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

**Module shelf (2026-12-10).** La libreria Windows è in `C:\@modules`. La repo principale usa tre junction e il worktree `hybrid-reply` ne usa quattro.

## Stato (12-12, ora italiana)
- PRODUZIONE, accesa dalle 19:31, invariata: server fbc05ef481af (Daylex e774b99), agent_providers 0.6.0, client
  v0.1.0-b5201 (daylex-client main f19fb2c).
- master = 235b182 = rfc/116 costruita e misurata, NON rilasciata e non ancora spinta su origin. Il rilascio aspetta
  l'OK esplicito dell'owner.
- Albero controllato cd7371e18fd2: server 1921 passati, 19 saltati, moduli 392.
- AGENTS.md ha modifiche non committate dell'owner: lasciarle.
- Ritorno del codice in produzione: /opt/daylex/api-backups/daylex_server.20261212T183124Z (ebb085f5905a, rfc/114),
  daylex_server.20261210T113420Z (b6a72c9c2066), oppure lo snapshot `dicembre-rilascio`.
- Shelf: agent_providers 0.6.0, page_ocr 0.6.1, doc_extract 0.11.1; bounded_planner 0.5.1 solo sullo shelf.
- rfc/113, 114 e 115 archiviate (archive/rfc-0016); rfc/116 viva, da archiviare dopo il rilascio.

## rfc/116 come funziona (agent/scheduler.py)
- Il server sceglie lo slot di OGNI generazione del 9B e manda sempre `id_slot`. llama-server (`--parallel 4
  --no-kv-unified`) decodifica in un passo solo slot con numeri consecutivi: 61 tok/s da sola, 58 in due vicine,
  29 in due lontane, 51 in quattro in fila.
- `Scheduler._place(key, intake, processing)`: tra gli slot liberi, in ordine: meno file con chi genera; lo slot
  che tiene il prompt della conversazione (`_wrote`); non la casa di un'altra conversazione che ha scritto negli
  ultimi `HOME_S` = 300 s; vicino a quelle case; lasciato da più tempo (`_idle`: slot libero → quando).
- Chi genera = slot piazzati qui + quelli che `/slots` dice occupati (`LlmClient.processing()`, un altro cliente
  del server: un banco, una sonda). Se `/slots` non risponde, solo i primi.
- `Scheduler._set_aside` → `LlmClient.set_aside(slot)`: quando una conversazione lascia lo slot che tiene il suo
  prompt, una richiesta da un token lì lo manda nella cache RAM (`--cache-ram 8192`) e la generazione lo ritrova nel
  nuovo slot in 0,65 s invece di rileggerlo (13 000 token = 5,3 s).
- `key` = `runstate.place(session, lane)`: le corsie di `leggi_insieme` («s1», «s1#1») sono conversazioni come le
  altre. Senza chiave (query, schede, controlli) la generazione va accanto alle case, non sopra.
- INTAKE_SLOT (ultimo slot al filtro) e INTAKE_PREFIX (la corsa nello slot del filtro) valgono come prima; in
  produzione sono off. Il log delle corse ha `calls[].slot`.
- Fatti di llama-server (build in produzione, commit 15fcfc7, sorgente in /opt/daylex/src/llama.cpp-15fcfc7357f8):
  uno slot a cui arriva un prompt diverso salva il proprio in RAM; gli slot fermi vengono salvati solo quando parte
  un altro compito (`--cache-idle-slots`); la cache tiene circa 330 000 token.

## Il resto di rfc/115
- Claude chiama leggi / scrivi_documento / modifica_documento con `ricetta` e `obiettivo`; `agent/recipes.py` ha le
  34 ricette, `Brief.of` valida e `Brief.render` scrive lo scheletro del compito.
- `leggi_insieme`: 2 o 3 letture indipendenti (`MAX_TOGETHER`), lanciate insieme dal conduttore (`_work`,
  `scheduler.merged`). Solo letture.
- Conti: `legal/terms.py` scrive il giorno in cui un termine scade; `terms.counted_ends` e
  `provenance.validate_claims` rifiutano un termine contato male in qualunque frase.

## Il banco (evals/task_bench.py)
- 17 turni sintetici, Claude e 9B veri, solo sul trainer, un albero alla volta; `--users N` = N turni insieme.
- Usa il llama-server di produzione: lanciarlo solo senza utenti (`/slots`, unità `daylex-planner@`).
- Script nello scratchpad della sessione, non nel repo: bench_drive.py `<label> "" serial <utenti> "<ordine>"`,
  users.py (velocità per chiamata), overlap.py (linea del tempo e chi stava accanto), probe_drive.py + probe.py.
- Ultimi numeri: due utenti 202-218 s e 49-52 tok/s (base 264-269 s, 38); un utente 349,7 s, 57,9 tok/s.
- I casi falliti cambiano a ogni giro (15-17 su 17 in entrambi gli alberi): sono sviste del 9B.

## Client e streaming
- `ConversationPresentation.arrange`: dentro un turno ordine createdAt, flow → sources → activity; fonti nascoste
  finché progress.running. `TurnProgress`: una riga per passo. `LiveDraft.reset` sostituisce il testo.
- Catena: modulo `converse(on_text=)` → planner_worker `{"text"}` → conductor `_converse` → evento `text`.
- PLANNER_PROVIDER=claude: app.py → agent/conductor.py → worker planner. `piano` è il primo strumento; i risultati
  tornano come variabili {RISPOSTA_n}/{NOTA_n}/{DOMANDA_n}/{VERIFICA_n}.

## Manutenzione
- ATTIVA, 2 esenzioni: THE CEO (u_c4c88718…) e The CTO (u_70394e7b…). Chiuderla solo con OK esplicito.

## Fragile / da sapere
- `BEFORE_SWITCH` (test_short_analysis.py, test_norms_card_lines.py) fissa l'impronta del prompt d'analisi.
- Un conto scritto dal server è letto dal 9B come un fatto: non calcolarne uno che la richiesta non chiede.
- Un test di concorrenza non dipende da chi arriva primo (controfigura `Routed`, test_conductor.py).
- `check.snapshot` su Windows non porta il bit eseguibile: confrontare con `git diff --raw <albero> <albero>`.
- Lo strumento Bash rompe gli heredoc con backslash: script con Write/Edit. git da src/server su `.sinapsi` è
  bloccato: fare `cd` alla radice.
- rollout-api.sh cambia solo daylex_server; se cambia pyproject.toml, `uv pip install --no-deps /opt/daylex/api`.
- daylex-ocr e daylex-ocr-model si fermano e ripartono con daylex-api. API_PORT 8787 (deploy/common.env).
- Le ultime tre righe di `lessons` sono in italiano e lunghe: il file è in inglese a 120 colonne.

## Deploy del server (procedura)
1. `git archive --format=tar.gz HEAD:src/server` con SHA256SUMS, in una /tmp propria sull'host.
2. Con activeRuns 0: `sudo -n bash /opt/daylex/src/server/deploy/rollout-api.sh <tar.gz>` (torna indietro da solo).
3. `conductor.probe("/run/daylex-planner.sock")` dal venv dell'API; `python scripts/release_check.py --host trainer
   --hold released` da src/server. 4. Rimuovere la /tmp.
- Release del client: release-notes.md, `git commit-tree HEAD:src/client -p <main>`, PR, fast-forward di main.

## Aperto, in ordine
- Rilasciare rfc/116 (solo server, nessun modulo, nessun client): serve l'OK. Poi push, archiviare rfc/116 e
  provare nell'app con due account insieme.
- Una lettura ferma gli altri: mentre uno slot legge un prompt gli altri scrivono 2,1 token/s (`--batch-size 2048`;
  21 000 token = 8,4 s di fermo). Nessun piazzamento lo evita: è una modifica al servizio llama-server, da misurare a
  parte e solo con OK.
- Una generazione non si sposta dopo l'avvio: se finisce quella in mezzo a tre, le altre due restano lontane.
- Prova nell'app reale del server di rfc/115 (due o tre domande distinte, una verifica di termini, una diffida).
- Tempo di un turno: resta nei giri di Claude e nella lunghezza di ciò che il 9B scrive.
- Sviste del 9B che i controlli non vedono: riassunto scritto come `{"summary": …}`, totale sbagliato, pagina
  sbagliata in una citazione, norma dell'atto lasciata fuori, termini fissati dalle norme (art. 644 c.p.c.).
- Il controllo di copia rifiuta la prima `leggi_insieme` quando l'avvocato fa domande brevi: un giro in più.
- Ripetizione a coppia; cifratura dei valori nell'app. Libreria da rigenerare entro l'08-01-2027. Audit visivo del
  client (in pausa). ULTIMO PASSO: rifare il fine-tuning del 9B con gli strumenti in italiano.

## PRODUZIONE (trainer)
- 9B + LoRA, 4 × 65536 q4_0, OCR B sulla GPU. Libreria e indice 41df681d.
- api e llm sono disabled al boot: dopo un riavvio serve `daylex on`. Snapshot in /srv/daylex/snapshots/.

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*, experiments/* (sola
  lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit, i job GPU di chatstory.

## Vincoli
- Mai leggere /etc/daylex/*.env. Solo dati sintetici. Niente notifiche push. Solo metriche delle corse.
- GPU solo via systemd-run --nice=19, ogni corsa in una sua /tmp. Niente apt o /etc senza OK.
- Test solo sul trainer; Flutter in locale a BelowNormal. Commit per percorso; deploy e servizi solo con OK.
- All'utente in italiano, in breve, con gli orari in ora italiana (UTC+1).
