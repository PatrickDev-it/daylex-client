# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (201 lines, ~4164 tokens) to archive/session-0025.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0025.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-11-24T00:11 -->
## 2026-11-24T00:11 — Publish the verified data lifecycle in Admin Workflow

Updated the live versioned admin map via revision-checked API. Verified 5 tracks and all 31 steps by full readback, plus HTTP 200 for /admin. No client documents inspected and no runtime configuration changed.

<!-- sinapsi:entry 2026-11-24T00:47 -->
## 2026-11-24T00:47 — Activate owner-only Claude orchestration and verify the dedicated private 9B runtime

Deployed dedicated one-slot Qwen3.5-9B Q4_K_M and b3202 on the owner's PC. Verified scoped native Claude login, Opus/high planning and local execution on a synthetic request. Checked the run's two planner actions and admin workflow revision 3. Dedicated server suite 1357 passed, 1 skipped. Windows Credential Manager retains the prior Daylex key. Temporary browser callback tunnel closed.

<!-- sinapsi:entry 2026-11-24T00:59 -->
## 2026-11-24T00:59 — Fix export blocking on outline labels omitted by the printed layout

Reproduced the PDF issue with a local render and the private production reviewer. Added six regression cases for template defaults, first-page overrides, covers and genuine missing body content. Updated the contract test for the dependency on the existing region resolver. Production preflight matched, rollout passed and the original bytes passed all PDF checks. The user chose to review a separate language finding in the app. Temporary copies of document content were deleted.

<!-- sinapsi:entry 2026-11-24T01:14 -->
## 2026-11-24T01:14 — Ground open-document completion in confirmed edits

Matched two unsupported completion reports to zero tool calls. Added local edit intent and acknowledgement verification, sample-data dispatch and repair for compound edits. Deployed the isolated server revision. Compared the installed package to the archive, checked health, ran the server suite (1371 passed, 1 skipped) and three synthetic personal Opus/high API runs with simulated editor acknowledgements. No matter content or client credentials recorded.

<!-- sinapsi:entry 2026-11-24T01:23 -->
## 2026-11-24T01:23 — Verify prior document work from the open snapshot

Investigated the failed follow-up in production using only operational metadata.
Reproduced stale edit classification in three tests before changing the code.
Confirmed a retried edit with zero dispatched tools.
Looked at current document structure on the owner device without disclosing contents.
Corrected the shared read-only boundary for standalone rechecks.
Preserved compound requests containing an explicit action.
Constrained the public planning goals for current-document verification.
Limited sample-fill reviews to document evidence and relevant prior user orders.
Detected invented names in a synthetic free-form review and removed that generation from the sample audit.
Kept cloud outage and locally measurable results visible independently.
Tested the fallback with an unavailable planner.
The production suite passed 1378 tests and skipped one.
Ran the screenshot request on a synthetic document through the production Opus/high planner.
Observed two unfilled labels reported, zero edit calls and a normal terminal event.
An explicit fill in a separate synthetic session produced two confirmed replacements.
The installed source matched the rollout archive and health returned ok.
Rollback package for the final rollout is daylex_server.20261124T012131Z.
Production source is 6d65470a8a92.
Runtime branch points at 10c818f.
Broader semantic and legal review quality remains outside this validation.

<!-- sinapsi:entry 2026-11-24T01:45 -->
## 2026-11-24T01:45 — Enable personal contract templates and disable the Gemma voice lane

CONTRACT TEMPLATES AND MODEL LANES (24 Nov)
- Runtime 6ea52a4, API source a6fb340477f4. Qwen handles private work. Claude plans public codes. Gemma CPU voice is inactive and its start condition is blocked.
- The API ignores the auxiliary voice URL with a cloud planner. The host marker is /etc/daylex/disable-gemma-voice.
- Dedicated suite 1389 passed, one skipped. Both synthetic draft variants created documents. Final live follow-up confirmed replace_text, with other terms preserved.
- One cloud plan was unavailable during a test. No write ran on that turn. Independent retry succeeded. Admin workflow revision 4.
- Previous production package /opt/daylex/api-backups/daylex_server.20261124T014000Z. Immediate predecessor /opt/daylex/api-backups/daylex_server.20261124T014307Z.

