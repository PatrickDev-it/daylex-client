# Session log

**Sinapsi writes this file — you do not.** One entry per patch, appended by the `end_task` tool. Past its line or token budget the whole log moves to `archive/` and a fresh one starts holding the most recent entries; each new patch then evicts one of them, so the window slides instead of cutting. Editing this file by hand breaks that slide.

<!-- Archived (186 lines, ~4324 tokens) to archive/session-0032.md — earlier logs live beside it (archive/session-0001.md is the oldest); archive/session-0032.md is the LATEST and the only one usually worth opening. -->

<!-- sinapsi:entry 2026-12-08T15:20 -->
## 2026-12-08T15:20 — I quattro punti ispirati a Music: una risoluzione sola (rfc/076), composizione dell'host e release check (rfc/077), superficie dichiarata dei moduli (rfc/078)

Obiettivo: i 4 punti proposti dall'analisi di Music, approvati dall'utente; ordine eseguito 1, 3, 4, 2, perché il release check legge la composizione.
1. Una risoluzione sola, rfc/076 (4704909):
   - pyproject dichiara doc-extract, agent-providers e bounded-planner con extra e sorgenti path; uv.lock ha 79 pacchetti, seminato sui 20 pin di produzione, invariati;
   - scripts/lock.py scrive requirements.lock con uv export (59 pacchetti, 888 hash, alberi degli SDK prima non pinnati);
   - `--check` e `uv lock --check` nel blocco check;
   - install.sh e check.py: pip sync del lock, poi i moduli --no-deps.
2. Composizione, rfc/077 (da25442):
   - daylex_server/composition.py, foglia stdlib: UNITS (modo, installer, allerta) e VENVS (lock, moduli, seed, server);
   - la leggono install.sh (python3 -m ... units, boot, daylex, modules), check.py e il watchdog, che ora richiede anche ocr-model;
   - modules.txt rimosso;
   - test_composition confronta deploy/ con la tabella nei due sensi, con violazioni piantate;
   - fingerprint.py porta l'algoritmo di SOURCE_SHA, con lo stesso valore.
3. Release check, rfc/077 (da25442 + 4c068d8):
   - scripts/release_check.py, in sola lettura via ssh: sorgente contro i blob del commit, venv contro lock e moduli, unità contro la composizione per lo stato della sospensione, file della sospensione;
   - 4c068d8 corregge `HEAD:<path>` (vuoto in questo checkout) e i percorsi Windows inviati all'host;
   - hooks.py, pipeline.py e gates.py normalizzati a LF (solo fine riga).
4. Superficie dei moduli, rfc/078 (663b2ab):
   - convenzione: l'`__all__` del pacchetto nomina nomi e sottomoduli pubblici, ognuno col proprio `__all__`;
   - versioni: doc_extract 0.9.0 (marks, samples), agent_providers 0.3.0 (claude_code), bounded_planner 0.4.0 (reporting);
   - test_layers rifiuta gli import oltre la superficie, con 4 violazioni piantate;
   - documentato in modules/README e nella practice.
Verifica:
- `python check.py --host trainer` exit 0 a ogni commit (ultimo: server 1828 passati e 19 saltati, moduli 220, tripwire 0);
- controprove: lock.py --check esce con 1 su un pin alterato;
- fingerprint del commit = source_sha di git archive calcolato sull'host (b1bc004b2eb0).
Prima esecuzione di release_check sull'host (held), exit 1: la sospensione è ok; il resto è la deriva dell'installazione di novembre.
Aperto: rfc/074 (GPU), rilascio rfc/064 con OK, unità una tantum sull'host, A1-A5 e M1-M6.

<!-- sinapsi:entry 2026-12-08T15:22 -->
## 2026-12-08T15:22 — Handoff ripristinato: la chiusura precedente aveva registrato il riferimento al file invece del testo

Correzione della chiusura delle 15:20 UTC. Il campo handoff era stato passato come `@<percorso del file>` e end_task salva il testo così com'è, senza espanderlo: l'handoff conteneva solo il percorso (5 righe). Questa chiusura lo sostituisce con il testo completo (circa 140 righe), invariato rispetto alla bozza.
Nessun cambio di codice, nessun commit. Lo stato resta quello della patch precedente (rfc/076-078, master a 663b2ab, verde sul trainer).
Lezione: i campi di end_task vanno passati come testo, mai come riferimento a un file.

<!-- sinapsi:entry 2026-12-08T15:42 -->
## 2026-12-08T15:42 — Revisione riga per riga dei quattro moduli: 33 RFC proposti (rfc/079-111), nessun codice cambiato

