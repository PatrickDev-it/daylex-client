# RFC 039 — Nessuna risposta prefatta: il dubbio passa all'agente, ogni rifiuto o interruzione e scritto da un modello

> Status: **ACCEPTED** (utente, 2026-11-12: "rimuovi a priori qualsiasi risposta fissa e predeterminata") · Classification: **LTS CRITICAL**

## Release criterion
Observable behaviour. Nessuna frase che l'avvocato legge nella chat (evento `text` o `error` del flusso di una run) e una costante del server; il filtro d'ingresso non blocca mai una richiesta per "scopo non chiaro" o per un proprio guasto. Protocollo invariato (`text`, `error`, `done`): le app installate non cambiano.

## Context
Riprodotto il 2026-11-12 sul server con il codice in produzione (20eb89b3564b) e il fascicolo reale di "The CEO" (sentenza di Corte d'Assise):
- `IntentGate` classifica `unclear` 10/10 "cosa mi sta dicendo ?", "la piu difficile", "quella legale", "questione legale", con e senza allegato; `route_intent` risponde ogni volta `CLARIFY_REPLY`, identica: l'avvocato ha ricevuto quattro volte la stessa domanda.
- Ablazione delle regole del prompt (una alla volta, poi tutte, poi una regola esplicita sul materiale giuridico): esiti instabili, "questione legale" resta `unclear`. Non e una regola: e il disegno. Un pre-filtro fail-closed giudica lo scopo dalle sole parole, tratta allegati e cronologia come non fidati, e ha una risposta fissa senza contatore ne uscita.
- Per un prodotto verticale per avvocati un falso rifiuto e un guasto del prodotto; una falsa ammissione costa qualche token, perche l'agente ha il fascicolo e la cronologia per capire.
- Oltre al filtro, il server scrive testi fissi in 15 punti: `OUT_OF_SCOPE/CLARIFY/UNAVAILABLE/TEMPORARY_REPLY` (scope.py), `CONTEXT_FULL/LAST_EDIT_FAILED/LENGTH_LIMIT/STUCK/UNKNOWN_CAPABILITY`, `_idle_note`, `_step_limit_note`, errore di generazione, provenienza esaurita (runs.py), `CapabilityGate.refusal` (template), `PreflightError` 503/413 in-stream (admission.py), rifiuto a regex (app.py, modo non enforce), riepilogo dell'analisi del caso (analysis.py).

## Proposal
1. **Il dubbio passa all'agente.** `route_intent` blocca solo `unrelated` e un'operazione mancante (PEC, deposito, firma...). `unclear` e il guasto del classificatore non bloccano: la richiesta va all'agente con fascicolo e cronologia (il guasto e loggato `intent classification unavailable, admitted`). Il filtro non fa piu domande: un chiarimento, se serve, lo chiede l'agente con il contesto.
2. **Una voce.** Nuovo modulo `voice.py`: ogni momento che nessun passo dell'agente scrive e una `Say(situation, facts)`; `SITUATIONS` contiene, per ogni situazione, cosa e successo e cosa puo fare l'avvocato, come istruzione al modello, mai come frase da mostrare. Il modello scrive 1-2 frasi in italiano (JSON `{"testo"}` vincolato, temperatura 0, max 320 caratteri) dai fatti e dalla richiesta dell'avvocato (dato, non istruzioni). I fatti sulle modifiche sono sempre espliciti, anche quando sono zero ("modifiche gia applicate e conservate nel documento: 4 (pagine 1, 3)" / "...: nessuna"): "4 modifiche al documento" veniva letto come quattro modifiche da fare.
3. **Due corsie in parallelo, il principale preferito.** Misurato il 2026-11-12 su 20 situazioni con lo stesso prompt. Gemma-4-E2B su CPU da sola e veloce (p50 2,8 s) ma omette o inverte l'evento in ~5/20 casi ("I documenti sono stati analizzati" per una richiesta troppo ampia, "le modifiche sono state applicate" per un'ultima modifica fallita). Il modello principale e corretto 20/20, p50 1,8 s a riposo. Entrambe partono subito: si mostra la risposta del principale se arriva entro 8 s (attesa dello slot compresa), altrimenti quella di Gemma, scritta nel frattempo (`paperagent-voice.service`, 127.0.0.1:8085, `CUDA_VISIBLE_DEVICES=`, core dedicati, `MemoryMax`, `DynamicUser`), che parla anche quando la GPU e giu. Il ripiego e loggato in warning (`lane=voice`; rfc/019: nessun ripiego silenzioso). Caso peggiore = timeout del principale, non la somma (in sequenza sotto carico: 13 s misurati). La corsia CPU si collega al primo uso e si ricollega dopo un guasto: l'API parte anche se la voce non c'e.
4. **Unica eccezione dichiarata.** Se nessun modello risponde, il server non puo far scrivere nulla: emette `error` con `VOICELESS`, l'unica costante rimasta, ed e loggato. Le tabelle di verifica (`critique.report`, `support.report`) restano: sono dati calcolati (citazioni, pagine, esiti) da rendere esatti, non risposte. Le etichette di avanzamento (`status`) restano: sono interfaccia, non risposte. Fuori da questo RFC: 401/409 e gli errori HTTP degli endpoint non di chat, e le stringhe d'errore localizzate dell'app.
5. Configurazione solo in `deploy/*.env`: `VOICE_PORT` e `VOICE_MODEL` in common.env, insieme o nessuno (vuoti = solo modello principale). Modello in `deploy/voice.env` con URL e sha256 (740185b21d22ceb83a11c3aa62ad5842ef32c70f6096d756bbee85a1e4ec34b8, 3 106 738 272 byte, Apache-2.0), scaricato da `bootstrap.sh`, unita installata da `install.sh`.

## Alternatives
- Ritoccare il prompt del filtro: misurato, instabile; il difetto e strutturale.
- Togliere il filtro: perde il rifiuto dei compiti estranei (ricette, codice), che resta utile.
- Solo il modello principale: tace proprio quando la GPU e il problema (503, avvio) o tutti gli slot sono occupati.
- Solo Gemma su CPU: misurata, inverte gli eventi negativi; inammissibile come voce primaria.
- Varianti casuali di frasi fisse: restano frasi prefatte.

## Decision
Proposta 1-5. Rollout API-only (backup, rollback); la voce CPU e un'unita nuova, non tocca `paperagent-llm`.

## Consequences
- Prova che sbaglierebbe: i test `test_voice.py` falliscono prima della modifica e passano dopo: nessuna costante del vecchio insieme raggiunge un evento; le quattro domande di The CEO con esito `unclear` arrivano all'agente; il guasto del classificatore ammette; senza modelli esce solo `VOICELESS`; un principale lento costa il suo timeout e non di piu. Live: le quattro domande sul fascicolo copiato non ricevono rifiuto; `fuori_ambito` e la PEC restano rifiutati con testo generato.
- Latenza: ~1,5-3 s solo nei momenti di rifiuto o interruzione; al massimo 8 s quando il principale e saturo.
- CPU: 4 core riservati alla voce (2-5, 14-17), condivisi con `trainer`; Gemma lavora a ogni frase anche quando vince il principale.
- Rollback: `VOICE_PORT`/`VOICE_MODEL` vuoti (solo modello principale) o il backup in /opt/paperagent/api-backups.
- Fase successiva (fuori da questo RFC): passo finale senza strumenti per STUCK/STEP_LIMIT, streaming della risposta e scheda norme fuori dal percorso critico (perf-profile 2026-11-12).
