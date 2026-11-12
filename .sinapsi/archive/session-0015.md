# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (145 lines, ~4304 tokens) to archive/session-0014.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0014.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-11T22:11 -->
## 2026-11-11T22:11 — Audit integrale del codice contro le convenzioni SSOT/SoC/fail-fast/ISO: debito macro (config, cicli, copie), micro già disciplinato; nessuna modifica

Obiettivo: scansione completa di server, app, deploy contro le convenzioni incollate dall'utente (SSOT, SoC, coupling, fail-fast, USL, ATAM, ISO25010/29119). Solo analisi.
Metodo: strumenti che leggono ogni riga (radon, ruff famiglie BLE/S/TRY/PLR/ARG, vulture, jscpd, grafo import AST per Python e Dart, coverage di ramo) + lettura mirata; Sinapsi per mappa e identità; STRUCTURE absent su Python quindi relazioni confermate con grep.
Misure: server 18k righe/85 moduli, app 29.6k/125 file; pytest locale 757 pass/19 skip, coverage riga+ramo 74%; dart analyze 0 issue; duplicazione testuale Python 0%, Dart 0.39%.
Positivi: contratti Dart generati da gen_dart.py con test di freschezza (drift 0); nessun global, cache illimitata o except vuoto; 14 S608 tutti falsi positivi (segnaposto/whitelist); un solo catch silenziato documentato nell'app.
Difetti: drift produzione: /etc/paperagent/api.env ha 5 chiavi (LEGAL_QUERY_PLANNING=on, retrieval dense/rrf/URL 8086, SEMANTIC_AUDIT_MODE) assenti da deploy/api.env, scritte da docs/t03-t06-t05-2026-11-04/deploy-host.py; rebuild le perderebbe.
Tre PAPERAGENT_* letti con os.getenv fuori da Settings (nessuna validazione fail-fast). API_PORT 8787 duplicato in rollout-api.sh, rollout-legal.sh, verify_production.py, q8_lab.py.
Cicli Python: SCC 9 moduli (llm->language->context->scope->capability->scheduler->analysis->legal.router); cause: language.build (build-time) nel modulo runtime e STRUCTURED_SAMPLING in analysis. Sampling definito in 5 posti, {"temperature":0,"top_p":1} tre volte.
Identità hash canoniche in 5 posti con 3 varianti; consolidare solo dove i byte coincidono (evidence/document_review = jobs.canonical), non toccare model_id del retrieval (persistito).
Dart: SCC 31 file; agent_protocol.dart importa l10n.dart (Riverpod+ui_state+storage) solo per il tipo AppLocalizations: simulato import diretto -> SCC 15. labels.dart in l10n importa features (posizione sbagliata).
Copertura rischio: checks._wrong_total 1/10 rami, _stale_figures 10/30, review_call 8/20, validate_analysis 18/38, RunManager._run 57/94; validate_claims 66/72.
Codice morto: legal/build._sha256 mai chiamata, RetrievalProvider Protocol senza consumer.
Igiene: 3 copie del pacchetto server (sorgente, diagnostics/github-source, evals/out/deployed-package) indicizzate nel grafo; 110 script in docs/, 12 toccano produzione; root senza git con zip/log; paperagent-backup 3.3G.
Aperto: nessuna correzione applicata; priorità proposte all'utente in attesa di scelta.

<!-- sinapsi:entry 2026-11-11T22:42 -->
## 2026-11-11T22:42 — Audit convenzioni applicato in locale: config produzione nel repo e validata, 47 test risk-based con mutation testing, cicli Python 9->5 e Dart 31->11, hash canonico unico, RFC038 igiene

Obiettivo: applicare i 5 punti dell'audit convenzioni dell'11 novembre ("procedi con il perseguimento di tutti i punti"). Solo codice locale; produzione NON toccata.
1) Config: deploy/api.env ora contiene LEGAL_QUERY_PLANNING=on, SEMANTIC_AUDIT_MODE=off, PAPERAGENT_RETRIEVAL_MODE=dense, PAPERAGENT_CASE_RETRIEVAL_MODE=rrf (prima solo in /etc, scritti da docs/.../deploy-host.py).
   common.env: RETRIEVAL_PORT=8086 e RETRIEVAL_INDEX (generazione 2942c80d…); retrieval.py espone configured_mode/configured_endpoint e le chiavi; case_retrieval e legal/retrieval non leggono più os.environ da soli.
   config.Settings fallisce all'avvio su modalità sconosciuta, porta fuori range, endpoint non loopback. rollout-api/legal.sh, verify_production.py, q8_lab.py leggono API_PORT da common.env.
   paperagent-retrieval.service legge common.env; retrieval_runtime --port obbligatorio quando serve.
