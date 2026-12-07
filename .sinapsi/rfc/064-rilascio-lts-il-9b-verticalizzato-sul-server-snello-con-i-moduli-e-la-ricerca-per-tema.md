# RFC 064 — Rilascio LTS: il 9B verticalizzato sul server snello, con i moduli e la ricerca per tema

> Status: **PROPOSED** · Classification: **LTS REQUIRED**
> Raccoglie la parte aperta di rfc/061, rfc/062 e rfc/063 (archiviate il 07-12 con il riordino LTS): è l'unica RFC
> viva. Il rilascio parte solo con l'OK dell'utente.

## Release criterion
- Runtime: llama-server con `--lora` (adattatore `qwen3.5-9b-daylex-v1`) sopra Qwen3.5-9B Q4_K_M, la build
  llama.cpp della ricetta, KV q4_0, 4 × 32768; `LEAN_HARNESS=on`; il server installa `src/modules`
  (`deploy/modules.txt`); l'app prende `packages/embedded_browser` per `path`. Nessun cambio di protocollo.
- Comportamento osservabile: l'agente legge la richiesta da sé (nessun cancello o correzione che la interpreta),
  le fonti normative si cercano per tema, i lettori dei file sono quelli del modulo `doc_extract` 0.3.0.

## Context
- **Il candidato misurato** è `master` dal 07-12: il codice di src32 (il ramo `vert-20261127`, unito e chiuso nel
  tag `archive/vert-20261127`) con in più `doc_extract` 0.3.0. McNemar esatto: test held-out 251/256 contro 60
  della produzione, sviluppo 244 contro 52, run_evals 24 e 24 contro 12 e 12; server completo con lo stesso
  adattatore 248 sullo sviluppo. Catalogo dei modelli, dati e ricetta:
  `src/reports/docs/modelli-verticalizzati/README.md`; i file sul trainer in `/srv/daylex/models/vertical`
  (0444, `SHA256SUMS`). Il confronto con la produzione: `src/reports/docs/modelli-2026-12-02/README.md`.
- **La regola di confine** (rfc/063 §1-2, §5, resta in vigore): il server fa una cosa solo se vale per qualunque
  modello e si verifica senza interpretare la richiesta; ciò che richiede capire la richiesta è un'abilità del
  modello e si ottiene addestrandolo. Nessuna nuova regola che legge la richiesta entra nel server senza un RFC che
  spieghi perché è un vincolo del dominio.
- **Moduli** (rfc/061, accettata 27-11; adr/024): `agent_providers` 0.1.0, `doc_extract` 0.3.0,
  `embedded_browser` 0.1.0 su master, mai rilasciati.
- **Ricerca per tema** (rfc/062): una richiesta che numera più temi cerca ciascun tema (`legal/query_plan.py`
  `topics`); costruita, mai rilasciata.

## Proposal
### 1. Prima del rilascio (misure)
1. Confronto per famiglia (8 famiglie di q8_hard) del candidato contro il 9B base con il server completo: nessuna
   famiglia persa oltre il rumore (criterio di rfc/063). Oggi sono registrati solo i totali.
2. Scenari realistici oltre i 30 di run_evals: lì il candidato fa 24/30, Inkling 29/30 e 28/30. Ogni fallimento
   diventa una famiglia del generatore di addestramento, non un `if`.
3. `relazione_sei_temi` e la prova che le altre richieste restano identiche byte per byte (rfc/062).
4. Carico: prova a 20 utenti (`evals/capacity_probe.py`), mai eseguita.
5. `python check.py --host trainer` verde sul commit esatto (07-12 su master: server 1769 test, 1 saltato,
   moduli, ruff, file Dart generati, tripwire; Flutter non gira sull'host).

### 2. Rilascio
- Server: `deploy/rollout-api.sh` con il commit misurato, adattatore e build llama.cpp della ricetta; pesi e
  configurazione della produzione attuale conservati per il ritorno.
- App: rilascio di `daylex-client` con il pacchetto `embedded_browser` e la schermata di manutenzione già
  pubblicata (4753719).
- Manutenzione: si chiude solo dopo la verifica in produzione, con le esenzioni intatte
  (`deploy/maintenance.sh message|off`).

### 3. Prerequisiti fuori dal codice
- Il pianificatore cloud usa il login Claude Code del titolare per tutti gli account autenticati (rfc/059): va
  chiarito con Anthropic, o si passa a una chiave API di un'organizzazione Console, prima di aprire oltre la
  dimostrazione (rfc/050 addendum 20-11).
- Dossier Architettura e informativa promettono ancora «nessun dato verso servizi di IA esterni»: vanno riscritti.
- Schema dei metadati per Opus (rfc/050 addendum 02-12): da progettare.

### 4. Dopo il rilascio
- Ritiro delle regole di rfc/063 §3 dal codice, famiglia per famiglia, quando il modello in produzione la passa
  con il server snello quanto con quello completo.
- Pulizia dei nomi e degli script superati: `deploy/rename-host.sh` con il suo diario sull'host (rfc/054),
  lanciatore `paper_agent` e `renamed_data.dart` quando nessuna build ≤ b2901 si fa viva, `SuccessExitStatus=143`
  nell'unità della grammatica, `daylex-retrieval.service` in `install.sh` (rfc/038 passo 4).
- Moduli, ciascuno con una RFC breve allocata da `new_doc`: motore Linux di `embedded_browser` (`webview_cef`,
  dopo prova su Linux); `document_review` che apre il PDF da sé; nomi dei provider in un solo posto; gli altri
  candidati del catalogo di rfc/061.
- Isolare la causa del peggioramento di `qwen3.5-9b-daylex-u32` (dati ed epoche cambiati insieme).

## Alternatives
- **Rilasciare subito con il server completo:** l'adattatore lì fa 248 contro 244, ma tiene in vita le regole che
  leggono la richiesta e rende di nuovo i modelli non confrontabili. Si misura come ritorno, non come obiettivo.
- **Tenere rfc/061-063 aperte separatamente:** tre documenti che dicono lo stesso passo rimasto, il rilascio.

## Decision
Proposta. Il rilascio parte con l'OK dell'utente dopo le misure del §1.

## Consequences
- Un solo ramo, `master`, e una sola RFC aperta.
- Il ritorno è la produzione attuale: pesi, configurazione e `srcprod` conservati.