Obiettivo: richiesta dell'utente di riscansionare ogni riga dei moduli (agent_providers, bounded_planner, page_ocr,
doc_extract) e dei loro consumatori nel server, poi una panoramica e un RFC per ogni punto trovato.
Metodo: lettura completa di tutti i sorgenti dei moduli, samples.py, i punti di consumo nel server (planner_worker,
orchestration.mirror, receipts.report, ocr_worker, casefile/formats, fascicolo.extract) e le unità di deploy. Il grafo
Sinapsi è servito poco: è vecchio (percorsi src/modules) e non risolve i consumatori tra pacchetti.
Ricontrolli fatti durante la scrittura degli RFC:
- page_ocr: `html.unescape` viene dopo `TAG.sub`; il testo in escape sopravvive, ma `[^>]+` attraversa le righe e
  un `<` isolato cancella tutto fino al `>` successivo;
- docx: `_bound` limita già i byte dichiarati e la ricorsione finisce in `_BROKEN`; il rischio vero è il numero di
  elementi (60 MB di `<a/>` occupano GB di memoria);
- date: test_formats.py si aspetta un EML a +0100 come "10:30" senza fuso e un .msg come "09:30 UTC";
- `clip`: con un a capo all'inizio taglia il testo alla prima riga;
- il planner ha RuntimeMaxSec=50, quindi la sovrapposizione dei ritentativi è limitata ma esiste;
- l'API è limitata a localhost solo con private-network.conf, opzionale in install.sh;
- `ClaudeCodeLogin` passa il prompt da stdin, ma il system prompt negli argomenti del processo.
Esito: 33 RFC PROPOSED, tutti in attesa della decisione dell'utente:
- LTS CRITICAL: 090 (testo tra < >), 096 (docx senza limiti del guard), 109 (scansione con timbro testuale mai OCR);
- LTS REQUIRED: 079, 080, 081, 086, 087, 088, 091, 093, 097, 098, 100, 102, 103, 105, 106, 108;
- RESEARCH: 084, 094, 101, 111;
- il resto FUTURE RELEASE.
Verifica: nessun test eseguito, nessun file di codice modificato. Sono solo documenti; i punti "to verify" lo dicono
esplicitamente dentro ogni RFC.
Aperto: decidere priorità e ordine con l'utente. Le misure prima delle correzioni valgono per 084, 094, 101, 109 e 090
(frequenza di `<` letterale sul set di fedeltà).

<!-- sinapsi:entry 2026-12-08T16:59 -->
## 2026-12-08T16:59 — I 33 RFC della revisione dei moduli implementati in parallelo, verificati due volte sul trainer, portati su master e archiviati (rfc/079-111)

Obiettivo, su richiesta dell'utente:
- implementare rfc/079-111, con uno o due subagenti per modulo in worktree isolati;
- eseguire ogni test solo sul trainer;
- portare un modulo su master locale soltanto dopo due check completi verdi consecutivi;
- chiudere e archiviare ogni RFC.

Integrazione: worktree `.claude/worktrees/integration`, ramo integration-modules-review, poi master avanzato con
--ff-only. Ogni passo ha avuto due run consecutivi di `python check.py --host trainer`, tutti verdi.

Commit, uno per passo:
- 6ddb708: agent_providers 0.4.0 e bounded_planner 0.5.0 (rfc/079-089). Una sola scadenza nella catena
  API→worker→provider (45→40→38 s, `CALL_SECONDS` rimosso) e resoconto a indici con fallback `default()`.
- 450f0a1: page_ocr 0.6.0 (rfc/090-095).
  - Il testo della pagina tra `<` e `>` resta.
  - colspan e rowspan sono gestiti; `<sup>` e `<sub>` si leggono come il LaTeX.
  - Una sola scadenza per pagina.
  - `Settings.context_tokens` è obbligatorio (8192 da ocr.env); impostazioni validate.
- 355fdf2: doc_extract 0.10.0 (rfc/096-101, 110).
  - docx usa `guard.Archive` e l'XML limitato, con profondità massima 128.
  - fuzz: sniff e read non sollevano mai eccezioni.
  - DTD rifiutato in ogni codifica.
  - `clean_name` toglie i caratteri bidi.
  - Profilo LibreOffice bloccato.
  - `max_part_bytes` portato a 256 MB.
- 2c217cc: doc_extract 0.11.0 (rfc/102-109, 111).
  - Strict letto come Transitional.
  - Una regola per il testo nascosto e per `[Header]`/`[Footer]`.
  - SmartArt e caselle ☐/☒ letti.
  - `Read.omitted` distinto da `complete`.
  - Date mail con l'offset.
  - Pagina scansionata con timbro testuale mandata all'OCR (`image_page`).
  - FatturaPA: valuta e tutte le voci.
  - Test di andata e ritorno con LibreOffice.

Conflitti dell'ultimo merge, risolti così:
- docx: le parti passano da `guard.xml_tree(ooxml.transitional(...))`;
- mail: scelta del corpo HTML con `html_text(h, loc)`;
- pages: `_look` dentro la gestione di `PdfiumError`.
L'ultimo run del check: server 1856 passati, doc_extract 392, tripwire 0.

Archivi:
- archive/rfc-0011: rfc/079-089;
- archive/rfc-0012: rfc/090-095;
- archive/rfc-0013: rfc/096-101 e 110;
- archive/rfc-0014: rfc/102-109 e 111.