2) Test risk-based nuovi: test_amount_checks (17), test_analysis_validation (8), test_table_rows (5), 6 percorsi d'errore in test_runs (resample, split, flood, step limit), test_language_bias (4), test_canonical (2), config (7).
   Mutation testing manuale (scratchpad mutate.py, file ripristinati byte-identici): checks totali 9/9, validate_analysis 11/11, tabelle 6/7 (il sopravvissuto è equivalente: add_table senza block), runs 8/8.
3) Cicli: language.py diviso -> language_bias.py (build-time, CLI `python -m paperagent_server.language_bias`, aggiornati bootstrap.sh, LEGAL-SOURCES.md, llm.env, config/lexicon/llm commenti). SCC Python 9 -> 5 (capability, context, runstate, scheduler, scope).
   Campionamenti in llm.py: SAMPLING, STRUCTURED_SAMPLING, DETERMINISTIC_SAMPLING; valori verificati identici via JSON prima/dopo; query_plan.SAMPLING resta alias.
   Dart: agent_protocol importa app_localizations.dart; l10nProvider spostato in features/workspace/ui_state.dart; SCC Dart 31 -> 11, l10n.dart non dipende più da features.
4) canonical.py (canonical, canonical_sha256) unica serializzazione; jobs/acquisition/obligations/temporal/legal pipeline/evidence/document_review la usano; hash prima/dopo byte-identici.
   Eccezioni commentate e lasciate: pipeline.py cache matrice (separatori default), retrieval_runtime model_id (ASCII). Rimosso legal/build._sha256 morto.
5) RFC038 PROPOSED: git alla radice, copie ombra (github-source, evals/out/deployed-package) fuori dall'indice, 24 script docs/ che toccano produzione, retrieval non installato da install.sh, artefatti radice. Nessuna cancellazione eseguita.
Verifica: pytest server 804 pass/19 skip (--ignore test_qseries_place); ruff check paperagent_server tests pulito; dart analyze lib test nessun problema; flutter test 343 pass.
Aperto: deploy backend (porta tutto in produzione; prima rimuovere drop-in 40/41 o installare la unit retrieval), scelte RFC038, verifica Cloudflare dopo cambio NS.

<!-- sinapsi:entry 2026-11-11T22:47 -->
## 2026-11-11T22:47 — Verificato il passaggio di daylex.it a Cloudflare: NS delegati, sito in cache HIT, certificati origine validi; api.daylex.it proxata per errore taglia gli upload sopra 100 MB (413 misurato)

