# RFC 021 — Corpus legale privato verificabile

## Stato
Autorizzato dall'utente per archiviazione sul proprio server e valutazioni; training futuro, non avviato.

## Contratto
Originali DOCX immutati, indirizzati da SHA256 e conservati fuori dalle cartelle pubbliche.
Manifest versione1: nome originale, hash, dimensione, famiglia del caso, estrazione e limiti, consenso d'uso dichiarato dall'utente.
Testo estratto conserva ordine e localizzatori OOXML; non attribuisce pagine fisiche ai DOCX.
Allegazioni, tesi difensive e conclusioni richieste non diventano fatti accertati.
Nessuna coppia input/output viene dedotta solo dal nome dei documenti; relazioni e label richiedono evidenza.
Originali separati da estratti, scenari sintetici e candidati training; dati privati non distribuiti con app/repository pubblico.
Famiglie di casi indivise nelle future partizioni training/holdout, per evitare contaminazione.
Valutazioni sviluppate su questi documenti sono regressioni note, non holdout indipendente.
Nessun invio del contenuto a servizi web o provider esterni.

## Prova
Inventario9/9, SHA256 locale=server, permessi directory0700/file0600, ripetizione idempotente senza sovrascrittura divergente.
Conservare versione estrattore e hash output; segnalare revisioni/commenti/note e parti non interpretate.
Verificare l'istanza Ciarlo contro il testo originale, poi usare chat lunghe con richieste reali e cambi di obiettivo.

## Alternative
Non accettata importazione diretta nel fine-tuning: i documenti non sono conversazioni etichettate.
Non accettata pubblicazione degli allegati tra gli artifact del client.
Ripristino: disabilitare consumatori; gli originali restano intatti e non sono modificati dalle valutazioni.

## Realizzato il 2 novembre 2026
Corpus /srv/paperagent/datasets/legal-cases-v1,9 originali verificati byte per byte e nuovamente controllati dopo il rilascio.
Quattro famiglie (Ciarlo,Villa Brasini,Montefibre,Champ Club) e procura SALDOGAS separata non assegnata.
Chat simulate su tutte le famiglie; estrazioni, prompt, candidati e log conservati privatamente.
Generazioni escluse dal training automatico finché non revisionate; evaluations/review-v1.json registra errori di evento
processuale, metadati editor, contraddizioni e timeout.
Nessuna coppia gold certificata; nessun training/distillation/fine-tuning avviato.
RFC022 riguarda il futuro classificatore dedicato e non modifica la separazione per famiglia di questo corpus.
