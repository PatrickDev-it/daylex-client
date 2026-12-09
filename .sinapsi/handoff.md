# Handoff

<!-- Written by the `end_task` tool, replaced whole on every patch. Do not edit by hand: the next close overwrites it. Target 150 lines, hard ceiling 200. -->

## Stato (09-12, fine mattina)
- Daylex master a 19285fe, verde su `python check.py --host trainer`: server 1876, doc_extract 392, tripwire 0.
  - Nessun push di Daylex: l'unico remote è il mirror daylex-client.
  - .sinapsi ha modifiche non committate (rfc/074 ACCEPTED B, rfc/064 riscritta, archivi rfc-0011..0015, session-0033
    e quelle di questo end_task). Vanno in un commit `sinapsi: memory of ...` a parte, come i precedenti.
- MODULI SULLO SHELF (rfc/112): `D:\@modules`, repo git proprio, su main a 3adde33.
  - In Daylex `modules/` traccia solo README.md e lock.json; `modules/<m>` sono junction
    (`python -I D:\@modules\vendorable.py link .`).
  - Versioni: agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1, doc_extract 0.11.1.
  - Leggere SEMPRE gli AGENTS.md dello shelf prima di toccarlo: commit per percorso, mai riscrivere la storia.

## Lista data all'utente (08-12): un punto alla volta, end_task e resoconto in italiano dopo ognuno
1. FATTO: rfc/074 (40b8152). Scelta B, OCR e layout sulla GPU condivisa. Metrica dell'utente: tempo di conclusione
   a parità di accuratezza; meglio più lento ma più accurato.
2. FATTO: rfc/064 §1, contesto del 9B per un utente (9105f4d). Config scelta dall'utente: 4 × 65536, KV q4_0.
3. PROSSIMO: prerequisiti non di codice, decisione dell'utente (rfc/064 §4). Preparare fatti e bozze:
   - libreria legale (§4.1, NUOVO e bloccante, vedi sotto);
   - pianificatore cloud con il login Claude Code del titolare per tutti gli account (rfc/059);
   - informativa e dossier che promettono «nessun dato verso IA esterne»;
   - schema dei metadati per Opus (rfc/050 addendum 02-12);
   - voce Gemma spenta dal flag `/etc/daylex/disable-gemma-voice` (24-11): resta spenta al rilascio?
4. FATTO (09-12): rfc/064 §1-§2, deploy di B, ritorno provato, run_evals. Esiti in rfc/064 §2.

