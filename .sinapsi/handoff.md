# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (08-12 sera: moduli spostati in modules/ alla root; A6 e A3 committati; rfc/074 in attesa della GPU)

### Moduli fuori dal prodotto (rfc/075, commit 891cc1e) — fatto
- `src/modules/` → `modules/` alla root, accanto a `src/` (come chatstory_studio rfc/218). `AREA.md` → `README.md`:
  un modulo non è un'area; il blocco `check` resta lì e `check.py` lo esegue dalla cartella `modules/`.
- Una relazione sola dal server: `../../modules` (pyproject, uv.lock, test_layers, install.sh `modules_dir`,
  bootstrap.sh). Sull'host i moduli andranno in `/opt/daylex/modules`; in produzione oggi non ce n'è nessuno.
- rebuild.ps1 impacchetta dalla root `src/server` e `modules` (e ora esclude `src/server/.venv`) e lancia
  `src/server/deploy/bootstrap.sh`. Verificato con `-PackageOnly` (307 voci, niente .venv).
- check.py: `REUSABLE`, `HOST_PATHS`, installazione sull'host da `$folder/modules/`, `src/modules/` in `RETIRED`.
- Documenti: README (paragrafo «Why `modules/` sits at the root»), practices/reusable-modules.md («Keep it outside
  the product's tree»), src/server/AREA.md, deploy/modules.txt.
- AGENTS.md aggiornato (percorso e regola «A module is not an area») ma NON committato: contiene anche la modifica
  dell'utente. Lo committa l'utente.
- `src/server/.venv` risincronizzato (`uv sync --locked --extra test`): doc_extract editable da `modules/`.
- Aperto: il pacchetto Dart `embedded_browser` resta in `src/client/packages/` perché il mirror porta `src/client/`
  intero a daylex-client (adr/024). Spostarlo è una scelta dell'utente, insieme al mirror.
- I resoconti in `src/reports/` citano ancora `../modules/...`: sono registri, restano così.

### Commit (master, nessun push: l'unico remote è daylex-client)
- 891cc1e moduli alla root (rfc/075).
- d30b36b A3 (rfc/073); f49c464 + 072624c A6 (rfc/072).
- 1302fd1, ce6cd61, 11b57dc: test TIFF, check.py con uv, installer uv/pnpm.
- 1083e6b page_ocr 0.5.0 (V4 + deform); 18c1384 doc_extract 0.8.0.
- Non si committano: .sinapsi, AGENTS.md (modifica dell'utente), sinapsi.json (snellito l'08-12, attende OK).

### Check
`python check.py --host trainer` exit 0 su 891cc1e: server 1809 passati e 19 saltati; moduli 20, 11, 18, 220
(dalla cartella `modules/`); ruff, gen_dart, tripwire 0. Mai `python check.py` senza `--host`: esegue i test qui.

### Grafo Sinapsi
- Il server MCP sinapsi a fine sessione era scollegato: usate le CLI `sinapsi read-doc`, `write-doc`, `new-doc`,
  `end-task`.
- Il grafo vivo è vecchio: `sinapsi build` su .sinapsi fallisce ("receipt input-set digest mismatch"); il build in
  un --out nuovo funziona. .sinapsi/journal corrotto secondo `sinapsi doctor`: chiedere all'utente.
- Il runtime sinapsi-mcp da 5,9 GB è di chatstory_studio: non toccarlo.

## Configurazione approvata dall'utente (08-12)
«9B daylex-v1 sul server snello, pianificatore cloud, MiniCPM-OCR con layout V4, OCR sulla GPU accanto al 9B».
La deroga di rfc/070 è approvata. Il rilascio resta rfc/064 e richiede l'OK esplicito.

## A6 e A3 — fatti
- A6: agent_providers 0.2.0 (`Failure` truncated, refused; `_stopped`), bounded_planner 0.3.0
  (`PlanningError.reason`), server (`WorkerReason`, `LASTING`, `plannerFailure`, `reportFailure`).
- A3: `retry.unanswered/unsettled/settled`, `dispatch._settle`, gate `Kind.UNSETTLED`, esito `partial` con una
  scrittura non risolta; `tests/test_unanswered_write.py`; `_run(..., app=...)` in test_runs.

## OCR in GPU accanto al 9B (rfc/074 PROPOSED) — prossimo passo tecnico
- Oggi ocr.env: GPU_LAYERS=0, CUDA_VISIBLE_DEVICES vuoto, PARALLEL 2, CTX 16384, 8 thread; layout V4 su CPU.
- Build pronto: `/srv/daylex/experiments/vert-20261127/llama-new/src/build/bin/llama-server` (15fcfc7, CUDA,
  draft-dspark).
- Misure a GPU libera (servizi fermi, `sudo -n systemd-run --unit=daylex-… --uid=trainer --nice=19`): VRAM con
  margine ≥ 1 GB; pagine/min su hard1 a parallel 1/2/4; contesa del 9B (p95 ≤ +15%); fedeltà set4 e hard1.
- Bloccante: GPU occupata dai `reconstruction.exe` di chatstory dell'utente (14,4 GB su 16). Non toccarli.

## PRODUZIONE SOSPESA (richiesta dell'utente, 08-12)
- `/etc/daylex/production-hold.json` e drop-in `90-daylex-production-hold.conf` in api e llm; api e llm inactive e
  disabled; inactive anche priority, ocr, grammar, retrieval.
- Ripristino solo con OK: `sudo rm /etc/daylex/production-hold.json`; `sudo systemctl enable daylex-api
  daylex-llm`; `sudo /opt/daylex/bin/daylex on`.
- In produzione c'è ancora il server di novembre (5d72f152bf6e).

## Aperto, da chiedere o decidere con l'utente
- Commit di AGENTS.md e sinapsi.json.
- `embedded_browser` fuori da `src/client/` (vedi sopra).
- uv.lock diverge da requirements.lock su 12 pin dei 20: proposta di vincolarlo ai pin di produzione con un test.
- Altre correzioni della revisione del 07-12: A1 bridge browser; A2 citazioni senza punto; A4 `lean` (rfc/063); A5
  PDF senza isolamento per pagina; M1-M6; trasversali (licenza, CI, py.typed, extras con `==`, page_ocr fuori da
  ruff).
- Host (serve OK): riavvio per il kernel 7.0.0-44; daylex-grammar senza `SuccessExitStatus=143`; needrestart.

## OCR a livelli (rfc/067 chiuso; resoconto src/reports/docs/ocr-livelli-2026-12-08)
- L2 V4 + deform (rfc/070); L4 regione tagliata = pagina incerta (rfc/068); L5 IBAN, CF, date, cifre (rfc/071);
  L7 note (rfc/069); slot 12288, Jev e strisce respinti.
- CPU a 8 thread: pagina normale 24-40 s, tabella densa 80-100 s. GPU: 495 pagine in 59 min.
- Trappole: OMP_THREAD_LIMIT=1 ereditato dal llama-server (`env -u OMP_THREAD_LIMIT`); un mock OCR prende la
  pagina dal proprio input.
- Banchi e script: `/srv/daylex/experiments/vert-20261127/fidelity`.

## Il confronto che decide il 9B (McNemar esatto)
| Configurazione | dev | test | run_evals dev + test |
|---|---|---|---|
| produzione, 9B base | 52 | 60 | 12 + 12 |
| 9B + v1, server snello | 244 | 251 | 24 + 24 |
| Inkling scrittore | 247 | 219 | 29 + 28 |
| Qwen 27B scrittore | 252 | 236 | 25 + 27 |
Manca (rfc/064 §1): confronto per famiglia, scenari realistici, `relazione_sei_temi`, prova a 20 utenti.

## Disco del trainer
~207 GB liberi su 457; soglia ~69 GB.

## Non toccare
models/vertical (sola lettura), il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/{runs,scratch,
datasets,data}, experiments/*/ (risultati), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit, i job
GPU dell'utente (chatstory).

## Vincoli
- Mai leggere /etc/daylex/*.env (porte in src/server/deploy/common.env); solo dati sintetici; nessuna notifica push.
- GPU solo con unità daylex-* via systemd-run, nice 19; mai modificare uno script in esecuzione (.new + mv).
- Nessun cambio di sistema (apt, /etc) senza OK.
- Test solo con `python check.py --host trainer` (verde prima di ogni commit); scrivere solo nel workspace o nello
  scratchpad.
- Un cambio di modulo alza la versione, ha la nota nel README e, se il modulo è in uv.lock, richiede `uv lock`.
- Un campo nuovo di dataclass va in coda; regex con Edit o Write, mai heredoc.
- Rilascio del 9B, deploy e rimozione della sospensione solo con OK esplicito.
- All'utente in italiano, orari in ora italiana (UTC+1; l'host è in UTC).
