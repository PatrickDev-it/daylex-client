# RFC 042 — Memoria di lavoro dell'agente (ritirata)

> Status: **WITHDRAWN** (2026-11-12) · sostituita da rfc/043

## Perché è ritirata
- **Premessa sbagliata.** Le "direttive" richiamate dall'avvocato erano state date nella STESSA chat, ore prima,
  e non in un'altra chat. La replica sintetica della conversazione lo conferma: sulle richieste di lavoro
  implicite l'agente ha agito 5 volte su 9.
- **Fuori perimetro.** L'utente non vuole memoria per avvocato né condivisa tra chat. Sono quindi esclusi il
  profilo dell'avvocato (strato B) e il recupero da altre chat (strato C).
- **Più del necessario.** Secondo la ricerca del 2026-11-12 (rfc/043) non servono un registro persistente, un
  profilo, la ricerca sui turni passati né un budget di storia più grande.
- **Dati del cliente.** La versione precedente riportava il nome del caso e la linea difensiva di un cliente
  reale: sono stati rimossi.

## Cosa resta valido
Due difetti reali ma separati, da trattare come voci a parte e misurare con la suite di rfc/043:
- l'esportazione si blocca per falsi errori di grammatica sulle abbreviazioni giuridiche;
- la riscrittura di un atto lungo esaurisce il limite di 12 passi.
