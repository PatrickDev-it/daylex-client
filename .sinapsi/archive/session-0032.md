# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (160 lines, ~4328 tokens) to archive/session-0031.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0031.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-08T12:30 -->
## 2026-12-08T12:30 — Punti 1-4 chiusi: page_ocr 0.5.0 (V4 + deform, 1083e6b), strisce respinte su tabelle reali e CPU, CPU rimisurata a 8 thread, resoconto ocr-livelli (b5c92a1); produzione sospesa fino al rilascio

Goal: complete rfc/067's points 1-4 one at a time (the user's standing request), then the conclusions on the production server.

Point 1, rfc/068 §3 (strips):
- Measured on the 84 real table pages of hard1 (probe_g real, GPU), 3 strips against the whole read:
  - exact keys 3331 → 3270;
  - keys missing on pages said read 2 → 45;
  - pages better 9, worse 23;
  - time 7.5 → 21.3 s a page.
- Short dense tables are read whole (1021/1024).
- On CPU with 8 threads, strips take 137-145 s for the 64x8 and 60x10.
- Read whole on CPU, the five dense tables match the GPU: 80-100 s, never failed, every cut table uncertain. The 70x8 read 131/560 against 495; greedy decoding diverges, and the signal still holds.
- §3 rejected:
  - it loses data silently;
  - there is no deterministic verifier;
  - whole read plus strips, about 225 s, is over PAGE_TIMEOUT_S 180.

Measurement bug:
- The queue exported OMP_THREAD_LIMIT=1 and the test llama-server inherited it, so it ran on 1 thread of 8.
- That gave the "failed at 188 s on CPU" claim in rfc/067 and rfc/068.
- with_minicpm.sh now uses `env -u OMP_THREAD_LIMIT`. Production's unit was not affected.

Point 3, rfc/070:
- Committed as 1083e6b: page_ocr 0.5.0 (layout_deform, refused with V3), the lock at 1.0.6 / 3.8.0 / 3.8.0, ocr.env with V4 + deform, the worker binding, and tests.
- Verified on the host: SDK 1.0.6 ensure_layout_model fetches V4 (sha 77ecec9d…) and 1.0.5 fetches V3 (98b9bac8…), so rollback is ocr.env plus the lock.
- The page_ocr README notes the form errors on hard1 (28 against 16).

Point 4: the report src/reports/docs/ocr-livelli-2026-12-08, committed as b5c92a1. It holds README, 25 scripts (strisce_sintesi.py new), environments, 24 result files and fingerprints.

Memory:
- rfc/067 ACCEPTED, with the step table and the CPU correction; rfc/068 §3 REJECTED; rfc/070 carries the hash.
- Two lessons: the inherited OMP limit, and strips losing rows.
- lessons prose-line warn on L64 and L76: entries from 28-11 and 01-12, not rewritten (append-only).

Verified: `python check.py --host trainer` exit 0, twice (the second after the README note):
- page_ocr 18, doc_extract 220, server 1788 passed and 19 skipped;
- ruff, gen_dart, tripwire 0.
- The committed scripts are LF with no control bytes.
- The host is empty: no probe unit, GPU at 2 MiB.

Open:
- the conclusions on production bugs and incapacities;
- the user's OK on the rfc/070 deviation and on the release (rfc/064), with the vertical 9B.

<!-- sinapsi:entry 2026-12-08T13:05 -->
## 2026-12-08T13:05 — uv e pnpm committati così come sono (11b57dc) e verificati sulla cache condivisa e sul trainer; check.py installa con uv (ce6cd61); corretto un test TIFF instabile (1302fd1)

Obiettivo: l'utente ha chiesto di committare la transizione uv/pnpm delle altre sessioni così com'è, dopo aver
verificato che tutto funzioni con la cache globale condivisa (DevCache\shared\uv, DevCache\shared\pnpm).

