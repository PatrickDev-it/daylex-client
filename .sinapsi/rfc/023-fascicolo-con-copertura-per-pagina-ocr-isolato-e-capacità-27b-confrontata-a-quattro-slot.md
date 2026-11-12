# RFC 023 — Fascicolo per pagina, risorse isolate e confronto 4×32k

## Status
Autorizzata l’implementazione dall’utente; promozione subordinata alle prove, rollback disponibile.
Integra RFC019/021/022. Nessuna delega della risposta giuridica o degli stati UI a Gemma.

## Problema osservato
Fascicolo già persistente SQLite/FTS, ma OCR in otto subprocessi sotto la stessa unità API.
Qualità solo in note aggregate; originali runtime conservati soltanto per PDF; manca copertura per pagina consultabile.
PDF renderer usa ClipRect su una pagina fissa: un testo troppo lungo può essere tagliato senza errore.
27B configurato8×16384; i precedenti test di tre chat lunghe avevano6/21timeout, non prova che4slot siano migliori.

## Contratti e implementazione
Conservare tutti i byte originali all’ingresso in tabella aggiuntiva per sessione/SHA; cancellazione e TTL includono le copie.
Metadati additivi per pagina: metodo, stato, qualità disponibile e motivo di mancata estrazione; niente confidence inventata.
OCR per pagina in servizio CPU separato, coda limitata, timeout e guasti espliciti, socket Unix privato.
Quote/affinità OCR distinte dal classificatore; nessun fallback locale se il worker configurato è indisponibile.
API pubblica upload compatibile: risponde alla fine della lavorazione; la nuova completezza è un campo opzionale.
Indice esistente FTS riusato per argomento; mappa di copertura separa estrazione da passaggi forniti al modello.
Un passaggio recuperato non dimostra comprensione, lettura completa o verità semantica.
Gli eventi UI sono prodotti soltanto da azioni effettive e non diventano history del modello.
PDF: verificare layout e bloccare esportazioni con overflow; preservare numerazione pagina editor/PDF finché contratto1:1 resta.
Nessuna riduzione automatica del font fino a illeggibilità o eliminazione di testo per farlo entrare.

## Confronto capacità e modello piccolo
Misurare prima8slot, poi4slot con contesto totale131072 invariato, stesso modello/pesi/cache/sampling/carico.
Registrare memoria GPU, contesto effettivo, tempi prefill/decode/coda e errori; provare prompt oltre16k sulla configurazione32k.
API legge proprietà effettive dopo restart; rollback unità/env prima di riaprire servizio se caricamento o test fallisce.
Gemma270M-it Q8 candidato da revisione immutabile ggml-org; prove italiane e concorrenti con quota2core.
Non attivare in enforce se sbaglia ammissioni/blocchi o se il beneficio non è dimostrato; nessuna promozione per sola velocità.
I casi esistenti sono regressioni note, non nuovo holdout cieco; RFC022 mantiene i gate del futuro modello addestrato.

## Verifica e alternative
Test: estrazione parziale/errore/limite pagine, isolamento sessioni, originali DOCX, cancellazione, coda satura e worker guasto.
Test: contenuto PDF oltre margini non esportato; esempio lungo ripaginato esplicitamente conserva il testo e pagine coerenti.
Confronto riproducibile8/4slot e probeGemma; smoke autenticato API e app, backup e verifica fingerprint finale.
Rifiutati: stati generati da LLM, confidence OCR ricostruita dalla sola lunghezza, migrazione distruttiva, più slot=più capacità.
Fonti: Google Gemma270M e ggml-org model card descrivono candidato, non certificano prestazioni Daylex.
https://developers.googleblog.com/introducing-gemma-3-270m/
https://huggingface.co/ggml-org/gemma-3-270m-it-GGUF


## Esito del rilascio — 2026-11-02
IMPLEMENTED nei limiti misurati; decisione ADR006. Produzione source553ec1b143d8, Windows0.1.0+8.
4×32768 attivi; quattro prompt21624token completati, piccoGPU13686MiB,89–92s.
Confronto sintetico8richieste:14.259s con8slot,11.309s con4; singolo campione non controbilanciato, nonSLA.
Tre utenti con Istanza reale:17.56/18.85/19.58s,nessun errore/scrittura,citazioniSHA navigabili.
OCR privato200%CPU/2GiB,affinità8,9,20,21;Gemma candidato10,11,22,23,inattivo.
Gemma270M Q8:6/62label esatte,23false ammissioni,mediana0.606s; gate fallito, intent resta27B.
Originali runtime tutti i formati, qualità per pagina, mappa unità non fornite, offset lettura, retry OCR stessoSHA.
Coda in memoria limitata, non broker persistente; dopo crash ripresentare il lavoro. Storico senza qualità resta ignoto.
PDF overflow rifiutato in tutti i layout; sei pagine visualizzate; ripaginazione richiesta esplicitamente all'utente.
510testPython,304Flutter+1skip,Ruff/analyze puliti,verifica produzione12/12; tutti i fallimenti preservati.
Rapporto docs/RAPPORTO-OCR-CAPACITA-2026-11-02.txt. Nessuna garanzia di verità semantica generale.
