# RFC 040 — Risposta progressiva verificata per frase

> Status: **ACCEPTED, IN PRODUZIONE** dal 2026-11-12 15:11 (sorgente cb511c7211ae, `STREAM_REPLY=on` in /etc/paperagent/api.env) · utente, 2026-11-12: "procedi" · Classification: **LTS CRITICAL** · Sei giri di review avversariale (21 + 12 + 6 + 2 + 1 difetti confermati, ultimo giro a secco).

## Release criterion
Observable behaviour. In una risposta di chat (nessuna modifica al documento, nessuna critica o matrice di precedenti) il testo arriva all'avvocato frase per frase mentre il modello scrive, e nessuna frase che non supera i controlli di pubblicazione arriva mai. Protocollo invariato (eventi `text` append-only); le app installate (b601-b1601) non cambiano.

## Context
Misurato il 2026-11-12 (runs.jsonl, journal di llama-server, codice = produzione):
- `runs.py` scartava ogni delta di testo ed emetteva la risposta intera dopo `follow_up`. Per The CEO il primo testo arrivava a p50 95 s, di cui 53 s di decodifica gia fatta e trattenuta (n=7). Su 130 risposte: 12.8 s p50, 53 s p90 trattenuti.
- I controlli dopo la risposta (hooks.py) costano 0.06-0.11 s e non riscrivono: accettano o rimandano indietro (5-9% delle risposte; 1.8% mai pubblicato).
- L'app accoda gli eventi `text`, ignora tipi e campi sconosciuti, non ritira testo mostrato. Caddy inoltra ogni riga (`flush_interval -1`).
- Prima del 2 novembre il server mostrava la bozza grezza e poi una seconda risposta: tolto per i riferimenti non verificati. Non si ripristina.

## Proposal
1. **Si giudica sempre la risposta intera.** Il testo di un passo cresce in `progressive.Draft`, il cui `before` e cio che l'avvocato gia legge (`state.reply`). Il prefisso giudicabile (`settled`) finisce all'ultima frase che un lettore vede chiusa (`reader_spans`): a fine riga, o a `.!?` + maiuscola dopo una parola che non e un'abbreviazione (`D.Lgs.`, `sez.`, `Cons. Stato`, lettere singole, maiuscole fino a 5 lettere); mai su un marcatore o numero di titolo da solo (`10.`, `IV.`, `## 3.10.`), mai dentro `[...]`, `(...)`, «...», "...", `**`, ``` aperti. `hooks.probe` (niente conteggi ne eventi, salta i controlli che interrogano un modello, audit intatto se trova qualcosa) giudica `before + prefisso` al massimo una volta al secondo; se passa, la parte nuova esce come `text`. Tra passi `gap`: spazio, o riga vuota se un lato e un blocco o il passo segue uno strumento (`apart`, che resta attraverso le riparazioni finche il passo non mostra).
2. **Controllo finale identico a oggi, sul testo intero**; esce solo la parte non mostrata; se rimanda indietro l'audit evidenze resta quello del testo mostrato. Due regole giudicano solo `hooks.unread` (la risposta meno `state.reply`: l'unica parte che una riparazione puo cambiare): la lingua (`_FRESH`, che il testo gia mostrato altrimenti coprirebbe) e il memo in chat dopo una modifica (`critique.memo_in_chat`). La lingua conta solo le parole proprie della risposta (`language.unquoted`: una clausola citata in inglese e prova, non lingua).
3. **Nessun taglio.** Se un controllo trova qualcosa mentre il modello scrive, il passo smette di mostrare e la generazione prosegue: decide e conta solo il controllo finale. `held` registra quale controllo ha fermato. Riparazione e ricampionamento ricevono `shown_note` (proseguire dalla coda letta senza ripetere); la riparazione non nomina ne si scusa per cio che il controllo ha fermato. Le frasi lunghe (>= 6 parole) gia mostrate non riescono. Invarianti esaurite dopo testo mostrato: nota della voce (rfc/039), run `partial`; senza testo mostrato resta l'errore di oggi.
4. **Narrazione.** Il testo di un passo esce solo oltre 280 caratteri e finche non compare una chiamata a strumento; `narrationShown` li conta.
5. **Dove vale.** `STREAM_REPLY=on`, nessuna critica, nessuna matrice di precedenti, nessuna modifica applicata al documento nella run (`checks.edits`, lo stesso predicato della regola del memo). `STREAM_REPLY=off` ripristina il comportamento precedente senza rilascio.

## Alternatives
- Inoltrare i delta grezzi: testo non verificato nel 5-22% delle risposte, duplicato dopo la riparazione (28 ottobre).
- Bozza in `status.detail`: contro la regola sui dettagli pubblici del 2 novembre.
- Nuovo evento di sostituzione: invisibile alle app installate.
- Tagliare la generazione alla prima frase rifiutata: un falso positivo interrompe strumenti e brucia controlli. Scartato.
- Trattenere ogni testo che "potrebbe" diventare un memo (38bbb61): in staging fermava 4 risposte normali su 4 (tre frasi lunghe sono qualunque spiegazione). Sostituito da `unread`.

## Decision
Proposta 1-5, solo server, rilascio API-only con misura prima/dopo sul tempo al primo testo.

## Consequences
- Prova: tests/test_progressive.py (44), ciascuna regola verificata fallire senza la modifica: citazione rifiutata mai mostrata; continuazione giudicata dopo il testo mostrato; narrazione con citazione errata non ferma lo strumento; confini; memo mostrato prima di una scrittura non rimandato, memo non letto rimandato anche dopo `remove_block`; inglese dopo italiano riscritto, clausola inglese citata no.
- Latenza, primo testo, 5 domande CEO-like in sequenza: spento 9.2/25.4/20.3/15.3 s; produzione 3.6/10.7/10.9/4.2 s (4-16 pezzi per risposta, nessun `held`); decodifica invariata (~31 tok/s); canary d'ingresso 7/7. La fine della run (`done`) non cambia.
- Limite intrinseco: il testo mostrato non si ritira. Una frase senza citazione che supera i controlli resta anche se la riparazione poi la contraddice.
- Non risolve: la scheda norme dopo il testo (compositore occupato fino a `done`; serve un segnale nell'app), la pianificazione legale prima del primo token (7-9 s), il filtro d'ingresso sotto carico (3.8-7.9 s con 3 richieste), il ciclo di ricerche rifiutate del 10:10:54.
