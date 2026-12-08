# RFC 075 — I moduli escono dal prodotto: modules/ alla root, non in src/

> Status: **ACCEPTED** (08-12, l'utente: «fai la medesima ristrutturazione e refactoring qui», come in
> chatstory_studio rfc/218) · Classification: **LTS REQUIRED**

## Release criterion
Albero del repository e layout di deploy; nessun cambio di contratto di un modulo né di protocollo con l'app.
- I moduli Python (`agent_providers`, `bounded_planner`, `doc_extract`, `page_ocr`) stanno in `modules/` alla root,
  accanto a `src/`, non dentro. `src/modules/` è un percorso ritirato: la tripwire di `check.py` lo rifiuta.
- Una relazione sola, uguale ovunque: dal server, i moduli sono in `../../modules` (`pyproject.toml`, `uv.lock`,
  `deploy/install.sh`, `deploy/bootstrap.sh`, il pacchetto di `rebuild.ps1`, `check.py --host`).
- Sull'host i moduli vanno in `/opt/daylex/modules` (il server resta in `/opt/daylex/src/server`). In produzione oggi
  non c'è nessun modulo (server di novembre), quindi non c'è niente da migrare: il primo rilascio (rfc/064) li mette
  lì.
- `modules/README.md` (era `src/modules/AREA.md`) dice cosa sono e porta il blocco `check` che `check.py` esegue.

## Context
- `src/` è il prodotto: ogni area lì esiste per Daylex, cambia con lui e si giudica su di lui. La root tiene ciò che
  non è il prodotto: `practices/` e, ora, `modules/`, la tecnologia che sviluppiamo e che il prodotto usa come
  qualunque altro utente.
- Un modulo dentro `src/` si legge come un pezzo del prodotto, e presto lo si scrive come tale. È successo in
  chatstory_studio, che ha fatto lo stesso spostamento (rfc/218 di quel progetto, README «Why `modules/` sits at the
  root»).
- adr/024 e rfc/061 (archiviata) restano in vigore nella sostanza: pacchetto con versione, README e test; neutro; il
  prodotto importa il modulo, mai il contrario. Cambia solo il posto.

## Proposal
1. `git mv src/modules modules`; `AREA.md` diventa `README.md` (un modulo non è un'area).
2. Riferimenti: `pyproject.toml` e `uv.lock` (`../../modules/…`), `test_layers.py`, `install.sh`, `bootstrap.sh`,
   `rebuild.ps1` (il pacchetto contiene `src/server` e `modules` come nel repo), `check.py` (`REUSABLE`,
   `HOST_PATHS`, l'installazione sull'host, il blocco `check` di `modules/README.md`, `src/modules/` in `RETIRED`).
3. Documenti: README (perché `modules/` sta alla root), AGENTS.md (un modulo non è un'area),
   `practices/reusable-modules.md` (fuori dall'albero del prodotto), `src/server/AREA.md`, `deploy/modules.txt`.
4. I resoconti in `src/reports/` restano come sono: sono registri, mai eseguiti.

## Alternatives
- **Spostare anche `embedded_browser` (Dart, `src/client/packages/`).** Non ora: adr/024 lo vuole dentro
  `src/client/`, che il mirror porta intero a daylex-client; fuori, il repository del client non compilerebbe più.
  Da decidere con l'utente insieme al mirror.
- **Lasciare i moduli in `/opt/daylex/src/modules` sull'host.** Due relazioni diverse tra server e moduli (repo e
  host), da tenere in due modi in ogni script.

## Decision
Accettata l'08-12. Verifica: `python check.py --host trainer` verde, `uv lock --check` in `src/server`,
`rebuild.ps1 -PackageOnly` che impacchetta `src/server` e `modules`.

## Consequences
- Un modulo cambiato entra nel prodotto solo con una versione nuova, la nota nel README e `uv lock` (test_layers lo
  tiene).
- L'ambiente locale `src/server/.venv` va risincronizzato (`uv sync --locked --extra test`): l'editable di
  `doc_extract` punta al percorso vecchio.