Verifiche fatte:
- **Windows.**
  - pnpm 10.26.2: install frozen dallo store condiviso, collegato con hardlink (`pnpm store status` intatto; l'offline
    ha riusato 4 pacchetti e scaricato 0).
  - uv 0.11.31: `uv sync --locked --extra test` con hardlink da DevCache\shared\uv (uv.toml cache-dir).
- **Trainer, uv 0.13.1 di host.env (sha verificato).**
  - I passi API di install.sh: 20/20 pin esatti, `uv pip check` pulito.
  - L'ambiente di uv.lock: 1789 passati, ruff pulito.
  - Node 22.13.0: 11/11 da un install pnpm frozen. Il test va lanciato con src/client/app/web e
    scripts/web-service-worker.js presenti.

Correzioni:
- **uv.lock era fermo a doc-extract 0.6.0.** `uv sync --locked` rifiutava. Rigenerato con `uv lock` (cambia solo
  quella riga). Il nuovo test in test_layers fallisce sul lock vecchio e passa sul nuovo (verificato).
- `*.egg-info/` aggiunto a .gitignore.
- **check.py ON_HOST ora installa con uv come install.sh:** uv da host.env con sha, requirements.lock con hash, poi i
  moduli sotto i pin, con UV_NO_CONFIG.
- **Test TIFF instabile.** Il primo check.py con uv ha fallito su
  test_every_page_of_a_fax_tiff_is_read_in_the_background_and_can_be_examined_again: al foglio 3 compariva
  «foglio 2».
  - Causa: il mock numerava per ordine d'arrivo, ma le pagine si leggono 2 alla volta (OCR_PARALLEL).
  - Riprodotto: HEAD fallisce 1/300 a host scarico e 93/300 con 0-20 ms di jitter; la versione corretta 0/600.
  - Il fascicolo è corretto: il render avviene sul thread chiamante e ogni lettura torna alla sua pagina.
  - Il mock ora prende il foglio dalla larghezza dell'immagine.
- `python check.py --host trainer` exit 0: moduli 220, server 1789 passati e 19 saltati, tripwire 0, host pulito.

Commit:
- 11b57dc: transizione così com'è, con uv.lock rigenerato.
- ce6cd61: check.py con uv, test di uv.lock, egg-info.
- 1302fd1: test TIFF.
- Fuori: AGENTS.md dell'utente e la memoria.

Aperto, da decidere con l'utente:
- uv.lock (sviluppo) e requirements.lock (produzione) divergono su 12 pin dei 20. Per esempio fastapi 0.165.2 contro
  0.141.1 e starlette 1.10.0 contro 1.7.0; starlette avvisa che httpx in TestClient è deprecato.
- Il gate resta sui pin di produzione (rfc/066 §Open).

<!-- sinapsi:entry 2026-12-08T14:04 -->
## 2026-12-08T14:04 — A6 e A3 corretti e committati (072624c, f49c464, d30b36b); deroga V4 approvata; rfc/074 OCR in GPU accanto al 9B proposta, misure in attesa della GPU

Obiettivo: con la configurazione approvata dall'utente (9B daylex-v1 sul server snello, pianificatore cloud,
MiniCPM-OCR con layout V4) correggere A6 e A3 area per area, poi l'OCR in GPU accanto al 9B.
A6 (rfc/072), commit 072624c (moduli) e f49c464 (server):
- agent_providers 0.2.0: Failure TRUNCATED e REFUSED; ogni formato legge il proprio motivo di stop; il figlio
  ClaudeCodeLogin scrive fatti JSON e il genitore li giudica come Remote.
- bounded_planner 0.3.0: PlanningError.reason (Cause: vocabulary, timeout, invalid, transport, o la ragione del
  trasporto).
- server: il worker risponde {"error": ragione} (StandardError=null, quindi niente journal); mirror la rialza;
  plannerFailure/reportFailure nelle metriche; LASTING non viene richiesto una seconda volta.