<!-- sinapsi:entry 2026-11-24T12:16 -->
## 2026-11-24T12:16 — Personal Opus reports verified template operations on the dedicated host

The owner requires a personal Opus response after private execution.
Previously only the schedule came from the cloud.
Local progress, analysis cards and calls retain their own channels.
The server collects editor acknowledgements before composing its report.
A completed field edit also needs a successful replay on the starting document.
Private labels, values and error details are excluded from the reporting request.
The worker reconstructs its prompt using an independent receipt vocabulary.
Opus chooses a permitted sentence for each observed fact.
Both sides of the socket validate all sentences.
The personal transport verifies the SDK assistant model.
A rejected edit produces an incomplete result.
A reporting error preserves changes without retrying tools.
The cloud profile refuses an unbound device at the API.
An independently installable module provides the report contract.
The dedicated suite passed 1391 tests with one skip.
The cloud planning tests and the standalone module suite passed.
A synthetic integration run exercised installed code, Qwen and the real Opus login.
The editor simulator confirmed creation and field replacement, then rejected a second edit.
All three turns delivered a verified Opus report.
The public PC remains subject to the scheduled maintenance window.
The production workflow view was updated and re-read at revision 5.

<!-- sinapsi:entry 2026-11-24T12:42 -->
## 2026-11-24T12:42 — Deliver newly generated and renewed access keys in the live admin panel

Admin frontend 1db097d on private main. Old Chromium baseline lost the rotation dialog. The patched browser flow shows both keys, confirms real clipboard contents and preserves manual selection if clipboard access fails. Six generation/rotation checks passed across three engines, 77 backend tests passed, one skipped. Dedicated rebuild matched manifest; 38 Chromium tests passed. Hosted CI blocked before running by billing. Restricted release receiver verified authenticated assets and anonymous HTML; public HTTPS matched. No personal keys rotated.

<!-- sinapsi:entry 2026-11-24T13:41 -->
## 2026-11-24T13:41 — Verifica dei sei profili e correzioni installate per note in linea, progressione dei task, contesto degli articoli e template privati

Esaminati sul dedicato i conteggi dei sei profili e l'intero registro tecnico disponibile.
909 richieste HTTP, 33 messaggi disponibili, 32 collegamenti univoci e uno ambiguo.
Il registro tecnico include 5.733 esecuzioni con collaudi, 51 esaurimenti passaggi e 75 contesti pieni.
Riprodotti riquadri fuori selezione, pagine perse, articolo 12 confuso con 120, arresto alla pagina 12.
Implementata formattazione in linea combinabile con selezione di bozza editabile e destinatario stabile.
Conservate pagina esplicita, conferme delle modifiche e capacità dichiarate dai client precedenti.
Indicizzazione dei riferimenti nel documento prima della compattazione e distinzione dalla ricerca normativa.
Estensione limitata del budget per scritture o nuova evidenza, con arresto dei cicli privi di progresso.
Corretta verifica del PDF su rappresentazione stampabile. Il caso falso positivo 4 pagine ora passa.
La bozza autonoma parte con creazione e recupera da risposta solo testuale tramite schema locale.
Anche il recupero procede attraverso gli stessi controlli e la conferma effettiva dell'editor.
Un modello che scrive una clausola può ancora introdurre assunzioni: distinte conferme terze e condizioni ipotetiche.
Il collaudo controlla l’artefatto e il rifiuto senza salvataggio. La qualità professionale richiede il revisore.
Tre generazioni indipendenti hanno conservato campi, indirizzo e condizioni richieste.
Due letture simultanee con esiti diversi e una slot hanno restituito la rispettiva scheda privata.
Sul dedicato pytest 1398 passed, 1 skipped; sul PC Flutter 814 passed, 8 skipped; python check.py exit 0.
Installazione Windows verificata. Release API 7f00b7a5420d con controllo della salute e dell'admin.
Sette casi sul pacchetto installato con Opus/Qwen reali, editor simulato e dati sintetici, sette resoconti ricevuti.
Il rapporto diagnostico aggregato riporta limiti del campione, esiti, ripristino e prove in manutenzione.

<!-- sinapsi:entry 2026-11-24T20:12 -->
## 2026-11-24T20:12 — Measured 384 paired workloads and required editor readback for Opus template completion

