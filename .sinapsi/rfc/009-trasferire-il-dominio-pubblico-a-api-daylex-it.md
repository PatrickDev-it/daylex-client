# RFC 009 — Trasferire il dominio pubblico a api.daylex.it

> Status: ACCEPTED by user request, deployment partial · Classification: LTS CRITICAL

## Criterio di rilascio
Repository, endpoint generati, Caddy e common.env devono indicare solo api.daylex.it.
Il nuovo host deve servire HTTPS e il canale aggiornamenti firmato.
Nessuna traccia del vecchio host deve restare nei sorgenti o artefatti distribuiti.
Il DNS del registrar si verifica separatamente.

## Contesto
Il 2026-11-01 entrambi i nomi risolvevano a 45.155.175.129.
Caddy e common.env remoto usavano ancora il precedente.
API e LLM erano inattivi, Caddy attivo.
PUBLIC_HOST genera endpoint dell'app e canale aggiornamenti.
I client installati hanno endpoint e canale precedenti compilati.
L'utente ha chiesto un taglio immediato e la rimozione del vecchio host.

## Decisione
Cambiare PUBLIC_HOST una volta e rigenerare i due output Dart.
Validare Caddy prima del cambio, verificare TLS e manifest firmato.
Costruire Windows e lo ZIP dei sorgenti Mac con la nuova configurazione.
Non avviare i servizi GPU solo per il cambio dominio.
Non mantenere un redirect legacy: contrasta con la rimozione esplicita.
I client precedenti richiedono reinstallazione manuale.

## Stato verificato 2026-11-02
Il vecchio hostname non risolve più; Caddy serve api.daylex.it con TLS valido.
Windows 0.1.0+3 è pubblicato con manifest firmato sul nuovo dominio.
Lo ZIP Mac b3 e le copie principali non contengono il vecchio hostname.
La nuova UI rimuove un URL salvato senza perdere la chiave.
Il binario Mac firmato richiede macOS e non è pubblicato.
Un archivio storico Mac b1 contiene ancora il vecchio hostname.
La sua eliminazione è stata respinta dalla revisione automatica.

## Reversibilità e conseguenze
I vecchi common.env e Caddyfile restano solo come copie di emergenza non pubblicate.
Il ripristino richiede una scelta operativa esplicita.
La nuova build non aggiorna automaticamente i client legati al canale precedente.
