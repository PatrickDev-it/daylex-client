# RFC 018 — Revisione grammaticale conservativa degli atti e del PDF finale

## Status
PARTIALLY IMPLEMENTED — 2026-11-04. API attiva; pipeline desktop implementata. ADR008 accettata.
La richiesta esplicita del2026-11-03 supera il precedente vincolo solaRFC.
Non chiudere: copertura grammaticale insufficiente per certificare italiano perfetto o abilitare autocorrezioni.

## Evidenza e scelta
LanguageTool6.6 locale identifica rilettuto ma suggerisce riflettuto: sostituzione automatica inaccettabile.
Diagnostica12 frasi:3/7 errori rilevati,0/5 falsi blocchi dopo protezione dei latinismi; campione non rappresentativo.
9 DOCX privati:394 passaggi,428 rilievi preliminari in25.35s; molti sono falsi positivi o preferenze stilistiche.
Esempi: a seguito→ha seguito; Salerno trattato come giorno della settimana; S.r.l. contestato.
Quindi il controllo accompagna le bozze senza costringere il modello a soddisfare ogni regola linguistica.

## Implementazione
paperagent_server/document_review.py: testo strutturato per campo,pagina,offsetUTF16; hash della revisione.
POST /v1/documents/review autenticato,limiti6richieste/2perutente; servizio assente/incompleto non equivale a pass.
LanguageTool6.6 su127.0.0.1:8084,Java21,CPU200%,affinity6,7,18,19,RAM1GiB,nessun egress esterno.
Distribuzione ufficiale LGPL2.1+,ZIP SHA53600506b399bb5ffe1e4c8dec794fd378212f14aaf38ccef9b6f89314d11631.
Installazione riproducibile deploy/install-grammar.sh; cache8192unità/16MiB,nessun testo nei log del motore.
Gate server valuta il documento risultante prima delle scritture e prima dell'export richiesto dall'agente.
I rilievi linguistici non bloccano la creazione della bozza; un servizio indisponibile impedisce il passaggio verificato.
Workspace client avvia la verifica ad ogni commit,anche senza un nuovo frameUI; include undo/restore e documenti inattivi.
Testo controllato prima del rendering; verifica PDF sulla resa effettiva; riesame prima del salvataggio.
Export sospeso se verifica incompleta,PDF difettoso o rilievi rilevanti non risolti.
Il professionista può mantenere un passo contestato: conferma circoscritta al rilievo e all'hash corrente.
Citazioni,dati originali,nomi propri e preferenze stilistiche sono segnalazioni conservative,mai riscritti automaticamente.
Una modifica durante verifica o dialogo di salvataggio impone nuova esportazione.
Il PDF controlla numero pagine,testo preservando punteggiatura,titolo,glyph fuori pagina e regioni invisibili.
Questa analisi visiva automatica non comprende la correttezza giuridica o ogni possibile difetto grafico.
CopertinaPDF:etichette e mesi italiani anche conUI inglese. Tutti gli originali caricati restano inalterati.

## Verifica
528 testPython e Ruff puliti;313 testFlutter+1skip,analyzer pulito dopo hook per singolo commit.
Il test delle modifiche consecutive fallisce prima dell'hook e passa dopo.
4 layoutPDF sintetici renderizzati,ispezionati visivamente e verificati sul server;nessuna omissione o overflow.
Prove:UTF16,citazioni,tabelle,refusi,servizio assente,PDFmancante/fuoripagina,risposte tardive e conferme obsolete.
Smoke produzione:creazione bozza5.9s,HTTP200,0errori;endpoint pubblico e revisionePDF4p riusciti.

## Residui e limiti
La chat finale non è coperta da questo controllo documentale: rilettuto in chat richiede ancora un intervento dedicato.
Nessuna correzione automatica né nuova inferenza Gemma/27B; modello e classificazione restano invariati.
Servono benchmark italiano giuridico indipendente,precisione/recall e revisore umano prima di promettere maggiore copertura.
Dizionario giuridico curato e motore grammaticale più completo restano aperti; non apprendere refusi dagli atti come verità.
PDF in memoria,limite verifica40MiB e singolo passaggio19000unitàUTF16; eccessi espliciti,nessun pass silenzioso.
Il controllo locale dell'export richiede il nuovo client; l'aggiornamento API non può modificare vecchi eseguibili installati.
Apple build,firma e notarizzazione richiedonoMac; ZIP sorgenti allineato non equivale a binarioApple.

## Rilascio verificato
API4b7971f2e76d,66file;Windows0.1.0+11 firmato;verify_production13/13.
ZIPMacb11:161file1128668byte,SHA7d8a7dfbd655b9c8686579793fb3b052b9dde41b25da43f580fe9ab83e147d62.
Rapporto dettagliato docs/RAPPORTO-GRAMMATICA-EXPORT-2026-11-04.txt;nessuna Apple build eseguita.
