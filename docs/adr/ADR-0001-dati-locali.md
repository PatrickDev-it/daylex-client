# ADR-0001 · Conversazioni, progetti e documenti sono dati locali

- **Stato:** accettato
- **Data:** 2026-10-05
- **Ambito:** app desktop (`app/` di daylex-client), rapporto con il server agente

## Contesto

Fino a oggi l'app teneva tutto in memoria: progetti, chat, messaggi e documenti. A ogni riavvio ripartiva dai dati demo e le chat nuove sparivano.

Un avvocato dà per scontato che il lavoro resti dov'è. Una chat su una pratica è lavoro dello studio, come un fascicolo cartaceo.

## Decisione

**Tutto ciò che l'avvocato crea nell'app è un dato locale del computer su cui lavora, e quel computer ne è la fonte di verità.** Questo comprende:
- i progetti;
- le chat: titolo, schede aperte, documento collegato;
- i messaggi, compresi i componenti (card, grafici, riepiloghi delle modifiche);
- i documenti;
- le versioni dei documenti a cui i messaggi rimandano;
- lo storico dei turni per la scheda Review;
- la chat aperta per ultima.

**Il server non conserva le conversazioni.** A ogni richiesta riceve lo storico dalla chat locale e non ne tiene una copia. L'unico dato che il server conserva è il fascicolo degli allegati: il testo estratto e indicizzato, cancellato dopo 30 giorni senza uso. È una copia derivata, non l'originale (vedi "Da fare").

### Dove

Una cartella per utente nei dati applicativi del sistema:
- **Windows:** `%APPDATA%\PaperAgent\data`
- **macOS:** `~/Library/Application Support/PaperAgent/data`
- **Linux:** `~/.local/share/paperagent/data`

La variabile `PAPERAGENT_DATA` sostituisce il percorso, per i test e per gli studi che vogliono la cartella su un disco cifrato o sottoposto a backup.

### Formato

File JSON, uno per entità, con un campo `version` per le migrazioni future:

```
data/
  workspace.json          progetti, chat (senza messaggi), chat attiva
  documents/<id>.json     un documento
  chats/<id>.json         messaggi e turni di una chat
  snapshots/<id>.json     una versione di documento citata in chat (immutabile: scritta una volta)
  preferences.json        tema e lingua scelti dall'avvocato
```

- **Scrittura atomica:** il file temporaneo viene rinominato sul definitivo, così un'interruzione non lascia mai un JSON a metà.
- **Ritardo di salvataggio:** 300 ms dopo l'ultima modifica, più un salvataggio forzato alla chiusura della finestra.
- **Scritture minime:** un documento si riscrive solo se è cambiato; una versione citata in chat non si riscrive mai.
- **File danneggiato o trattenuto:** un file che non è JSON valido si mette da parte (`.corrupt-<ms>`) per una persona; un file che il sistema non lascia leggere (aperto da un antivirus o da un indicizzatore) si riprova per qualche istante e, se resta bloccato, non si tocca: l'app mostra ciò che ha letto e non scrive più nulla fino al riavvio, così nessun file viene sovrascritto senza essere stato letto.

### Cosa non si salva, di proposito

- **La cronologia annulla/ripeti** dei documenti: vale per la sessione di lavoro. Le versioni citate in chat restano, e "Undo agent turn" continua a funzionare dalla Review.
- **Il log dell'agente:** è diagnostica.
- **Ciò che è in corso:** il testo non inviato, gli allegati scelti e non inviati, una risposta che sta arrivando.
- **Le approvazioni in attesa:** dopo un riavvio la richiesta dell'agente non c'è più, quindi la card viene riaperta come rifiutata.

## Alternative considerate

- **Conversazioni sul server.** Scartata: i dati delle pratiche resterebbero su una macchina che lo studio non controlla, l'app smetterebbe di funzionare senza rete, e servirebbero autenticazione per utente e backup lato server prima del necessario.
- **SQLite locale (drift).** Rimandata. Con decine o centinaia di chat, file JSON separati bastano, si leggono a mano e si salvano con un backup qualsiasi. Si torna su questa scelta quando serviranno ricerca testuale su tutte le chat o oltre circa 1.000 chat.
- **`shared_preferences`.** Scartata: non è fatto per documenti di decine di KB.

## Conseguenze

- Riavviare l'app non perde nulla. Una chat ripresa dopo il riavvio continua con lo stesso fascicolo sul server, perché l'id della chat non cambia.
- I dati delle pratiche stanno sul disco dell'avvocato. La loro protezione dipende dal disco (BitLocker o FileVault) e dal backup dello studio, finché non arriva la cifratura applicativa (vedi sotto).
- Nei test (`FLUTTER_TEST`) l'archivio è spento: l'app parte vuota, o dai dati di prova che il test dichiara (ADR-0002), e non scrive su disco.

## Da fare

| # | Punto | Priorità |
|---|---|---|
| 1 | **Originali degli allegati in locale** (`chats/<id>/allegati/`): passati i 30 giorni il server cancella il fascicolo, e l'app deve poterlo ricaricare senza chiedere di nuovo i file all'avvocato. Il server risponde "allegato mancante" e l'app reinvia i byte. | P0 |
| 2 | ~~**Cancellare una chat cancella anche il suo fascicolo sul server** (`DELETE /v1/sessions/{id}/attachments`).~~ Fatto il 5/10/2026 (`AgentController.deleteChat`). | chiuso |
| 3 | **Cifratura a riposo** con una chiave protetta da DPAPI o Keychain, per gli studi senza disco cifrato. | P1 |
| 4 | **Esporta e importa un progetto** (zip della cartella), per cambiare computer o archiviare una pratica chiusa. | P1 |
| 5 | **Pulizia delle versioni orfane** in `snapshots/` dopo la cancellazione delle chat. | P2 |
