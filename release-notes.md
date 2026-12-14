# Novità della prossima versione

L'app mostra all'avvocato, una volta installato l'aggiornamento, le righe di questo file che iniziano con un
trattino: da 1 a 12, al massimo 220 caratteri ciascuna, in parole semplici. Vanno riscritte a ogni rilascio
(scripts/sign-release.py le firma con la release); un elenco già mostrato su un computer non viene mostrato di nuovo.

- Se la connessione cade durante un turno, l'assistente continua a lavorare e l'app riprende da dove si era fermata appena la rete torna, entro due minuti.
- Stop ferma subito il lavoro dell'assistente.
- La chat resta ferma mentre leggi: ciò che arriva si aggiunge in fondo senza spostare il resto, e una scheda che hai aperto resta aperta quando scorri.
- Se premi Invio mentre l'assistente lavora, ciò che hai scritto resta nella casella, pronto per il messaggio successivo.
- I documenti che l'assistente esporta vanno nella cartella Download senza aprire finestre, e un file che c'è già non viene mai sovrascritto.
- L'esportazione mostra quando è in corso, non parte due volte con un doppio clic e porta nel file anche le immagini del documento.
- I titoli dei documenti scritti dall'assistente hanno il livello giusto, anche mentre li vedi formarsi.
