# Fonti giuridiche verificate di PaperAgent

`/opt/paperagent/legal/legal.sqlite` contiene soltanto testi ufficiali pubblicati in open data.
Il file `meta` del database registra lo SHA-256 dei file sorgente e la data di costruzione.
Prima di ogni installazione, `paperagent_server.legal.verify` controlla integrità SQLite,
schema, conteggi, indice FTS, hash delle sorgenti disponibili e un'età massima di 30 giorni.
`/health` espone `legalBuiltAt` per il monitoraggio. Se il controllo fallisce, ricostruire
con `deploy/rebuild.ps1 -FreshLegal`; uno snapshot assente non prova che una norma non esista.

| Fonte | Contenuto | Licenza / condizioni |
|---|---|---|
| Normattiva (IPZS), collezione "Codici" in formato AKN | c.c., c.p.c., c.p., c.p.p., disposizioni di attuazione, codici di settore (vigenza nel nome del file) | Open data Normattiva, riuso consentito con attribuzione |
| Normattiva API `dettaglio-atto-urn` | Costituzione e leggi speciali di uso quotidiano (D.Lgs. 231/2002, L. 247/2012, D.M. 55/2014, D.P.R. 115/2002, …) | Come sopra |
| Corte costituzionale, open data | Sentenze e ordinanze con dispositivo e testo | CC BY-SA 3.0 IT - © Corte costituzionale |

Non inclusi, di proposito:

- **SentenzeWeb / Cassazione**: le condizioni d'uso vietano il trattamento automatizzato e con IA.
  Per questo l'agente non cita mai numeri di Cassazione o di merito che l'utente non abbia fornito:
  li sostituisce con "[giurisprudenza da verificare]".
- **Giustizia amministrativa (Open GA)**: disponibili solo metadati, senza testo verificabile.
- **EUR-Lex**: non ancora integrato.

Gli URL firmati di download di Normattiva non vengono mai salvati.

Di norma se ne occupa `deploy/rebuild.ps1` (dalla postazione; `-FreshLegal` riscarica e ricostruisce la
libreria, e il bias di lingua viene rigenerato da solo quando cambiano modello o libreria).
A mano, sull'host GPU, con un llama-server attivo per il bias di lingua:

```
python -m paperagent_server.legal.build --raw RAW_DIR --out RAW_DIR/legal.sqlite --download
python -m paperagent_server.language_bias --gguf MODEL.gguf --db RAW_DIR/legal.sqlite --out RAW_DIR/lang_bias.json
sudo LEGAL_BUILD=RAW_DIR bash deploy/install.sh
```