The frozen V21 corpus on the dedicated machine recorded 207/384 correct against the historical 336/384 with zero runner exceptions.
13 improved, 142 regressed, 28 critical regressions. 106 requests signalled completion with failed checks.
69 of the 106 involve reading an attachment. The stricter source-only comparison improved from 6/18 in V29 to 11/18 in V33.
V34 sometimes routed the sample fill to a different destination and bypassed field verification. V35 binds the explicit fill to the open editor and checks actual identity and field values.
The eight targeted live tests covered retry, conflicting version, derived notes, conflicting dates, fill and two negative readbacks.
Three template cases were incorporated into evals.editor_scope. A second live run passed all 15 checks.
Root python check.py passed on Windows, 1468 passed and 23 skipped for the server. Dedicated pytest: 1495 passed, 1 skipped.
git -c core.whitespace=cr-at-eol diff --check passed.
The new candidate is frozen and queued for 384 matched pairs. A one-run local status file follows the dedicated services and emits aggregates only.

<!-- sinapsi:entry 2026-11-25T01:56 -->
## 2026-11-25T01:56 — Reschedule Daylex maintenance end to Thursday 26 November at 10:30 Paris

Updated the live admin maintenance message and armed the existing persistent end timer. Retained the explicit production hold and message guards, and preserved exemptions through the admin API. Verified via daylex-maintenance status and systemctl show that maintenance is live and the next elapse is 2026-11-26 09:30 UTC.

<!-- sinapsi:entry 2026-11-25T15:46 -->
## 2026-11-25T15:46 — Trace the reported Claude connection error to the Daylex device binding

Read-only production diagnosis. The last two production run POSTs returned 403 at 16:16:18 and 16:17:05 Paris after verified access-key and registered-device checks. Both were maintenance-exempt and reached the run handler. Deployed app.py returns 403 there for failure to match the personal planner binding. Only the owner profile exists. A synthetic enum-only request through the actual production systemd planner socket returned a valid Opus plan. No credential, profile binding, or runtime change.

<!-- sinapsi:entry 2026-11-25T15:50 -->
## 2026-11-25T15:50 — Enable the shared personal Opus profile for all authenticated MVP accounts

The user explicitly removed cloud pairing restrictions for all named demo accounts. RFC 059 documents all-authenticated mode. The existing auth gate and private namespaces remain in place. Deploy updated access.py and owner-planner.env only; 72 targeted tests passed and one skipped. First probe lacked the service supplementary group and rollback ran. Second deployment verified active worker config, valid real Opus plans for two synthetic identities with distinct namespaces, HTTP 401 without credentials, and unchanged active maintenance timer. No real client session was replayed.

<!-- sinapsi:entry 2026-11-25T15:53 -->
## 2026-11-25T15:53 — Commit the production MVP Opus access patch

Commit c564797 on codex/daylex-9b-personal-runtime contains only the access resolver, its regression test and area documentation, based on the branch that already includes personal planning. Targeted suite passed in that checkout with the existing planner module on PYTHONPATH: 46 passed, 1 skipped. Git blob ID of the deployed access.py equals the committed blob.

<!-- sinapsi:entry 2026-11-26T00:25 -->
## 2026-11-26T00:25 — Extend Daylex maintenance until Friday 27 November at 10:30 Paris

Rescheduled the live maintenance notice and the existing persistent end timer, preserving the existing exemptions. Verified public maintenance status and the timer next elapse, 2026-11-27 09:30 UTC.

<!-- sinapsi:entry 2026-11-27T13:13 -->
## 2026-11-27T13:13 — Scansione dei moduli riutilizzabili e rfc/061 PROPOSED: doc_extract, embedded_browser, agent_providers più nove candidati

