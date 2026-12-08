# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (186 lines, ~4324 tokens) to archive/session-0032.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0032.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:carried 3 from archive/session-0032.md — inherited entries, oldest first: one leaves on every new patch until none is left. Sinapsi maintains this line. -->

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