Correzioni che le misure degli agenti hanno fatto alla revisione:
- rfc/090: oggi nessun carattere veniva cancellato davvero;
- lo slot OCR è 8192;
- rfc/099: l'EBCDIC era già rifiutato da expat;
- rfc/101: "update never" da solo non bastava;
- rfc/106: l'affermazione sull'RTF era imprecisa.

Restano aperti i punti elencati nel handoff. Nessun push.

<!-- sinapsi:entry 2026-12-08T17:20 -->
## 2026-12-08T17:20 — I quattro moduli spostati sullo shelf condiviso D:\@modules (rfc/112): link e lock in Daylex, export per il trainer e il rebuild, push su GitHub

Obiettivo, dall'utente: centralizzare i moduli come in D:\@modules, con il repo GitHub tramite gh.

Lo shelf (repo git condiviso con chatstory, privato) chiede quattro regole a ogni modulo:
- release fissata in `release.json`;
- `**Contract.**` nel README;
- nessun riferimento ai progetti che lo usano;
- test che passano da soli.

Fatto sullo shelf:
- I quattro moduli sono entrati come agent_providers 0.4.1, bounded_planner 0.5.1, page_ocr 0.6.1 e doc_extract
  0.11.1. Ognuno ha guadagnato contratto, extra `test`, `uv.lock` proprio e circa 57 riferimenti rfc/NNN riscritti
  come testo.
- La regola 4 è passata sul trainer con Python 3.12, 3.13 e 3.14.
- Sul 3.13 è emerso un difetto di doc_extract: il parser riscriveva un `To:` malformato e aggiungeva virgolette.
  Ora `mail._header` legge il valore grezzo.
- `vendorable.py`:
  - `export <project>` produce il tar dei moduli ai commit fissati;
  - la regola 3 riconosce `daylex` e non legge più `\d:\d` come unità D;
  - `ALLOWED` ammette l'entry ostile `c:/windows`;
  - `link .` falliva su Windows con un percorso relativo: corretto.
- Commit dello shelf da 4e41e97 a 3adde33. Push su origin; CI `sources` verde (gh run).

Fatto in Daylex (9dd7956):
- `modules/` traccia solo README.md e lock.json; i link sono junction ignorate da git.
- `check.py` esegue `link` e `check --quick` in locale e invia l'export dopo l'albero (`tar -x --ignore-zeros`).
- `rebuild.ps1` impacchetta l'export, scritto tramite `cmd` per non corrompere i byte. La prova a secco del
  pacchetto dà 64 voci.
- Aggiornati AGENTS, README, practices, AREA e uv.lock.

Verifica: `python check.py --host trainer` due volte, entrambe verdi: server 1856, doc_extract 392, regole 1-3 ok,
tripwire 0.

rfc/112 archiviato in archive/rfc-0015. Il worktree di integrazione è stato rimosso.

<!-- sinapsi:entry 2026-12-08T17:27 -->
## 2026-12-08T17:27 — Valutazione di prontezza per il rilascio del 9B con MiniCPM-OCR: codice pronto, mancano misure (rfc/064 §1, rfc/074) e prerequisiti non di codice

Domanda dell'utente: a che punto stanno affidabilità, accuratezza, scalabilità e manutenibilità dopo la revisione dei moduli, e se è il momento di mettere in produzione il 9B verticalizzato con MiniCPM-OCR.
Nessun codice cambiato. Letti rfc/064, 067-071, 074, 077 e l'handoff.
Verifiche in sola lettura sul trainer:
- nvidia-smi: GPU libera (2 MiB su 16311, 0%), i job chatstory sono finiti; uptime 54 giorni, kernel 7.0.0-38, /var/run/reboot-required presente.
- `python scripts/release_check.py --host trainer --hold held` su 9dd7956: FAIL source (installato 5d72f152bf6e), FAIL venvs (api vecchia, moduli mancanti, venv OCR assente), FAIL units (ocr-model non installata, grammar/retrieval disabled, tuning non al boot, 3 coppie di unità una tantum), ok hold. È la lista di lavoro attesa del rilascio.
Giudizio dato all'utente:
- il codice è nel suo stato migliore e non serve altra revisione dei moduli prima del rilascio;
- i bloccanti sono misure mai fatte (rfc/064 §1: famiglie, scenari realistici 24/30 contro Inkling 29/30, prova a 20 utenti; rfc/074: VRAM, contesa, fedeltà su GPU) e prerequisiti non di codice (login Claude Code del titolare per tutti gli account, informativa che promette nessun dato a IA esterne);
- rfc/064 descrive ancora src/modules, doc_extract 0.3.0 e modules.txt: va riscritta prima del rilascio;
- bwrap per LibreOffice, riavvio del kernel e pulizia delle unità vanno dentro il rilascio;
- prova del ritorno alla produzione di novembre prima di togliere l'hold;
- rebuild.ps1 con l'export è provato solo a secco.
Aperto: l'OK dell'utente per partire con le misure ora che la GPU è libera.