## Host dopo la finestra del 09-12
- Installato: la release di dicembre (sorgente 0b5f0c03e5ce, build 15fcfc7, 4 × 65536, OCR B a 4 GB, venv API di uv).
- Sospensione rimessa: `/etc/daylex/production-hold.json` (ora 09-12 10:42 UTC) e drop-in su api e llm.
- Manutenzione attiva con le sue 2 esenzioni, rimessa identica.
- Unità ferme: api, llm, ocr, ocr-model, priority, grammar, retrieval (disabled, come dopo l'08-12).
- Unità attive: tuning (ora enabled), planner.socket, backup.timer, watchdog.timer.
- GPU libera.
- Ritorno: `/srv/daylex/snapshots/{novembre,dicembre}` (solo root, 1,7 e 7,5 GB).
  - Si usa `bash snapshot.sh restore NOME` da una copia fuori da /opt/daylex.
  - Riporta anche /etc/daylex (token, chiavi di accesso) com'era al salvataggio.
- Backup delle unità una tantum rimosse: `/srv/daylex/retired/units-20261209` (SHA256SUMS).
- Disco: 180 GB liberi.
- release_check: `--hold held` ok su sorgente, venv e sospensione; FAIL solo per grammar e retrieval disabled.

## LIBRERIA LEGALE (bloccante per il rilascio, rfc/064 §4.1)
- install.sh verifica la libreria con un massimo di 30 giorni; quella di novembre (release_id 2942c80d…, 11-05) ne ha 34.
- `rebuild.ps1 -FreshLegal` usa `legal.build --download` e produce una libreria più povera; è quella installata ora,
  dietro la sospensione:
  - 111 atti contro 127, 18.867 articoli contro 21.388, 11 lacune, 0 versioni temporali;
  - mancano 16 atti: GDPR, AI Act, NIS2, D.P.R. 917/1986, D.Lgs. 385/1993, 58/1998, 81/2008, 286/1998, 33/2013,
    D.P.R. 309/1990, 380/2001, 600/1973, L. 203/1982, 218/1995, 24/2017, 287/1990;
  - nessun release_id: l'indice dense (`RETRIEVAL_INDEX` = generations/2942c80d…) non combacia, quindi la ricerca
    legale dense ricade sempre sulla lessicale.
- La libreria di novembre viene dalla pipeline (rfc/034-035, `daylex_server.legal.pipeline`, `deploy/rollout-legal.sh`).
  Il suo stato vive in /opt/daylex/ingestion/t0{2,3}-20261104 e /srv/daylex/experiments/{retrieval,diagnosis}-20261105.
- Strade:
  - (a) nuova generazione con la pipeline e il suo indice (`retrieval_runtime --build`), poi `RETRIEVAL_INDEX`; raccomandata;
  - (b) novembre con un'eccezione esplicita ai 30 giorni;
  - (c) la libreria di bootstrap, sconsigliata.
- Difetto di repo da RFC (rfc/064 Consequences 1): un solo produttore della libreria legale.

## Misure del 09-12 (dettagli in rfc/064 §2)
- run_evals (2 × 30, API isolata con libreria di novembre, dense/rrf, pianificatore claude): 24 e 22 contro 24 del
  candidato a 4 × 32768 (v-9b-lean32).
  - Sistematici: crea_diffida (231/2002, Giulia Bianchi) e relazione_anonimizza (Rossi, Edilnord restano).
  - Gli altri cambiano tra le corse.
- fascicolo_e2e --parallel 2: 24/42. Il turno dell'atto fallisce sempre senza l'editor dell'app; il test va aggiornato.
- VRAM 12,99 GB a riposo, 13,43 GB massimo. OCR: 0 riavvii, picco 2,65 GB, 21 task.
- Strumenti usati e poi rimossi (erano nella scratchpad di sessione):
  - evalapi.py: un'API isolata senza OPERATIONS_DB, che esporta in os.environ l'env del deploy, perché
    OCR_WORKER_SOCKET e le chiavi di retrieval si leggono da lì;
  - measure.sh.
  - Si eseguono con `systemd-run --uid=trainer -p SupplementaryGroups="daylex-planning daylex-workers"`.

## Rilascio (§3 di rfc/064, solo con OK e dopo §4.1)
1. Libreria e indice allineati.
2. Togliere la sospensione: rm del file e dei drop-in `90-daylex-production-hold.conf`, poi
   `systemctl enable daylex-api daylex-llm` e `systemctl enable --now daylex-grammar daylex-retrieval`.
3. `daylex on` e app con embedded_browser.
4. Chiudere la manutenzione con le esenzioni intatte.
5. Ritorno: `snapshot.sh restore novembre`.

## Aperto (non fatto)
- Dopo il rilascio: le leve di rfc/064 Consequences 1-7.
- Revisione dei moduli:
  - pianificazione fino a 90 s; la scadenza OCR di pagina non conta la coda; rfc/084 non verificato sul CLI reale;
  - pagine dense non misurate; soglie rfc/109 da misurare su PDF veri.
- Fedeltà: HTML mail con testo nascosto; piè di pagina ODP; codici xlsx; `omitted` vuoto per formati vecchi; FatturaPA.
- Pulizia documentale: rfc/065, 066, 075-078 fatti ma ancora live; 067-071 accettati.
- install-grammar.sh lascia /tmp/daylex-languagetool-6.6.zip come cache (comportamento del deploy).

## Non toccare
- models/vertical, il 9B di produzione, i pesi OCR, i dischi VM, srcprod, src32, tts/*.
- experiments/*/ (solo lettura), /home/daylex/.cache/{Daylex,huggingface}, /mnt/daylex-model-audit (~69 GB liberi).
- I job GPU di chatstory; /tmp/daylex-neg-* e /tmp/daylex-qseries-code non sono nostri (il riavvio del 09-12 li ha svuotati).
- Le cartelle dello shelf che non sono moduli.

## Vincoli
- Dati e GPU:
  - mai leggere /etc/daylex/*.env, nemmeno i nomi delle chiavi; solo dati sintetici; nessuna notifica push;
  - GPU solo via systemd-run daylex-*, nice 19, cartella /tmp propria rimossa alla fine;
  - niente apt o /etc senza OK; mai modificare uno script in esecuzione.
- ssh:
  - l'alias `gpu` non entra più (publickey): usare `trainer`, anche per `rebuild.ps1 -HostName trainer`;
  - mai due stdin sullo stesso ssh (pipe più heredoc).
- Script shell: mai con Python write_text su Windows (CRLF); caricarli come file nuovo, poi mv.
- Download di binari non pinnati sull'host: rifiutati, non riprovare.
- Test e commit: test solo sul trainer, verdi prima del commit; commit per percorso, Co-Authored-By di Claude Opus
  5.5 (1M context).
- Memoria: mai aprire .sinapsi per percorso; end_task con testo.
- Rilascio, deploy e sospensione solo con OK esplicito; aprire agli utenti richiede un OK a parte.
- All'utente in italiano, orari in ora italiana (UTC+1).