Obiettivo: verificare il cutover Cloudflare segnalato dall'utente ("mi da che sono a sua gestione").
Nota metodo: nslookup di Windows aggiunge il suffisso homenet.telecomitalia.it e restituisce 127.0.0.1 (falso negativo); usare dig dal server (ssh gpu).
Delega: registro .it -> carter.ns.cloudflare.com, linda.ns.cloudflare.com; SOA Cloudflare; 1.1.1.1 e 8.8.8.8 concordi.
daylex.it, www, api, admin risolvono su IP Cloudflare (188.114.96.3/97.3 + IPv6) e rispondono con cf-ray (nodo MXP).
Sito: www -> 301 daylex.it; http -> redirect https (lo fa Caddy, passa attraverso CF).
Installer downloads/Daylex-Setup-0.1.0-b1301-windows-x64.exe (41.5 MB): MISS poi HIT, Age crescente, ~40 MB/s; Cache-Control immutable dall'origine.
API: /health pubblico 404 per progetto (Caddy espone solo /v1/* e /updates/*); /v1/legal/schema 401 sia via CF sia origine diretta = raggiungibile.
PROBLEMA: api.daylex.it è proxata (arancione). POST di 120 MB via CF -> 413 Payload Too Large da Cloudflare; API consente MAX_BODY_BYTES=209715200.
  Fascicoli 100-200 MB falliscono finché api non torna "DNS only". Il piano originale prevedeva api solo DNS; serve intervento utente nel pannello (nessun token API CF qui).
Certificati origine Let's Encrypt validi: daylex.it/www fino 5 feb 2027, api 30 gen 2027, admin 8 feb 2027.
ACME HTTP-01: /.well-known/acme-challenge via CF arriva a Caddy (stessa 308 dell'origine diretta), quindi rinnovo funzionante con proxy e senza Always Use HTTPS.
daylex.setupgaming.it NXDOMAIN: dismesso, PUBLIC_HOST=api.daylex.it; memoria utente aggiornata.
Nessuna modifica a produzione o codice.
Aperto: utente imposta api.daylex.it DNS only, poi riverifica (A 45.155.175.129, niente cf-ray, POST 120 MB non più 413 da CF).

<!-- sinapsi:entry 2026-11-11T23:03 -->
## 2026-11-11T23:03 — Verifica indipendente del resoconto audit (confermato, 1 flaky) e profilo di latenza di produzione: server decode-bound, nessuna modifica

Obiettivo: mettere in dubbio il resoconto della sessione esterna e capire come rendere il server il più veloce possibile per l'utente. Solo analisi e letture; nessun file di progetto modificato, produzione non toccata.
Verifica resoconto: pytest 804 passed/19 skipped e ruff pulito riprodotti (5 run consecutivi identici). Un run con -x ha fallito tests/test_language_bias.py::test_bootstrap_runs_the_builder_by_its_module_name: da solo passa, 1 su 7 run, causa NON diagnosticata.
Deploy confermato: sul server esistono i drop-in 40-rfc034.conf e 41-rfc035.conf della retrieval (indice 2942c80d coincide con deploy/common.env); common.env remoto non ha RETRIEVAL_*; deploy/api.env locale ha le 4 chiavi.
Scoperta: llm.env è LLM_PARALLEL=4 x 32768, non 8x16k come in memoria utente (stale).
Profilo (runs.jsonl via ssh gpu sudo, 761 righe con tempi, mescolate a traffico eval): decode 85% del tempo LLM, ~31 tok/s singolo/15-17 misto; prefill 4-5.7k tok/s, cache hit 85-91%; ogni messaggio paga in serie la chiamata intent gate (p50 762 ms, runs.py prepare, stesso modello, intentIsolated=false).
Il baseline evals/BASELINE.md è su Qwen3-14B (6 ott) e non descrive la produzione attuale.
Aperto: decisioni utente su speculative decoding (richiede restart paperagent-llm, vietato senza ok), sovrapposizione/rimozione dell'intent gate (RFC + eval), nuovo baseline di latenza sul modello attuale.

<!-- sinapsi:entry 2026-11-11T23:05 -->
## 2026-11-11T23:05 — api.daylex.it passato a DNS only e verificato: risolve sull'origine, nessun cf-ray, upload 120 MB arriva all'API (401 applicativo, non più 413 Cloudflare)

Goal: re-verify after the user switched api.daylex.it to "DNS only" in the Cloudflare panel.
DNS (dig from ssh gpu): api.daylex.it A 45.155.175.129 on 1.1.1.1, 8.8.8.8 and the authoritative carter.ns.cloudflare.com; no AAAA; daylex.it still on Cloudflare IPs (188.114.96.3/97.3).
HTTP from the local machine: /v1/legal/schema -> 401 straight from the origin (remote_ip 45.155.175.129, no cf-ray or Server: cloudflare), 0.13 s.
Origin certificate api Let's Encrypt YE1 valid until 30 Jan 2027; /updates/app/ 200.
Unauthenticated 120 MB POST: body sent in full (125829120 B in 6.0 s, about 20 MB/s) and answered 401 by the API itself ("La chiave di accesso manca..."). Before the change Cloudflare answered 413.
Site daylex.it still proxied (200, cf-ray MXP): the split is as planned.
No changes to production or to code; activeRuns=0 at the time of the check.
Open: the items in the handoff (performance levers, audit backend deploy, RFC038).

<!-- sinapsi:entry 2026-11-11T23:12 -->
## 2026-11-11T23:12 — Test intermittente test_language_bias reso deterministico: niente sottoprocesso, verifica in processo del comando reale di bootstrap.sh (causa originale non riproducibile, messaggio non conservato)

Obiettivo: diagnosticare il test intermittente segnalato dalla verifica indipendente (test_bootstrap_runs_the_builder_by_its_module_name, 1 fallimento su 7 run).
Riproduzione tentata: 10 suite complete in serie, 6 suite in parallelo a coppie e 60 avvii isolati di `python -m paperagent_server.language_bias --help` sotto quel carico. 0 fallimenti.
Fonte del fallimento originale: transcript della sessione 3fc8, ore 22:59:35 UTC, primo run `-x` in PowerShell. L'output era troncato all'ultima riga, quindi nessun messaggio è conservato e la causa resta NON diagnosticata. I marcatori ">" visti dopo venivano da Select-String, non da pytest.
Unico elemento non deterministico del test: avviare un nuovo interprete. Sostituito con una verifica in processo, più forte.
  language_bias.arguments() espone il parser (main lo usa: una sola definizione delle opzioni).
  Il test estrae da deploy/bootstrap.sh il comando `-m paperagent_server.language_bias ...` reale, lo fa leggere al parser, verifica i 4 flag e la guardia `__main__` via AST.
Mutation: flag rinominato in bootstrap.sh -> fallisce; modulo vecchio `paperagent_server.language` -> fallisce. bootstrap.sh ripristinato identico (cmp).
Verifica: ruff pulito; 5 suite complete 804 pass/19 skip.
In parallelo: la sessione 3fc8 sta eseguendo (dalle 23:11 UTC, con consenso esplicito dell'utente) il test di speculative decoding ngram su un'istanza paperagent-spectest. paperagent-llm resta fermo durante il test, con rollback automatico tramite timer. Questa sessione non ha toccato GPU né servizi.
Baseline misurato da quella sessione: 32,4 tok/s con 1 richiesta; 4 in parallelo 20 tok/s per flusso, 71 aggregati.

<!-- sinapsi:entry 2026-11-11T23:28 -->
## 2026-11-11T23:28 — Test controllato di decodifica speculativa su ssh gpu: ngram-map-k +41% sulla citazione e fino a 2-4x sulla riscrittura, neutro sul resto; produzione ripristinata, nulla distribuito

Obiettivo: misurare se la decodifica speculativa senza modello (ngram) accelera il server, che è decode-bound. Autorizzazione esplicita dell'utente allo stop di paperagent-llm per il solo test.
Metodo: runner con trap di ripristino e timer di sicurezza a 40 min; istanza transitoria paperagent-spectest (nome paperagent-* per non essere evitta da gpu-priority; DynamicUser=yes, gruppi video render) con gli stessi flag del servizio più --spec-type; prompt sintetici, nessun dato cliente.
Primo run: fallito per utente paperagent-llm inesistente (dinamico), ripristino automatico in circa 15 s verificato. Secondo run (benchmark v1) invalidato da un mio difetto: prompt ripetuti gonfiavano ngram-mod (self-replay).
Benchmark v2 pulito (prompt nuovi, baseline nella stessa istanza, 4 varianti, testi salvati): baseline 32.4 tok/s; map-k default copy 45.6, riscrittura 70.3 (134 su 2 item su 5), scrittura libera 32.4, concorrenza 15.98 s contro 16.07; map-k 8/16 simile; mod-short riscrittura 82.8 ma output divergenti (similarità minima 0.36) e concorrenza peggiore (18.27 s): scartata.
Qualità: output non identici bit a bit al baseline (1-4 item su 5 diversi); le divergenze lette sono parafrasi o grassetto dopo le citazioni, non errori fattuali, ma campione piccolo. Il primo benchmark mostrò una concorrenza peggiore con map-k (19.4 s contro 16.1): evidenza contrastante, da ripetere.
Stato finale verificato: paperagent-llm, api, priority active; spectest e timer inactive; activeRuns=0; ctxPerSlot 32768; 13378 MiB.
Aperto: nessun deploy fatto (richiede restart llm e eval); servono run_evals/fascicolo_e2e con map-k e il peso reale della riscrittura nel traffico.