Obiettivo: richiesta dell'utente di capire come è gestito il concetto di modulo (sottoprogetti neutri, parametrizzati,
vendorizzabili) e di registrare come moduli da portare avanti l'estrazione documenti con OCR, il browser integrato
multipiattaforma e l'accesso multi-provider agli agent SDK, valutando altri candidati.
Cosa è cambiato: solo documentazione. Creata con new_doc e scritta rfc/061 (PROPOSED, LTS REQUIRED, 140 righe):
definizione di modulo, i tre moduli principali, nove candidati, distribuzione, ordine, prova, alternative.
Nessun codice toccato, nessun commit, nessun deploy.
Scoperte verificate:
- practices/reusable-modules.md non è in nessun commit; src/modules/ non è su master (solo nei branch
  codex/daylex-9b-personal-runtime e vert-20261127, ultimo 49a1256); su master anche planner_worker.py e il
  pythonpath del server verso ../modules/bounded_planner non sono committati.
- rfc/048 e src/server/AREA.md applicano la regola del secondo chiamante, in contrasto con la practice.
- bounded_planner è l'unico modulo; mescola policy di pianificazione e trasporto; Provider chiuso a
  claude/codex/gemini con base URL fissi; nessun endpoint compatibile OpenAI; solo Claude ha il login personale.
- Lettori di casefile/ (~2.400 righe) già chiusi tra loro, ma guard importa kit.limits, note utente in italiano nel
  codice, tesseract -l ita fisso, testo PDF dentro fascicolo.py.
- Browser: interfaccia motore già separata, ma Linux e web senza motore (ExternalBrowser).
- Documentazione Agent SDK (letta 27-11): niente login claude.ai offerto da terzi senza approvazione; rilevante per
  PLANNER_OWNER_DEVICE=all-authenticated.
Verifica: python -m unittest discover -s tests -t . in src/modules/bounded_planner: 6 test OK, 1 saltato.
Aperto: decisione dell'utente su rfc/061 (definizione, ordine, meccanismo Dart); portare su master practice e modulo.

<!-- sinapsi:entry 2026-11-27T15:42 -->
## 2026-11-27T15:42 — Verticalizzazione 9B: i sette errori q8 e i quattro run_evals del 9B hanno ciascuno una correzione in fix13 (bcfb334: testo dato alla lettera rifiutato alla scrittura se riformulato o diviso in un riquadro)

Goal: the user's three critiques (1 edits not as asked, boxes instead of what the documentation says; 2 runs that do not
finish drafting/research; 3 the right article lost as the chat grows) and 100% on the benchmarks, by fixing what the 9B
gets wrong, measuring other local models (Gemma 4 12B, Spark-X2.5-4B, Inkling 2 mini next, three OCR engines).
This patch: the last three unexplained 9B q8 misses of fix12 (377/384).
- bancario-/ambiente-obligation_known: «Scadenza: 2026-02-11» written as a callout titled "Scadenza:" holding the
  value. Closing check read title+text joined as the quote; `parted` compared the title without its colon.
- internazionale-create: the dictated fact paraphrased ("ha escluso la sussistenza di un danno ... dell'immobile"),
  5/6 asked words but Jaccard 5/12 < 3/5, so the VERBATIM gate passed it; the closing check named it, but the repair
  frame said "Una correzione della chat non richiede modifiche all'atto" and the 9B replied "Ho corretto" with no call.
Commit bcfb334 on vert-20261127 (checks.py, critique.py, gates.py, repair.py + 3 test files):
quote matched within one string; `parted` public, label with colon, add_table rows; VERBATIM gate also refuses a
parted quote at the write and judges drift against the document as the run left it (`_applied`); nearly = 3/5 of the
asked words; the cue's own sentence ("conserva integralmente text_sha256") gives only what follows its colon;
repair frame: a document problem is corrected with the tools, saying so corrects nothing.
Verified: each new test failed first (6, then the replay's false alarm); full suite 1664 passed, 21 skipped
(test_backup excluded: local disk 7.2% free); ruff clean; replay over 619 fix12 final documents (9B 384, Gemma 235)
flags the 3 misses + Gemma's responsabilita-review and locazioni-extract and no passing case.
Also confirmed from raw completions: immigrazione-extract (flat table row) is repaired by e48ce65; the bench
normalises figures. Host: src23/stage23 synced to bcfb334 (sha checked), run.pre header names bcfb334 (ea261288),
installed atomically before it started; probe scripts removed from /var/tmp. Lessons appended (rotated mechanically).
Open: fix13 numbers (run.pre runs after Spark, OCR and the Inkling fetch); edit_claims guard misses documents
created in the same run; RFC 060/062 decisions; report; releases with rollback.