A3 (rfc/073), commit d30b36b:
- una scrittura MUTATING scaduta ha effect unknown; le chiamate seguenti del messaggio non partono (NOT_SENT);
  _settle rilegge e la risolve (applicata / non applicata e ripetibile una volta / ancora ignota);
- gate Kind.UNSETTLED; _again non ripristina; a fine run una scrittura non risolta dà partial;
- la correzione letterale scritta dal server riusa la rilettura di _settle.
- Il primo check ha trovato il caso reale «done con scrittura ignota»: corretto, non solo il test.
Verifica: python check.py --host trainer exit 0 (moduli 220, server 1809 passati e 19 saltati, ruff, gen_dart,
tripwire 0).
Memoria: rfc/072 e rfc/073 hanno le note di implementazione; rfc/070 registra la deroga approvata; rfc/074 è
proposta (OCR in GPU: memoria, pagine/min a parallel 1/2/4, contesa del 9B p95 ≤ 15%, fedeltà set4/hard1).
Aperto: GPU occupata dai job chatstory dell'utente (14,4 GB su 16), quindi le misure di rfc/074 attendono; uv.lock
contro requirements.lock senza risposta.

<!-- sinapsi:entry 2026-12-08T14:18 -->
## 2026-12-08T14:18 — sinapsi.json ignore: binari, lock, Xcode/Flutter generati e localizzazioni ARB fuori dal grafo (19240 → 16740 nodi, 64 → 0 binari letti)

Obiettivo: alleggerire il grafo Sinapsi e la RAM del runtime escludendo con sinapsi.json ciò che non va indicizzato.
Misura di partenza (`sinapsi build --out <scratch>`, config precedente): 19240 nodi, 25033 archi, 896 artefatti,
64 binari letti e ~250 file senza frontend (font, PNG, lock, Xcode, runner C++), grafo 156 MB, 19,3 s.
I tre god node erano AppLocalizations, AppLocalizationsEn e AppLocalizationsIt, cioè i Dart generati dagli ARB.
Modifiche a sinapsi.json (solo `ignore`, nessun altro file di codice):
- esclusioni esplicite per `.venv/` (src/server/.venv da 108 MB, oggi coperta solo dal .gitignore di uv),
  `node_modules/`, `.dart_tool/`, `/.claude/` (worktree), `/.codex/`, `/.gemini/`, `/.taste-skill/`,
  `/src/client/.impeccable/`;
- `*.lock`, `pnpm-lock.yaml`, font, immagini, ICC, PDF e TIFF;
- `/src/client/app/assets/`, `site/fonts/`, `site/media/`, goldens e fixture del client;
- `app_localizations*.dart` generati (la sorgente sono gli .arb), `.metadata`, registrant Flutter linux, windows
  e macos, `*.xcodeproj/`, `*.xcworkspace/`, `*.xcassets/` e `*.xib`.
Restano i `*.g.dart` di gen_dart.py (34 nodi, ponte del contratto tra server e client), i runner C++ e Swift scritti
a mano, evals, script e deploy.
Verifica con la stessa build in una cartella temporanea: 16740 nodi (−13%), 22494 archi, 778 artefatti, 0 binari,
dart getter da 1749 a 189, god node ora json, checks, pathlib e fascicolo; grafo 150 MB, 18,6 s.
I ~150 MB del .plasmai non dipendono dai nodi: il JSON del grafo è di 22 MB, quindi il resto sono evidenze native
che `ignore` non governa.
Nessun check del repo legge sinapsi.json (grep). check.py non è stato eseguito: non c'era codice da verificare.
Aperto: `sinapsi build` sul grafo vivo è rifiutato mentre il runtime MCP lo tiene aperto ("receipt input-set
digest mismatch"). Il grafo vivo è integro e la nuova lista entra al riavvio del runtime (nuova sessione o
riconnessione MCP). Lezione aggiunta in `lessons`. sinapsi.json è modificato e non committato.

