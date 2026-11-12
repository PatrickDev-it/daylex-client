# ADR 014 — Avanzamento operativo e interfaccia italiana

Stato: accettata. Attua RFC030.

## Decisione
Il servizio pubblica eventi operativi e conteggi misurati; mantiene privati istruzioni interne e battiti del modello.
TurnProgress è l’unica proiezione del lavoro: una scheda persistente per turno, appartenente alla propria conversazione.
Ogni modifica applicata espone ricevuta e confronto prima/dopo; il tempo trascorso non diventa percentuale o stima.
Fine, errore e arresto sono distinti. Dopo riavvio una ricevuta in corso ha esito sconosciuto, mai «non applicata» presunto.
Le evidenze API diventano una scheda con affermazioni, fonti, passaggi, voce e versione; tracciabilità non significa validità giuridica.
UI italiana anche con vecchie preferenze inglesi. Etichette e stati riusano ARB/ModelLabels; modelli iniziali italiani.
Identificatori restano nei contratti e nei dati tecnici copiabili. Originali e citazioni non vengono tradotti.
Terminologia italiana comune anche nelle istruzioni al modello; nessuna sostituzione automatica del testo delle fonti.
Identità grafica precedente conservata, dettagli espandibili e aggiornamento corrente sempre disponibile nel compositore.

## Prove e limiti
327 test Flutter, 697 Python; analisi statica e Ruff puliti. Screenshot chiaro/scuro,390px,testo200% verificati.
Prova reale su bozza legale: avvio locale13ms, prima modifica10.266s, confronto10.268s, conclusione14.360s.
È una singola osservazione, non un miglioramento della latenza del modello né uno SLO.
Il precedente campione commerciale è stato respinto dal filtro: esito conservato, politica di ammissione invariata.
53 titoli del menu macOS tradotti; XML e azioni invariati, compilazione nativa macOS non verificata su Windows.
552 etichette inizialmente censite; audit finale e artefatti in docs/ui-progressiva-2026-11-04.
Distribuzione Windows firmata, servizio con rollback; modello, corpus e configurazione di recupero invariati.