<!-- sinapsi:entry 2026-12-08T14:39 -->
## 2026-12-08T14:39 — MCP sinapsi riaggiunto (.mcp.json da HEAD); il grafo vivo non si rigenera: build rifiutato per lo stato del grafo, non per il runtime

Richiesta: riaggiungere il server MCP sinapsi revocato dall'utente.
.mcp.json era stato svuotato ({"mcpServers": {}}); ripristinato con git checkout HEAD -- .mcp.json (voce sinapsi,
sinapsi-mcp.exe serve .sinapsi/graph.plasmai, alwaysLoad). Verifica: claude mcp list → sinapsi ✔ Connected;
sinapsi doctor → mcp ✓, hook SessionStart ✓.
Poi il tentativo di applicare la nuova lista ignore al grafo vivo. Fatti, uno alla volta:
- sinapsi stats: grafo vivo ancora vecchio (19149 nodi, AppLocalizations tra i god node).
- L'unico runtime sinapsi-mcp attivo (5,9 GB) ha --root chatstory_studio: non è di Daylex, non toccato.
- sinapsi build . fallisce ancora (receipt input-set digest mismatch) senza runtime Daylex: la diagnosi della patch
  precedente (runtime che tiene il grafo) era sbagliata; corretta con una riga in lessons.
- sinapsi index . riesce (scip-python e scip-typescript; archi 24969 → 36776), il build dopo fallisce ancora.
- Nella cartella temporanea: rebuild sullo stesso grafo ok; index poi build ok; grafo indicizzato con la lista
  vecchia, poi build con la lista nuova ok (16740 nodi, 36078 archi). L'errore non si riproduce fuori da .sinapsi.
- doctor: freshness stale (nessun watcher), journal corrotto (truncated record).
Aperto: causa del rifiuto sul grafo vivo; journal da spostare (chiedere all'utente); commit di sinapsi.json
(.mcp.json ora coincide con HEAD).

<!-- sinapsi:entry 2026-12-08T14:50 -->
## 2026-12-08T14:50 — Moduli fuori dal prodotto: src/modules → modules/ alla root come in chatstory_studio (rfc/075, 891cc1e), deploy e check.py con una relazione sola

Obiettivo: prima dello sviluppo per la produzione, rifare qui la transizione di chatstory_studio (rfc/218 di quel
progetto): i moduli escono da src/ e stanno in modules/ alla root.
Studio di chatstory: worktree .claude/worktrees/modules-root (820 file, quasi tutti rinomine), README «Why
`modules/` sits at the root», AGENTS «A module is not an area», practice 060 «Keep it outside the product's tree»,
glossario «module».
Fatto qui (rfc/075, commit 891cc1e):
- git mv src/modules modules; AREA.md → README.md (resta il blocco check, che check.py ora esegue).
- Una relazione sola server → ../../modules: pyproject, uv.lock (uv lock --check ok), test_layers, install.sh
  (`modules_dir`), bootstrap.sh (/opt/daylex/modules), rebuild.ps1 (pacchetto = src/server + modules, senza .venv).
- check.py: REUSABLE, HOST_PATHS, installazione sull'host, src/modules/ ritirato nella tripwire.
- Documenti: README, practice reusable-modules, src/server/AREA.md, modules.txt, modules/README.md; AGENTS.md
  aggiornato ma non committato (ha la modifica dell'utente).
- Non spostato: embedded_browser (Dart), dentro src/client per il mirror verso daylex-client (adr/024).
Verifica: `python check.py --host trainer` exit 0 (server 1809 passati e 19 saltati; moduli 20, 11, 18, 220 dalla
cartella modules/; ruff, gen_dart, tripwire 0); `rebuild.ps1 -PackageOnly` con src/server e modules alla radice
del pacchetto; .venv locale risincronizzato.
Incidente: un `python check.py` locale è stato bloccato dal classificatore: i test si lanciano solo con --host.
Aperto: commit di AGENTS.md e sinapsi.json; embedded_browser; rfc/074 in attesa della GPU.
